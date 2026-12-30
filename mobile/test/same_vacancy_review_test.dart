import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

const _page = 'https://job-boards.eu.greenhouse.io/examplecorp/jobs/4700000101';
const _board = 'https://www.linkedin.com/jobs/view/4000000001';

Map<String, dynamic> _unverified() => {
  'job_id': 2,
  'task_id': 9,
  'title': 'DevOps Engineer',
  'company': 'ExampleCorp',
  'platform': 'linkedin',
  'url': _board,
  'board_url': _board,
  'apply_url': _page,
  'employer_url': _page,
  'manual_employer_link': true,
  'need': 'company_site',
  // An older display address must not send the owner back to the board.
  'display': {
    'state': 'company_site',
    'label': 'Apply on company site',
    'action': 'open_site',
    'url': _board,
  },
  'reason': 'The location differs: this listing says "Pune", the employer page says "Hyderabad".',
};

Future<List<Object?>> _pump(
  WidgetTester tester,
  Map<String, dynamic> job, {
  ApiClient? client,
}) async {
  final opened = <Object?>[];
  final router = GoRouter(
    routes: [
      GoRoute(
        path: '/',
        builder: (_, _) => Scaffold(
          body: SingleChildScrollView(
            child: ReviewWhatsNeededSection(job: job, onActionDone: () {}),
          ),
        ),
      ),
      GoRoute(
        path: '/copilot',
        builder: (_, state) {
          opened.add(state.extra);
          return const Scaffold();
        },
      ),
    ],
  );
  addTearDown(router.dispose);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        clientProvider.overrideWithValue(client),
        reviewProvider.overrideWith((ref) async => {'items': []}),
      ],
      child: MaterialApp.router(routerConfig: router),
    ),
  );
  await tester.pumpAndSettle();
  return opened;
}

void main() {
  testWidgets('an unconfirmed employer page is named and opened first', (
    tester,
  ) async {
    final opened = await _pump(tester, _unverified());
    expect(
      find.textContaining('employer page says "Hyderabad"'),
      findsOneWidget,
    );
    expect(
      find.textContaining('role on job-boards.eu.greenhouse.io'),
      findsOneWidget,
    );
    expect(find.text('Open job-boards.eu.greenhouse.io'), findsOneWidget);
    expect(find.text('See the posting on linkedin.com'), findsOneWidget);
    await tester.tap(find.text('Autofill on job-boards.eu.greenhouse.io'));
    await tester.pumpAndSettle();
    expect((opened.first! as Map)['url'], _page);
  });

  testWidgets('a second listing leads to the first one, never to a new form', (
    tester,
  ) async {
    final asked = <Object?>[];
    final client = ApiClient(
      baseUrl: 'https://example.invalid',
      token: 'fixture',
      httpClient: MockClient((request) async {
        asked.add(jsonDecode(request.body));
        return http.Response(
          jsonEncode({
            'tool': 'list_jobs',
            'is_error': false,
            'result': {
              'jobs': [
                {
                  'id': 1,
                  'title': 'DevOps Engineer, Widgets',
                  'status': 'applied',
                },
              ],
            },
          }),
          200,
        );
      }),
    );
    addTearDown(client.close);
    const message =
        'You already applied to this vacancy through another listing (job #1).';
    final job = {
      ..._unverified(),
      'reason': message,
      'duplicate_of': {'job_id': 1, 'state': 'applied', 'message': message},
    };
    expect(jobStandingMessage(job), message);
    expect(canRetryReviewSelection([job]), isFalse);
    await _pump(tester, job, client: client);
    expect(find.text(message), findsOneWidget);
    expect(find.textContaining('utofill'), findsNothing);
    await tester.tap(find.text('View the other listing'));
    await tester.pumpAndSettle();
    expect(find.text('DevOps Engineer, Widgets'), findsOneWidget);
    expect('$asked', contains('job_ids: [1]'));
  });

  testWidgets('a form that sent nothing lists the answers it still needs', (
    tester,
  ) async {
    await _pump(tester, {
      'job_id': 3,
      'title': 'DevOps Engineer',
      'company': 'ExampleCorp',
      'location': 'Pune',
      'need': 'answer',
      'reason': 'Not sent: 2 answers missing.',
      'not_sent': true,
      'missing': [
        'Do you hold any other offers?',
        'Do any relatives work here?',
      ],
      'questions': <Object>[],
      'apply_url': _page,
    });
    expect(find.text('Not sent: 2 answers missing.'), findsOneWidget);
    expect(
      find.textContaining('Do you hold any other offers?'),
      findsOneWidget,
    );
    expect(find.textContaining('Do any relatives work here?'), findsOneWidget);
    expect(find.textContaining('No question could be read'), findsNothing);
    expect(find.textContaining('no confirmation'), findsNothing);
  });
}
