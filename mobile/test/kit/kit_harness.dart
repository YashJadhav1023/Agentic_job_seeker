import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:agentic_job_seeker/ui/theme.dart';

/// Real letters, so that widths and line breaks are those of the phone.
Future<void> loadKitFont() async {
  final font = FontLoader('PlusJakartaSans');
  for (final weight in ['Regular', 'Medium', 'SemiBold', 'Bold', 'ExtraBold']) {
    font.addFont(
      File('assets/fonts/PlusJakartaSans-$weight.ttf')
          .readAsBytes()
          .then((b) => ByteData.sublistView(b)),
    );
  }
  await font.load();
}

final kitPaint = GlobalKey();

Future<void> pumpKit(
  WidgetTester tester,
  Widget home, {
  NrPalette palette = NrPalette.blue,
  Brightness brightness = Brightness.light,
  Size size = const Size(360, 800),
  double text = 1,
  bool still = false,
  bool talk = false,
  TextDirection direction = TextDirection.ltr,
  Widget Function(Widget)? around,
}) async {
  tester.view
    ..devicePixelRatio = 2
    ..physicalSize = size * 2
    ..padding = const FakeViewPadding(top: 64, bottom: 48)
    ..viewPadding = const FakeViewPadding(top: 64, bottom: 48);
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    RepaintBoundary(
      key: kitPaint,
      child: MaterialApp(
        debugShowCheckedModeBanner: false,
        theme: AppTheme.themeFor(palette, brightness),
        builder: (context, child) => MediaQuery(
          data: MediaQuery.of(context).copyWith(
            textScaler: TextScaler.linear(text),
            disableAnimations: still,
            accessibleNavigation: talk,
          ),
          child: Directionality(
            textDirection: direction,
            child: around?.call(child!) ?? child!,
          ),
        ),
        home: home,
      ),
    ),
  );
}

/// Where the pictures go: `--dart-define=KIT_PICTURES=<folder>`. Without it
/// none is written.
const kitFolder = String.fromEnvironment('KIT_PICTURES');

Future<void> kitShot(WidgetTester tester, String name) async {
  if (kitFolder.isEmpty) return;
  final box =
      kitPaint.currentContext!.findRenderObject()! as RenderRepaintBoundary;
  await tester.runAsync(() async {
    final image = await box.toImage(pixelRatio: 2);
    final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
    await File('$kitFolder/$name.png')
        .writeAsBytes(bytes!.buffer.asUint8List());
    image.dispose();
  });
}
