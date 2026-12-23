import 'package:agentic_job_seeker/ui/screens/feature_menu_screen.dart';
import 'package:agentic_job_seeker/ui/screens/naukri_alerts_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  const link = 'https://www.naukri.com/job-listings-cloud-engineer-12345';

  test('alert links are direct, deduplicated and stripped of tracking', () {
    expect(
      naukriAlertLinks(
        'Daily jobs\n<$link?recipient=private>\n'
        'https://naukri.com/job-listings-another-title-12345/ '
        '(https://www.naukri.com/job-listings-dev-ops-98765#apply).',
      ),
      {
        '12345': link,
        '98765': 'https://www.naukri.com/job-listings-dev-ops-98765',
      },
    );
  });

  test('untrusted hosts, redirects and malformed paths are ignored', () {
    for (final invalid in [
      'https://example.org/go?to=$link',
      'https://www.naukri.com/redirect?dest=$link',
      'https://www.naukri.com.evil.test/job-listings-title-1',
      'https://user@naukri.com/job-listings-title-1',
      'https://naukri.com@evil.test/job-listings-title-1',
      'https://naukri.com:8080/job-listings-title-1',
      'https://naukri.com/job-listings-test%2fother-2',
      'https://naukri.com/job-listings-abc',
      'http://www.naukri.com/job-listings-title-3',
      '$link/other',
    ]) {
      expect(naukriAlertLinks(invalid), isEmpty, reason: invalid);
    }
  });

  testWidgets('alerts preview and clear locally on a narrow phone', (
    tester,
  ) async {
    expect(
      featureGroups.values
          .expand((entries) => entries)
          .where((entry) => entry.route == '/naukri-alerts'),
      hasLength(1),
    );
    tester.view.physicalSize = const Size(320, 700);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(
      const MaterialApp(
        home: MediaQuery(
          data: MediaQueryData(textScaler: TextScaler.linear(1.25)),
          child: NaukriAlertsScreen(),
        ),
      ),
    );
    final input = find.byType(TextField);
    await tester.enterText(input, 'https://example.org/go?to=$link');
    await tester.pump();
    expect(find.textContaining('No direct listing'), findsOneWidget);
    expect(find.text('Open job'), findsNothing);
    await tester.enterText(input, '$link?tracking=one\n$link');
    await tester.pump();
    expect(find.text('cloud engineer'), findsOneWidget);
    expect(find.text('Open job'), findsOneWidget);
    expect(tester.takeException(), isNull);
    await tester.tap(find.byTooltip('Clear links'));
    await tester.pump();
    expect(find.text('Open job'), findsNothing);
    expect(tester.widget<TextField>(input).controller!.text, isEmpty);
  });
}
