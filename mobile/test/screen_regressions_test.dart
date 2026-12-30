import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/models/tool_spec.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/screens/tool_run_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void phoneSize(WidgetTester tester) {
  tester.view.physicalSize = const Size(360, 740);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

ApiClient fixtureClient(Future<http.Response> Function(http.Request) handler) =>
    ApiClient(
      baseUrl: 'https://example.invalid',
      token: 'fixture-token',
      httpClient: MockClient(handler),
    );

http.Response toolResponse(
  String name,
  Map<String, dynamic> data, {
  bool error = false,
}) => http.Response(
  jsonEncode({'tool': name, 'is_error': error, 'result': data}),
  200,
);

final hrSpec = ToolSpec.fromJson({
  'name': 'find_hr_emails',
  'description': 'Discover HR/recruiter emails at companies by country, state and/or city (public sources + MX checks). Provide at least one location. Omit industry for a broad search across industries. Stored in hub DB. Background; poll run_status.',
  'inputSchema': {
    'properties': {
      'country': {
        'type': 'string',
        'description': 'Country (optional), e.g. India',
      },
      'state': {
        'type': 'string',
        'description': 'State or region (optional), e.g. Maharashtra',
      },
      'city': {'type': 'string', 'description': 'City (optional), e.g. Pune'},
      'industry': {
        'type': 'string',
        'description':
            'Optional industry, e.g. IT services, or All Industries (default)',
      },
      'limit': {
        'type': 'integer',
        'minimum': 1,
        'maximum': 100,
        'default': 100,
        'description': 'companies to check',
      },
    },
  },
});

final verifySpec = ToolSpec.fromJson({
  'name': 'verify_email',
  'description': 'Check an address: syntax, MX, SMTP mailbox probe (or Reacher if REACHER_URL set). Result: valid | catch_all | invalid | unknown | no_mx.',
  'inputSchema': {
    'properties': {
      'email': {'type': 'string'},
    },
    'required': ['email'],
  },
  'annotations': {'readOnlyHint': true},
});

Widget runnerApp(ToolSpec spec, ApiClient client) => ProviderScope(
  overrides: [
    clientProvider.overrideWithValue(client),
    toolsProvider.overrideWith((ref) async => [spec]),
  ],
  child: MaterialApp(
    theme: AppTheme.darkTheme,
    home: ToolRunScreen(name: spec.name),
  ),
);

Future<void> reveal(WidgetTester tester, Finder target) async {
  if (target.evaluate().isEmpty) {
    await tester.scrollUntilVisible(
      target,
      180,
      scrollable: find.byType(Scrollable).first,
    );
  }
  await tester.ensureVisible(target);
  await tester.pumpAndSettle();
}

/// The job boards of the search form sit behind one row that names them.
Future<void> openBoards(WidgetTester tester) async {
  if (find.byType(FilterChip).evaluate().isNotEmpty) return;
  await reveal(tester, find.text('Job boards'));
  await tester.tap(find.text('Job boards'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('Saved jobs filters can be reached and changed on Android', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(360, 740);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final semantics = tester.ensureSemantics();
    final filters = <JobFilter>[];
    // Saved jobs have one home: the Jobs tab (no Menu copy).
    final router = buildRouter(initialLocation: '/jobs');
    addTearDown(router.dispose);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(
            fixtureClient((_) async => http.Response('{}', 200)),
          ),
          jobsProvider.overrideWith((ref, filter) async {
            filters.add(filter);
            return {'jobs': [], 'total': 0, 'has_more': false};
          }),
        ],
        child: JobSeekerApp(router: router),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.widgetWithText(NrScreenHeader, 'Jobs'), findsOneWidget);
    expect(find.text('Filters'), findsNothing);
    expect(find.byType(DropdownButtonFormField<String>), findsNothing);
    expect(find.byType(TextField), findsOneWidget);
    await tester.ensureVisible(
      find.byKey(const ValueKey('jobs-stage:applied')),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('jobs-stage:applied')));
    await tester.pumpAndSettle();
    expect(filters.any((f) => f.status == jobsAppliedGroup), isTrue);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    semantics.dispose();
  }, variant: const TargetPlatformVariant({TargetPlatform.android}));

  testWidgets(
    'Search rejects zero selected boards visibly without a search request',
    (tester) async {
      phoneSize(tester);
      final requests = <http.Request>[];
      final router = buildRouter(initialLocation: '/search');
      addTearDown(router.dispose);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            clientProvider.overrideWithValue(
              fixtureClient((request) async {
                requests.add(request);
                return http.Response(
                  jsonEncode({
                    'profile': {
                      'search': {
                        'locations': ['Remote'],
                      },
                    },
                  }),
                  200,
                );
              }),
            ),
          ],
          child: JobSeekerApp(router: router),
        ),
      );
      await tester.pumpAndSettle();
      await openBoards(tester);
      for (final name in ['LinkedIn', 'Indeed', 'Naukri', 'Free Feeds']) {
        final chip = find.widgetWithText(FilterChip, name);
        await reveal(tester, chip);
        expect(tester.widget<FilterChip>(chip).selected, isTrue);
        await tester.tap(chip);
        await tester.pumpAndSettle();
      }
      final google = find.widgetWithText(FilterChip, 'Google Jobs');
      expect(tester.widget<FilterChip>(google).selected, isFalse);
      final glassdoor = find.widgetWithText(FilterChip, 'Glassdoor');
      expect(tester.widget<FilterChip>(glassdoor).selected, isFalse);
      final submit = find.text('Find jobs');
      await reveal(tester, submit);
      await tester.tap(submit);
      await tester.pumpAndSettle();
      expect(requests.where((request) => request.method == 'POST'), isEmpty);
      expect(
        find.text('Choose at least one job board.').hitTestable(),
        findsOneWidget,
      );
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'HR discovery rejects blank locations before requesting discovery',
    (tester) async {
      phoneSize(tester);
      final requests = <http.Request>[];
      await tester.pumpWidget(
        runnerApp(
          hrSpec,
          fixtureClient((request) async {
            requests.add(request);
            return toolResponse('find_hr_emails', {
              'error': 'Enter at least one location: country, state or city.',
            }, error: true);
          }),
        ),
      );
      await tester.pumpAndSettle();
      final submit = find.text('Start now');
      await reveal(tester, submit);
      await tester.tap(submit);
      await tester.pumpAndSettle();
      expect(requests, isEmpty);
      expect(
        find
            .text('Enter at least one location: country, state or city.')
            .hitTestable(),
        findsOneWidget,
      );
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'Verify Email reports bad syntax plainly and retains technical response',
    (tester) async {
      phoneSize(tester);
      final requests = <http.Request>[];
      await tester.pumpWidget(
        runnerApp(
          verifySpec,
          fixtureClient((request) async {
            requests.add(request);
            return toolResponse('verify_email', {
              'email': 'qa-invalid',
              'result': 'bad_syntax',
              'suppressed': false,
            });
          }),
        ),
      );
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextFormField), 'qa-invalid');
      final submit = find.text('Start now');
      await reveal(tester, submit);
      await tester.tap(submit);
      await tester.pumpAndSettle();
      expect(jsonDecode(requests.single.body), {'email': 'qa-invalid'});
      expect(
        find.text('Invalid email address syntax.').hitTestable(),
        findsOneWidget,
      );
      expect(find.text('Finished'), findsNothing);
      final technical = find.text('Technical response');
      await reveal(tester, technical);
      await tester.tap(technical);
      await tester.pumpAndSettle();
      expect(find.textContaining('bad_syntax'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );
}
