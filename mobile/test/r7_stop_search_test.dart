import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/global_search_screen.dart';
import 'package:agentic_job_seeker/ui/screens/jobs_screen.dart';
import 'package:agentic_job_seeker/ui/screens/tool_run_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'application_flow_test.dart' show confirmPreview;
import 'screen_regressions_test.dart' show phoneSize, reveal;
import 'search_activity_helpers.dart';
import 'ui_regression_test.dart' show testApp, testClient;

http.Response response(
  String tool,
  Map<String, dynamic> result, {
  bool error = false,
}) => http.Response(
  jsonEncode({'tool': tool, 'is_error': error, 'result': result}),
  200,
);

const _refusal = 'Automatic mode is off. Applications are paused.';

void main() {
  testWidgets('STOP refusal is explicit and visible on applications', (
    tester,
  ) async {
    phoneSize(tester);
    var calls = 0;
    await tester.pumpWidget(
      testApp(
        const JobsScreen(),
        client: testClient(
          handler: (request) async {
            if (request.method == 'GET' &&
                request.url.path == '/api/v1/review') {
              return http.Response('{"items":[]}', 200);
            }
            calls++;
            return response('apply_to_jobs', {
              'error': 'Applications are paused. Resume them before starting another run.',
            }, error: true);
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    final job = find.byType(JobCard);
    await reveal(tester, job);
    await tester.tap(job);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Apply'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));
    final confirm = find.byKey(const ValueKey('test-first-button'));
    if (confirm.evaluate().isEmpty) {
      await tester.scrollUntilVisible(
        confirm,
        180,
        scrollable: find.byType(Scrollable).last,
      );
    }
    await confirmPreview(tester);
    expect(calls, 1);
    await tester.pump(const Duration(seconds: 6));
    expect(find.textContaining(_refusal).hitTestable(), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('Autopilot displays STOP refusal at the start button', (
    tester,
  ) async {
    phoneSize(tester);
    await tester.pumpWidget(
      testApp(
        const ToolRunScreen(name: 'autopilot_run', initial: {'dry_run': true}),
        client: testClient(
          handler: (request) async {
            if (request.method == 'GET') {
              return http.Response(
                jsonEncode({
                  'tools': [
                    {
                      'name': 'autopilot_run',
                      'description': 'Full autopilot',
                      'inputSchema': {
                        'properties': {
                          'dry_run': {'type': 'boolean'},
                        },
                      },
                      'annotations': {'destructiveHint': true},
                    },
                  ],
                }),
                200,
              );
            }
            return response('autopilot_run', {
              'error': 'kill-switch active (data/STOP); autopilot_stop(on=false) to clear',
            }, error: true);
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    await reveal(tester, find.text('Start practice'));
    await tester.tap(find.text('Start practice'));
    await tester.pumpAndSettle();
    expect(find.textContaining(_refusal).hitTestable(), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('search and apply displays saved STOP refusal', (tester) async {
    phoneSize(tester);
    await tester.pumpWidget(
      testApp(
        const GlobalSearchScreen(),
        client: testClient(
          handler: (request) async {
            final tool = request.url.path.split('/').last;
            if (tool == 'profile') return http.Response('{"profile":{}}', 200);
            if (tool == 'search-fixture') {
              return http.Response(
                '{"state":"ok","running":false,"queued":false}',
                200,
              );
            }
            if (tool == 'global_search') {
              return response(tool, {'run_id': 'search-fixture'});
            }
            return response('search_results', {
              'search_status': 'ok',
              'jobs': [],
              'auto_apply': {'error': 'STOP is on. Applications are paused.'},
            });
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    final auto = find.text('Apply automatically');
    await reveal(tester, auto);
    await tester.tap(auto);
    await tester.pumpAndSettle();
    final start = find.text('Find jobs and practice applying');
    await reveal(tester, start);
    await tester.tap(start);
    await tester.pumpAndSettle();
    expect(find.textContaining(_refusal).hitTestable(), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('search shows why auto-apply started no applications', (
    tester,
  ) async {
    phoneSize(tester);
    const note =
        'Auto-apply started no applications. All results were already marked as skipped.';
    await tester.pumpWidget(
      testApp(
        const GlobalSearchScreen(),
        client: testClient(
          handler: (request) async {
            final tool = request.url.path.split('/').last;
            if (tool == 'profile') return http.Response('{"profile":{}}', 200);
            if (tool == 'search-fixture') {
              return http.Response(
                '{"state":"ok","running":false,"queued":false}',
                200,
              );
            }
            if (tool == 'global_search') {
              return response(tool, {'run_id': 'search-fixture'});
            }
            return response('search_results', {
              'search_status': 'ok',
              'jobs': [
                {'id': 1, 'title': 'Cloud Engineer', 'status': 'skip'},
              ],
              'auto_apply': {
                'reason_code': 'no_eligible_matches',
                'note': note,
              },
            });
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    final auto = find.text('Apply automatically');
    await reveal(tester, auto);
    await tester.tap(auto);
    await tester.pumpAndSettle();
    final start = find.text('Find jobs and practice applying');
    await reveal(tester, start);
    await tester.tap(start);
    await tester.pumpAndSettle();
    expect(find.text(note).hitTestable(), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'failed search and apply shows provider failure and STOP refusal',
    (tester) async {
      phoneSize(tester);
      await tester.pumpWidget(
        testApp(
          const GlobalSearchScreen(),
          client: testClient(
            handler: (request) async {
              final tool = request.url.path.split('/').last;
              if (tool == 'profile') {
                return http.Response('{"profile":{}}', 200);
              }
              if (tool == 'search-fixture') {
                return http.Response(
                  '{"state":"failed","running":false,"queued":false}',
                  200,
                );
              }
              if (tool == 'global_search') {
                return response(tool, {'run_id': 'search-fixture'});
              }
              return response('search_results', {
                'search_status': 'failed',
                'jobs': [],
                'provider_outcomes': [
                  {
                    'site': 'indeed',
                    'status': 'failed',
                    'error': 'network_timeout',
                  },
                ],
                'auto_apply': {'error': 'STOP is on. Applications are paused.'},
              }, error: true);
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      final auto = find.text('Apply automatically');
      await reveal(tester, auto);
      await tester.tap(auto);
      await tester.pumpAndSettle();
      final start = find.text('Find jobs and practice applying');
      await reveal(tester, start);
      await tester.tap(start);
      await tester.pumpAndSettle();
      expect(
        find.textContaining('Indeed: network timeout.').hitTestable(),
        findsOneWidget,
      );
      expect(
        find
            .textContaining(
              'Automatic mode is off. Applications are paused. Turn it on from Home, then try again.',
            )
            .hitTestable(),
        findsOneWidget,
      );
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('empty boards show the required message and never post', (
    tester,
  ) async {
    phoneSize(tester);
    var posts = 0;
    await tester.pumpWidget(
      testApp(
        const GlobalSearchScreen(),
        client: testClient(
          handler: (request) async {
            if (request.method == 'POST') posts++;
            return http.Response('{"profile":{}}', 200);
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    for (final id in ['linkedin', 'indeed', 'naukri', 'feeds']) {
      await toggleBoardRow(tester, id);
    }
    await closeSheet(tester);
    final start = find.text('Find jobs');
    await reveal(tester, start);
    await tester.tap(start);
    await tester.pumpAndSettle();
    expect(posts, 0);
    expect(find.text('Choose at least one job board.'), findsOneWidget);
    expect(find.text('Pick at least one job board'), findsNothing);
    await openBoardSheet(tester);
    final before = tester.getSize(boardRow('linkedin'));
    await toggleBoardRow(tester, 'linkedin');
    expect(tester.getSize(boardRow('linkedin')), before);
    await closeSheet(tester);
    expect(find.text('Choose at least one job board.'), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('a rate-limited board does not block a search on another board', (
    tester,
  ) async {
    phoneSize(tester);
    final searchedSites = <List<String>>[];
    await tester.pumpWidget(
      testApp(
        const GlobalSearchScreen(),
        client: testClient(
          handler: (request) async {
            final tool = request.url.path.split('/').last;
            if (tool == 'profile') return http.Response('{"profile":{}}', 200);
            if (tool == 'search-fixture') {
              return http.Response(
                '{"state":"ok","running":false,"queued":false}',
                200,
              );
            }
            if (tool == 'global_search') {
              final args = jsonDecode(request.body) as Map<String, dynamic>;
              searchedSites.add((args['sites'] as List).cast<String>());
              return response(tool, {'run_id': 'search-fixture'});
            }
            if (searchedSites.length == 1) {
              return response('search_results', {
                'search_status': 'failed',
                'provider_outcomes': [
                  {
                    'site': 'linkedin',
                    'status': 'failed',
                    'error': 'HTTP 429 rate limit',
                    'retry_after_seconds': 180,
                  },
                ],
              }, error: true);
            }
            return response('search_results', {
              'search_status': 'ok',
              'jobs': [],
            });
          },
        ),
      ),
    );
    await tester.pumpAndSettle();

    Future<void> toggleBoard(String id) async {
      await toggleBoardRow(tester, id);
      await closeSheet(tester);
    }

    Future<void> startSearch() async {
      final start = find.text('Find jobs');
      await reveal(tester, start);
      await tester.tap(start);
      await tester.pumpAndSettle();
    }

    for (final board in ['indeed', 'naukri', 'feeds']) {
      await toggleBoard(board);
    }
    await startSearch();
    expect(searchedSites, [
      ['linkedin'],
    ]);
    expect(
      find.textContaining('LinkedIn: rate limit. Try again in 3 min.'),
      findsOneWidget,
    );

    await toggleBoard('linkedin');
    await toggleBoard('indeed');
    await startSearch();
    expect(searchedSites, [
      ['linkedin'],
      ['indeed'],
    ]);
    expect(find.text('No matches this time'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  for (final hasTimestamp in [true, false]) {
    testWidgets('refresh keeps the original board cooldown '
        '(${hasTimestamp ? 'with' : 'without'} a saved timestamp)', (
      tester,
    ) async {
      phoneSize(tester);
      final originalResponse = tester.binding.clock.now();
      final searchedSites = <List<String>>[];
      var savedResultReads = 0;
      await tester.pumpWidget(
        testApp(
          GlobalSearchScreen(now: tester.binding.clock.now),
          client: testClient(
            handler: (request) async {
              final tool = request.url.path.split('/').last;
              if (tool == 'profile') {
                return http.Response('{"profile":{}}', 200);
              }
              if (tool.startsWith('search-fixture-')) {
                return http.Response(
                  '{"state":"ok","running":false,"queued":false}',
                  200,
                );
              }
              if (tool == 'global_search') {
                final args = jsonDecode(request.body) as Map<String, dynamic>;
                searchedSites.add((args['sites'] as List).cast<String>());
                return response(tool, {
                  'run_id': 'search-fixture-${searchedSites.length}',
                });
              }
              if (searchedSites.length > 1) {
                return response('search_results', {
                  'search_status': 'ok',
                  'jobs': [],
                });
              }
              savedResultReads++;
              return response('search_results', {
                if (hasTimestamp)
                  'finished': originalResponse.toIso8601String(),
                'search_status': 'partial',
                'jobs': [
                  for (var id = 1; id <= 4; id++)
                    {'id': id, 'title': 'Job $id'},
                ],
                'provider_outcomes': [
                  {
                    'site': 'linkedin',
                    'status': 'failed',
                    'error': 'HTTP 429 rate limit',
                    'retry_after_seconds': 60,
                  },
                ],
              });
            },
          ),
        ),
      );
      await tester.pumpAndSettle();

      if (hasTimestamp) await tester.pump(const Duration(seconds: 20));
      final start = find.text('Find jobs');
      await reveal(tester, start);
      await tester.tap(start);
      await tester.pumpAndSettle();
      expect(savedResultReads, 1);

      // With a timestamp, expire the saved deadline before a deadline
      // based on the first read could expire.
      await tester.pump(Duration(seconds: hasTimestamp ? 45 : 61));
      await tester.drag(find.byType(ListView).first, const Offset(0, 450));
      await tester.pumpAndSettle();
      expect(savedResultReads, 2);

      await tester.tap(find.byTooltip('New search'));
      await tester.pumpAndSettle();
      for (final board in ['indeed', 'naukri', 'feeds']) {
        await toggleBoardRow(tester, board);
      }
      await closeSheet(tester);
      await reveal(tester, start);
      await tester.tap(start);
      await tester.pumpAndSettle();
      expect(searchedSites.skip(1), [
        ['linkedin'],
      ]);
      await tester.pumpWidget(const SizedBox());
    });
  }

  testWidgets('failed search without saved results returns to the form', (
    tester,
  ) async {
    phoneSize(tester);
    var searchCalls = 0;
    await tester.pumpWidget(
      testApp(
        const GlobalSearchScreen(),
        client: testClient(
          handler: (request) async {
            final tool = request.url.path.split('/').last;
            if (tool == 'profile') return http.Response('{"profile":{}}', 200);
            if (tool == 'global_search') {
              searchCalls++;
              return response(tool, {'run_id': 'search-fixture'});
            }
            if (tool == 'search-fixture') {
              return http.Response(
                '{"state":"failed","running":false,"queued":false}',
                200,
              );
            }
            return response('search_results', {
              'error': 'no results yet',
              'state': 'failed',
              'queued': false,
            }, error: true);
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    final start = find.text('Find jobs');
    await reveal(tester, start);
    await tester.tap(start);
    await tester.pump();

    expect(find.byKey(const ValueKey('search-form')), findsOneWidget);
    expect(find.byKey(const ValueKey('search-progress')), findsNothing);
    expect(
      find.textContaining('Search failed before saving results.'),
      findsOneWidget,
    );

    await reveal(tester, start);
    await tester.tap(start);
    await tester.pump();
    expect(searchCalls, 2);
  });

  testWidgets('a lost answer while loading the results does not end the search', (
    tester,
  ) async {
    phoneSize(tester);
    var resultCalls = 0;
    await tester.pumpWidget(
      testApp(
        const GlobalSearchScreen(),
        client: testClient(
          handler: (request) async {
            final tool = request.url.path.split('/').last;
            if (tool == 'profile') return http.Response('{"profile":{}}', 200);
            if (tool == 'global_search') {
              return response(tool, {'run_id': 'search-fixture'});
            }
            if (tool == 'search-fixture') {
              return http.Response(
                '{"state":"ok","running":false,"queued":false}',
                200,
              );
            }
            if (++resultCalls == 1) throw http.ClientException('lost');
            return response('search_results', {
              'search_status': 'ok',
              'jobs': [
                {
                  'id': 1,
                  'title': 'Cloud Engineer',
                  'company': 'Northwind Labs',
                  'status': 'new',
                  'score': 90,
                },
              ],
            });
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    final start = find.text('Find jobs');
    await reveal(tester, start);
    await tester.tap(start);
    await tester.pump();
    expect(find.byKey(const ValueKey('search-progress')), findsOneWidget);
    await tester.pump(const Duration(seconds: 5));
    await tester.pump();
    expect(resultCalls, 2);
    expect(find.text('Cloud Engineer'), findsOneWidget);
    await tester.pump(const Duration(seconds: 9));
    expect(resultCalls, 2, reason: 'asking ends with the results');
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('a search that saved nothing returns to the form', (
    tester,
  ) async {
    phoneSize(tester);
    await tester.pumpWidget(
      testApp(
        const GlobalSearchScreen(),
        client: testClient(
          handler: (request) async {
            final tool = request.url.path.split('/').last;
            if (tool == 'profile') return http.Response('{"profile":{}}', 200);
            if (tool == 'global_search') {
              return response(tool, {'run_id': 'search-fixture'});
            }
            if (tool == 'search-fixture') {
              return http.Response(
                '{"state":"ok","running":false,"queued":false}',
                200,
              );
            }
            return response('search_results', {
              'error': 'no results yet',
              'state': 'ok',
            }, error: true);
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    final start = find.text('Find jobs');
    await reveal(tester, start);
    await tester.tap(start);
    await tester.pump();
    expect(find.byKey(const ValueKey('search-form')), findsOneWidget);
    expect(
      find.textContaining('The search ended without saving results.'),
      findsOneWidget,
    );
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'failed search retrieves saved provider reasons and retry guidance',
    (tester) async {
      phoneSize(tester);
      var resultCalls = 0;
      var searchCalls = 0;
      await tester.pumpWidget(
        testApp(
          const GlobalSearchScreen(),
          client: testClient(
            handler: (request) async {
              final tool = request.url.path.split('/').last;
              if (tool == 'profile') {
                return http.Response('{"profile":{}}', 200);
              }
              if (tool == 'search-fixture') {
                return http.Response(
                  '{"state":"failed","running":false,"queued":false}',
                  200,
                );
              }
              if (tool == 'global_search') {
                searchCalls++;
                return response(tool, {'run_id': 'search-fixture'});
              }
              resultCalls++;
              return response('search_results', {
                'error': 'All selected search providers failed or no searches were executed.',
                'search_status': 'failed',
                'jobs': [],
                'provider_outcomes': [
                  {
                    'site': 'linkedin',
                    'status': 'failed',
                    'error': 'HTTP 429 rate limit',
                    'retry_after_seconds': 180,
                  },
                  {
                    'site': 'indeed',
                    'status': 'failed',
                    'error': 'network_timeout',
                  },
                ],
              }, error: true);
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      final start = find.text('Find jobs');
      await reveal(tester, start);
      await tester.tap(start);
      await tester.pumpAndSettle();
      expect(resultCalls, 1);
      expect(searchCalls, 1);
      expect(find.textContaining('LinkedIn').evaluate(), isNotEmpty);
      expect(
        find.textContaining('Try again in 3 min').hitTestable(),
        findsOneWidget,
      );
      expect(
        find.textContaining('network timeout').hitTestable(),
        findsOneWidget,
      );
      await reveal(tester, start);
      await tester.tap(start);
      await tester.pumpAndSettle();
      expect(searchCalls, 1);
      expect(resultCalls, 1);
      await tester.pumpWidget(const SizedBox());
    },
  );
}
