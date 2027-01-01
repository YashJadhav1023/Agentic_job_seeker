import 'dart:convert';
import 'dart:io';

/// A short mark of [text] that is the same after a restart. Not a secret code.
String digestOf(String text) => digestBytes(utf8.encode(text));

String digestBytes(List<int> bytes) {
  // FNV-1a, 64 bits.
  var hash = 0xcbf29ce484222325;
  for (final byte in bytes) {
    hash = (hash ^ byte) * 0x100000001b3;
  }
  return '${hash.toUnsigned(64).toRadixString(16)}${bytes.length.toRadixString(36)}'
      .replaceAll('-', 'n');
}

/// A change without a known result, and the id it was sent with.
typedef OpenTap = (String id, DateTime at);

/// Keeps the ids of changes whose result is not known. The app can be closed
/// between a tap and its answer: the same tap after that is then still a repeat
/// for the server and not a second application.
abstract class TapMemory {
  Map<String, OpenTap> load();
  void save(Map<String, OpenTap> taps);
}

/// In the app's private storage. Only marks and ids, never what was sent.
class FileTapMemory implements TapMemory {
  const FileTapMemory(this.file);
  final File file;

  @override
  Map<String, OpenTap> load() {
    try {
      final raw = jsonDecode(file.readAsStringSync());
      if (raw is! Map) return {};
      return {
        for (final entry in raw.entries)
          if (entry.value case [final String id, final int at])
            '${entry.key}': (id, DateTime.fromMillisecondsSinceEpoch(at)),
      };
    } catch (_) {
      return {}; // No file yet, or a broken one.
    }
  }

  @override
  void save(Map<String, OpenTap> taps) {
    try {
      if (taps.isEmpty) {
        if (file.existsSync()) file.deleteSync();
        return;
      }
      file.parent.createSync(recursive: true);
      final next = File('${file.path}.tmp')
        ..writeAsStringSync(
          jsonEncode({
            for (final e in taps.entries)
              e.key: [e.value.$1, e.value.$2.millisecondsSinceEpoch],
          }),
          flush: true,
        );
      next.renameSync(file.path);
    } catch (_) {
      // Full or locked storage: the id is still kept until the app closes.
    }
  }
}
