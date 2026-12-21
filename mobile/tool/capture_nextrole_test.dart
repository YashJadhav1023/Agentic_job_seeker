// Controlled 390 x 844 renders of the NextRole Home and Menu tabs in Light
// and Dark with the bundled Plus Jakarta Sans. Synthetic fixtures only: no
// live API or account is used.
//
//   flutter test tool/capture_nextrole_test.dart --dart-define=CAPTURE_UI=true
//     [--dart-define=CAPTURE_DIR=<folder>]
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

const _status = <String, dynamic>{
  'candidate': 'Sample Candidate',
  'resume': {
    'exists': true,
    'original_filename': 'Sample_Resume.pdf',
    'skills': ['Kubernetes', 'Docker', 'Terraform', 'AWS'],
  },
  'missing_profile_fields': [],
  'dry_run_default': true,
  'real_actions_allowed': true,
  'send_window': '09:00-18:00, every day (autopilot.send_window / send_days in the profile)',
  'today': {
    'applications': 5,
    'emails_sent': 20,
    'caps': {'applications': 100, 'emails': 100},
  },
  'autopilot': {'stopped': false, 'cooldowns': {}},
  'login_sessions_saved': {'linkedin': true, 'naukri': true, 'indeed': true},
};

const _questions = [
  {
    'id': 3,
    'question': 'Expected annual CTC?',
    'answer': '1,600,000',
    'seen': 11,
  },
  {
    'id': 2,
    'question': 'Preferred work location?',
    'answer': 'Pune, Bangalore, Remote',
    'seen': 19,
  },
  {'id': 1, 'question': 'Notice period?', 'answer': null, 'seen': 2},
  {'id': 4, 'question': 'Earliest joining date?', 'answer': '', 'seen': 1},
];

// Synthetic fixtures for the part 2 tabs (Search, Jobs, Runs) only.
String _ago(Duration d) => DateTime.now().subtract(d).toIso8601String();

List<Map<String, dynamic>> _runs() => [
  {
    'run_id': 'fixture-live',
    'kind': 'apply-linkedin',
    'state': 'running',
    'running': true,
    'dry_run': false,
    'started': _ago(const Duration(minutes: 6)),
    'log_tail': ['Applying to DevOps roles in Pune (14 / 40)'],
    'application_outcomes': [
      for (var i = 0; i < 40; i++)
        {'job_id': i, 'state': i < 14 ? 'applied' : 'queued'},
    ],
  },
  {
    'run_id': 'fixture-failed',
    'kind': 'login indeed',
    'state': 'failed',
    'exit_code': 1,
    'dry_run': true,
    'started': _ago(const Duration(hours: 3)),
  },
  {
    'run_id': 'fixture-review',
    'kind': 'apply-naukri',
    'state': 'ok',
    'dry_run': false,
    'started': _ago(const Duration(days: 1)),
    'outcome_summary': {
      'applications_submitted': 3,
      'applications_needing_review': 1,
    },
  },
  {
    'run_id': 'fixture-email',
    'kind': 'autopilot-email',
    'state': 'ok',
    'dry_run': false,
    'started': _ago(const Duration(days: 2)),
    'outcome_summary': {'emails_sent': 8},
  },
  {
    'run_id': 'fixture-email-2',
    'kind': 'autopilot',
    'state': 'ok',
    'dry_run': false,
    'started': _ago(const Duration(days: 4)),
    'outcome_summary': {'emails_sent': 5, 'applications_submitted': 2},
  },
];

const _reviewItems = [
  {
    'id': 101,
    'job_id': 101,
    'task_id': 1,
    'title': 'DevOps Engineer (Azure)',
    'company': 'Example Cloud',
    'location': 'Remote',
    'score': 92,
    'need': 'answer',
    'reason': 'The form asks something not in your saved answers.',
    'questions': [
      {'id': 1, 'question': 'Notice period?'},
    ],
  },
  {
    'id': 102,
    'job_id': 102,
    'task_id': 2,
    'title': 'DevOps Engineer (AWS)',
    'company': 'Example Cloud',
    'location': 'Pune',
    'score': 88,
    'need': 'answer',
    'reason': 'Same question as the role above.',
    'questions': [
      {'id': 1, 'question': 'Notice period?'},
    ],
  },
];

Map<String, dynamic> _jobs(JobFilter f) {
  final total = f.needsReview
      ? 2
      : switch (f.status) {
          'previewed' => 1,
          'emailed' => 3,
          'applied' => 5,
          'error' => 1,
          _ => 12,
        };
  return {
    'jobs': [
      {
        'id': 7,
        'title': 'Platform Engineer',
        'company': 'Sample Labs',
        'location': 'Bangalore',
        'source': 'linkedin',
        'score': 81,
        'status': f.status ?? 'scored',
        'matched': ['Kubernetes', 'Terraform'],
      },
    ],
    'total': total,
    'offset': 0,
    'has_more': false,
  };
}

const _contacts = [
  {
    'email': 'talent@example.com',
    'company': 'Example Cloud',
    'confidence': 'high',
    'status': 'new',
  },
  {
    'email': 'careers@sample.dev',
    'company': 'Sample Labs',
    'confidence': 'high',
    'status': 'emailed',
  },
];

const _alarms = {
  'alarms': [
    {
      'id': 'al-1',
      'label': 'Morning job applications',
      'time': '09:30',
      'days': ['mon', 'tue', 'wed', 'thu', 'fri'],
      'tasks': ['linkedin_apply', 'naukri_apply'],
      'enabled': true,
      'dry_run': true,
      'next': '2026-12-22T09:30',
    },
    {
      'id': 'al-2',
      'label': 'HR Email Outreach',
      'time': '11:30',
      'days': ['mon', 'tue', 'wed', 'thu', 'fri', 'sat'],
      'tasks': ['find_emails', 'send_emails'],
      'enabled': false,
      'dry_run': true,
    },
  ],
  'tasks': {
    'linkedin_apply': 'LinkedIn apply',
    'naukri_apply': 'Naukri apply',
    'find_emails': 'Find HR emails',
    'send_emails': 'Send emails',
  },
  'server_time': '2026-12-21T10:00',
};

ApiClient _client() => ApiClient(
  baseUrl: 'https://example.invalid',
  token: 'x' * 40,
  httpClient: MockClient((req) async {
    if (req.url.path == '/api/v1/form-questions') {
      final all = req.url.queryParameters['all'] == 'true';
      return http.Response(
        jsonEncode({
          'questions': all
              ? _questions
              : _questions
                    .where((q) => '${q['answer'] ?? ''}'.isEmpty)
                    .toList(),
        }),
        200,
      );
    }
    if (req.url.path == '/api/v1/profile') {
      return http.Response(
        jsonEncode({
          'autopilot': {
            'company_blocklist': ['example-employer', 'jobgether'],
          },
        }),
        200,
      );
    }
    return http.Response('{}', 200);
  }),
);

Future<void> _loadFonts() async {
  final family = FontLoader('PlusJakartaSans');
  for (final w in ['Regular', 'Medium', 'SemiBold', 'Bold', 'ExtraBold']) {
    final bytes = File('assets/fonts/PlusJakartaSans-$w.ttf').readAsBytesSync();
    family.addFont(Future.value(ByteData.sublistView(bytes)));
  }
  await family.load();
  final flutterRoot = Platform.environment['FLUTTER_ROOT'] ?? r'C:\src\flutter';
  final icons = File(
    '$flutterRoot/bin/cache/artifacts/material_fonts/MaterialIcons-Regular.otf',
  );
  if (icons.existsSync()) {
    await (FontLoader(
          'MaterialIcons',
        )..addFont(Future.value(ByteData.sublistView(icons.readAsBytesSync()))))
        .load();
  }
}

void main() {
  const capture = bool.fromEnvironment('CAPTURE_UI');
  const outDir = String.fromEnvironment(
    'CAPTURE_DIR',
    defaultValue: 'build/review/nextrole',
  );
  testWidgets('capture NextRole Home and Menu, light and dark', (tester) async {
    await tester.runAsync(_loadFonts);
    // Render real blurred shadows (tests disable them by default).
    debugDisableShadows = false;
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    for (final theme in ['light', 'dark']) {
      for (final tab in const [
        ('/', 'home', null),
        ('/menu', 'menu', null),
        ('/search', 'search', null),
        ('/search', 'search-hr', 'search-mode:hr'),
        ('/jobs', 'jobs', 'jobs-stage:review'),
        ('/runs', 'runs', null),
        ('/runs', 'runs-schedule', 'runs-mode:schedule'),
      ]) {
        final boundary = GlobalKey();
        final router = buildRouter(initialLocation: tab.$1);
        await tester.pumpWidget(
          RepaintBoundary(
            key: boundary,
            child: ProviderScope(
              overrides: [
                clientProvider.overrideWithValue(_client()),
                statusProvider.overrideWith((ref) async => _status),
                attentionProvider.overrideWith((ref) async => []),
                queueProvider.overrideWith(
                  (ref) async => {
                    'running': [],
                    'queued': [],
                    'max_parallel': 4,
                  },
                ),
                runsProvider.overrideWith((ref) async => _runs()),
                jobsProvider.overrideWith((ref, f) async => _jobs(f)),
                contactsProvider.overrideWith((ref) async => _contacts),
                alarmsProvider.overrideWith((ref) async => _alarms),
                reviewProvider.overrideWith(
                  (ref) async => {
                    'counts': {'answer': 2},
                    'items': _reviewItems,
                  },
                ),
                settingsProvider.overrideWith(
                  () => _FixedSettings(
                    theme == 'dark' ? ThemeMode.dark : ThemeMode.light,
                  ),
                ),
              ],
              child: JobSeekerApp(router: router),
            ),
          ),
        );
        await tester.pumpAndSettle();
        if (tab.$3 != null) {
          await tester.tap(find.byKey(ValueKey(tab.$3!)));
          await tester.pumpAndSettle();
        }
        expect(tester.takeException(), isNull);
        await tester.runAsync(() async {
          final image =
              await (boundary.currentContext!.findRenderObject()
                      as RenderRepaintBoundary)
                  .toImage(pixelRatio: 1);
          final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
          final file = File('$outDir/${tab.$2}-$theme.png');
          await file.parent.create(recursive: true);
          await file.writeAsBytes(bytes!.buffer.asUint8List());
          image.dispose();
        });
        await tester.pumpWidget(const SizedBox());
        router.dispose();
      }
    }
    debugDisableShadows = true;
  }, skip: !capture);
}

class _FixedSettings extends SettingsNotifier {
  _FixedSettings(this.mode);
  final ThemeMode mode;
  @override
  Future<ServerSettings> build() async => ServerSettings(
    baseUrl: 'https://example.invalid',
    token: 'x' * 40,
    themeMode: mode,
  );
}
