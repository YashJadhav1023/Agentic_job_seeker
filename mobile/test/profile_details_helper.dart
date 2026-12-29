import 'package:flutter_test/flutter_test.dart';

Future<void> openProfileDetails(WidgetTester tester) async {
  final details = find.text('Advanced details');
  await tester.ensureVisible(details);
  await tester.tap(details);
  await tester.pumpAndSettle();
}
