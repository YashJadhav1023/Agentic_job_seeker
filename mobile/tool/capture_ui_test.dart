// Controlled Flutter renders with synthetic fixtures. No live API or account is used.
// Run explicitly with CAPTURE_UI=true and UI_FONT_FILE set to a local Roboto font.
import 'dart:io';
import 'dart:ui' as ui;

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../test/ui_regression_test.dart'
    show sampleJob, sampleStatus, testClient;

void main() {
  const capture = bool.fromEnvironment('CAPTURE_UI');
  testWidgets('capture the redesigned app with deterministic sample data', (
    tester,
  ) async {
    const fontPath = String.fromEnvironment('UI_FONT_FILE');
    if (fontPath.isEmpty || !File(fontPath).existsSync()) {
      fail('Provide UI_FONT_FILE for legible controlled renders.');
    }
    await tester.runAsync(() async {
      final fontBytes = ByteData.sublistView(File(fontPath).readAsBytesSync());
      // Widget tests replace platform text with Ahem. Register the same Roboto
      // face for both names so the render uses Android's actual typeface.
      for (final family in ['Roboto', 'Ahem']) {
        final font = FontLoader(family)..addFont(Future.value(fontBytes));
        await font.load();
      }
      final icons = File(
        '${File(fontPath).parent.path}/MaterialIcons-Regular.otf',
      );
      if (icons.existsSync()) {
        final font = FontLoader(
          'MaterialIcons',
        )..addFont(Future.value(ByteData.sublistView(icons.readAsBytesSync())));
        await font.load();
      }
    });
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    for (final entry in const [
      ('/', 'today'),
      ('/search', 'discover'),
      ('/jobs', 'applications'),
      ('/runs', 'progress'),
    ]) {
      final boundary = GlobalKey();
      final router = buildRouter(initialLocation: entry.$1);
      await tester.pumpWidget(
        RepaintBoundary(
          key: boundary,
          child: ProviderScope(
            overrides: [
              clientProvider.overrideWithValue(testClient()),
              statusProvider.overrideWith((ref) async => sampleStatus),
              attentionProvider.overrideWith((ref) async => []),
              queueProvider.overrideWith(
                (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
              ),
              runsProvider.overrideWith(
                (ref) async => [
                  {
                    'run_id': 'preview-1',
                    'kind': 'global-search',
                    'state': 'ok',
                    'dry_run': true,
                    'started': '10 Dec, 10:20',
                  },
                  {
                    'run_id': 'preview-2',
                    'kind': 'autopilot-selected',
                    'state': 'ok',
                    'dry_run': true,
                    'started': '10 Dec, 09:40',
                  },
                ],
              ),
              jobsProvider.overrideWith(
                (ref, filter) async => {
                  'jobs': [
                    sampleJob,
                    {
                      ...sampleJob,
                      'id': 18,
                      'title': 'Mobile Engineer',
                      'company': 'Sample Labs',
                      'source': 'career',
                      'application_method': 'career',
                      'score': 76,
                      'location': 'Bengaluru',
                    },
                  ],
                  'total': 2,
                  'offset': 0,
                  'limit': 30,
                  'has_more': false,
                },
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
                .toImage(pixelRatio: 2);
        final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
        final file = File('build/review/${entry.$2}.png');
        await file.parent.create(recursive: true);
        await file.writeAsBytes(bytes!.buffer.asUint8List());
        image.dispose();
      });
      await tester.pumpWidget(const SizedBox());
      router.dispose();
    }
  }, skip: !capture);
}
