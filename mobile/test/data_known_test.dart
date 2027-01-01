// Old answers first, then the new one: slow, failing, out of order, another
// server, and the app closed in the middle.
import 'dart:async';
import 'dart:io';

import 'package:agentic_job_seeker/state/known.dart';
import 'package:agentic_job_seeker/state/last_known_store.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart'
    show reviewProvider;
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'data_world.dart';

const _jobs = 'POST /api/v1/tools/list_jobs';
const _status = 'POST /api/v1/tools/hub_status';
const _questions = 'GET /api/v1/form-questions';
const _review = 'GET /api/v1/review';

Map<String, dynamic> _list(List<Map<String, dynamic>> jobs) => {
  'jobs': jobs,
  'total': jobs.length,
};

void main() {
  late DataWorld world;
  tearDown(() => world.dispose());

  test('a first load is loading, never an empty list or a number', () async {
    world = DataWorld();
    final gate = Completer<http.Response>();
    world.server.answers[_jobs] = (_) => gate.future;
    await world.connect();
    final seen = world.watch(knownJobsProvider(firstJobsFilter));
    await settle();
    expect(seen.every((k) => k.loading && !k.broken), isTrue);
    expect(seen.last.value, isNull);
    expect(seen.last.asOf(), '');
    gate.complete(toolReply(_list([row(1, 'Data Engineer')])));
    await settle();
    expect(seen.last.current, isTrue);
    expect(seen.last.refreshing, isFalse);
    expect(seen.last.value!['total'], 1);
  });

  test('a failed load is broken, never empty', () async {
    world = DataWorld();
    world.server.answers[_questions] = (_) => jsonReply({'detail': 'No.'}, 500);
    await world.connect();
    final seen = world.watch(knownQuestionsProvider);
    await settle();
    expect(seen.last.broken, isTrue);
    expect(seen.last.loading, isFalse);
    expect(seen.last.value, isNull);
    expect('${seen.last.failed}', contains('No.'));
  });

  test(
    'the old list stays while it is refreshed, and when that fails',
    () async {
      world = DataWorld();
      var answer = Completer<http.Response>();
      world.server.answers[_review] = (_) => answer.future;
      await world.connect();
      final seen = world.watch(knownReviewProvider);
      answer.complete(jsonReply({'items': [], 'counts': {}}));
      await settle();
      final at = world.now;
      expect(seen.last.current, isTrue);

      answer = Completer();
      world.now = world.now.add(const Duration(minutes: 30));
      world.container.invalidate(reviewProvider);
      await settle();
      expect(seen.last.refreshing, isTrue);
      expect(seen.last.value, isNotNull);
      expect(seen.last.old, isTrue, reason: 'half an hour old');
      expect(seen.last.asOf(now: world.now), 'As of 12:00');

      answer.complete(jsonReply({'detail': 'Down.'}, 503));
      await settle();
      expect(seen.last.refreshing, isFalse);
      expect(seen.last.failed, isNotNull);
      expect(seen.last.value, isNotNull);
      expect(seen.last.at, at);
      expect(seen.last.now, isNull);
    },
  );

  test('an answer that comes late never replaces the newer one', () async {
    world = DataWorld();
    final answers = <Completer<http.Response>>[];
    world.server.answers[_review] = (_) {
      answers.add(Completer());
      return answers.last.future;
    };
    await world.connect();
    final seen = world.watch(knownReviewProvider);
    await settle();
    world.container.invalidate(reviewProvider);
    await settle();
    expect(answers, hasLength(2));
    answers[1].complete(jsonReply({'items': [], 'n': 'new'}));
    await settle();
    answers[0].complete(jsonReply({'items': [], 'n': 'old'}));
    await settle();
    expect(seen.last.value!['n'], 'new');
    expect(seen.where((k) => k.value?['n'] == 'old'), isEmpty);
  });

  test('sending on or off and what runs are never shown old as now', () async {
    world = DataWorld();
    world.server.answers[_status] = (_) => toolReply({'dry_run': false});
    await world.connect();
    final seen = world.watch(knownStatusProvider);
    await settle();
    expect(seen.last.now, isNotNull);
    world.server.answers[_status] = (_) => Completer<http.Response>().future;
    world.now = world.now.add(const Duration(minutes: 5));
    world.container.invalidate(statusProvider);
    await settle();
    expect(seen.last.now, isNull);
    expect(seen.last.value, isNotNull, reason: 'for "last seen 12:00"');
  });

  testWidgets('the status gets old by itself when nobody asks', (tester) async {
    world = DataWorld();
    world.server.answers[_status] = (_) => toolReply({'dry_run': false});
    await world.connect();
    final seen = world.watch(knownStatusProvider);
    await tester.pump(const Duration(milliseconds: 10));
    expect(seen.last.now, isNotNull);
    world.now = world.now.add(const Duration(seconds: 92));
    await tester.pump(const Duration(seconds: 92));
    expect(seen.last.now, isNull);
    world.container.dispose();
  });

  test('a refused access code shows nothing of before', () async {
    world = DataWorld();
    world.server.answers[_review] = (_) => jsonReply({'items': []});
    await world.connect();
    final seen = world.watch(knownReviewProvider);
    await settle();
    expect(seen.last.value, isNotNull);
    world.server.answers[_review] = (_) =>
        jsonReply({'detail': 'Unauthorized'}, 401);
    world.container.invalidate(reviewProvider);
    await settle();
    expect(seen.last.broken, isTrue);
  });

  test(
    'another server starts with nothing, also when the old one answers late',
    () async {
      world = DataWorld();
      final late = Completer<http.Response>();
      world.server.answers[_review] = (r) => r.url.host == 'jobs.example.com'
          ? late.future
          : jsonReply({'items': [], 'n': 'second'});
      world.server.answers[_questions] = (_) => jsonReply({
        'questions': [
          {'id': 1, 'question': 'Notice period?'},
        ],
      });
      await world.connect();
      final review = world.watch(knownReviewProvider);
      final questions = world.watch(knownQuestionsProvider);
      await settle();
      expect(questions.last.value, hasLength(1));
      final again = Completer<http.Response>();
      world.server.answers[_questions] = (_) => again.future;
      await world.container.read(settingsProvider.notifier).save(secondServer);
      await settle();
      expect(questions.last.loading, isTrue);
      late.complete(jsonReply({'items': [], 'n': 'first'}));
      await settle();
      expect(review.last.value!['n'], 'second');
      expect(review.where((k) => k.value?['n'] == 'first'), isEmpty);
    },
  );

  test('a job opens with what the list showed, then its own facts', () async {
    world = DataWorld();
    final one = Completer<http.Response>();
    world.server.answers[_jobs] = (r) => r.body.contains('job_ids')
        ? one.future
        : toolReply(_list([row(1, 'Data Engineer'), row(2, 'Designer')]));
    await world.connect();
    world.watch(knownJobsProvider(firstJobsFilter));
    await settle();
    final job = world.watch(knownJobProvider(2));
    await settle();
    expect(job.first.value!['title'], 'Designer');
    expect(job.last.refreshing, isTrue);
    expect(job.last.current, isFalse);
    one.complete(
      toolReply(
        _list([
          {...row(2, 'Designer'), 'description': 'Long text'},
        ]),
      ),
    );
    await settle();
    expect(job.last.value!['description'], 'Long text');
    expect(job.last.current, isTrue);
  });

  test('a list opened again is shown and asked again, once', () async {
    world = DataWorld();
    world.server.answers[_jobs] = (_) =>
        toolReply(_list([row(1, 'Data Engineer')]));
    await world.connect();
    final page = world.container.listen(
      knownJobsProvider(firstJobsFilter),
      (_, _) {},
    );
    await settle();
    page.close();
    await settle();
    world.now = world.now.add(const Duration(minutes: 3));
    final seen = world.watch(knownJobsProvider(firstJobsFilter));
    expect(seen.first.value, isNotNull);
    await settle();
    expect(world.server.count(_jobs), 2);
    expect(seen.last.at, world.now);
  });

  test('times read like a clock', () {
    world = DataWorld();
    final now = DateTime(2027, 1, 4, 9);
    String at(DateTime t) => knownTime(t, now: now);
    expect(at(DateTime(2027, 1, 4, 0, 5)), '0:05');
    expect(at(DateTime(2027, 1, 3, 23, 59)), 'yesterday, 23:59');
    expect(at(DateTime(2026, 12, 31, 9, 5)), '31 Dec, 9:05');
  });

  group('the app closed and opened again', () {
    late Directory dir;
    LastKnownFiles files() =>
        LastKnownFiles(Directory('${dir.path}/last'), now: () => world.now);
    setUp(() => dir = Directory.systemTemp.createTempSync('nr_known_test'));
    tearDown(() async {
      await world.container.read(lastKnownFilesProvider).settled;
      dir.deleteSync(recursive: true);
    });
    Future<void> disk() async {
      for (var i = 0; i < 6; i++) {
        await settle();
        await world.container.read(lastKnownFilesProvider).settled;
      }
    }

    setUp(() async {
      late DataWorld first;
      final store = LastKnownFiles(
        Directory('${dir.path}/last'),
        now: () => first.now,
      );
      first = world = DataWorld(files: store);
      world.server.answers[_jobs] = (_) =>
          toolReply(_list([row(1, 'Data Engineer')]));
      world.server.answers[_status] = (_) => toolReply({
        'dry_run': false,
        'today': {
          'applications': 4,
          'emails_sent': 2,
          'caps': {'applications': 10},
        },
      });
      await world.connect();
      world
        ..watch(knownJobsProvider(firstJobsFilter))
        ..watch(knownStatusProvider)
        ..watch(knownTodayNumbersProvider);
      await disk();
      world.dispose();
    });

    test('the lists and the numbers of today are there, in the past', () async {
      world = DataWorld(files: files());
      world.now = world.now.add(const Duration(hours: 2));
      for (final what in [_jobs, _status]) {
        world.server.answers[what] = (_) => Completer<http.Response>().future;
      }
      await world.connect();
      final jobs = world.watch(knownJobsProvider(firstJobsFilter));
      final numbers = world.watch(knownTodayNumbersProvider);
      final status = world.watch(knownStatusProvider);
      await disk();
      expect(jobs.last.value!['jobs'], hasLength(1));
      expect(jobs.last.old, isTrue);
      expect(jobs.last.refreshing, isTrue);
      expect(jobs.last.asOf(now: world.now), 'As of 12:00');
      expect(numbers.last.value!.applications, 4);
      expect(numbers.last.value!.limit, 10);
      expect(numbers.last.now, isNull);
      expect(status.last.loading, isTrue, reason: 'there is no old status');
    });

    test('without a connection the old list stays and says why', () async {
      world = DataWorld(files: files());
      world.server.answers[_jobs] = (_) =>
          throw http.ClientException('Connection refused');
      await world.connect();
      final jobs = world.watch(knownJobsProvider(firstJobsFilter));
      await disk();
      expect(jobs.last.value, isNotNull);
      expect(jobs.last.failed, isNotNull);
      expect(jobs.last.broken, isFalse);
    });

    test('an old answer never replaces a new one that was faster', () async {
      world = DataWorld(files: files());
      world.server.answers[_jobs] = (_) => toolReply(_list([]));
      await world.connect();
      final jobs = world.watch(knownJobsProvider(firstJobsFilter));
      await disk();
      expect(jobs.last.value!['jobs'], isEmpty);
      expect(jobs.last.current, isTrue);
      final fresh = jobs.indexWhere((k) => k.current);
      expect(jobs.skip(fresh).every((k) => k.current || k.refreshing), isTrue);
    });

    for (final (name, to) in [
      ('disconnecting', const ServerSettings()),
      ('another server', secondServer),
      (
        'another access code',
        ServerSettings(baseUrl: firstServer.baseUrl, token: 'u' * 40),
      ),
    ]) {
      test('$name removes everything', () async {
        world = DataWorld(files: files());
        await world.connect();
        world.watch(knownJobsProvider(firstJobsFilter));
        await disk();
        world.server.answers.clear();
        await world.container.read(settingsProvider.notifier).save(to);
        await disk();
        final left = Directory('${dir.path}/last');
        expect(
          left.existsSync()
              ? left.listSync(recursive: true).whereType<File>()
              : const <File>[],
          isEmpty,
        );
        expect(
          world.container.read(knownJobsProvider(firstJobsFilter)).value,
          isNull,
        );
      });
    }

    test('changing the look removes nothing', () async {
      world = DataWorld(files: files());
      world.server.answers[_jobs] = (_) => Completer<http.Response>().future;
      await world.connect();
      final jobs = world.watch(knownJobsProvider(firstJobsFilter));
      await world.container
          .read(settingsProvider.notifier)
          .save(firstServer.copyWith(fcmPermissionPrompted: true));
      await disk();
      expect(jobs.last.value, isNotNull);
    });

    test('closed in the middle of disconnecting: nothing stays', () async {
      world = DataWorld(files: files(), start: const ServerSettings());
      await world.connect();
      await disk();
      expect(Directory('${dir.path}/last').existsSync(), isFalse);
    });
  });
}
