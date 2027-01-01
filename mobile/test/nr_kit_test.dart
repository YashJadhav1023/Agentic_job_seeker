import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole_nav.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

Widget _app(Widget body, {bool still = false}) => MaterialApp(
  theme: AppTheme.lightTheme,
  builder: (context, child) => MediaQuery(
    data: MediaQuery.of(context).copyWith(disableAnimations: still),
    child: child!,
  ),
  home: Scaffold(body: body),
);

void main() {
  test('dates read like a person would say them', () {
    final now = DateTime(2026, 12, 30, 18);
    expect(nrTime('2026-12-29 15:23'), '3:23 PM');
    expect(nrTime('2026-12-29T00:05'), '12:05 AM');
    expect(nrDay('2026-12-30T09:00', now: now), 'Today');
    expect(nrDay('2026-12-29 23:59', now: now), 'Yesterday');
    expect(nrDay('2026-12-31', now: now), 'Tomorrow');
    expect(nrDay('2026-12-21', now: now), 'Mon, 21 Dec');
    expect(nrDay('2025-12-21', now: now), 'Sun, 21 Dec 2025');
    expect(nrWhen('2026-12-29 15:23', now: now), 'Yesterday, 3:23 PM');
    expect(nrAgo('2026-12-30T17:48', now: now), '12 min ago');
    final epoch = DateTime(2026, 12, 29, 15, 23).millisecondsSinceEpoch;
    expect(nrTime(epoch), '3:23 PM');
    expect(nrTime(epoch ~/ 1000), '3:23 PM');
    expect(nrTime('${epoch ~/ 1000}'), '3:23 PM');
    for (final bad in [null, '', 'soon', 0]) {
      expect(nrParseDate(bad), isNull);
      expect(nrWhen(bad, fallback: 'Not yet'), 'Not yet');
    }
    expect(
      nrParseDate('2026-12-29T15:23', assumeUtc: true),
      DateTime.utc(2026, 12, 29, 15, 23).toLocal(),
    );
  });

  test('monogram initials cope with odd names', () {
    expect(NrMonogram.initials('Example Cloud Ltd'), 'EC');
    expect(NrMonogram.initials('zen'), 'Z');
    expect(NrMonogram.initials('  '), '?');
  });

  testWidgets('a busy or disabled button ignores taps', (tester) async {
    var taps = 0;
    Widget button({bool busy = false, bool on = true}) => _app(
      NrButton(label: 'Send', busy: busy, onPressed: on ? () => taps++ : null),
      still: true,
    );
    await tester.pumpWidget(button());
    await tester.tap(find.text('Send'));
    expect(taps, 1);
    await tester.pumpWidget(button(busy: true));
    await tester.tap(find.text('Send'));
    await tester.pumpWidget(button(on: false));
    await tester.tap(find.text('Send'));
    expect(taps, 1);
  });

  testWidgets('a skeleton never moves and has the rows of the real list', (
    tester,
  ) async {
    await tester.pumpWidget(_app(const NrSkeletonList(rows: 3)));
    await tester.pumpAndSettle();
    expect(find.byType(NrListRow), findsNWidgets(3));
  });

  testWidgets('the nav hides while a tab sheet is open', (tester) async {
    final open = ValueNotifier(0);
    addTearDown(open.dispose);
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme,
        navigatorObservers: [NrSheetObserver(open)],
        home: Builder(
          builder: (context) => TextButton(
            onPressed: () => showNrSheet<void>(
              context,
              builder: (_) =>
                  const NrSheet(title: 'Options', child: Text('Body')),
            ),
            child: const Text('Open'),
          ),
        ),
      ),
    );
    await tester.tap(find.text('Open'));
    await tester.pumpAndSettle();
    expect(open.value, 1);
    expect(find.text('Body'), findsOneWidget);
    await tester.tap(find.byTooltip('Close'));
    await tester.pumpAndSettle();
    expect(open.value, 0);
  });
}
