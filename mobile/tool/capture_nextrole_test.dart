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
      for (final tab in const [('/', 'home'), ('/menu', 'menu')]) {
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
                runsProvider.overrideWith((ref) async => []),
                reviewProvider.overrideWith(
                  (ref) async => {'counts': <String, int>{}, 'items': []},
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
