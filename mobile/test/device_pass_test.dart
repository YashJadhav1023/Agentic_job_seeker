// Small faults seen while trying the app on an Android emulator.
import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/screens/profile_screen.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart' show runTitle;
import 'package:agentic_job_seeker/ui/screens/tool_run_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/common.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart' show jobSource;
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart' show NrDot;
import 'package:agentic_job_seeker/ui/widgets/nextrole_nav.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart'
    show reviewProvider;
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'field_finder.dart';
import 'profile_details_helper.dart';
import 'screen_regressions_test.dart' show phoneSize, reveal;
import 'ui_regression_test.dart' show testApp, testClient;

const _tool = {
  'tools': [
    {
      'name': 'autopilot_run',
      'description': 'Full autopilot',
      'inputSchema': {
        'properties': {
          'dry_run': {'type': 'boolean'},
        },
      },
      'annotations': {'destructiveHint': true},
    },
  ],
};

Future<void> _start(WidgetTester tester, Map<String, dynamic> answer) async {
  phoneSize(tester);
  await tester.pumpWidget(
    testApp(
      const ToolRunScreen(name: 'autopilot_run', initial: {'dry_run': true}),
      client: testClient(
        handler: (r) async => http.Response(
          jsonEncode(
            r.method == 'GET'
                ? _tool
                : {
                    'tool': 'autopilot_run',
                    'is_error': false,
                    'result': answer,
                    'run_id': answer['run_id'],
                  },
          ),
          200,
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
  final start = find.text('Start practice');
  await reveal(tester, start);
  await tester.tap(start);
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 400));
}

Widget _panel(Object error, VoidCallback onRetry) => ProviderScope(
  child: MaterialApp(
    theme: AppTheme.lightTheme,
    home: Scaffold(
      body: ErrorPanel(error: error, onRetry: onRetry),
    ),
  ),
);

void main() {
  _phoneOnItsSide();
  _leavingProfile();
  test('a job board is written as a name', () {
    expect(jobSource({'source': 'greenhouse'}), 'Greenhouse');
    expect(jobSource({'source': 'linkedin'}), 'LinkedIn');
  });

  test('every kind of task has a name in plain words', () {
    expect(runTitle('posts'), 'Hiring post discovery');
    expect(runTitle('hr'), 'Recruiter search');
    expect(runTitle('hr-find'), 'Recruiter search');
    expect(runTitle('career-page-scan'), 'Company page scan');
    expect(runTitle('indeed-search'), 'Indeed job search');
    expect(runTitle('task-whatsapp_send'), 'WhatsApp messages');
    expect(runTitle('prepare-linkedin'), 'LinkedIn preparation');
    expect(runTitle('some-new-kind'), startsWith('Some'));
  });

  testWidgets('a started task does not show the note meant for programs', (
    tester,
  ) async {
    await _start(tester, {
      'run_id': 'autopilot-1',
      'note': 'poll run_status, stop with cancel_run',
    });
    expect(
      find.textContaining('You can follow it and stop it here.'),
      findsOneWidget,
    );
    expect(find.textContaining('cancel_run'), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('a waiting task says that it starts by itself', (tester) async {
    await _start(tester, {'run_id': 'autopilot-1', 'queued': true});
    expect(
      find.textContaining('It starts by itself as soon as there is room.'),
      findsOneWidget,
    );
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('Try again shows that a new try is under way', (tester) async {
    var tries = 0;
    final first = ApiException('Cannot reach server.');
    await tester.pumpWidget(_panel(first, () => tries++));
    final spinner = find.byType(CircularProgressIndicator);
    expect(spinner, findsNothing);
    await tester.tap(find.text('Try again'));
    await tester.pump();
    expect(tries, 1);
    expect(spinner, findsOneWidget);
    // The next answer is again an error: the button is free once more.
    await tester.pumpWidget(
      _panel(ApiException('Cannot reach server.'), () => tries++),
    );
    await tester.pump();
    expect(spinner, findsNothing);
    await tester.pumpWidget(const SizedBox());
  });
}

Future<void> _openProfile(
  WidgetTester tester, {
  bool yearsFromResume = false,
}) async {
  phoneSize(tester);
  await tester.pumpWidget(
    testApp(
      Builder(
        builder: (context) => TextButton(
          onPressed: () => Navigator.of(context).push(
            MaterialPageRoute<void>(
              builder: (_) => const ProfileEditorScreen(),
            ),
          ),
          child: const Text('Open profile'),
        ),
      ),
      client: testClient(
        handler: (r) async => http.Response(
          r.url.path.contains('form-questions')
              ? '{"questions":[]}'
              : r.url.path == '/api/v1/resume'
              ? jsonEncode({
                  'exists': yearsFromResume,
                  if (yearsFromResume)
                    'experience': {'work_years': 6, 'estimated_years': 6},
                })
              : jsonEncode({
                  'profile': {
                    'applicant': {
                      'city': 'Pune',
                      'experience_years': yearsFromResume ? '' : 6,
                      'resume_path': '/data/resume.pdf',
                    },
                  },
                  'yaml': 'applicant: {}',
                }),
          200,
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
  await tester.tap(find.text('Open profile'));
  await tester.pumpAndSettle();
}

void _leavingProfile() {
  testWidgets('leaving Profile asks when something typed would be lost', (
    tester,
  ) async {
    await _openProfile(tester);
    await openProfileDetails(tester, 'Contact and location');
    await tester.enterText(fieldLabelled('City'), 'Nashik');
    await tester.pumpAndSettle();
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(find.byType(ProfileEditorScreen), findsOneWidget);
    expect(find.text('Leave without saving?'), findsNothing);

    // The second Back would close the page with the change in it.
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(find.text('Leave without saving?'), findsOneWidget);
    await tester.tap(find.text('Keep editing'));
    await tester.pumpAndSettle();
    expect(find.text('Save profile'), findsOneWidget);
    await openProfileDetails(tester, 'Contact and location');
    expect(find.text('Nashik'), findsOneWidget);

    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Back'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Leave'));
    await tester.pumpAndSettle();
    expect(find.byType(ProfileEditorScreen), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('years the app filled in by itself do not raise the question', (
    tester,
  ) async {
    await _openProfile(tester, yearsFromResume: true);
    expect(find.text('Save profile'), findsOneWidget);
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(find.byType(ProfileEditorScreen), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('leaving Profile unchanged asks nothing', (tester) async {
    await _openProfile(tester);
    await openProfileDetails(tester, 'Contact and location');
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(find.byType(ProfileEditorScreen), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });
}

void _phoneOnItsSide() {
  testWidgets('a phone on its side shows all five places and the dot', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(844, 390);
    tester.view.devicePixelRatio = 1;
    tester.view.padding = const FakeViewPadding(top: 24, bottom: 24);
    addTearDown(tester.view.reset);
    final router = buildRouter();
    addTearDown(router.dispose);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(
            testClient(handler: (_) async => http.Response('{}', 200)),
          ),
          reviewProvider.overrideWith(
            (ref) async => {
              'items': [
                {
                  'id': 1,
                  'job_id': 1,
                  'need': 'answers',
                  'status': 'needs_info',
                },
              ],
              'counts': {'needs_info': 1},
            },
          ),
        ],
        child: JobSeekerApp(router: router),
      ),
    );
    await tester.pump(const Duration(milliseconds: 500));
    await tester.pump(const Duration(milliseconds: 500));
    final rail = find.byType(NavigationRail);
    for (final item in nextRoleNavItems) {
      final name = find.descendant(of: rail, matching: find.text(item.label));
      expect(
        tester.getRect(name).bottom,
        lessThanOrEqualTo(390 - 24),
        reason: item.label,
      );
    }
    expect(find.descendant(of: rail, matching: find.byType(NrDot)), findsOne);
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 1));
  });
}
