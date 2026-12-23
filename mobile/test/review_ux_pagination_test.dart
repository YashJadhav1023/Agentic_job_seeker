import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/common.dart' show SectionHeader;
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testApp, testClient;

void main() {
  testWidgets('Needs Review filters by category chip and paginates large groups', (tester) async {
    tester.view.physicalSize = const Size(800, 6500);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final items = <Map<String, dynamic>>[
      for (var i = 1; i <= 22; i++)
        {
          'job_id': i,
          'task_id': 100 + i,
          'title': 'Company Role $i',
          'company': 'Acme $i',
          'platform': 'career',
          'need': 'company_site',
          'url': 'https://acme.example/jobs/$i',
        },
      {
        'job_id': 999,
        'task_id': 999,
        'title': 'Captcha Role',
        'company': 'Quadra',
        'platform': 'career',
        'need': 'human_check',
        'url': 'https://quadra.example/',
      },
    ];
    final client = testClient(
      handler: (_) async => http.Response(
        jsonEncode({
          'items': items,
          'counts': {'company_site': 22, 'human_check': 1},
        }),
        200,
      ),
    );
    await tester.pumpWidget(testApp(const JobsScreen(reviewOnly: true), client: client));
    await tester.pumpAndSettle();

    // Only 5 of 22 company_site items render initially in All view.
    expect(find.text('Company Role 1'), findsOneWidget);
    expect(find.text('Company Role 5'), findsOneWidget);
    expect(find.text('Company Role 6'), findsNothing);
    expect(find.byKey(const ValueKey('review-more:company_site')), findsOneWidget);
    expect(find.text('Captcha Role'), findsOneWidget);

    // Filter chip jumps straight to Human check (1).
    await tester.tap(find.byKey(const ValueKey('review-chip:human_check')));
    await tester.pumpAndSettle();
    expect(find.text('Captcha Role'), findsOneWidget);
    expect(find.text('Company Role 1'), findsNothing);

    // Switch back to All, expand more, then collapse group header.
    await tester.tap(find.byKey(const ValueKey('review-chip:all')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const ValueKey('review-more:company_site')));
    await tester.tap(find.byKey(const ValueKey('review-more:company_site')));
    await tester.pumpAndSettle();
    expect(find.text('Company Role 20'), findsOneWidget);
    expect(find.byKey(const ValueKey('review-less:company_site')), findsOneWidget);

    await tester.ensureVisible(find.byKey(const ValueKey('review-group-toggle:company_site')));
    await tester.tap(find.byKey(const ValueKey('review-group-toggle:company_site')));
    await tester.pumpAndSettle();
    expect(find.text('Company Role 1'), findsNothing);
  });

  testWidgets('split company_site count stays accurate when chip is active and fits 320px dark mode', (tester) async {
    tester.view.physicalSize = const Size(320, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final items = <Map<String, dynamic>>[
      {
        'job_id': 1,
        'task_id': 10,
        'title': 'Naukri Role',
        'company': 'NkCo',
        'platform': 'naukri',
        'need': 'company_site',
        'url': 'https://www.naukri.com/job-listings-devops-nkco-12345',
        'handoff_url': 'https://www.naukri.com/job-listings-devops-nkco-12345',
      },
      {
        'job_id': 2,
        'task_id': 11,
        'title': 'Company Role',
        'company': 'BetaCo',
        'platform': 'career',
        'need': 'company_site',
        'url': 'https://beta.example/jobs/2',
      },
    ];
    final client = testClient(
      handler: (_) async => http.Response(
        jsonEncode({'items': items, 'counts': {'company_site': 2}}),
        200,
      ),
    );
    await tester.pumpWidget(
      testApp(
        Theme(
          data: AppTheme.darkTheme,
          child: const JobsScreen(reviewOnly: true),
        ),
        client: client,
      ),
    );
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);

    await tester.ensureVisible(find.byKey(const ValueKey('review-chip:company_site')));
    await tester.tap(find.byKey(const ValueKey('review-chip:company_site')));
    await tester.pumpAndSettle();
    expect(
      find.descendant(
        of: find.byType(SectionHeader),
        matching: find.text('Apply on company site (1)'),
      ),
      findsOneWidget,
    );
    expect(tester.takeException(), isNull);

    // Search matching only Naukri clears stale company_site filter so visible card can be selected.
    await tester.drag(find.byType(NestedScrollView), const Offset(0, 300));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).first, 'NkCo');
    await tester.pumpAndSettle();
    expect(find.text('Naukri Role'), findsOneWidget);
    await tester.ensureVisible(find.byType(Checkbox).first);
    await tester.tap(find.byType(Checkbox).first);
    await tester.pumpAndSettle();
    expect(tester.widget<Checkbox>(find.byType(Checkbox).first).value, isTrue);

    // Collapsing the group clears its hidden selection.
    await tester.ensureVisible(find.byKey(const ValueKey('review-group-toggle:naukri_phone')));
    await tester.tap(find.byKey(const ValueKey('review-group-toggle:naukri_phone')));
    await tester.pumpAndSettle();
    expect(find.byType(Checkbox), findsNothing);
    expect(find.text('1 selected'), findsNothing);
  });
}
