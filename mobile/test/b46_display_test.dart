import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/review_widgets.dart';
import 'package:flutter_test/flutter_test.dart';

const _workday = 'https://rackspace.wd1.myworkdayjobs.com/job/R-1';

Map<String, dynamic> _job(
  Map<String, dynamic> display, {
  String state = 'needs_review',
  List questions = const [],
}) => {
  'id': 950,
  'title': 'GCP Cloud Administrator',
  'company': 'Rackspace Technology',
  'status': 'scored',
  'application_state': state,
  'application_outcome': {'status': 'no_form', 'submission_attempted': false},
  'questions': questions,
  'display': display,
};

void main() {
  test('no Retry for apply-on-company-site or human-check results', () {
    for (final d in [
      {
        'state': 'company_site',
        'label': 'Apply on company site',
        'action': 'open_site',
        'url': _workday,
      },
      {
        'state': 'human_check',
        'label': 'Human check on site',
        'action': 'solve_on_site',
        'url': '',
      },
    ]) {
      final item = {
        ..._job(d),
        'need': d['state'] == 'human_check' ? 'human_check' : 'company_site',
      };
      expect(reviewCanRetry(item), isFalse);
      // Owner explicitly requested bulk Retry on company_site jobs (Build 75), never on human_check.
      expect(canRetryReviewSelection([item]), item['need'] == 'company_site');
    }
    final retry = {
      ..._job({
        'state': 'retryable',
        'label': 'Will retry later',
        'action': 'retry',
        'url': '',
      }),
      'need': 'error',
    };
    expect(reviewCanRetry(retry), isTrue);
  });

  test(
    'company-site job has one action: open the company site, never apply again',
    () {
      final job = _job({
        'state': 'company_site',
        'label': 'Apply on company site',
        'action': 'open_site',
        'url': _workday,
      });
      expect(canApplyToJob(job), isFalse);
      final a = jobPrimaryAction(job);
      expect(a.label, 'Open company site');
      expect(a.action, 'open_site');
      expect(a.url, _workday);
    },
  );

  test('human check is not an answer form', () {
    final job = _job({
      'state': 'human_check',
      'label': 'Human check on site',
      'action': 'solve_on_site',
      'url': '',
    }, state: 'human_check');
    expect(canApplyToJob(job), isFalse);
    expect(jobPrimaryAction(job).label, isNot(contains('Review form')));
    expect(jobNeedsReview(job), isTrue);
  });

  test('answer state shows the answer button only when there are questions to edit', () {
    final none = _job({
      'state': 'requires_input',
      'label': 'Needs your answers',
      'action': 'answer',
      'url': '',
    }, state: 'requires_input');
    expect(jobPrimaryAction(none).label, isNot('Review form'));
    final some = _job(
      {
        'state': 'requires_input',
        'label': 'Needs your answers',
        'action': 'answer',
        'url': '',
      },
      state: 'requires_input',
      questions: [
        {'id': 5, 'question': 'Years with Python?', 'answer': '', 'qkey': 'py'},
      ],
    );
    expect(jobPrimaryAction(some).action, 'answer');
  });

  test('latest attempt shows plain words, never raw status lines', () {
    final job = {
      ..._job({
        'state': 'company_site',
        'label': 'Apply on company site',
        'action': 'open_site',
        'url': _workday,
      }),
      'application_outcome': {
        'status': 'no_form',
        'state': 'needs_review',
        'reason': 'no application form found',
      },
    };
    final lines = latestAttemptLines(job);
    expect(
      lines.any(
        (l) =>
            l.contains('no_form') ||
            l.startsWith('status:') ||
            l.startsWith('state:'),
      ),
      isFalse,
    );
    expect(lines.first, 'Result: Apply on company site');
    expect(lines, contains('Why: no application form found'));
  });

  test('Jobs and Runs use the same words for one task', () {
    final display = {
      'state': 'company_site',
      'label': 'Apply on company site',
      'action': 'open_site',
      'url': _workday,
    };
    final runItem = {
      'job_id': 950,
      'state': 'needs_review',
      'status': 'no_form',
      'display': display,
    };
    expect(applicationLabel(runItem), applicationLabel(_job(display)));
    expect(applicationLabel(runItem), 'Apply on company site');
  });
}
