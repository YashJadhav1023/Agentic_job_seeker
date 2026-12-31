import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

/// The job boards of the search form: one row each, in a sheet.
Finder boardRow(String id) => find.byKey(ValueKey('search-board:$id'));

bool boardPicked(WidgetTester tester, String id) => tester
    .widget<NrCheck>(
      find.descendant(of: boardRow(id), matching: find.byType(NrCheck)),
    )
    .value;

Future<void> openBoardSheet(WidgetTester tester) async {
  if (find.byType(BottomSheet).evaluate().isNotEmpty) return;
  final row = find.byKey(const ValueKey('search-boards'));
  await tester.ensureVisible(row);
  await tester.pumpAndSettle();
  await tester.tap(row);
  await tester.pumpAndSettle();
}

Future<void> toggleBoardRow(WidgetTester tester, String id) async {
  await openBoardSheet(tester);
  await tester.ensureVisible(boardRow(id));
  await tester.pumpAndSettle();
  await tester.tap(boardRow(id));
  await tester.pumpAndSettle();
}

Future<void> closeSheet(WidgetTester tester) async {
  if (find.byType(BottomSheet).evaluate().isEmpty) return;
  await tester.tap(find.text('Done'));
  await tester.pumpAndSettle();
}

/// The filter of Activity is a menu behind the link in its first heading.
Future<void> pickRunFilter(WidgetTester tester, String name) async {
  await tester.tap(find.byKey(const ValueKey('runs-filter-pills')));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(ValueKey('runs-filter:$name')));
  await tester.pumpAndSettle();
}
