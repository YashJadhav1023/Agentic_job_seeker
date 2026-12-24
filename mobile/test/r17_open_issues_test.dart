import 'package:agentic_job_seeker/ui/widgets/common.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('questionLabel', () {
    test('a checkbox option shows its group prompt first', () {
      expect(
        questionLabel({
          'question': r'$36,000 to $45,000 per year',
          'context': 'Which salary range are you comfortable with?*',
        }),
        r'Which salary range are you comfortable with?*: $36,000 to $45,000 per year',
      );
    });

    test('a plain question is unchanged, with or without a context field', () {
      expect(questionLabel({'question': 'Notice period?'}), 'Notice period?');
      expect(
        questionLabel({'question': 'Notice period?', 'context': ''}),
        'Notice period?',
      );
      expect(
        questionLabel({'question': ' Notice period? ', 'context': '  '}),
        'Notice period?',
      );
    });
  });

  group('readableReason', () {
    test('bare status words are not reasons', () {
      for (final w in ['sent', 'Sent', ' queued ', 'ok', 'error', 'failed']) {
        expect(readableReason(w), '', reason: w);
      }
    });

    test('real sentences are kept', () {
      const text = 'The form got stuck on a step.';
      expect(readableReason(text), text);
      expect(readableReason('  $text  '), text);
    });
  });

  group('jobNeedMessage', () {
    test('"Why: sent" is never shown; a plain fallback is used', () {
      final message = jobNeedMessage({
        'application_state': 'needs_review',
        'reason': 'sent',
        'title': 'DevOps Engineer',
      });
      expect(message, isNot(contains('Why: sent')));
      expect(message, contains('Why: the last attempt did not finish'));
    });

    test('a real reason is still shown', () {
      final message = jobNeedMessage({
        'application_state': 'failed',
        'reason': 'Naukri refused to show this posting. Nothing was sent.',
      });
      expect(
        message,
        contains('Why: Naukri refused to show this posting. Nothing was sent.'),
      );
    });

    test('a question with context reads as a question', () {
      final message = jobNeedMessage({
        'need': 'answer',
        'questions': [
          {'id': 1, 'question': 'Debian', 'context': 'Which Linux distros have you used?'},
        ],
      });
      expect(message, contains('Which Linux distros have you used?: Debian'));
    });
  });
}
