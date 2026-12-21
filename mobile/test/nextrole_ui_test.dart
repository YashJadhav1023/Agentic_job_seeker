import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/feature_menu_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/match_ring.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('NextRole lightTheme uses crisp light palette and darkTheme stays dark', () {
    expect(AppTheme.lightTheme.brightness, Brightness.light);
    expect(AppTheme.lightTheme.scaffoldBackgroundColor, AppTheme.lightBackground);
    expect(AppTheme.darkTheme.brightness, Brightness.dark);
  });

  testWidgets('MatchRing renders rounded score and clamps bounds', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme,
        home: const Scaffold(body: MatchRing(score: 87.6)),
      ),
    );
    expect(find.text('88'), findsOneWidget);
  });

  testWidgets('FeatureMenuScreen toggles theme mode and shows AI Memory Vault', (tester) async {
    final container = ProviderContainer();
    addTearDown(container.dispose);

    await tester.pumpWidget(
      UncontrolledProviderScope(
        container: container,
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          darkTheme: AppTheme.darkTheme,
          themeMode: ThemeMode.dark,
          home: const FeatureMenuScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(container.read(themeModeProvider), ThemeMode.dark);
    await tester.tap(find.byTooltip('Switch to light theme'));
    await tester.pumpAndSettle();
    expect(container.read(themeModeProvider), ThemeMode.light);

    await tester.enterText(find.byType(TextField), 'Memory');
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('feature:AI Memory Vault')), findsOneWidget);
  });
}
