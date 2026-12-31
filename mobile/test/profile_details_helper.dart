import 'package:flutter_test/flutter_test.dart';

/// Opens one page of the profile from its overview.
Future<void> openProfileDetails(
  WidgetTester tester, [
  String page = 'Pay and notice period',
]) async {
  final row = find.text(page);
  await tester.ensureVisible(row);
  await tester.pumpAndSettle();
  await tester.tap(row);
  await tester.pumpAndSettle();
}

/// Save slides in once something changed.
Future<void> saveProfile(WidgetTester tester) async {
  await tester.pumpAndSettle();
  await tester.tap(find.text('Save profile'));
  await tester.pumpAndSettle();
}

Future<void> tapProfileText(WidgetTester tester, String text) async {
  await tester.ensureVisible(find.text(text));
  await tester.pumpAndSettle();
  await tester.tap(find.text(text));
}
