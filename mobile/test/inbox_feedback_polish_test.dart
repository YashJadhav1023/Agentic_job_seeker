import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/recruiter_inbox_screen.dart';
import 'package:agentic_job_seeker/ui/screens/whatsapp_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testApp, testClient;

/// Dismiss is in the menu of the row; it still asks before it does anything.
Future<void> _openDismiss(WidgetTester tester) async {
  await tester.tap(find.byTooltip('More for this message'));
  await tester.pumpAndSettle();
  await tester.tap(find.text('Dismiss'));
}

void main() {
  group('whatsappGatewayMessage', () {
    test('activation problems get the license copy', () {
      for (final err in [
        'Gateway not activated',
        'HTTP 503',
        'License missing',
      ]) {
        final msg = whatsappGatewayMessage(err);
        expect(msg, contains("isn't activated yet"));
        expect(msg, isNot(contains('Evolution Go')));
      }
    });

    test('other errors get the generic copy', () {
      final msg = whatsappGatewayMessage('connection reset');
      expect(msg, contains('temporarily unavailable'));
      expect(msg, isNot(contains('Evolution Go')));
    });
  });

  group('jobUsefulReason', () {
    test('skips an internal token in either field', () {
      expect(
        jobUsefulReason({'reason': 'failed', 'detail': 'Form timed out'}),
        'Form timed out',
      );
      expect(
        jobUsefulReason({'reason': 'Login expired', 'detail': 'error'}),
        'Login expired',
      );
      expect(jobUsefulReason({'reason': 'failed', 'detail': 'error'}), '');
    });

    test('detailFirst controls precedence when both are useful', () {
      const job = {'reason': 'Login expired', 'detail': 'Form timed out'};
      expect(jobUsefulReason(job, detailFirst: true), 'Form timed out');
      expect(jobUsefulReason(job, detailFirst: false), 'Login expired');
      expect(jobUsefulReason(job), 'Login expired');
    });

    test(
      'detailFirst skips a generic reason and keeps the specific detail',
      () {
        const job = {'reason': 'failed', 'detail': 'Form timed out'};
        expect(jobUsefulReason(job, detailFirst: true), 'Form timed out');
        expect(jobUsefulReason(job, detailFirst: false), 'Form timed out');
      },
    );
  });

  group('jobNeedMessage', () {
    test('falls back to detail when reason is a token', () {
      final msg = jobNeedMessage({
        'need': 'error',
        'reason': 'failed',
        'detail': 'Form timed out',
      });
      expect(msg, contains('Why: Form timed out'));
    });

    test('shows generic text when both fields are tokens', () {
      final msg = jobNeedMessage({
        'need': 'error',
        'state': 'failed',
        'reason': 'failed',
        'detail': 'error',
      });
      expect(msg, isNot(contains('Why: failed')));
      expect(msg, isNot(contains('Why: error')));
      expect(msg, contains('did not finish'));
    });

    test('prefers a real reason over detail', () {
      final msg = jobNeedMessage({
        'need': 'error',
        'reason': 'Login expired',
        'detail': 'Form timed out',
      });
      expect(msg, contains('Why: Login expired'));
      expect(msg, isNot(contains('Form timed out')));
    });
  });

  group('canDismissReply', () {
    test('open replies can be dismissed', () {
      expect(canDismissReply({'status': 'pending_review'}), isTrue);
      expect(
        canDismissReply({
          'status': 'pending_review',
          'classification': 'interview',
        }),
        isTrue,
      );
    });

    test('sent, sending, uncertain and ignored replies cannot', () {
      for (final status in ['sent', 'sending', 'send_uncertain', 'ignored']) {
        expect(canDismissReply({'status': status}), isFalse, reason: status);
      }
      expect(
        canDismissReply({
          'status': 'pending_review',
          'classification': 'ignored',
        }),
        isFalse,
      );
    });
  });

  group('RecruiterInboxScreen', () {
    final replies = [
      {'id': 7, 'subject': 'Open reply', 'status': 'pending_review'},
      {'id': 8, 'subject': 'Sent reply', 'status': 'sent'},
      {
        'id': 9,
        'subject': 'Ignored reply',
        'status': 'pending_review',
        'classification': 'ignored',
      },
    ];

    Future<List<String>> pump(
      WidgetTester tester, {
      http.Response Function()? onIgnore,
    }) async {
      final calls = <String>[];
      final client = testClient(
        handler: (request) async {
          calls.add('${request.method} ${request.url.path}');
          if (request.url.path == '/api/v1/emails/replies') {
            return http.Response(jsonEncode({'replies': replies}), 200);
          }
          if (request.url.path == '/api/v1/email_replies/7/ignore') {
            return (onIgnore ??
                () => http.Response(jsonEncode({'ok': true}), 200))();
          }
          return http.Response('{}', 404);
        },
      );
      await tester.pumpWidget(
        testApp(const RecruiterInboxScreen(), client: client),
      );
      await tester.pumpAndSettle();
      return calls;
    }

    testWidgets('shows Dismiss only for open replies', (tester) async {
      await pump(tester);
      expect(find.text('Open reply'), findsOneWidget);
      expect(find.byTooltip('More for this message'), findsOneWidget);
    });

    testWidgets('confirm posts the ignore and refreshes the list', (
      tester,
    ) async {
      final calls = await pump(tester);
      int listCalls() =>
          calls.where((c) => c == 'GET /api/v1/emails/replies').length;
      final before = listCalls();

      await _openDismiss(tester);
      await tester.pumpAndSettle();
      await tester.tap(
        find.descendant(
          of: find.byType(AlertDialog),
          matching: find.text('Dismiss'),
        ),
      );
      await tester.pumpAndSettle();

      expect(calls, contains('POST /api/v1/email_replies/7/ignore'));
      expect(listCalls(), greaterThan(before));
      expect(find.text('Message dismissed. Nothing was sent.'), findsOneWidget);
    });

    testWidgets('cancel sends nothing', (tester) async {
      final calls = await pump(tester);
      await _openDismiss(tester);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Keep'));
      await tester.pumpAndSettle();

      expect(calls.where((c) => c.startsWith('POST')), isEmpty);
      expect(find.byType(AlertDialog), findsNothing);
    });

    testWidgets('a 409 conflict is shown, not swallowed', (tester) async {
      await pump(
        tester,
        onIgnore: () => http.Response(
          jsonEncode({'detail': 'Reply was already sent'}),
          409,
        ),
      );
      await _openDismiss(tester);
      await tester.pumpAndSettle();
      await tester.tap(
        find.descendant(
          of: find.byType(AlertDialog),
          matching: find.text('Dismiss'),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.textContaining('Reply was already sent'), findsOneWidget);
      expect(find.text('Message dismissed. Nothing was sent.'), findsNothing);
    });
  });
}
