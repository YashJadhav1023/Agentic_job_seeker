// Getting Jobs, Questions and the next job ready, without asking too much.
import 'dart:async';

import 'package:agentic_job_seeker/state/fetch_ahead.dart';
import 'package:agentic_job_seeker/state/known.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/state/seen_answers.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'data_world.dart';

const _jobs = 'POST /api/v1/tools/list_jobs';
const _status = 'POST /api/v1/tools/hub_status';
const _questions = 'GET /api/v1/form-questions';

void main() {
  final binding = TestWidgetsFlutterBinding.ensureInitialized();
  late DataWorld world;

  setUp(() async {
    world = DataWorld();
    world.server.answers[_status] = (_) => toolReply({'dry_run': true});
    world.server.answers[_questions] = (_) => jsonReply({'questions': []});
    world.server.answers[_jobs] = (r) => toolReply({
      'jobs': [row(1, 'Data Engineer'), row(2, 'Designer')],
      'total': 2,
    });
    await world.connect();
  });
  tearDown(() => world.dispose());

  FetchAhead start() {
    world.watch(fetchAheadProvider);
    return world.container.read(fetchAheadProvider);
  }

  int asked() => world.server.count(_jobs) + world.server.count(_questions);
  Future<void> status() async {
    world.container.invalidate(statusProvider);
    world.container.read(statusProvider);
    await settle();
  }

  test('questions, jobs and the first job, one at a time', () async {
    var open = 0, most = 0;
    for (final what in [_questions, _jobs]) {
      final answer = world.server.answers[what]!;
      world.server.answers[what] = (r) async {
        open++;
        if (open > most) most = open;
        await Future<void>.delayed(Duration.zero);
        open--;
        return answer(r);
      };
    }
    start();
    await settle(60);
    expect(most, 1);
    expect(world.server.count(_questions), 1);
    expect(world.server.bodies(_jobs).last['job_ids'], [1]);
    expect(asked(), 3);

    // The page opens with it, at once, and the same list is meant.
    final jobs = world.watch(knownJobsProvider(firstJobsFilter));
    final questions = world.watch(knownQuestionsProvider);
    expect(jobs.first.value!['total'], 2);
    expect(questions.first.value, isEmpty);
    expect(world.watch(knownJobProvider(1)).first.value, isNotNull);
  });

  test('not before the server answered well', () async {
    world.server.answers[_status] = (_) => jsonReply({'detail': 'No.'}, 500);
    start();
    await settle();
    expect(asked(), 0);
    world.server.answers[_status] = (_) => toolReply({});
    await status();
    expect(asked(), 3);
  });

  test('not again before two minutes, and only what is old', () async {
    start();
    await settle();
    expect(asked(), 3);
    for (var i = 0; i < 5; i++) {
      await status();
    }
    expect(asked(), 3);
    world.now = world.now.add(const Duration(minutes: 3));
    world.container
        .read(seenAnswersProvider)
        .look(questionsSlot, <Map<String, dynamic>>[]);
    await status();
    expect(world.server.count(_questions), 1, reason: 'just seen');
    expect(asked(), 5);
  });

  test('after an error it waits longer each time', () async {
    world.server.answers[_questions] = (_) => jsonReply({'detail': 'x'}, 500);
    start();
    await settle();
    expect(asked(), 1, reason: 'nothing more after the error');
    var minutes = 0;
    final at = <int>[];
    var before = asked();
    while (minutes < 60) {
      minutes++;
      world.now = world.now.add(const Duration(minutes: 1));
      await status();
      if (asked() != before) at.add(minutes);
      before = asked();
    }
    expect(at, [4, 12, 28, 44, 60]);
  });

  test('at most sixty in an hour', () async {
    final ahead = start();
    await settle();
    for (var i = 10; i < 200; i++) {
      await ahead.nextJob(i);
    }
    expect(asked(), 60);
    world.now = world.now.add(const Duration(minutes: 61));
    await ahead.nextJob(999);
    expect(asked(), 61);
  });

  test('not in the background', () async {
    binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    addTearDown(() {
      binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    });
    final ahead = start();
    await settle();
    await ahead.nextJob(5);
    expect(asked(), 0);
  });

  test('an old answer never replaces what the page just got', () async {
    final slow = Completer<http.Response>();
    world.server.answers[_questions] = (_) => slow.future;
    start();
    await settle();
    world.server.answers[_questions] = (_) => jsonReply({
      'questions': [
        {'id': 7, 'question': 'New?'},
      ],
    });
    final page = world.watch(knownQuestionsProvider);
    await settle();
    expect(page.last.value, hasLength(1));
    slow.complete(jsonReply({'questions': []}));
    await settle();
    world.container.invalidate(knownQuestionsProvider);
    await settle();
    expect(page.last.value, hasLength(1));
  });

  test('another server never gets the answers of the first', () async {
    final slow = Completer<http.Response>();
    world.server.answers[_questions] = (r) => r.url.host == 'jobs.example.com'
        ? slow.future
        : jsonReply({'detail': 'x'}, 500);
    start();
    await settle();
    final before = world.server.asked.length;
    await world.container.read(settingsProvider.notifier).save(secondServer);
    await settle();
    slow.complete(
      jsonReply({
        'questions': [
          {'id': 7, 'question': 'From the first'},
        ],
      }),
    );
    await settle();
    expect(world.server.asked.skip(before).map((r) => r.url.host).toSet(), {
      'other.example.com',
    });
    expect(world.container.read(seenAnswersProvider)[questionsSlot], isNull);
  });

  test('without a server it does nothing', () async {
    world.dispose();
    world = DataWorld(start: const ServerSettings());
    await world.connect();
    final ahead = start();
    await ahead.nextJob(1);
    await settle();
    expect(world.server.asked, isEmpty);
  });
}
