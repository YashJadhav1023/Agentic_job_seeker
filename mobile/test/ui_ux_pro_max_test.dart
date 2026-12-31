import 'dart:convert';
import 'dart:math' as math;

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/contacts_screen.dart';
import 'package:agentic_job_seeker/ui/screens/home_screen.dart';
import 'package:agentic_job_seeker/ui/screens/report_screen.dart';
import 'package:agentic_job_seeker/ui/screens/schedule_screen.dart';
import 'package:agentic_job_seeker/ui/screens/settings_screen.dart';
import 'package:agentic_job_seeker/ui/screens/tools_screen.dart';
import 'package:agentic_job_seeker/ui/screens/whatsapp_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/attention_banner.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'ui_regression_test.dart' show testApp, testClient;

class _FakeStore implements SettingsStore {
  @override
  Future<ServerSettings> load() async =>
      ServerSettings(baseUrl: 'https://example.invalid', token: 't' * 40);

  @override
  Future<void> save(ServerSettings s) async {}
}

double _luminance(Color c) {
  double ch(double v) =>
      v <= 0.03928 ? v / 12.92 : math.pow((v + 0.055) / 1.055, 2.4).toDouble();
  return 0.2126 * ch(c.r) + 0.7152 * ch(c.g) + 0.0722 * ch(c.b);
}

double _contrast(Color a, Color b) {
  final l1 = _luminance(a);
  final l2 = _luminance(b);
  return (math.max(l1, l2) + 0.05) / (math.min(l1, l2) + 0.05);
}

void _setNarrowViewport(WidgetTester tester, {double textScale = 1.5}) {
  tester.view.physicalSize = const Size(360, 720);
  tester.view.devicePixelRatio = 1.0;
  tester.platformDispatcher.textScaleFactorTestValue = textScale;
  addTearDown(() {
    tester.view.resetPhysicalSize();
    tester.view.resetDevicePixelRatio();
    tester.platformDispatcher.clearTextScaleFactorTestValue();
  });
}

void main() {
  test('the edge of a control meets >= 3:1 contrast vs the card', () {
    for (final palette in NrPalette.values) {
      for (final brightness in Brightness.values) {
        final c = NrColors.forTheme(palette, brightness);
        expect(_contrast(c.controlEdge, c.card), greaterThanOrEqualTo(3.0));
      }
    }
  });

  testWidgets(
    'ContactsScreen wraps actions without overflow at 360dp and 1.5x text scale',
    (tester) async {
      _setNarrowViewport(tester);
      await tester.pumpWidget(
        testApp(
          const ContactsScreen(),
          client: testClient(
            handler: (_) async => http.Response(
              jsonEncode({
                'tool': 'list_hr_contacts',
                'is_error': false,
                'result': {
                  'contacts': [
                    {
                      'email': 'recruiter.verylongname@example-company.invalid',
                      'company': 'Acme Enterprise Cloud Solutions',
                      'role': 'Technical Talent Acquisition Partner',
                      'city': 'Bengaluru',
                      'confidence': 'high',
                    },
                  ],
                },
              }),
              200,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.byTooltip('Draft email'), findsOneWidget);
      expect(tester.takeException(), isNull);
      // Every other action opens from the row itself.
      await tester.tap(
        find.text('recruiter.verylongname@example-company.invalid'),
      );
      await tester.pumpAndSettle();
      for (final action in [
        'Draft email',
        'Copy email address',
        'Check the address works',
        'Never email again',
      ]) {
        expect(find.text(action), findsOneWidget, reason: action);
      }
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'ToolsScreen Clear search resets TextField controller and tooltip exists',
    (tester) async {
      _setNarrowViewport(tester);
      await tester.pumpWidget(
        testApp(
          const ToolsScreen(),
          client: testClient(
            handler: (req) async {
              if (req.url.path == '/api/v1/tools') {
                return http.Response(
                  jsonEncode({
                    'tools': [
                      {
                        'name': 'search_jobs',
                        'description': 'Search jobs across sites',
                        'inputSchema': {'properties': {}, 'required': []},
                        'annotations': {'readOnlyHint': true},
                      },
                      {
                        'name': 'hub_status',
                        'description': 'Read hub diagnostics',
                        'inputSchema': {'properties': {}, 'required': []},
                        'annotations': {'readOnlyHint': true},
                      },
                    ],
                  }),
                  200,
                );
              }
              return http.Response('{}', 200);
            },
          ),
        ),
      );
      await tester.pumpAndSettle();

      await tester.enterText(find.byType(TextField), 'search');
      await tester.pumpAndSettle();
      expect(find.text('All tools'), findsOneWidget);
      expect(find.byTooltip('Clear search'), findsOneWidget);

      await tester.tap(find.byTooltip('Clear search'));
      await tester.pumpAndSettle();
      final tf = tester.widget<TextField>(find.byType(TextField));
      expect(tf.controller?.text, isEmpty);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'ScheduleScreen renders Material icons instead of emojis and surfaces toggle failures',
    (tester) async {
      _setNarrowViewport(tester);
      await tester.pumpWidget(
        testApp(
          const ScheduleScreen(),
          client: testClient(
            handler: (req) async {
              if (req.url.path.endsWith('/alarm_list')) {
                return http.Response(
                  jsonEncode({
                    'tool': 'alarm_list',
                    'is_error': false,
                    'result': {
                      'alarms': [
                        {
                          'id': 'al-1',
                          'label': 'Morning job scan',
                          'time': '09:00',
                          'days': ['mon', 'wed', 'fri'],
                          'tasks': ['find_emails'],
                          'enabled': true,
                          'dry_run': true,
                          'next': '2026-12-19T09:00',
                        },
                      ],
                      'tasks': {'find_emails': 'Find HR emails'},
                      'server_time': '2026-12-18T10:00',
                    },
                  }),
                  200,
                );
              }
              if (req.url.path.endsWith('/alarm_set')) {
                return http.Response(
                  jsonEncode({
                    'tool': 'alarm_set',
                    'is_error': true,
                    'result': {'error': 'Fixture alarm update rejected'},
                  }),
                  200,
                );
              }
              return http.Response('{}', 200);
            },
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.textContaining('🛡️'), findsNothing);
      expect(find.textContaining('⚡'), findsNothing);
      expect(find.textContaining('⚙️'), findsNothing);
      expect(find.text('Practice, nothing is sent'), findsOneWidget);
      expect(tester.takeException(), isNull);

      await tester.ensureVisible(find.byType(NrSwitch));
      await tester.pumpAndSettle();
      await tester.tap(find.byType(NrSwitch));
      await tester.pumpAndSettle();
      expect(
        find.textContaining('Fixture alarm update rejected'),
        findsOneWidget,
      );
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'AttentionBanner guidance modal scrolls cleanly without emojis or captcha jargon and closes smoothly',
    (tester) async {
      _setNarrowViewport(tester);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(testClient()),
            attentionProvider.overrideWith(
              (ref) async => [
                {
                  'id': 42,
                  'kind': 'human_check',
                  'site': 'LinkedIn',
                  'job': 'Senior Cloud DevOps Engineer at Very Long Enterprise Name',
                  'reason': 'Verify security check before continuing',
                  'open_url': 'https://example.invalid/open',
                },
              ],
            ),
          ],
          child: MaterialApp(
            theme: AppTheme.darkTheme,
            home: const Scaffold(body: SafeArea(child: AttentionBanner())),
          ),
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.text('Other ways'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('How it works'));
      await tester.pumpAndSettle();
      expect(find.byTooltip('Close'), findsOneWidget);
      expect(find.textContaining('solve the captcha'), findsNothing);
      expect(find.textContaining('security check'), findsWidgets);
      expect(tester.takeException(), isNull);

      await tester.tap(find.byTooltip('Close'));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'SettingsScreen adds token toggle tooltip and validates empty Gmail dialog inline',
    (tester) async {
      _setNarrowViewport(tester);
      var gmailRequests = 0;
      final client = ApiClient(
        baseUrl: 'https://example.invalid',
        token: 't' * 40,
        httpClient: MockClient((req) async {
          if (req.url.path == '/api/v1/accounts/gmail') {
            gmailRequests++;
          }
          if (req.url.path == '/health') {
            return http.Response(
              jsonEncode({'ok': true, 'commit': 'abc123def'}),
              200,
            );
          }
          if (req.url.path == '/api/v1/tools/hub_status') {
            return http.Response(
              jsonEncode({
                'tool': 'hub_status',
                'is_error': false,
                'result': {
                  'credentials': {},
                  'llm': {'provider': 'groq', 'ready': true},
                },
              }),
              200,
            );
          }
          return http.Response('{}', 200);
        }),
      );

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            settingsStoreProvider.overrideWithValue(_FakeStore()),
            clientProvider.overrideWithValue(client),
          ],
          child: MaterialApp(
            theme: AppTheme.darkTheme,
            home: const SettingsScreen(),
          ),
        ),
      );
      await tester.pumpAndSettle();

      // A working connection keeps its form folded away.
      expect(find.byTooltip('Show access code'), findsNothing);
      final server = find.byKey(const ValueKey('settings-server'));
      await tester.scrollUntilVisible(
        server,
        150,
        scrollable: find.byType(Scrollable).first,
      );
      await Scrollable.ensureVisible(tester.element(server), alignment: .5);
      await tester.pumpAndSettle();
      await tester.tap(server);
      await tester.pumpAndSettle();
      expect(find.byTooltip('Show access code'), findsOneWidget);
      await tester.tap(find.byTooltip('Show access code'));
      await tester.pump();
      expect(find.byTooltip('Hide access code'), findsOneWidget);
      await tester.tap(find.byTooltip('Close'));
      await tester.pumpAndSettle();

      await tester.dragUntilVisible(
        find.text('Gmail'),
        find.byType(Scrollable).first,
        const Offset(0, -300),
      );
      await tester.pumpAndSettle();
      final gmailRow = find.byKey(const ValueKey('settings-gmail'));
      await tester.ensureVisible(gmailRow);
      await tester.pumpAndSettle();
      await tester.tap(gmailRow);
      await tester.pumpAndSettle();

      // Tap Test and save with empty email -> stays open with inline error
      await tester.tap(find.text('Test and save'));
      await tester.pumpAndSettle();
      expect(gmailRequests, 0);
      expect(find.text('Link Gmail'), findsOneWidget);
      expect(tester.takeException(), isNull);

      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'WhatsAppScreen, ReportScreen, and HomeScreen expose tooltips, review card, and zero narrow overflow',
    (tester) async {
      _setNarrowViewport(tester);
      await tester.pumpWidget(
        testApp(
          const WhatsAppScreen(),
          client: testClient(
            handler: (_) async => http.Response(
              jsonEncode({
                'tool': 'whatsapp_status',
                'is_error': false,
                'result': {
                  // The steps of an unlinked number stand alone.
                  'configured': true,
                  'linked': true,
                  'daily_cap': 20,
                  'sent_today': 2,
                  'counts': {},
                  'contacts': {'new': 2},
                },
              }),
              200,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.byTooltip('Refresh WhatsApp outreach'), findsOneWidget);
      expect(find.byTooltip('Decrease daily cap'), findsOneWidget);
      expect(find.byTooltip('Increase daily cap'), findsOneWidget);
      expect(tester.takeException(), isNull);

      await tester.pumpWidget(
        testApp(
          const ReportScreen(),
          client: testClient(
            handler: (_) async => http.Response(
              jsonEncode({
                'tool': 'tracker_report',
                'is_error': false,
                'result': {
                  'totals': {'applied': 4, 'sent_emails': 3},
                  'jobs_by_status': {'scored': 5, 'needs_review': 2},
                  'last_7_days': [
                    {'day': '2026-12-18', 'emails': 3, 'applications': 4},
                  ],
                },
              }),
              200,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.byTooltip('Refresh tracker report'), findsOneWidget);
      expect(tester.takeException(), isNull);

      await tester.pumpWidget(testApp(const HomeScreen()));
      await tester.pumpAndSettle();
      // NextRole Home: the bell and the pending card both open the review inbox.
      expect(find.byTooltip('Review pending actions'), findsOneWidget);
      expect(find.text('Start applying'), findsOneWidget);
      await tester.dragUntilVisible(
        find.byKey(const ValueKey('home-send-mode')),
        find.byType(ListView).first,
        const Offset(0, -300),
      );
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('home-send-mode')), findsOneWidget);
      // Setup is complete here, so it no longer takes room on Home.
      expect(find.byKey(const ValueKey('home-setup')), findsNothing);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
    },
  );
}
