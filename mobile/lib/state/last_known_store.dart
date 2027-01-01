import 'dart:async';
import 'dart:convert';
import 'dart:io';

import '../api/tap_memory.dart';
import '../models/read.dart';

/// The answers that may be kept on the phone. Only these: what runs now, open
/// sign-in requests, whether sending is on, the profile, keys and accounts are
/// not in this list and so cannot be written down.
enum KeptAnswer {
  tools(_same),
  jobs(_jobList),
  job(_oneJob),
  review(_review),
  questions(_savedQuestions),
  decisions(_same),
  today(_same, onlyToday: true),
  todayNumbers(_numbers, onlyToday: true),
  tracker(_same),
  funnel(_same),
  contacts(_same),
  replies(_same);

  const KeptAnswer(this._clean, {this.onlyToday = false});

  /// Takes out what must not be shown later as if it was still so.
  final Object? Function(Object? answer) _clean;

  /// A number of today is wrong tomorrow.
  final bool onlyToday;
}

Object? _same(Object? answer) => answer;

const _activeStates = {'queued', 'running'};

/// A job without what was only true at that moment.
Object? _oneJob(Object? raw) {
  final job = readMap(raw);
  if (job == null) return raw;
  final display = readMap(job['display']);
  final active =
      _activeStates.contains(job['application_state']) ||
      '${job['active_run_id'] ?? ''}'.isNotEmpty ||
      display?['state'] == 'running';
  job
    ..remove('active_run_id')
    ..remove('waiting_for');
  if (active) {
    job['application_state'] = 'was_running';
    job['display'] = {
      'state': 'was_running',
      'label': 'Was in progress',
      'action': 'view',
      'url': '',
    };
  }
  return job;
}

Object? _rows(Object? raw, String key) {
  final data = readMap(raw);
  if (data == null || data[key] is! List) return raw;
  return data..[key] = [for (final row in data[key] as List) _oneJob(row)];
}

Object? _jobList(Object? raw) => _rows(raw, 'jobs');
Object? _review(Object? raw) => _rows(raw, 'items');

/// A question a form waits for right now has an end. It is not kept.
Object? _savedQuestions(Object? raw) => raw is List
    ? [
        for (final row in raw)
          if (row is Map &&
              row['live'] != true &&
              (readInt(row['id']) ?? 0) > 0)
            row,
      ]
    : raw;

/// Of the status only the counters of the day.
Object? _numbers(Object? raw) {
  final data = readMap(raw);
  return data == null
      ? null
      : {
          for (final key in const [
            'applications',
            'emails',
            'limit',
            'no_limit',
          ])
            if (data.containsKey(key)) key: data[key],
        };
}

class SavedAnswer {
  const SavedAnswer(this.data, this.at);
  final Object? data;
  final DateTime at;
}

/// The files with the last answers, in [root]. One server at a time: another
/// server, or none, throws everything away.
///
/// Nothing here ever throws. Without storage the app simply has no old answers.
class LastKnownFiles {
  LastKnownFiles(
    this.root, {
    DateTime Function()? now,
    this.maxFile = 512 * 1024,
    this.maxTotal = 4 * 1024 * 1024,
    this.maxFiles = 60,
    this.maxAge = const Duration(days: 14),
  }) : now = now ?? DateTime.now;

  /// Null: nothing is written, for tests and systems without private storage.
  final Directory? root;
  final DateTime Function() now;
  final int maxFile;
  final int maxTotal;
  final int maxFiles;
  final Duration maxAge;

  static const _format = 1;

  /// Goes up with every [wipe]. A late answer of before is then not written.
  int _age = 0;
  Future<void> _line = Future.value();

  /// One after another: a later answer never loses against an earlier one.
  Future<T?> _inLine<T>(Future<T?> Function() work) {
    final done = _line
        .then((_) => work())
        .then<T?>((value) => value, onError: (Object _) => null);
    _line = done.then((_) {});
    return done;
  }

  /// Everything asked for so far is on the disk.
  Future<void> get settled => _line;

  Directory _folder(String server) =>
      Directory('${root!.path}${Platform.pathSeparator}${digestOf(server)}');

  String _name(KeptAnswer kind, String variant) =>
      '${kind.name}-${digestOf(variant)}.json';

  LastKnownFolder open(String server) {
    final folder = LastKnownFolder._(this, server, _age);
    if (root != null) {
      unawaited(_inLine(() => _tidy(server)));
    }
    return folder;
  }

  /// Removes everything, of every server.
  Future<void> wipe() {
    _age++;
    final dir = root;
    if (dir == null) return Future.value();
    return _inLine<void>(() async {
      if (!await dir.exists()) return;
      try {
        await dir.delete(recursive: true);
      } on FileSystemException {
        // One file is still open: take the others.
        await for (final entry in dir.list(recursive: true)) {
          if (entry is File) await _drop(entry);
        }
      }
    });
  }

  static Future<void> _drop(File file) async {
    try {
      await file.delete();
    } on FileSystemException {
      // Gone already, or still open. It is tried again at the next start.
    }
  }

  /// At the start: other servers, half written and old files go, then the
  /// oldest until the rest is small enough.
  Future<void> _tidy(String server) async {
    final dir = root!;
    if (!await dir.exists()) return;
    final mine = _folder(server).path;
    final files = <(File, FileStat)>[];
    await for (final entry in dir.list()) {
      if (entry is Directory && entry.path == mine) {
        await for (final file in entry.list()) {
          if (file is! File || file.path.endsWith('taps.json')) continue;
          final stat = await file.stat();
          if (file.path.endsWith('.tmp') ||
              now().difference(stat.modified) > maxAge) {
            await _drop(file);
          } else {
            files.add((file, stat));
          }
        }
      } else {
        try {
          await entry.delete(recursive: true);
        } on FileSystemException {
          // At the next start.
        }
      }
    }
    await _trim(files);
  }

  Future<void> _trim(List<(File, FileStat)> files) async {
    files.sort((a, b) => b.$2.modified.compareTo(a.$2.modified));
    var size = 0;
    for (final (i, (file, stat)) in files.indexed) {
      size += stat.size;
      if (i >= maxFiles || size > maxTotal) await _drop(file);
    }
  }
}

/// The answers of one server.
class LastKnownFolder {
  LastKnownFolder._(this._files, this.server, this._age);
  final LastKnownFiles _files;
  final String server;
  final int _age;

  final _written = <String, (String, DateTime)>{};

  bool get _gone => _files.root == null || _age != _files._age;

  /// The ids of taps without a known result live beside the answers, so they
  /// go with them.
  late final TapMemory? taps = _files.root == null ? null : _FolderTaps(this);

  Future<SavedAnswer?> read(KeptAnswer kind, [String variant = '']) async {
    if (_gone) return null;
    return _files._inLine(() async {
      if (_gone) return null;
      final file = File(
        '${_files._folder(server).path}${Platform.pathSeparator}'
        '${_files._name(kind, variant)}',
      );
      if (!await file.exists()) return null;
      try {
        if (await file.length() > _files.maxFile * 2) {
          throw const FormatException('too large');
        }
        final saved = jsonDecode(await file.readAsString());
        final at = DateTime.fromMillisecondsSinceEpoch(saved['at'] as int);
        final age = _files.now().difference(at);
        if (saved['format'] != LastKnownFiles._format ||
            saved['kind'] != kind.name ||
            saved['variant'] != variant ||
            saved['server'] != digestOf(server) ||
            // A clock that was changed: nobody knows how old it is.
            age < const Duration(minutes: -5) ||
            age > _files.maxAge ||
            (kind.onlyToday && !_sameDay(at, _files.now()))) {
          throw const FormatException('not usable');
        }
        return SavedAnswer(saved['data'], at);
      } catch (_) {
        // Broken, half written, or from an older app.
        await LastKnownFiles._drop(file);
        return null;
      }
    });
  }

  Future<void> write(
    KeptAnswer kind,
    String variant,
    Object? answer,
    DateTime at,
  ) async {
    if (_gone) return;
    final name = _files._name(kind, variant);
    final List<int> bytes;
    try {
      final data = jsonEncode(kind._clean(answer));
      final mark = digestOf(data);
      final last = _written[name];
      if (last != null &&
          last.$1 == mark &&
          at.difference(last.$2).abs() < const Duration(minutes: 1)) {
        return; // The same again, a moment later.
      }
      _written[name] = (mark, at);
      final head = jsonEncode({
        'format': LastKnownFiles._format,
        'kind': kind.name,
        'variant': variant,
        'server': digestOf(server),
        'at': at.millisecondsSinceEpoch,
      });
      bytes = utf8.encode(
        '${head.substring(0, head.length - 1)},"data":$data}',
      );
    } catch (_) {
      return; // Not an answer that can be written.
    }
    await _files._inLine<void>(() async {
      if (_gone) return;
      final dir = _files._folder(server);
      final path = '${dir.path}${Platform.pathSeparator}$name';
      if (bytes.length > _files.maxFile) {
        // The old one would be older than it has to be.
        await LastKnownFiles._drop(File(path));
        return;
      }
      await dir.create(recursive: true);
      // The app can be closed while it writes: the old file stays whole.
      final next = File('$path.tmp');
      await next.writeAsBytes(bytes, flush: true);
      if (_gone) {
        await LastKnownFiles._drop(next);
        return;
      }
      await next.rename(path);
      await _files._trim([
        await for (final file in dir.list())
          if (file is File && !file.path.endsWith('taps.json'))
            (file, await file.stat()),
      ]);
    });
  }
}

class _FolderTaps implements TapMemory {
  _FolderTaps(this._folder)
    : _file = FileTapMemory(
        File(
          '${_folder._files._folder(_folder.server).path}'
          '${Platform.pathSeparator}taps.json',
        ),
      );
  final LastKnownFolder _folder;
  final FileTapMemory _file;

  @override
  Map<String, OpenTap> load() => _folder._gone ? {} : _file.load();

  @override
  void save(Map<String, OpenTap> taps) {
    if (!_folder._gone) _file.save(taps);
  }
}

bool _sameDay(DateTime a, DateTime b) {
  final x = a.toLocal(), y = b.toLocal();
  return x.year == y.year && x.month == y.month && x.day == y.day;
}
