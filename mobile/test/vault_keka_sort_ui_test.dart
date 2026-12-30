import 'dart:convert';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/recruiter_inbox_screen.dart';
import 'package:agentic_job_seeker/ui/screens/settings_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/common.dart';
import 'package:agentic_job_seeker/ui/widgets/conversion.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show sampleJob, testApp, testClient;

void _phone(WidgetTester t, {double width = 320}) {
  t.view.physicalSize = Size(width, 2400);
  t.view.devicePixelRatio = 1;
  addTearDown(t.view.resetPhysicalSize);
  addTearDown(t.view.resetDevicePixelRatio);
}

Finder _chip(String label) =>
    find.byWidgetPredicate((w) => w is StatusChip && w.label == label);

void main() {
  group('JobFilter sort', () {
    test('participates in equality and hashCode', () {
      expect(const JobFilter(sort: 'score'), const JobFilter(sort: 'score'));
      expect(
        const JobFilter(sort: 'score').hashCode,
        const JobFilter(sort: 'score').hashCode,
      );
      expect(
        const JobFilter(sort: 'score') == const JobFilter(sort: 'newest'),
        isFalse,
      );
      expect(const JobFilter(sort: 'score') == const JobFilter(), isFalse);
    });

    test('jobsProvider forwards sort to list_jobs', () async {
      final bodies = <String>[];
      final container = ProviderContainer(
        overrides: [
          clientProvider.overrideWithValue(
            testClient(
              handler: (request) async {
                bodies.add(request.body);
                return http.Response(
                  jsonEncode({
                    'tool': 'list_jobs',
                    'is_error': false,
                    'result': {'jobs': [], 'total': 0},
                  }),
                  200,
                );
              },
            ),
          ),
        ],
      );
      addTearDown(container.dispose);
      await container.read(
        jobsProvider(const JobFilter(sort: 'newest')).future,
      );
      await container.read(jobsProvider(const JobFilter(sort: 'score')).future);
      await container.read(jobsProvider(const JobFilter()).future);
      expect(bodies[0], contains('"sort":"newest"'));
      expect(bodies[1], contains('"sort":"score"'));
      expect(bodies[2], isNot(contains('"sort"')));
    });
  });

  group('JobsScreen sort + Needs Review count', () {
    testWidgets(
      'defaults to newest, Best match sends score, no overflow at 320px',
      (t) async {
        _phone(t);
        final seen = <JobFilter>[];
        await t.pumpWidget(
          testApp(
            const JobsScreen(),
            jobs: (f) async {
              seen.add(f);
              return {
                'jobs': [sampleJob],
                'total': 40,
                'offset': f.offset,
              };
            },
          ),
        );
        await t.pumpAndSettle();
        expect(seen.any((f) => f.sort == 'newest'), isTrue);
        expect(seen.any((f) => f.sort == 'score'), isFalse);
        expect(find.text('Newest'), findsOneWidget);
        await t.tap(find.byKey(const ValueKey('jobs-sort-toggle')));
        await t.pumpAndSettle();
        expect(find.text('Best match'), findsOneWidget);
        expect(t.takeException(), isNull);

        await t.tap(find.text('Best match'));
        await t.pumpAndSettle();
        expect(seen.any((f) => f.sort == 'score' && f.offset == 0), isTrue);
        expect(t.takeException(), isNull);
      },
    );

    testWidgets('Needs Review pill count stays at the inbox total', (t) async {
      _phone(t, width: 900);
      await t.pumpWidget(
        ProviderScope(
          overrides: [
            reviewProvider.overrideWith(
              (ref) async => {
                'counts': {'answer': 12},
                'items': [
                  for (var i = 0; i < 12; i++)
                    {
                      'id': 100 + i,
                      'title': 'Review $i',
                      'company': 'Co $i',
                      'status': 'needs_answer',
                      'need': 'answer',
                    },
                ],
              },
            ),
          ],
          child: testApp(
            const JobsScreen(),
            jobs: (f) async => {
              'jobs': [sampleJob],
              'total': f.needsReview ? 260 : 40,
              'offset': 0,
            },
          ),
        ),
      );
      await t.pumpAndSettle();
      expect(find.bySemanticsLabel('Needs review, 12'), findsOneWidget);
      await t.tap(find.byKey(const ValueKey('jobs-stage:review')));
      await t.pumpAndSettle();
      expect(find.bySemanticsLabel('Needs review, 12'), findsOneWidget);
      expect(find.bySemanticsLabel('Needs review, 260'), findsNothing);
      expect(find.text('12 jobs need you'), findsOneWidget);
      expect(find.text('Newest'), findsNothing);
    });
  });

  group('jobRelativeDate', () {
    final now = DateTime.utc(2025, 12, 28, 12);
    String f(Object? v) => jobRelativeDate({'found_at': v}, now: now);
    test('buckets', () {
      expect(f('2025-12-28T08:00:00Z'), 'Today');
      expect(f('2025-12-28T08:00:00'), 'Today');
      expect(f('2025-12-27T11:00:00Z'), anyOf('1d ago', 'Today'));
      expect(f('2025-12-25T00:00:00Z'), '3d ago');
      expect(f('2025-12-21T00:00:00Z'), 'Dec 21');
      expect(f('2024-12-21T00:00:00Z'), 'Dec 21, 2024');
      expect(f('nonsense'), '');
      expect(f(null), '');
      expect(jobRelativeDate({}, now: now), '');
    });

    test('falls back to posted then updated_at', () {
      expect(
        jobRelativeDate({'posted': '2025-12-28T10:00:00Z'}, now: now),
        'Today',
      );
      expect(
        jobRelativeDate({'updated_at': '2025-12-25T00:00:00Z'}, now: now),
        '3d ago',
      );
      expect(
        jobRelativeDate({
          'posted': '2 days ago',
          'updated_at': '2025-12-25T00:00:00Z',
        }, now: now),
        '3d ago',
      );
      expect(jobRelativeDate({'posted': '2025-12-21'}, now: now), 'Dec 21');
    });

    test('1d ago for roughly one day old', () {
      expect(
        jobRelativeDate({
          'found_at': '2025-12-27T00:00:00Z',
        }, now: DateTime.utc(2025, 12, 28, 23)),
        anyOf('1d ago', '2d ago'),
      );
      expect(
        jobRelativeDate({
          'found_at': '2025-12-26T10:00:00Z',
        }, now: DateTime.utc(2025, 12, 27, 14)),
        '1d ago',
      );
    });

    testWidgets('JobCard shows it without overflow at 320px', (t) async {
      _phone(t);
      final ts = DateTime.now().toUtc().subtract(const Duration(hours: 1));
      await t.pumpWidget(
        MaterialApp(
          theme: AppTheme.darkTheme,
          home: Scaffold(
            body: SingleChildScrollView(
              child: JobCard(
                job: {...sampleJob, 'found_at': ts.toIso8601String()},
              ),
            ),
          ),
        ),
      );
      expect(find.textContaining('Today'), findsOneWidget);
      expect(t.takeException(), isNull);
    });
  });

  group('ConversionResults source labels', () {
    testWidgets('keeps JobSpy and native sources distinct', (t) async {
      _phone(t);
      await t.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: ConversionResults({
                'platforms': [
                  for (final s in [
                    'linkedin',
                    'jobspy-linkedin',
                    'naukri',
                    'jobspy-naukri',
                    'career',
                    'careerops',
                  ])
                    {'source': s, 'jobs': 5, 'applied': 1, 'applied_pct': 20},
                ],
                'phone': {'completion_pct': null},
              }),
            ),
          ),
        ),
      );
      for (final label in [
        'LinkedIn',
        'LinkedIn (JobSpy)',
        'Naukri',
        'Naukri (JobSpy)',
        'Career forms',
        'Career sites',
      ]) {
        expect(find.text(label), findsOneWidget, reason: label);
      }
      expect(t.takeException(), isNull);
    });
  });

  group('RecruiterInboxScreen classification chip', () {
    Future<void> pump(
      WidgetTester t,
      List<Map<String, dynamic>> replies,
    ) async {
      _phone(t);
      await t.pumpWidget(
        testApp(
          const RecruiterInboxScreen(),
          client: testClient(
            handler: (request) async =>
                request.url.path == '/api/v1/emails/replies'
                ? http.Response(jsonEncode({'replies': replies}), 200)
                : http.Response('{}', 404),
          ),
        ),
      );
      await t.pumpAndSettle();
    }

    testWidgets('hides a duplicate classification chip', (t) async {
      await pump(t, [
        {
          'id': 1,
          'subject': 'Dup',
          'status': 'ignored',
          'classification': 'ignored',
        },
      ]);
      expect(find.text('Dup'), findsOneWidget);
      expect(_chip('ignored'), findsOneWidget);
      expect(_chip('Ignored'), findsNothing);
      expect(t.takeException(), isNull);
    });

    testWidgets('shows both when they differ', (t) async {
      await pump(t, [
        {
          'id': 2,
          'subject': 'Diff',
          'status': 'pending_review',
          'classification': 'interview',
        },
      ]);
      expect(_chip('pending_review'), findsOneWidget);
      expect(_chip('Interview'), findsOneWidget);
      expect(t.takeException(), isNull);
    });
  });

  group('SettingsScreen Telegram + Jina rows', () {
    Future<void> pump(WidgetTester t, Map<String, dynamic> creds) async {
      _phone(t);
      final client = testClient(
        handler: (request) async => http.Response(
          jsonEncode({
            'tool': 'hub_status',
            'is_error': false,
            'result': {
              'credentials': {'gmail_user': 'o@example.test', ...creds},
              'key_cooldowns': {},
              'key_env_overrides': {},
              'login_sessions_saved': {
                'linkedin': true,
                'naukri': false,
                'indeed': false,
              },
              'resume': {'exists': false},
              'llm': {'provider': 'groq', 'ready': true},
              'runs': {'running': [], 'queued': []},
              'today': {
                'applications': 0,
                'emails_sent': 0,
                'caps': {'applications': 10, 'emails': 20},
              },
            },
          }),
          200,
        ),
      );
      await t.pumpWidget(
        ProviderScope(
          overrides: [clientProvider.overrideWithValue(client)],
          child: MaterialApp(
            theme: AppTheme.darkTheme,
            home: const SettingsScreen(),
          ),
        ),
      );
      await t.pumpAndSettle();
      await t.dragUntilVisible(
        find.byKey(const ValueKey('settings-telegram')),
        find.byType(ListView).first,
        const Offset(0, -300),
      );
    }

    Finder row(String key, Finder inner) =>
        find.descendant(of: find.byKey(ValueKey(key)), matching: inner);

    testWidgets('token saved without chat ID is not Linked', (t) async {
      await pump(t, {'telegram_ready': false, 'telegram_bot_token': true});
      expect(
        row(
          'settings-telegram',
          find.text('Token saved \u00B7 add chat ID in profile'),
        ),
        findsOneWidget,
      );
      expect(row('settings-telegram', find.text('Linked')), findsNothing);
      expect(t.takeException(), isNull);
    });

    testWidgets('telegram_ready true is Linked', (t) async {
      await pump(t, {'telegram_ready': true, 'telegram_bot_token': true});
      expect(row('settings-telegram', find.text('Linked')), findsOneWidget);
      expect(
        row('settings-telegram', find.textContaining('Token saved')),
        findsNothing,
      );
    });

    testWidgets('legacy payload without telegram_ready is Linked', (t) async {
      await pump(t, {'telegram_bot_token': true});
      expect(row('settings-telegram', find.text('Linked')), findsOneWidget);
    });

    testWidgets('Jina Reader default subtitle', (t) async {
      await pump(t, {'jina_api_key': false});
      await t.tap(find.byKey(const ValueKey('settings-advanced-ai')));
      await t.pumpAndSettle();
      await t.dragUntilVisible(
        find.byKey(const ValueKey('settings-jina-key')),
        find.byType(ListView).first,
        const Offset(0, -300),
      );
      expect(
        find.text('Optional \u00B7 page reader (used before Firecrawl if set)'),
        findsOneWidget,
      );
      expect(t.takeException(), isNull);
    });
  });
}
