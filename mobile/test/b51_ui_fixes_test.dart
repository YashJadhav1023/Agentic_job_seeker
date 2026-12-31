import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/models/automation_status.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/home_screen.dart';
import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/resume_ats_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

const status = <String, dynamic>{
  'real_actions_allowed': true,
  'dry_run_default': false,
  'scheduler': {
    'autopilot': {'every_hours': 2},
  },
};

const job = <String, dynamic>{
  'id': 42,
  'title': 'QA Engineer',
  'need': 'answer',
  'apply_url': 'https://example.org/apply',
  'detail': 'Submit is disabled after filling the form',
};

Widget app(Widget home, {int count = 1}) => ProviderScope(
  overrides: [
    clientProvider.overrideWithValue(
      ApiClient(
        baseUrl: 'https://example.org',
        token: 'x' * 40,
        httpClient: MockClient((_) async => http.Response('{}', 200)),
      ),
    ),
    statusProvider.overrideWith((ref) async => status),
    attentionProvider.overrideWith((ref) async => []),
    runsProvider.overrideWith((ref) async => []),
    queueProvider.overrideWith((ref) async => {'running': [], 'queued': []}),
    pendingQuestionsProvider.overrideWith(
      (ref) async => List.generate(count, (i) => {'id': i}),
    ),
    reviewProvider.overrideWith(
      (ref) async => {
        'items': [job],
        'counts': {'answer': 1},
      },
    ),
  ],
  child: MaterialApp.router(
    theme: AppTheme.lightTheme,
    routerConfig: GoRouter(
      routes: [GoRoute(path: '/', builder: (_, _) => home)],
    ),
  ),
);

void main() {
  for (final count in [1, 2]) {
    testWidgets('Home alert labels $count pending questions', (tester) async {
      await tester.pumpWidget(app(const HomeScreen(), count: count));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('home-bell')));
      await tester.pumpAndSettle();
      expect(
        find.descendant(
          of: find.byKey(const ValueKey('alert-questions')),
          matching: find.text(
            count == 1 ? 'Answer 1 question' : 'Answer 2 questions',
          ),
        ),
        findsOneWidget,
      );
      expect(find.textContaining('Answer once'), findsOneWidget);
    });
  }

  testWidgets('Home omits the matching mode from Next', (tester) async {
    await tester.pumpWidget(app(const HomeScreen()));
    await tester.pumpAndSettle();
    // The mode is said once, in its own row, not again on the next run.
    await tester.scrollUntilVisible(
      find.text('Sending for real'),
      200,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.textContaining('On. Next:'), findsOneWidget);
    expect(find.text('This one sends for real'), findsNothing);
    expect(find.text('Sending for real'), findsOneWidget);
    expect(find.textContaining('Real applications and emails'), findsNothing);
    expect(AutomationStatus(status).next, endsWith('Live sends on'));
  });

  test('Home retains a different alarm mode', () {
    final automation = AutomationStatus(
      status,
      alarms: [
        {'enabled': true, 'dry_run': true, 'next_at': '1960-01-01'},
      ],
    );
    expect(automation.nextForHero, endsWith('Practice'));
  });

  testWidgets('ATS keyword helper can wrap on phones', (tester) async {
    await tester.binding.setSurfaceSize(const Size(390, 844));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(app(const ResumeAtsScreen()));
    await tester.pumpAndSettle();
    final field = tester.widget<TextField>(find.byType(TextField));
    expect(field.decoration!.helperMaxLines, greaterThanOrEqualTo(2));
  });

  for (final waited in [true, false]) {
    testWidgets('Empty question fallback with waited reason $waited', (
      tester,
    ) async {
      final reason = waited
          ? 'The form WAITED for your answer to "Interest Picker *".'
          : 'Form blocked';
      await tester.pumpWidget(
        app(
          Scaffold(
            body: ReviewWhatsNeededSection(
              job: {...job, 'reason': reason},
              onActionDone: () {},
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text(reason), findsOneWidget);
      expect(
        find.textContaining('No question could be read'),
        waited ? findsNothing : findsOneWidget,
      );
      final bottom = tester.getBottomLeft(find.text(job['detail'])).dy;
      final button = find.ancestor(
        of: find.text('Open company site'),
        matching: find.byWidgetPredicate(
          (widget) => widget is NrButton || widget is NrListRow,
        ),
      );
      final top = tester.getTopLeft(button).dy;
      expect(top - bottom, greaterThanOrEqualTo(12));
    });
  }

  testWidgets('Back from review details leaves filter unfocused', (
    tester,
  ) async {
    await tester.pumpWidget(app(const JobsScreen(reviewOnly: true)));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('jobs-search')));
    await tester.pumpAndSettle();
    await tester.showKeyboard(find.byType(TextField));
    final focus = tester
        .widget<EditableText>(find.byType(EditableText))
        .focusNode;
    expect(focus.hasFocus, isTrue);
    await tester.tap(find.text('QA Engineer'));
    await tester.pumpAndSettle();
    expect(find.byType(BottomSheet), findsOneWidget);
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(focus.hasFocus, isFalse);
  });
}
