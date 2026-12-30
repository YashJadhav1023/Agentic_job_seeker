import 'dart:convert';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/screens/feature_menu_screen.dart';
import 'package:agentic_job_seeker/ui/screens/global_search_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'screen_regressions_test.dart' show openBoards, phoneSize, reveal;
import 'ui_regression_test.dart' show sampleStatus, testApp, testClient;

const _linksLabel = 'Company or career page links (optional)';
const _helper = 'Finds jobs on company career pages for your role and city.';

final _careerChip = find.widgetWithText(FilterChip, 'Career');
final _linksField = find.byKey(const ValueKey('search-career-links'));

http.Response _tool(String tool, Object result) => http.Response(
  jsonEncode({'tool': tool, 'is_error': false, 'result': result}),
  200,
);

/// Records what the app sends and returns one job found on a career page.
class _Server {
  final searches = <Map<String, dynamic>>[];
  final applies = <Map<String, dynamic>>[];

  late final client = testClient(
    handler: (req) async {
      final last = req.url.path.split('/').last;
      switch (last) {
        case 'global_search':
          searches.add(jsonDecode(req.body) as Map<String, dynamic>);
          return _tool(last, {'run_id': 'gs-1'});
        case 'gs-1':
          return http.Response(
            '{"state":"ok","running":false,"queued":false}',
            200,
          );
        case 'search_results':
          return _tool(last, {
            'search_status': 'ok',
            'jobs': [
              {
                'id': 801,
                'title': 'DevOps Engineer',
                'company': 'Acme',
                'location': 'Pune',
                'url': 'https://acme.test/jobs/801',
                'source': 'career',
                'application_method': 'career',
                'score': 88,
              },
            ],
          });
        case 'apply_to_jobs':
          applies.add(jsonDecode(req.body) as Map<String, dynamic>);
          return _tool(last, {
            'run_id': 'apply-1',
            'run_ids': ['apply-1'],
            'accepted_job_ids': [801],
            'skipped': [],
          });
        default:
          return http.Response('{}', 200);
      }
    },
  );
}

Future<void> _open(WidgetTester tester, _Server server, {String? mode}) async {
  phoneSize(tester);
  await tester.pumpWidget(
    testApp(GlobalSearchScreen(initialMode: mode), client: server.client),
  );
  await tester.pumpAndSettle();
  await openBoards(tester);
}

Future<void> _tap(WidgetTester tester, Finder target) async {
  await reveal(tester, target);
  await tester.tap(target);
  await tester.pumpAndSettle();
}

Future<void> _enterLinks(WidgetTester tester, String text) async {
  await reveal(tester, _linksField);
  await tester.enterText(_linksField, text);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('Search has no standalone Career tab', (tester) async {
    await _open(tester, _Server());

    expect(find.byKey(const ValueKey('search-mode:boards')), findsOneWidget);
    expect(find.byKey(const ValueKey('search-mode:posts')), findsOneWidget);
    expect(find.byKey(const ValueKey('search-mode:hr')), findsOneWidget);
    expect(find.byKey(const ValueKey('search-mode:career')), findsNothing);
    expect(find.text('Find jobs on career page'), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'Career is a board chip, off by default, and shows the optional links field',
    (tester) async {
      await _open(tester, _Server());

      await reveal(tester, _careerChip);
      expect(tester.widget<FilterChip>(_careerChip).selected, isFalse);
      expect(_linksField, findsNothing);

      await _tap(tester, _careerChip);
      expect(tester.widget<FilterChip>(_careerChip).selected, isTrue);
      await reveal(tester, _linksField);
      expect(find.text(_linksLabel), findsOneWidget);
      expect(find.text(_helper), findsOneWidget);

      await _tap(tester, _careerChip);
      expect(_linksField, findsNothing);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('Search sends career and career_urls, results say Career, '
      'and Test first previews the picked job', (tester) async {
    final server = _Server();
    await _open(tester, server);

    await _tap(tester, _careerChip);
    await _enterLinks(
      tester,
      'acme.com/careers, https://boards.greenhouse.io/acme\n'
      'stripe.com acme.com/careers',
    );
    await _tap(tester, find.text('Find jobs'));

    expect(server.searches.single['sites'], contains('career'));
    expect(server.searches.single['career_urls'], [
      'acme.com/careers',
      'https://boards.greenhouse.io/acme',
      'stripe.com',
    ]);
    expect(find.text('Acme · Pune'), findsOneWidget);
    expect(find.textContaining('Career'), findsOneWidget);

    await _tap(tester, find.byType(Checkbox));
    // The button spins while the apply sheet is open, so pump by time.
    await reveal(tester, find.text('Review selected (1)'));
    await tester.tap(find.text('Review selected (1)'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));
    final testFirst = find.byKey(const ValueKey('test-first-button'));
    await tester.ensureVisible(testFirst);
    await tester.pump(const Duration(milliseconds: 400));
    await tester.tap(testFirst);
    await tester.pumpAndSettle();

    expect(server.applies.single['job_ids'], [801]);
    expect(server.applies.single['dry_run'], isTrue);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('career_urls is left out when empty or when Career is off', (
    tester,
  ) async {
    final server = _Server();
    await _open(tester, server);

    await _tap(tester, _careerChip);
    await _tap(tester, find.text('Find jobs'));
    expect(server.searches.last['sites'], contains('career'));
    expect(server.searches.last.containsKey('career_urls'), isFalse);

    await _tap(tester, find.text('New search'));
    await _enterLinks(tester, 'acme.com');
    await _tap(tester, _careerChip);
    await _tap(tester, find.text('Find jobs'));
    expect(server.searches.last['sites'], isNot(contains('career')));
    expect(server.searches.last.containsKey('career_urls'), isFalse);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('More than 10 links stops the search; 10 are sent', (
    tester,
  ) async {
    final server = _Server();
    await _open(tester, server);
    await _tap(tester, _careerChip);
    String links(int n) => [for (var i = 0; i < n; i++) 'c$i.com'].join(', ');

    await _enterLinks(tester, links(11));
    await _tap(tester, find.text('Find jobs'));
    expect(server.searches, isEmpty);
    expect(find.text('Add 10 links or fewer.'), findsOneWidget);

    await _enterLinks(tester, links(10));
    expect(find.text('Add 10 links or fewer.'), findsNothing);
    await _tap(tester, find.text('Find jobs'));
    expect(server.searches.single['career_urls'], hasLength(10));
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('Live auto apply with Career confirms first and sends dry_run '
      'false', (tester) async {
    final server = _Server();
    await _open(tester, server);
    await _tap(tester, _careerChip);
    await _enterLinks(tester, 'acme.com');
    await _tap(tester, find.text('Apply automatically'));
    await _tap(tester, find.text('Practice mode'));
    await _tap(tester, find.text('Find jobs and apply for real'));
    expect(server.searches, isEmpty);
    await _tap(tester, find.text('Confirm live search'));

    expect(server.searches.single['auto_apply'], isTrue);
    expect(server.searches.single['dry_run'], isFalse);
    expect(server.searches.single['career_urls'], ['acme.com']);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('The old Career mode opens Boards with Career selected', (
    tester,
  ) async {
    await _open(tester, _Server(), mode: 'career');

    expect(find.text('What are you looking for?'), findsOneWidget);
    await reveal(tester, _careerChip);
    expect(tester.widget<FilterChip>(_careerChip).selected, isTrue);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('Menu search for career opens Boards with Career selected', (
    tester,
  ) async {
    phoneSize(tester);
    final home = tabHomesMatching('career')
        .firstWhere((h) => h.feature == 'Company career search');
    expect(home.label, 'Search > Boards > Career');

    final router = buildRouter(initialLocation: '/menu');
    addTearDown(router.dispose);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(_Server().client),
          statusProvider.overrideWith((ref) async => sampleStatus),
          attentionProvider.overrideWith((ref) async => []),
          queueProvider.overrideWith(
            (ref) async => {'running': [], 'queued': [], 'max_parallel': 4},
          ),
          runsProvider.overrideWith((ref) async => []),
          memoryVaultProvider.overrideWith((ref) async => []),
          profileProvider.overrideWith((ref) async => {'profile': {}}),
        ],
        child: JobSeekerApp(router: router),
      ),
    );
    await tester.pumpAndSettle();

    final search = find.byWidgetPredicate(
      (w) =>
          w is TextField &&
          (w.decoration?.hintText ?? '').startsWith('Search features'),
    );
    await reveal(tester, search);
    await tester.enterText(search, 'career');
    await tester.pumpAndSettle();
    await _tap(
      tester,
      find.byKey(const ValueKey('menu-tab-home:Search > Boards > Career')),
    );

    await reveal(tester, _careerChip);
    expect(tester.widget<FilterChip>(_careerChip).selected, isTrue);
    await tester.pumpWidget(const SizedBox());
  });

  test('Any source starting with "career" is labelled Career', () {
    for (final source in ['career', 'careerops', 'career-greenhouse']) {
      expect(jobSource({'source': source}), 'Career', reason: source);
    }
  });
}
