import 'dart:io';

import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

/// What the files of the Android side promise. Nobody notices there until a
/// phone is lost, or an update is refused.
void main() {
  const main = 'android/app/src/main';
  String read(String path) => File(path).readAsStringSync();
  final manifest = read('$main/AndroidManifest.xml');

  test('the app asks for no more permissions than before', () {
    expect(
      RegExp(r'<uses-permission[^>]*android:name="([^"]+)"')
          .allMatches(manifest)
          .map((m) => m[1]!.replaceFirst('android.permission.', '')),
      ['INTERNET', 'POST_NOTIFICATIONS', 'REQUEST_INSTALL_PACKAGES'],
    );
  });

  test('the id of the app stays, or no update would install', () {
    expect(
      read('android/app/build.gradle.kts'),
      contains('applicationId = "com.yashjadhav.agentic_job_seeker"'),
    );
  });

  test('nothing goes into a backup or to a new phone', () {
    expect(manifest, contains('android:allowBackup="false"'));
    expect(
      manifest,
      contains('android:dataExtractionRules="@xml/data_extraction_rules"'),
    );
    expect(manifest, contains('android:fullBackupContent="@xml/backup_rules"'));
    const places = {
      'root',
      'file',
      'database',
      'sharedpref',
      'external',
      'device_root',
      'device_file',
      'device_database',
      'device_sharedpref',
    };
    Set<String> left(String xml) => {
      for (final m in RegExp(
        r'<exclude domain="(\w+)" path="\." />',
      ).allMatches(xml))
        m[1]!,
    };
    final rules = read('$main/res/xml/data_extraction_rules.xml');
    for (final part in ['cloud-backup', 'device-transfer']) {
      final body = rules.split('<$part>')[1].split('</$part>')[0];
      expect(left(body), places, reason: part);
    }
    final old = read('$main/res/xml/backup_rules.xml');
    expect(left(old), places);
    expect('$rules$old', isNot(contains('<include')));
  });

  test('back shows where it goes, on every Android that can', () {
    expect(manifest, contains('android:enableOnBackInvokedCallback="true"'));
  });

  test('only this app can say that the notification was swiped away', () {
    expect(
      manifest,
      matches(
        RegExp(
          r'android:name="\.RunNoticeReceiver"\s+android:exported="false"',
        ),
      ),
    );
  });

  test('the splash has the page colour of each theme', () {
    final colors = {
      for (final m in RegExp(
        r'<color name="(\w+)">#([0-9A-F]{6})</color>',
      ).allMatches(read('$main/res/values/colors.xml')))
        m[1]!: Color(int.parse('FF${m[2]}', radix: 16)),
    };
    for (final palette in NrPalette.values) {
      for (final brightness in Brightness.values) {
        final name = 'ground_${palette.name}_${brightness.name}';
        final splash = colors[name]!;
        final page = NrColors.forTheme(palette, brightness).ground;
        // One step of 255 more or less is not visible.
        for (final (a, b) in [
          (splash.r, page.r),
          (splash.g, page.g),
          (splash.b, page.b),
        ]) {
          expect((a - b).abs() * 255, lessThan(1.5), reason: name);
        }
        // Look.kt chooses the style by this name.
        final style =
            'LaunchTheme.${palette == NrPalette.blue ? 'Blue' : 'Plum'}'
            '${brightness == Brightness.dark ? 'Dark' : 'Light'}';
        final body = read('$main/res/values-v31/styles.xml')
            .split('<style name="$style">')[1]
            .split('</style>')[0];
        expect('@color/$name'.allMatches(body), hasLength(2), reason: style);
      }
    }
  });
}
