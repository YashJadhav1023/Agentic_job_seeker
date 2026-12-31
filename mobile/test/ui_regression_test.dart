import 'dart:async';
import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/global_search_screen.dart';
import 'package:agentic_job_seeker/ui/screens/home_screen.dart';
import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/common.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:agentic_job_seeker/ui/widgets/schema_form.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

const sampleJob = <String, dynamic>{
  'id': 17,
  'title': 'Flutter Developer',
  'company': 'Example Studio',
  'location': 'Remote',
  'source': 'linkedin',
  'url': 'https://example.com/jobs/17',
  'score': 87,
  'status': 'scored',
  'matched': ['Flutter', 'Dart'],
  'application_method': 'linkedin',
};

const sampleStatus = <String, dynamic>{
  'candidate': 'Demo candidate',
  'keywords': ['Flutter developer', 'Mobile engineer'],
  'locations': ['Remote', 'Bengaluru'],
  'resume': {'exists': true},
  'missing_profile_fields': [],
  'today': {
    'applications': 3,
    'emails_sent': 2,
    'caps': {'applications': 20, 'emails': 10},
  },
  'autopilot': {'stopped': false, 'cooldowns': {}},
  'login_sessions_saved': {'linkedin': true, 'naukri': false, 'indeed': false},
  'real_actions_allowed': false,
};

ApiClient testClient({Future<http.Response> Function(http.Request)? handler}) =>
    ApiClient(
      baseUrl: 'https://example.invalid',
      token: 'test-token',
      httpClient: MockClient(
        handler ??
            (request) async => http.Response(
              jsonEncode({
                'profile': {
                  'search': {
                    'locations': ['Remote'],
                  },
                },
              }),
              200,
            ),
      ),
    );

Widget testApp(
  Widget screen, {
  ApiClient? client,
  double textScale = 1,
  Future<Map<String, dynamic>> Function(JobFilter)? jobs,
  Future<Map<String, dynamic>> Function(String)? runDetail,
}) => ProviderScope(
  overrides: [
    clientProvider.overrideWithValue(client ?? testClient()),
    statusProvider.overrideWith((ref) async => sampleStatus),
    attentionProvider.overrideWith((ref) async => []),
    queueProvider.overrideWith(
      (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
    ),
    runsProvider.overrideWith(
      (ref) async => [
        {
          'run_id': 'search-fixture',
          'kind': 'global-search',
          'state': 'ok',
          'dry_run': true,
          'started': '10 Dec, 10:20',
        },
      ],
    ),
    jobsProvider.overrideWith(
      (ref, filter) async => jobs != null
          ? jobs(filter)
          : {
              'jobs': [sampleJob],
              'total': 1,
              'offset': 0,
              'limit': 30,
              'has_more': false,
            },
    ),
    if (runDetail != null)
      runDetailProvider.overrideWith((ref, id) => runDetail(id)),
  ],
  child: MaterialApp(
    theme: AppTheme.darkTheme,
    builder: (context, child) => MediaQuery(
      data: MediaQuery.of(context)
          .copyWith(textScaler: TextScaler.linear(textScale)),
      child: child!,
    ),
    home: screen,
  ),
);

void main() {
  test('technical and closed outcomes remain separate from review', () {
    final run = <String, dynamic>{
      'application_outcomes': [
        {'status': 'error', 'state': 'retryable'},
        {'status': 'closed', 'state': 'closed'},
      ],
      'outcome_summary': {
        'applications_needing_review': 0,
        'applications_retryable': 1,
        'applications_closed': 1,
      },
    };
    expect(runNeedsReview(run), isFalse);
    expect(runOutcomeText(run), contains('1 to retry later'));
    expect(runOutcomeText(run), contains('1 closed'));
    expect(
      runNeedsReview({
        'application_outcomes': [
          {'status': 'unconfirmed', 'state': 'form_unconfirmed'},
        ],
      }),
      isTrue,
    );
  });

  test('unconfirmed or active applications cannot be launched again', () {
    expect(
      canApplyToJob({...sampleJob, 'application_state': 'closed'}),
      isFalse,
    );
    expect(
      jobNeedsReview({...sampleJob, 'application_state': 'retryable'}),
      isFalse,
    );
    expect(
      canApplyToJob({...sampleJob, 'status': 'form_unconfirmed'}),
      isFalse,
    );
    expect(canApplyToJob({...sampleJob, 'active_run_id': 'apply-1'}), isFalse);
    expect(
      canApplyToJob({...sampleJob, 'application_state': 'running'}),
      isFalse,
    );
    expect(canApplyToJob({...sampleJob, 'status': 'applied'}), isFalse);
    expect(
      jobNeedsReview({...sampleJob, 'application_state': 'login_required'}),
      isTrue,
    );
    expect(
      jobNeedsReview({
        ...sampleJob,
        'status': 'emailed',
        'application_state': 'requires_input',
      }),
      isTrue,
    );
    expect(
      jobMethod({...sampleJob, 'application_method': null}),
      'Method checked before applying',
    );
  });

  testWidgets(
    'chosen jobs use apply_to_jobs and report tool failure without success',
    (tester) async {
      final requests = <http.Request>[];
      await tester.pumpWidget(
        testApp(
          const JobsScreen(),
          client: testClient(
            handler: (request) async {
              if (request.method == 'GET' &&
                  request.url.path == '/api/v1/review') {
                return http.Response('{"items":[]}', 200);
              }
              requests.add(request);
              return http.Response(
                jsonEncode({
                  'tool': 'apply_to_jobs',
                  'is_error': true,
                  'result': {'error': 'Session needs reconnecting'},
                }),
                200,
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.byType(JobCard));
      await tester.tap(find.byType(JobCard));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Apply'));
      await tester.pumpAndSettle();
      expect(requests, isEmpty);
      await tester.ensureVisible(
        find.byKey(const ValueKey('test-first-button')),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('test-first-button')));
      await tester.pumpAndSettle();
      expect(requests.single.url.path, '/api/v1/tools/apply_to_jobs');
      expect(jsonDecode(requests.single.body), {
        'job_ids': [17],
        'dry_run': true,
      });
      expect(find.text('Session needs reconnecting'), findsOneWidget);
      expect(find.textContaining('Practice run started.'), findsNothing);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'live application needs reviewed confirmation and uses explicit false',
    (tester) async {
      final requests = <http.Request>[];
      final response = Completer<http.Response>();
      await tester.pumpWidget(
        testApp(
          const JobsScreen(),
          client: testClient(
            handler: (request) {
              if (request.method == 'GET' &&
                  request.url.path == '/api/v1/review') {
                return Future.value(http.Response('{"items":[]}', 200));
              }
              requests.add(request);
              return response.future;
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.byType(JobCard));
      await tester.tap(find.byType(JobCard));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Apply'));
      await tester.pumpAndSettle();
      expect(find.byType(SwitchListTile), findsNothing);
      expect(requests, isEmpty);
      expect(find.text('Apply now'), findsOneWidget);
      await tester.ensureVisible(
        find.byKey(const ValueKey('apply-now-button')),
      );
      await tester.tap(find.byKey(const ValueKey('apply-now-button')));
      await tester.pump(const Duration(milliseconds: 500));
      expect(requests, hasLength(1));
      expect(jsonDecode(requests.single.body), {
        'job_ids': [17],
        'dry_run': false,
      });
      // While the request is pending the job offers no second Apply and
      // cannot be selected: a long press only opens its details.
      await tester.longPress(find.byType(JobCard));
      await tester.pump(const Duration(milliseconds: 500));
      expect(find.byType(NrCheck), findsNothing);
      expect(find.textContaining('selected'), findsNothing);
      expect(find.byTooltip('Close'), findsOneWidget);
      expect(
        find.text('Apply'),
        findsNothing,
        reason: 'a pending request cannot be duplicated',
      );
      await tester.tap(find.byTooltip('Close'));
      await tester.pump(const Duration(milliseconds: 500));
      response.complete(
        http.Response(
          jsonEncode({
            'tool': 'apply_to_jobs',
            'is_error': false,
            'result': {'run_id': 'apply-fixture'},
          }),
          200,
        ),
      );
      await tester.pumpAndSettle();
      expect(find.textContaining('Application task started.'), findsOneWidget);
      // Starting the task is not proof that the job was applied to.
      expect(
        find.descendant(
          of: find.byType(JobCard),
          matching: find.text('Applied'),
        ),
        findsNothing,
      );
      expect(
        find.descendant(
          of: find.byType(StatusChip),
          matching: find.text('Applied'),
        ),
        findsNothing,
      );
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'queued detail keeps polling until the task reaches a terminal state',
    (tester) async {
      var requests = 0;
      await tester.pumpWidget(
        testApp(
          const RunDetailScreen(runId: 'apply-fixture'),
          runDetail: (_) async {
            requests++;
            final state = requests == 1
                ? 'queued'
                : requests == 2
                ? 'running'
                : 'ok';
            return {
              'run_id': 'apply-fixture',
              'kind': 'autopilot-selected',
              'state': state,
              'queued': state == 'queued',
              'running': state == 'running',
              'dry_run': true,
              'log_tail': [],
            };
          },
        ),
      );
      await tester.pump();
      expect(find.text('Waiting'), findsOneWidget);
      await tester.pump(const Duration(seconds: 3));
      await tester.pump();
      expect(requests, 2);
      expect(find.text('Running'), findsOneWidget);
      await tester.pump(const Duration(seconds: 3));
      await tester.pump();
      expect(requests, 3);
      expect(find.text('Done'), findsOneWidget);
      await tester.pump(const Duration(seconds: 6));
      expect(requests, 3);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'pagination requests the next server page and clear search clears the field',
    (tester) async {
      final offsets = <int>[];
      await tester.pumpWidget(
        testApp(
          const JobsScreen(),
          jobs: (filter) async {
            // Stage count pills ask for per-stage totals; record the To apply list pages.
            if (filter.status == jobsToApplyGroup && !filter.needsReview) {
              offsets.add(filter.offset);
            }
            return {
              'jobs': [
                {
                  ...sampleJob,
                  'title': filter.offset == 0
                      ? 'Flutter Developer'
                      : 'Mobile Engineer',
                },
              ],
              'total': 31,
              'offset': filter.offset,
              'has_more': filter.offset == 0,
              'next_offset': 30,
            };
          },
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('jobs-search')));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField), 'flutter');
      await tester.pump();
      await tester.tap(find.byTooltip('Clear search'));
      await tester.pump();
      expect(
        tester.widget<TextField>(find.byType(TextField)).controller!.text,
        isEmpty,
      );
      await tester.scrollUntilVisible(
        find.text('Next'),
        250,
        scrollable: find.byType(Scrollable).last,
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Next'));
      await tester.pumpAndSettle();
      expect(offsets, [0, 30]);
      expect(find.text('Mobile Engineer'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'primary screens support narrow width and large text without overflow',
    (tester) async {
      tester.view.physicalSize = const Size(320, 800);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      for (final screen in const <Widget>[
        HomeScreen(),
        JobsScreen(),
        GlobalSearchScreen(),
        RunsScreen(),
      ]) {
        await tester.pumpWidget(testApp(screen, textScale: 1.8));
        await tester.pumpAndSettle();
        expect(
          tester.takeException(),
          isNull,
          reason: '${screen.runtimeType} initial layout',
        );
        final scrollables = find.byType(Scrollable);
        if (scrollables.evaluate().isNotEmpty) {
          await tester.drag(scrollables.first, const Offset(0, -450));
          await tester.pumpAndSettle();
          expect(
            tester.takeException(),
            isNull,
            reason: '${screen.runtimeType} scrolled layout',
          );
        }
        await tester.pumpWidget(const SizedBox());
      }
    },
  );

  testWidgets('tools with no arguments are runnable', (tester) async {
    final key = GlobalKey<SchemaFormState>();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SchemaForm(
            key: key,
            properties: const {},
            required: const [],
            onChanged: (_) {},
          ),
        ),
      ),
    );
    await tester.pump();
    expect(key.currentState!.validate(), isTrue);
  });

  testWidgets(
    'integer job IDs are sent as integers and malformed arrays are rejected',
    (tester) async {
      final key = GlobalKey<SchemaFormState>();
      Map<String, dynamic> args = {};
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SchemaForm(
              key: key,
              properties: const {
                'job_ids': {
                  'type': 'array',
                  'items': {'type': 'integer'},
                },
              },
              required: const ['job_ids'],
              onChanged: (value) => args = value,
            ),
          ),
        ),
      );
      await tester.pump();
      await tester.enterText(find.byType(TextFormField), '17, 23');
      expect(key.currentState!.validate(), isTrue);
      expect(args['job_ids'], [17, 23]);
      await tester.enterText(find.byType(TextFormField), '17, wrong');
      expect(key.currentState!.validate(), isFalse);
    },
  );
}
