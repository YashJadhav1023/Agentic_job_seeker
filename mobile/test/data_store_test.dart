// The old answers on the phone: what is kept, what never is, and that no broken
// file stops the app.
import 'dart:convert';
import 'dart:io';

import 'package:agentic_job_seeker/state/last_known_store.dart';
import 'package:agentic_job_seeker/state/seen_answers.dart';
import 'package:flutter_test/flutter_test.dart';

const _server = 'https://jobs.example.com';
const _other = 'https://other.example.com';

void main() {
  late Directory dir;
  late DateTime now;
  setUp(() {
    dir = Directory.systemTemp.createTempSync('nr_store_test');
    now = DateTime.now();
  });
  tearDown(() {
    if (dir.existsSync()) dir.deleteSync(recursive: true);
  });

  LastKnownFiles files({int? maxFile, int? maxTotal, int? maxFiles}) =>
      LastKnownFiles(
        Directory('${dir.path}/last'),
        now: () => now,
        maxFile: maxFile ?? 512 * 1024,
        maxTotal: maxTotal ?? 4 * 1024 * 1024,
        maxFiles: maxFiles ?? 60,
      );
  List<File> onDisk() {
    final root = Directory('${dir.path}/last');
    return root.existsSync()
        ? root.listSync(recursive: true).whereType<File>().toList()
        : [];
  }

  String text() => onDisk().map((f) => f.readAsStringSync()).join('\n');

  test('an answer is there at the next start, with its time', () async {
    final first = files();
    await first.open(_server).write(KeptAnswer.contacts, '', [
      {'name': 'Asha'},
    ], now);
    await first.settled;

    final at = now;
    now = now.add(const Duration(hours: 20));
    final saved = await files().open(_server).read(KeptAnswer.contacts);
    expect(saved!.data, [
      {'name': 'Asha'},
    ]);
    expect(saved.at.millisecondsSinceEpoch, at.millisecondsSinceEpoch);
    expect(
      await files().open(_server).read(KeptAnswer.contacts, 'x'),
      isNull,
      reason: 'another list',
    );
  });

  group('never kept', () {
    test('there is no name for the live and the private things', () {
      // A new name here needs a look at what BRIEF.md allows.
      expect(KeptAnswer.values.map((k) => k.name), [
        'tools', 'jobs', 'job', 'review', 'questions', 'decisions', 'today', //
        'todayNumbers', 'tracker', 'funnel', 'contacts', 'replies',
      ]);
    });

    test('what runs now is taken out of every job', () async {
      final folder = files().open(_server);
      final running = {
        'id': 1,
        'title': 'Data Engineer',
        'application_state': 'running',
        'active_run_id': 'run-77',
        'waiting_for': {'kind': 'your_sign_in', 'text': 'Sign in.'},
        'display': {'state': 'running', 'label': 'Applying'},
      };
      await folder.write(KeptAnswer.job, '1', running, now);
      await folder.write(KeptAnswer.jobs, '', {
        'jobs': [
          running,
          {'id': 2, 'application_state': 'applied', 'active_run_id': null},
        ],
        'total': 2,
      }, now);
      await folder.write(KeptAnswer.review, '', {
        'items': [running],
      }, now);
      expect(text(), isNot(contains('run-77')));
      expect(text(), isNot(contains('your_sign_in')));
      expect(text(), isNot(contains('"running"')));
      final job = (await folder.read(KeptAnswer.job, '1'))!.data as Map;
      expect(job['display']['label'], 'Was in progress');
      final jobs = (await folder.read(KeptAnswer.jobs))!.data as Map;
      expect(jobs['jobs'][1]['application_state'], 'applied');
      expect(running['active_run_id'], 'run-77', reason: 'the page keeps it');
    });

    test('a question a form waits for, and whether sending is on', () async {
      final folder = files().open(_server);
      await folder.write(KeptAnswer.questions, '', [
        {'id': 1, 'question': 'Notice period?'},
        {'id': 2, 'question': 'Live one?', 'live': true},
        {'id': -4, 'question': 'Live too?'},
        'odd',
      ], now);
      await folder.write(KeptAnswer.todayNumbers, '', {
        'applications': 3,
        'emails': 1,
        'dry_run': false,
        'autopilot': {'running': true},
      }, now);
      expect((await folder.read(KeptAnswer.questions))!.data, hasLength(1));
      expect(text(), isNot(contains('dry_run')));
      expect(text(), isNot(contains('autopilot')));
    });

    test('the address of the server', () async {
      await files().open(_server).write(KeptAnswer.tracker, '', {'a': 1}, now);
      expect(text(), isNot(contains('jobs.example.com')));
      expect(onDisk().single.path, isNot(contains('example')));
    });
  });

  group('a file that cannot be used', () {
    test('is as if it was not there, and goes away', () async {
      final folder = files().open(_server);
      await folder.write(KeptAnswer.tracker, '', {'a': 1}, now);
      final file = onDisk().single;
      final good = file.readAsStringSync();
      final odd = <List<int>>[
        [],
        utf8.encode('{'),
        utf8.encode('null'),
        utf8.encode('[1,2]'),
        utf8.encode(good.substring(0, good.length ~/ 2)),
        [0xff, 0xfe, 0x00, 0x80],
        utf8.encode(good.replaceFirst('"format":1', '"format":0')),
        utf8.encode(good.replaceFirst('"kind":"tracker"', '"kind":"jobs"')),
        utf8.encode(good.replaceFirst('"at":', '"when":')),
      ];
      for (final bytes in odd) {
        file.writeAsBytesSync(bytes);
        expect(await files().open(_server).read(KeptAnswer.tracker), isNull);
        expect(file.existsSync(), isFalse);
      }
      // And the next answer is written as always.
      await files().open(_server).write(KeptAnswer.tracker, '', {'a': 2}, now);
      expect((await files().open(_server).read(KeptAnswer.tracker))!.data, {
        'a': 2,
      });
    });

    test('a folder in its place, or a storage that is gone', () async {
      final folder = files().open(_server);
      await folder.write(KeptAnswer.tracker, '', {'a': 1}, now);
      final path = onDisk().single.path;
      File(path).deleteSync();
      Directory(path).createSync();
      await folder.write(KeptAnswer.tracker, '', {'a': 2}, now);
      expect(await folder.read(KeptAnswer.tracker), isNull);
      // The root is a file: nothing can be written at all.
      File('${dir.path}/file').writeAsStringSync('x');
      final none = LastKnownFiles(Directory('${dir.path}/file'));
      await none.open(_server).write(KeptAnswer.tracker, '', {'a': 1}, now);
      expect(await none.open(_server).read(KeptAnswer.tracker), isNull);
      await none.wipe();
      final without = LastKnownFiles(null);
      await without.open(_server).write(KeptAnswer.tracker, '', {'a': 1}, now);
      expect(await without.open(_server).read(KeptAnswer.tracker), isNull);
      await without.wipe();
    });

    test('closed while writing: the older answer stays whole', () async {
      final folder = files().open(_server);
      await folder.write(KeptAnswer.tracker, '', {'a': 1}, now);
      final path = onDisk().single.path;
      File('$path.tmp').writeAsStringSync('{"format":1,"da');
      final next = files();
      final saved = await next.open(_server).read(KeptAnswer.tracker);
      expect(saved!.data, {'a': 1});
      expect(File('$path.tmp').existsSync(), isFalse);
    });

    test('something that cannot be written is left out', () async {
      final folder = files().open(_server);
      await folder.write(KeptAnswer.tracker, '', {'a': DateTime.now()}, now);
      await folder.write(KeptAnswer.jobs, '', 'text', now);
      expect(await folder.read(KeptAnswer.tracker), isNull);
    });
  });

  group('limits', () {
    test(
      'an answer that is too large is not kept, nor the older one',
      () async {
        final folder = files(maxFile: 300).open(_server);
        await folder.write(KeptAnswer.tracker, '', {'a': 1}, now);
        await folder.write(KeptAnswer.tracker, '', {'a': 'x' * 400}, now);
        expect(onDisk(), isEmpty);
      },
    );

    test('the oldest go first, by number and by size', () async {
      final few = files(maxFiles: 3);
      final folder = few.open(_server);
      for (var i = 0; i < 6; i++) {
        await folder.write(KeptAnswer.job, '$i', {'id': i}, now);
        for (final file in onDisk()) {
          // Files of the same second have no order on some systems.
          file.setLastModifiedSync(
            file.lastModifiedSync().subtract(const Duration(seconds: 10)),
          );
        }
      }
      expect(onDisk(), hasLength(3));
      expect((await folder.read(KeptAnswer.job, '5'))!.data, {'id': 5});
      expect(await folder.read(KeptAnswer.job, '0'), isNull);

      await few.wipe();
      final small = files(maxTotal: 1000).open(_server);
      for (var i = 0; i < 6; i++) {
        await small.write(KeptAnswer.job, '$i', {'id': i, 'x': 'x' * 200}, now);
      }
      final size = onDisk().fold(0, (sum, f) => sum + f.lengthSync());
      expect(size, lessThanOrEqualTo(1000));
    });

    test('too old, from yesterday, or from the future', () async {
      final folder = files().open(_server);
      await folder.write(KeptAnswer.tracker, '', {'a': 1}, now);
      await folder.write(KeptAnswer.today, '', {'a': 1}, now);
      await folder.write(KeptAnswer.todayNumbers, '', {'emails': 1}, now);
      final start = now;
      now = start.add(const Duration(days: 1));
      final next = files().open(_server);
      expect(await next.read(KeptAnswer.today), isNull);
      expect(await next.read(KeptAnswer.todayNumbers), isNull);
      expect(await next.read(KeptAnswer.tracker), isNotNull);
      now = start.subtract(const Duration(hours: 1));
      expect(await files().open(_server).read(KeptAnswer.tracker), isNull);
      await files().open(_server).write(KeptAnswer.tracker, '', {'a': 1}, now);
      now = now.add(const Duration(days: 15));
      expect(await files().open(_server).read(KeptAnswer.tracker), isNull);
    });

    test('memory too: the oldest answer goes', () {
      final seen = SeenAnswers();
      for (var i = 0; i < 200; i++) {
        seen.look('job:$i', {'id': i});
      }
      expect(seen['job:0'], isNull);
      expect(seen['job:199'], isNotNull);
    });
  });

  group('removed', () {
    test('everything with a wipe, also what is still on its way', () async {
      final store = files();
      final folder = store.open(_server);
      await folder.write(KeptAnswer.tracker, '', {'a': 1}, now);
      final late = folder.write(KeptAnswer.contacts, '', [], now);
      await store.wipe();
      await late;
      await folder.write(KeptAnswer.contacts, '', [], now);
      folder.taps!.save({'n1': ('k', now)});
      expect(onDisk(), isEmpty);
      expect(await folder.read(KeptAnswer.tracker), isNull);
      // The new connection works.
      await store.open(_server).write(KeptAnswer.tracker, '', {'a': 2}, now);
      expect(onDisk(), hasLength(1));
    });

    test('the answers of another server, when one is opened', () async {
      await files().open(_server).write(KeptAnswer.tracker, '', {'a': 1}, now);
      final next = files();
      final other = next.open(_other);
      expect(await other.read(KeptAnswer.tracker), isNull);
      await next.settled;
      expect(onDisk(), isEmpty);
    });
  });

  group('answers out of order', () {
    test('one that was asked for earlier never wins', () {
      final seen = SeenAnswers();
      final first = seen.ask();
      final second = seen.ask();
      seen.look('a', 'new', asked: second);
      seen.look('a', 'old', asked: first);
      expect(seen['a']!.value, 'new');
    });

    test('a page does not put back what it got before', () {
      final seen = SeenAnswers();
      final own = {'n': 1};
      seen.look('a', own);
      final time = seen['a']!.at;
      seen.look('a', own);
      expect(seen['a']!.at, time, reason: 'the same answer is no new one');
      seen.look('a', {'n': 2}, asked: seen.ask());
      seen.look('a', own);
      expect(seen['a']!.value, {'n': 2});
      seen.look('a', {'n': 3});
      expect(seen['a']!.value, {'n': 3});
    });

    test('on the disk the last one written counts', () async {
      final folder = files().open(_server);
      await Future.wait([
        for (var i = 0; i < 10; i++)
          folder.write(KeptAnswer.tracker, '', {'a': i}, now),
      ]);
      expect((await folder.read(KeptAnswer.tracker))!.data, {'a': 9});
    });
  });
}
