import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../models/application_launch.dart';
import '../../state/providers.dart';
import '../theme.dart';
import 'application_outcome_review.dart';
import 'common.dart';
import 'lucide_icon.dart';
import 'match_ring.dart';
import 'nextrole.dart';
import 'resume_match_panel.dart';
import 'review_widgets.dart';

String jobText(Map<String, dynamic> job, String key, [String fallback = '']) {
  final value = job[key]?.toString().trim() ?? '';
  return value.isEmpty ? fallback : value;
}

/// One-line JD experience summary from the backend (empty when JD states no years).
String jobExperienceLine(Map<String, dynamic> job) {
  final exp = job['experience'];
  // "you have 6" stays together: a number alone on a line says nothing.
  if (exp is Map) {
    return '${exp['text'] ?? ''}'.trim().replaceAllMapped(
      RegExp(r'you have \d+'),
      (m) => m[0]!.replaceAll(' ', '\u00a0'),
    );
  }
  return '';
}

/// "Strong match", "Possible match" or "Low match": the server's band, else the
/// score.
String jobFitLabel(Map<String, dynamic> job) {
  final score = job['score'] is num ? (job['score'] as num).round() : 0;
  final band =
      '${job['fit_band'] ?? (score >= 70
              ? 'strong'
              : score >= 50
              ? 'maybe'
              : 'low')}';
  return switch (band) {
    'strong' => 'Strong match',
    'maybe' => 'Possible match',
    _ => 'Low match',
  };
}

int? jobId(Map<String, dynamic> job) =>
    int.tryParse('${job['id'] ?? job['job_id'] ?? ''}');

/// The other listing of the same vacancy that already has an application, if any.
Map<String, dynamic>? otherListing(Map<String, dynamic> job) {
  final other = job['duplicate_of'];
  return other is Map && other['job_id'] is num
      ? other.cast<String, dynamic>()
      : null;
}

/// Only hand off the original Naukri listing, with clear evidence that
/// nothing was sent. Older servers keep pre-submit refusals in Failed.
String? naukriPhoneUrl(Map<String, dynamic> job) {
  if (jobText(job, 'platform', jobText(job, 'application_method')) !=
          'naukri' ||
      jobText(job, 'active_run_id').isNotEmpty ||
      !const {'needs_review', 'retryable', 'failed'}.contains(jobState(job))) {
    return null;
  }
  final outcome = job['application_outcome'];
  final need = jobText(job, 'need');
  if (outcome is Map &&
      (outcome['submission_attempted'] == true ||
          outcome['submission_confirmed'] == true)) {
    return null;
  }
  if (need != 'company_site') {
    if (need.isNotEmpty ||
        outcome is! Map ||
        outcome['submission_attempted'] != false ||
        !const {
          'access_denied',
          'navigation_stalled',
          'apply_yourself',
        }.contains(outcome['reason_code'])) {
      return null;
    }
  }
  final uri = Uri.tryParse(jobText(job, 'url'));
  if (uri == null ||
      uri.scheme != 'https' ||
      uri.userInfo.isNotEmpty ||
      uri.port != 443 ||
      !const {'naukri.com', 'www.naukri.com'}.contains(uri.host) ||
      !RegExp(r'^/job-listings-[\w.-]+-\d+/?$').hasMatch(uri.path)) {
    return null;
  }
  final original = Uri.https(uri.host, uri.path).toString();
  final supplied = jobText(job, 'handoff_url');
  if (supplied.isNotEmpty && supplied != original) return null;
  if (need == 'company_site' &&
      supplied.isEmpty &&
      jobText(job, 'apply_url').isNotEmpty &&
      jobText(job, 'apply_url') != original) {
    return null;
  }
  return original;
}

/// Only hand off canonical Indeed `/viewjob?jk=<id>` listings when nothing was sent.
String? indeedPhoneUrl(Map<String, dynamic> job) {
  if (jobText(job, 'platform', jobText(job, 'application_method')) !=
          'indeed' ||
      jobText(job, 'active_run_id').isNotEmpty ||
      !const {'needs_review', 'retryable', 'failed'}.contains(jobState(job))) {
    return null;
  }
  final outcome = job['application_outcome'];
  final need = jobText(job, 'need');
  if (outcome is Map &&
      (outcome['submission_attempted'] == true ||
          outcome['submission_confirmed'] == true)) {
    return null;
  }
  if (need != 'company_site') {
    if (need.isNotEmpty ||
        outcome is! Map ||
        outcome['submission_attempted'] != false ||
        !const {
          'access_denied',
          'navigation_stalled',
          'apply_yourself',
        }.contains(outcome['reason_code'])) {
      return null;
    }
  }
  final raw = jobText(job, 'url');
  final uri = Uri.tryParse(raw);
  if (uri == null ||
      uri.scheme != 'https' ||
      raw.contains(r'\') ||
      RegExp(r'^https://[^/?#]*@', caseSensitive: false).hasMatch(raw) ||
      uri.userInfo.isNotEmpty ||
      uri.port != 443 ||
      !RegExp(r'^(?:indeed\.com|(?:www|[a-z]{2})\.indeed\.com)$')
          .hasMatch(uri.host) ||
      uri.path.replaceFirst(RegExp(r'/+$'), '') != '/viewjob') {
    return null;
  }
  final fieldCount = uri.queryParametersAll.values.fold<int>(
    0,
    (s, v) => s + v.length,
  );
  if (fieldCount > 40) return null;
  final jks = uri.queryParametersAll['jk'] ?? const [];
  if (jks.length != 1 ||
      !RegExp(r'^[A-Za-z0-9_-]{8,64}$').hasMatch(jks.single)) {
    return null;
  }
  final original = Uri.https(uri.host, '/viewjob', {
    'jk': jks.single,
  }).toString();
  final supplied = jobText(job, 'handoff_url');
  if (supplied.isNotEmpty && supplied != original) return null;
  if (need == 'company_site' && supplied != original) return null;
  return original;
}

String? phoneHandoffUrl(Map<String, dynamic> job) =>
    naukriPhoneUrl(job) ?? indeedPhoneUrl(job);

String phoneHandoffPlatform(Map<String, dynamic> job) {
  if (naukriPhoneUrl(job) != null) return 'Naukri';
  if (indeedPhoneUrl(job) != null) return 'Indeed';
  return '';
}

String jobState(Map<String, dynamic> job) {
  final status = jobText(job, 'status');
  final state = jobText(job, 'application_state');
  if (status == 'applied') return status;
  if (status == 'skip' && (state.isEmpty || state == 'cancelled')) {
    return status;
  }
  if (const {'already_applied', 'reviewed_not_submitted'}.contains(state)) {
    return state;
  }
  if (const {'form_unconfirmed', 'form_submitted'}.contains(status)) {
    return status;
  }
  if (state.isNotEmpty) return state;
  if (status.isNotEmpty) return status;
  final need = jobText(job, 'need');
  if (need.isNotEmpty) {
    return switch (need) {
      'answer' => 'requires_input',
      'check_sent' => 'form_unconfirmed',
      'sign_in' => 'login_required',
      'error' => 'failed',
      _ => 'needs_review',
    };
  }
  return 'new';
}

/// B46: the backend's one state, label and next action for this application (Jobs, Review and Runs).
Map<String, dynamic>? jobDisplay(Map<String, dynamic> job) {
  final d = job['display'];
  return d is Map ? d.cast<String, dynamic>() : null;
}

/// Single source of truth for the state shown across Jobs, Review, Runs and job boxes.
/// Never reports `requires_input` ("Needs your answers") when there is no editable question.
String effectiveJobState(Map<String, dynamic> job) {
  final raw = '${jobDisplay(job)?['state'] ?? jobState(job)}';
  if ((raw == 'requires_input' || jobText(job, 'need') == 'answer') &&
      editableQuestions(job).isEmpty) {
    return 'company_site';
  }
  return raw;
}

/// The words every screen shows for one application.
String applicationLabel(Map<String, dynamic> item) {
  final effective = effectiveJobState(item);
  final d = jobDisplay(item);
  final raw = '${d?['state'] ?? jobState(item)}';
  if (effective != raw) return statusLabel(effective);
  final label = '${d?['label'] ?? ''}';
  return label.isNotEmpty ? label : statusLabel(effective);
}

/// B46: the latest attempt in plain words (no raw "status: no_form" lines).
List<String> latestAttemptLines(Map<String, dynamic> job) {
  final outcome = job['application_outcome'];
  if (outcome is! Map) return const [];
  String text(String key) => '${outcome[key] ?? ''}'.trim();
  final why = readableReason(
    text('reason').isNotEmpty ? text('reason') : text('message'),
  );
  return [
    'Result: ${applicationLabel(job)}',
    if (why.isNotEmpty) 'Why: $why',
    if (text('evidence').isNotEmpty) 'Confirmation: ${text('evidence')}',
  ];
}

typedef JobAction = ({String label, String action, String url});

/// The one main button for a job card or a run item.
JobAction jobPrimaryAction(Map<String, dynamic> job) {
  final d = jobDisplay(job);
  final shown = '${d?['url'] ?? ''}';
  final url = shown.isNotEmpty
      ? shown
      : jobText(job, 'apply_url', jobText(job, 'url'));
  const none = '';
  final displayAction = '${d?['action'] ?? ''}';
  if (displayAction.isNotEmpty) {
    return switch (displayAction) {
      'open_site' => (
        label: 'Open company site',
        action: 'open_site',
        url: url,
      ),
      // Nothing to edit in the app (an unreadable or site-only field): finish on the company site.
      'answer' =>
        editableQuestions(job).isEmpty
            ? (label: 'Open company site', action: 'open_site', url: url)
            : (label: 'Answer', action: 'answer', url: none),
      'solve_on_site' => (
        label: 'Solve human check',
        action: 'details',
        url: none,
      ),
      'sign_in' => (label: 'Sign in', action: 'details', url: none),
      'confirm_sent' => (label: 'Check if sent', action: 'details', url: none),
      'retry' => (label: 'Retry', action: 'details', url: none),
      'view_progress' => (
        label: 'View progress',
        action: 'progress',
        url: none,
      ),
      'apply' => (label: 'Review application', action: 'review', url: none),
      _ => (label: 'View details', action: 'details', url: none),
    };
  }
  final need = jobText(job, 'need');
  final state = jobState(job);
  if (need == 'answer' || state == 'requires_input') {
    return editableQuestions(job).isEmpty
        ? (label: 'Open company site', action: 'open_site', url: url)
        : (label: 'Answer', action: 'answer', url: none);
  }
  return (label: 'View details', action: 'details', url: none);
}

bool jobNeedsReview(Map<String, dynamic> job) => const {
  'form_unconfirmed',
  'form_submitted',
  'requires_input',
  'human_check',
  'login_required',
  'needs_review',
  'blocked',
  'error',
  'failed',
}.contains(jobState(job));

bool jobHasUncertainOutcome(Map<String, dynamic> job) {
  final outcome = job['application_outcome'];
  final state = jobState(job);
  return state == 'form_unconfirmed' ||
      state == 'form_submitted' ||
      (state == 'needs_review' &&
          (outcome is! Map || outcome['submission_attempted'] != false));
}

bool canApplyToJob(Map<String, dynamic> job) =>
    jobId(job) != null &&
    // B46: the owner finishes these on the site; applying again repeats the same stop.
    !const {
      'open_site',
      'solve_on_site',
    }.contains('${jobDisplay(job)?['action'] ?? ''}') &&
    jobPrimaryAction(job).action != 'open_site' &&
    jobText(job, 'active_run_id').isEmpty &&
    naukriPhoneUrl(job) == null &&
    indeedPhoneUrl(job) == null &&
    !jobHasUncertainOutcome(job) &&
    !const {
      'applied',
      'already_applied',
      'closed',
      'form_unconfirmed',
      'form_submitted',
      'queued',
      'running',
    }.contains(jobState(job));

/// The rule the card checkbox uses; Select all on the Jobs screen uses it too.
bool canSelectJob(Map<String, dynamic> job) =>
    canApplyToJob(job) || jobText(job, 'need').isNotEmpty;

const int maxSelectedApplications = 100;

bool exceedsSelectionLimit(BuildContext context, Iterable<int> ids) {
  if (ids.length <= maxSelectedApplications) return false;
  showLaunchError(
    context,
    'Select $maxSelectedApplications or fewer jobs at a time.',
  );
  return true;
}

String jobMethod(Map<String, dynamic> job) =>
    switch (jobText(job, 'application_method')) {
      'linkedin' => 'LinkedIn Easy Apply',
      'naukri' => 'Naukri application',
      'career' => 'Company application form',
      _ => 'Method checked before applying',
    };

/// Compact age label from found_at / posted / updated_at, or '' if unknown.
String jobRelativeDate(Map<String, dynamic> job, {DateTime? now}) {
  DateTime? parsed;
  final hasZoneRx = RegExp(r'(Z|[+-]\d\d:?\d\d)$', caseSensitive: false);
  final hasTimeRx = RegExp(r'[T ]\d\d:\d\d', caseSensitive: false);
  for (final k in const ['found_at', 'posted', 'updated_at']) {
    final raw = '${job[k] ?? ''}'.trim();
    if (raw.isEmpty) continue;
    final candidate = hasTimeRx.hasMatch(raw) && !hasZoneRx.hasMatch(raw)
        ? '${raw}Z'
        : raw;
    parsed = DateTime.tryParse(candidate);
    if (parsed != null) break;
  }
  if (parsed == null) return '';
  final at = parsed.toLocal();
  final ref = (now ?? DateTime.now()).toLocal();
  final diff = ref.difference(at);
  if (diff.isNegative) return 'Today';
  if (diff.inHours < 24) return 'Today';
  final days = DateTime(
    ref.year,
    ref.month,
    ref.day,
  ).difference(DateTime(at.year, at.month, at.day)).inDays;
  if (days <= 1) return '1d ago';
  if (days < 7) return '${days}d ago';
  const months = [
    'Jan',
    'Feb',
    'Mar',
    'Apr',
    'May',
    'Jun',
    'Jul',
    'Aug',
    'Sep',
    'Oct',
    'Nov',
    'Dec',
  ];
  final label = '${months[at.month - 1]} ${at.day}';
  return at.year == ref.year ? label : '$label, ${at.year}';
}

String jobSource(Map<String, dynamic> job) {
  final primary = jobText(job, 'source', jobText(job, 'platform'));
  final method = jobText(job, 'application_method').toLowerCase();
  final source = primary.isNotEmpty
      ? primary
      : (const {
              'linkedin',
              'naukri',
              'indeed',
              'glassdoor',
              'google',
            }.contains(method) ||
            method.startsWith('career'))
      ? method
      : '';
  if (source.isEmpty) return '';
  return switch (source.replaceAll('jobspy-', '').toLowerCase()) {
    'linkedin' => 'LinkedIn',
    'naukri' => 'Naukri',
    'indeed' => 'Indeed',
    'glassdoor' => 'Glassdoor',
    'google' => 'Google Jobs',
    final s when s.startsWith('career') => 'Career',
    'post' => 'Hiring post',
    _ => friendlyPlatformName(source),
  };
}

/// Groups skipped rows by reason: 12 · reason lines, most common first.
List<String> groupedSkipReasons(List<Map<String, dynamic>> skipped) {
  final counts = <String, int>{};
  for (final item in skipped) {
    final reason = '${item['reason'] ?? ''}'.trim();
    final key = reason.isEmpty ? 'Needs you' : reason;
    counts[key] = (counts[key] ?? 0) + 1;
  }
  final entries = counts.entries.toList()
    ..sort((a, b) => b.value.compareTo(a.value));
  return [for (final e in entries) '${e.value} · ${e.key}'];
}

void showApplicationLaunchFeedback(
  BuildContext context,
  ApplicationLaunch launch,
  List<Map<String, dynamic>> jobs, {
  required bool preview,
  String? runId,
}) {
  if (launch.acceptedIds.isEmpty && launch.skipped.isNotEmpty) {
    showDialog<void>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('No applications started'),
        scrollable: true,
        content: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              'No application task started. '
              '${launch.skipped.length} selected job'
              '${launch.skipped.length == 1 ? '' : 's'} could not be started:',
            ),
            const SizedBox(height: s8),
            for (final line in groupedSkipReasons(launch.skipped))
              Padding(
                padding: const EdgeInsets.only(bottom: s8),
                child: Text(line),
              ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(),
            child: const Text('OK'),
          ),
        ],
      ),
    );
    return;
  }
  final messenger = ScaffoldMessenger.of(context);
  messenger.clearSnackBars();
  messenger.showSnackBar(
    SnackBar(
      persist: false,
      duration: const Duration(seconds: 4),
      content: Text(
        launch.message(preview: preview),
        maxLines: 5,
        overflow: TextOverflow.ellipsis,
      ),
      action: launch.skipped.isNotEmpty
          ? SnackBarAction(
              label: 'Review skipped',
              onPressed: () {
                messenger.hideCurrentSnackBar();
                if (!context.mounted) return;
                showDialog<void>(
                  context: context,
                  builder: (dialogContext) => AlertDialog(
                    title: Text(
                      '${launch.skipped.length} skipped application(s)',
                    ),
                    scrollable: true,
                    content: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        for (final skipped in launch.skipped) ...[
                          Text(
                            jobs
                                    .where(
                                      (job) =>
                                          jobId(job)?.toString() ==
                                          skipped['job_id']?.toString(),
                                    )
                                    .map(
                                      (job) =>
                                          jobText(job, 'title', 'Application'),
                                    )
                                    .firstOrNull ??
                                'Application',
                            style: nrType(context, NrType.text, strong: true),
                          ),
                          const SizedBox(height: s8),
                          Text(
                            '${skipped['reason'] ?? 'Needs you before it can continue.'}',
                          ),
                          const SizedBox(height: s16),
                        ],
                        const Text(
                          'Skipped jobs remain available to review. Opening this summary does not retry them.',
                        ),
                      ],
                    ),
                    actions: [
                      TextButton(
                        onPressed: () => Navigator.pop(dialogContext),
                        child: const Text('Back to applications'),
                      ),
                    ],
                  ),
                );
              },
            )
          : launch.runIds.length > 1
          ? SnackBarAction(
              label: 'View progress',
              onPressed: () {
                messenger.hideCurrentSnackBar();
                if (context.mounted) {
                  context.go('/runs');
                }
              },
            )
          : (launch.runIds.singleOrNull ?? runId) != null
          ? SnackBarAction(
              label: 'View progress',
              onPressed: () {
                messenger.hideCurrentSnackBar();
                if (context.mounted) {
                  final target = launch.runIds.singleOrNull ?? runId!;
                  context.push('/runs/${Uri.encodeComponent(target)}');
                }
              },
            )
          : null,
    ),
  );
}

class ApplicationRunsNotice extends StatelessWidget {
  const ApplicationRunsNotice({
    super.key,
    required this.runIds,
    required this.singleMessage,
    required this.singleActionLabel,
  });

  final List<String> runIds;
  final String singleMessage;
  final String singleActionLabel;

  @override
  Widget build(BuildContext context) {
    final multi = runIds.length > 1;
    void open(String id) => context.push('/runs/${Uri.encodeComponent(id)}');
    return NrCard(
      padding: const EdgeInsets.fromLTRB(s16, s16, s16, s8),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            multi
                ? '${runIds.length} application tasks started. Follow each lane or open any job card.'
                : singleMessage,
            style: nrType(context, NrType.small),
          ),
          Wrap(
            spacing: s16,
            children: multi
                ? [
                    for (var i = 0; i < runIds.length; i++)
                      NrLink(
                        'View task ${i + 1}',
                        onPressed: () => open(runIds[i]),
                      ),
                  ]
                : [
                    NrLink(
                      singleActionLabel,
                      onPressed: () => open(runIds.single),
                    ),
                  ],
          ),
        ],
      ),
    );
  }
}

/// What a review item needs from the owner and why, for the card message
/// (`/api/v1/review` `need`, `questions` and `reason` / `detail`).
bool _isFormOnlyContactReason(Map<String, dynamic> job, String reason) {
  final lower = reason.toLowerCase();
  if (!lower.contains('no verified contact yet') &&
      !lower.contains('mailbox could not be verified')) {
    return false;
  }
  final status = jobText(job, 'status').toLowerCase();
  if (status == 'no_contact' || status == 'emailed') return false;
  final method = jobText(job, 'application_method').toLowerCase();
  final source = jobText(job, 'source').toLowerCase();
  return method == 'career' || source.startsWith('career');
}

/// First readable text across `reason` and `detail`. A bare token such as
/// 'failed' in one field must not hide a useful message in the other.
/// Set [detailFirst] to preserve detail-first precedence (e.g. retry sheets).
String jobUsefulReason(Map<String, dynamic> job, {bool detailFirst = false}) {
  final first = readableReason(jobText(job, detailFirst ? 'detail' : 'reason'));
  if (first.isNotEmpty && !_isFormOnlyContactReason(job, first)) return first;
  final second = readableReason(
    jobText(job, detailFirst ? 'reason' : 'detail'),
  );
  if (second.isNotEmpty && !_isFormOnlyContactReason(job, second)) {
    return second;
  }
  return '';
}

List<Map<String, dynamic>> editableQuestions(Map<String, dynamic> job) =>
    (job['questions'] as List? ?? const [])
        .whereType<Map>()
        .where(
          (q) =>
              (int.tryParse('${q['id']}') ?? 0) > 0 &&
              '${q['question'] ?? ''}'.trim().isNotEmpty,
        )
        .map((q) => q.cast<String, dynamic>())
        .toList();

String jobNeedMessage(Map<String, dynamic> job) {
  final elsewhere = jobText(otherListing(job) ?? const {}, 'message');
  if (elsewhere.isNotEmpty) return elsewhere;
  final phonePlatform = phoneHandoffPlatform(job);
  if (phonePlatform.isNotEmpty) {
    return 'Finish on $phonePlatform from your phone. Nothing was sent. Return here to record the result.';
  }
  final state = jobState(job);
  final need = jobText(job, 'need');
  final questions = editableQuestions(job)
      .map((q) => questionLabel(q))
      .where((q) => q.isNotEmpty)
      .toList();
  final noEditableQuestions =
      (need == 'answer' || state == 'requires_input') && questions.isEmpty;
  final rawWhy = jobUsefulReason(job);
  final why =
      noEditableQuestions &&
          rawWhy.toLowerCase() ==
              'the bot needs your answers to finish this form.'
      ? ''
      : rawWhy;
  final needed = switch (need) {
    'answer' =>
      questions.isEmpty
          ? 'Needed: apply on the company site.'
          : 'Needed: answer ${questions.length == 1 ? '"${questions.first}"' : '${questions.length} questions, starting with "${questions.first}"'} once.',
    'check_sent' => 'Needed: check on the employer site whether it was sent.',
    'company_site' => 'Needed: apply on the company site.',
    'human_check' => 'Needed: complete a human check on the site.',
    'sign_in' => 'Needed: sign in to the job site again.',
    'error' => 'Needed: review the error, then retry or skip.',
    _ when state == 'requires_input' && questions.isEmpty =>
      'Needed: apply on the company site.',
    _ when state == 'requires_input' =>
      'Needed: answer the open screening questions once.',
    _ when state == 'login_required' =>
      'Needed: sign in to the job site again.',
    _ when state == 'form_unconfirmed' || state == 'form_submitted' =>
      'Needed: check the original posting before trying again.',
    _ => 'Needed: open the details to resolve the next step.',
  };
  final status = jobText(job, 'status').toLowerCase();
  final hideSentWhy = status == 'emailed' && why.toLowerCase() == 'sent';
  final reason = why.isNotEmpty && !hideSentWhy
      ? 'Why: $why'
      : state == 'form_unconfirmed' || state == 'form_submitted'
      ? 'Why: the site did not confirm submission.'
      : state == 'needs_review' || state == 'failed' || state == 'error'
      ? 'Why: the last attempt did not finish. Open the details to see what happened.'
      : '';
  final memory =
      questions.isNotEmpty && (need == 'answer' || state == 'requires_input')
      ? ' Saved answers fill matching questions in future applications.'
      : '';
  return [needed, if (reason.isNotEmpty) reason].join(' ') + memory;
}

/// The server stores bare status words ("sent", "queued"...) in a job's reason
/// when nothing more specific was recorded. Those are not reasons; show none
/// instead of "Why: sent".
const _declinedConsentTag = '(saved answer declined this required consent)';
final _salaryRangeRx = RegExp(
  r'(?:[$€£₹]\s*\d|\b\d[\d,]*\s*(?:k|lpa|lakhs?)?\s*(?:to|-|–|or more|and above)\b|\bper\s+(?:year|month|annum|hour)\b|\bsalary\b|\bcompensation\b|\bctc\b)',
  caseSensitive: false,
);

String _plainDeclinedSalaryReason(String reason) {
  final colon = reason.indexOf(':');
  if (!reason.contains(_declinedConsentTag) || colon < 0) return reason;
  var rest = reason.substring(colon + 1);
  var suffix = '';
  const tailMarker = ' (answer in the app under form_questions';
  final tailIdx = rest.indexOf(tailMarker);
  if (tailIdx >= 0) {
    suffix = rest.substring(tailIdx);
    rest = rest.substring(0, tailIdx);
  }
  final parts = rest
      .split(';')
      .map((p) => p.trim())
      .where((p) => p.isNotEmpty)
      .toList();
  final kept = <String>[];
  var salaryDeclined = 0;
  for (final part in parts) {
    if (part.contains(_declinedConsentTag) && _salaryRangeRx.hasMatch(part)) {
      salaryDeclined++;
    } else {
      kept.add(part);
    }
  }
  if (salaryDeclined == 0) return reason;
  const plain = 'You answered No to every salary range this form offers';
  if (kept.isNotEmpty) {
    return '$plain. Also needed: ${kept.join('; ')}$suffix';
  }
  return '$plain.$suffix';
}

String readableReason(String reason) {
  final r = reason.trim();
  const internal = {
    'sent',
    'queued',
    'ok',
    'done',
    'applied',
    'emailed',
    'replied',
    'new',
    'scored',
    'skip',
    'error',
    'failed',
    'running',
    'none',
    'null',
  };
  if (internal.contains(r.toLowerCase())) return '';
  return _plainDeclinedSalaryReason(r);
}

/// Pipeline stage of a job card: badge text and colours.
(String, Color, Color) jobStageBadge(
  BuildContext context,
  Map<String, dynamic> job,
) {
  final state = jobState(job);
  final need = jobText(job, 'need');
  final c = NrColors.of(context);
  final warn = (c.needsYouText, c.needsYouSoft);
  // Practice never looks like a result.
  final practice = ('Practice, not sent', c.text2, c.soft);
  if (phoneHandoffUrl(job) != null) {
    return ('Apply on phone', warn.$1, warn.$2);
  }
  final hasDisplay = jobDisplay(job) != null;
  final effective = effectiveJobState(job);
  final shown = hasDisplay
      ? effective
      : (effective == 'company_site' &&
            (need == 'answer' || state == 'requires_input'))
      ? 'company_site'
      : '';
  if (shown == 'skipped') {
    return (applicationLabel(job), c.text2, c.soft);
  }
  if (const {
    'requires_input',
    'human_check',
    'sign_in',
    'company_site',
    'check_sent',
    'retryable',
  }.contains(shown)) {
    // B46: the backend's label, the same words Runs and Review use.
    return (applicationLabel(job), warn.$1, warn.$2);
  }
  if (shown == 'previewed') {
    return practice;
  }
  if (shown == 'failed') {
    return (applicationLabel(job), c.failed, c.failedSoft);
  }
  if (need == 'answer' || state == 'requires_input') {
    return (
      editableQuestions(job).isEmpty ? 'Form needs you' : 'Needs your answer',
      warn.$1,
      warn.$2,
    );
  }
  if (const {'failed', 'error'}.contains(state) || need == 'error') {
    return ('Failed', c.failed, c.failedSoft);
  }
  if (need.isNotEmpty || jobNeedsReview(job)) {
    return (
      switch (need) {
        'check_sent' => 'Unconfirmed submission',
        'company_site' => 'Company site needed',
        'human_check' => 'Needs a human check',
        'sign_in' => 'Needs sign-in',
        '' => statusLabel(state),
        _ => 'Needs you',
      },
      warn.$1,
      warn.$2,
    );
  }
  final applyType = jobText(job, 'apply_type').toLowerCase();
  final applyUrl = jobText(job, 'apply_url');
  final host = Uri.tryParse(jobText(job, 'url'))?.host.toLowerCase() ?? '';
  if (state == 'scored' &&
      applyUrl.isEmpty &&
      applyType != 'easy' &&
      (host == 'indeed.com' || host.endsWith('.indeed.com'))) {
    return ('Needs employer link', warn.$1, warn.$2);
  }
  return switch (state) {
    'previewed' => practice,
    'running' || 'in_progress' => ('Applying now', c.link, c.selected),
    'emailed' => ('Emailed', c.link, c.selected),
    'applied' || 'already_applied' => ('Applied', c.confirmed, c.confirmedSoft),
    _ => (statusLabel(state), c.text2, c.soft),
  };
}

/// Where this job stands, in one or two plain sentences, for the detail sheet.
String jobStandingMessage(Map<String, dynamic> job) {
  final state = jobState(job);
  final elsewhere = jobText(otherListing(job) ?? const {}, 'message');
  if (elsewhere.isNotEmpty) return elsewhere;
  if (jobText(job, 'need').isNotEmpty ||
      jobNeedsReview(job) ||
      phoneHandoffUrl(job) != null) {
    return jobNeedMessage(job);
  }
  final reason = jobUsefulReason(job);
  return switch (state) {
    'previewed' => 'Practice: filled in with your saved answers. Nothing was sent. Apply to send it for real.',
    'emailed' =>
      'NextRole emailed this application to a recruiter${jobText(job, 'contact').isEmpty ? '' : ' (${jobText(job, 'contact')})'}.',
    'applied' || 'already_applied' =>
      reason.isNotEmpty ? reason : 'The site confirmed this application.',
    'queued' || 'running' => 'An application task is working on this job.',
    // 'failed' and 'error' are handled above via jobNeedMessage().
    'retryable' =>
      readableReason(jobText(job, 'detail', reason)).isNotEmpty
          ? readableReason(jobText(job, 'detail', reason))
          : 'The last attempt failed. Retry, or apply on the site yourself.',
    _ => reason,
  };
}

/// The coloured words on a job row, or null when the stage says nothing that
/// the list itself does not already say (a fresh job waiting under To apply).
(String, Color, String?)? _rowStatus(
  BuildContext context,
  Map<String, dynamic> job,
) {
  final (label, ink, _) = jobStageBadge(context, job);
  final c = NrColors.of(context);
  final state = jobState(job);
  final quiet = ink == c.text2;
  if (quiet && const {'new', 'scored', 'ready'}.contains(state)) return null;
  final icon = switch (state) {
    'applied' || 'already_applied' when ink == c.confirmed => 'circle-check',
    'emailed' => 'mail',
    'running' || 'queued' => 'loader',
    'previewed' => 'shield-check',
    _ => null,
  };
  return (label, ink, icon);
}

/// What the owner has to do or to know on a waiting row: the question, or what
/// went wrong. Empty when there is nothing to say beyond the status.
String _rowReason(Map<String, dynamic> job) {
  if (jobText(job, 'need').isNotEmpty || jobNeedsReview(job)) {
    final questions = editableQuestions(job)
        .map(questionLabel)
        .where((q) => q.isNotEmpty)
        .toList();
    if (questions.isNotEmpty) {
      return questions.length == 1
          ? questions.first
          : '${questions.first} +${questions.length - 1} more';
    }
    if (phoneHandoffUrl(job) == null) return jobUsefulReason(job);
  }
  return jobState(job) == 'retryable'
      ? readableReason(jobText(job, 'detail', jobUsefulReason(job)))
      : '';
}

/// [jobRelativeDate] as part of a line: "today", "2 days ago", "Dec 21".
String _foundDay(Map<String, dynamic> job) {
  final day = jobRelativeDate(job);
  if (day == 'Today') return 'today';
  final days = RegExp(r'^(\d+)d ago$').firstMatch(day)?.group(1);
  if (days == null) return day;
  return days == '1' ? 'yesterday' : '$days days ago';
}

/// Where the job was found, in the words of a row. A job of a career page is
/// one on the company's own site.
String _rowSource(Map<String, dynamic> job) => siteWord(jobSource(job));

/// The word for a job site in a list: a career page is the company's own site.
String siteWord(String name) => name == 'Career' ? 'Company site' : name;

/// "LinkedIn, today, 4 to 8 years".
///
/// The found date is left out beside a status, where "Applied, 2d ago" would
/// read as the day it was applied. The details still give it.
String _rowFacts(Map<String, dynamic> job, {required bool hasStatus}) => [
  _rowSource(job),
  if (!hasStatus) _foundDay(job),
  jobExperienceLine(job),
].where((s) => s.isNotEmpty).join(', ');

/// One job in a list, for an [NrGroup]: match at the left, then title, company
/// and place, then its facts or what it waits for. A tap opens the details, or
/// ticks the job while [selecting]; a long press starts selecting.
class JobCard extends StatelessWidget {
  const JobCard({
    super.key,
    required this.job,
    this.selecting = false,
    this.selected = false,
    this.inReviewGroup = false,
    this.onSelect,
    this.onReview,
    this.busy = false,
  });
  final Map<String, dynamic> job;

  /// A tick box stands in the place of the word "match". No row changes its
  /// height for it.
  final bool selecting;
  final bool selected;

  /// The heading of the group already says what kind of help it needs.
  final bool inReviewGroup;
  final ValueChanged<bool>? onSelect;
  final VoidCallback? onReview;
  final bool busy;

  /// Start of the words, for the hairline between two jobs.
  static double indentOf(BuildContext context) => nrVeryLargeText(context)
      ? s16
      : nrLargeText(context)
      ? s16 + s64 + s16
      : s16 + s48 + s16;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final large = nrLargeText(context);
    final veryLarge = nrVeryLargeText(context);
    final title = jobText(job, 'title', 'Untitled role');
    final company = jobText(job, 'company', 'Company not provided');
    final score = job['score'] as num?;
    final canSelect = onSelect != null && canSelectJob(job);
    final box = selecting && canSelect;
    final reason = _rowReason(job);
    final full = _rowStatus(context, job);
    final status = inReviewGroup && reason.isNotEmpty ? null : full;
    // In a group of waiting jobs the reason is what counts.
    final facts = inReviewGroup && reason.isNotEmpty
        ? ''
        : _rowFacts(job, hasStatus: full != null);
    final small = nrType(context, NrType.small);
    void details() => showJobDetails(
      context,
      job,
      onReview: canApplyToJob(job) && !busy ? onReview : null,
    );
    void toggle() {
      if (!busy) onSelect!(!selected);
    }

    final words = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          title,
          maxLines: large ? null : 2,
          overflow: large ? null : TextOverflow.ellipsis,
          style: nrType(context, NrType.text, strong: true),
        ),
        Text(
          [
            company,
            jobText(job, 'location'),
          ].where((s) => s.isNotEmpty).join(', '),
          maxLines: large ? null : 1,
          overflow: large ? null : TextOverflow.ellipsis,
          style: small,
        ),
        if (status != null || facts.isNotEmpty)
          Wrap(
            spacing: s8,
            children: [
              if (status != null)
                Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    if (status.$3 != null) ...[
                      LucideIcon(status.$3!, size: s16, color: status.$2),
                      const SizedBox(width: s4),
                    ],
                    Flexible(
                      child: Text(
                        status.$1,
                        style: nrType(
                          context,
                          NrType.small,
                          strong: true,
                          color: status.$2,
                        ),
                      ),
                    ),
                  ],
                ),
              if (facts.isNotEmpty)
                Text(facts, style: small.copyWith(color: c.text2)),
            ],
          ),
        if (reason.isNotEmpty)
          Text(
            reason,
            style: small.copyWith(
              color: full != null && full.$2 == c.failed
                  ? c.failed
                  : c.needsYouText,
            ),
          ),
      ],
    );
    final percent = score?.clamp(0, 100).round();
    final Widget row;
    if (veryLarge) {
      // The box takes the place of the word "match", so nothing moves.
      final match = nrType(context, NrType.title);
      row = Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (percent != null || onSelect != null)
            ConstrainedBox(
              constraints: const BoxConstraints(minHeight: s24),
              child: Wrap(
                spacing: s8,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  if (percent != null)
                    Text(
                      '$percent%',
                      style: match.copyWith(
                        color: MatchPercent.colorFor(context, percent),
                      ),
                    ),
                  if (box)
                    NrCheck(value: selected)
                  else if (percent != null)
                    Text('match', style: match.copyWith(color: c.text2)),
                ],
              ),
            ),
          words,
        ],
      );
    } else {
      row = Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: large ? s64 : s48,
            child: Column(
              children: [
                if (percent != null)
                  Semantics(
                    label: '$percent% match',
                    excludeSemantics: true,
                    child: MatchPercent(score: percent),
                  ),
                if (box)
                  Padding(
                    padding: EdgeInsets.only(top: percent == null ? 0 : s8),
                    child: NrCheck(value: selected),
                  )
                else if (percent != null)
                  ExcludeSemantics(
                    child: Text(
                      'match',
                      textAlign: TextAlign.center,
                      style: small.copyWith(color: c.text2),
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(width: s16),
          Expanded(child: words),
        ],
      );
    }
    return MergeSemantics(
      child: Semantics(
        button: true,
        checked: box ? selected : null,
        hint: box ? 'Select $title at $company' : null,
        child: Material(
          type: MaterialType.transparency,
          child: InkWell(
            onTap: box ? toggle : details,
            onLongPress: canSelect && !busy && !selecting ? toggle : null,
            child: ConstrainedBox(
              constraints: const BoxConstraints(minHeight: 88),
              child: Padding(padding: const EdgeInsets.all(s16), child: row),
            ),
          ),
        ),
      ),
    );
  }
}

/// Grey bars in the shape of [JobCard], so that the list does not jump when
/// the jobs arrive.
class JobListSkeleton extends StatelessWidget {
  const JobListSkeleton({super.key, this.rows = 6});
  final int rows;

  @override
  Widget build(BuildContext context) {
    final stacked = nrVeryLargeText(context);
    final scale = MediaQuery.textScalerOf(context).scale(1);
    Widget bar(double line, double factor, {double height = 12}) => SizedBox(
      height: line * scale,
      child: Align(
        alignment: AlignmentDirectional.centerStart,
        child: FractionallySizedBox(
          widthFactor: factor,
          child: NrSkeleton(height: height),
        ),
      ),
    );
    return Semantics(
      container: true,
      label: 'Loading',
      child: NrGroup(
        dividerIndent: JobCard.indentOf(context),
        children: [
          for (var i = 0; i < rows; i++)
            Padding(
              padding: const EdgeInsets.all(s16),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (!stacked) ...[
                    SizedBox(
                      width: nrLargeText(context) ? s64 : s48,
                      child: Column(
                        children: [
                          bar(24, 1, height: s16),
                          bar(16, .75),
                        ],
                      ),
                    ),
                    const SizedBox(width: s16),
                  ],
                  Expanded(
                    child: Column(
                      children: [
                        if (stacked) bar(24, .4, height: s16),
                        bar(24, i.isEven ? .7 : .85, height: s16),
                        bar(16, i.isEven ? .85 : .6),
                        bar(16, i.isEven ? .6 : .7),
                      ],
                    ),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

/// A job that needs the owner but came without what is needed: looks it up in
/// the review list, else says what is known.
class _JobReviewBridge extends ConsumerWidget {
  const _JobReviewBridge({
    required this.job,
    required this.messenger,
    required this.router,
    required this.onActionDone,
    required this.layout,
  });

  final Map<String, dynamic> job;
  final ScaffoldMessengerState? messenger;
  final GoRouter? router;
  final VoidCallback onActionDone;
  final ReviewLayout layout;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final targetId = jobId(job);
    final reviewAsync = ref.watch(reviewProvider);
    // Also the last list after a failed refresh: the owner may be typing.
    final match = (reviewAsync.value?['items'] as List? ?? const [])
        .whereType<Map>()
        .map((item) => item.cast<String, dynamic>())
        .where((item) => jobId(item) == targetId)
        .firstOrNull;
    if (match != null) {
      return ReviewWhatsNeededSection(
        job: match,
        messenger: messenger,
        router: router,
        onActionDone: onActionDone,
        layout: layout,
      );
    }
    final primary = jobPrimaryAction(job);
    final url = primary.url.isNotEmpty
        ? primary.url
        : jobText(job, 'apply_url', jobText(job, 'url'));
    final hasUrl =
        Uri.tryParse(url)?.hasScheme == true &&
        const {'http', 'https'}.contains(Uri.tryParse(url)?.scheme) &&
        (Uri.tryParse(url)?.host ?? '').isNotEmpty;
    final reason = jobText(job, 'reason');
    final asksResult = hasUrl && primary.action == 'open_site';
    return layout(context, (
      body: [
        SheetBand(
          title: applicationLabel(job),
          text: reason.isNotEmpty
              ? reason
              : reviewAsync.isLoading || reviewAsync.hasError
              ? ''
              : 'Nothing is waiting for you on this job.',
          tone: reason.isEmpty ? NrTone.neutral : NrTone.needsYou,
        ),
        if (reviewAsync.isLoading)
          const Padding(
            padding: EdgeInsets.all(s16),
            child: LinearProgressIndicator(),
          ),
        if (reviewAsync.hasError)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: s16, vertical: s8),
            child: NrPartError(
              'What this job needs could not be loaded.',
              onRetry: () => ref.invalidate(reviewProvider),
            ),
          ),
        if (hasUrl && !asksResult)
          NrListRow(
            icon: 'external-link',
            title: 'Open company site',
            onTap: () => openJobPosting(context, url),
          ),
      ],
      note: null,
      main: hasUrl && jobId(job) != null
          ? NrButton(
              label: 'Open and autofill',
              onPressed: () => context.push(
                '/copilot',
                extra: {
                  'job_id': jobId(job),
                  'task_id': (job['task_id'] as num?)?.toInt(),
                  'url': url,
                  'title': jobText(job, 'title'),
                  'company': jobText(job, 'company'),
                },
              ),
            )
          : null,
      // The owner finishes this one on the site, so ask for the result.
      second: asksResult
          ? _CompanySiteActions(
              job: job,
              url: url,
              messenger: messenger,
              onRecorded: onActionDone,
              kind: NrButtonKind.tonal,
            )
          : null,
    ));
  }
}

Future<bool> openJobPosting(BuildContext context, String url) async {
  final uri = Uri.tryParse(url);
  if (uri == null ||
      !const {'http', 'https'}.contains(uri.scheme) ||
      uri.host.isEmpty) {
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(
        content: Text('This job does not have a valid posting link.'),
      ),
    );
    return false;
  }
  try {
    if (await launchUrl(uri, mode: LaunchMode.externalApplication)) return true;
    if (context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('The posting could not be opened.')),
      );
    }
  } catch (_) {
    if (context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('The posting could not be opened.')),
      );
    }
  }
  return false;
}

/// Opens the company site, then asks for the result. Only the owner's own
/// answer records the job as applied.
class _CompanySiteActions extends ConsumerStatefulWidget {
  const _CompanySiteActions({
    required this.job,
    required this.url,
    required this.messenger,
    required this.onRecorded,
    this.kind = NrButtonKind.primary,
  });
  final Map<String, dynamic> job;
  final String url;
  final ScaffoldMessengerState? messenger;
  final VoidCallback onRecorded;

  /// Look of the button that opens the site.
  final NrButtonKind kind;

  @override
  ConsumerState<_CompanySiteActions> createState() =>
      _CompanySiteActionsState();
}

class _CompanySiteActionsState extends ConsumerState<_CompanySiteActions> {
  bool _opened = false;
  bool _saving = false;

  Future<void> _open() async {
    final opened = await openJobPosting(context, widget.url);
    if (mounted && opened) setState(() => _opened = true);
  }

  Future<void> _markApplied() async {
    final id = jobId(widget.job);
    final client = ref.read(clientProvider);
    if (_saving || id == null || client == null) return;
    setState(() => _saving = true);
    final messenger = widget.messenger ?? ScaffoldMessenger.of(context);
    try {
      final res = await client.reviewAction('mark_applied', [id]);
      if (!mounted) return;
      ref.invalidate(reviewProvider);
      ref.invalidate(jobsProvider);
      ref.invalidate(attentionProvider);
      ref.invalidate(runsProvider);
      ref.invalidate(queueProvider);
      showReviewActionFeedback(
        context,
        res,
        messenger: messenger.mounted ? messenger : null,
      );
      widget.onRecorded();
    } catch (error) {
      if (mounted) {
        showLaunchError(
          context,
          error,
          messenger: messenger.mounted ? messenger : null,
        );
      }
    } finally {
      if (mounted) {
        setState(() {
          _saving = false;
          _opened = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    if (!_opened || jobId(widget.job) == null) {
      return NrButton(
        label: 'Open company site',
        icon: 'external-link',
        kind: widget.kind,
        onPressed: _open,
      );
    }
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          'Did you send this application?',
          textAlign: TextAlign.center,
          style: nrType(context, NrType.text, strong: true),
        ),
        const SizedBox(height: s16),
        NrPair(
          NrButton(
            label: 'I applied',
            height: s48,
            busy: _saving,
            onPressed: _markApplied,
          ),
          NrButton(
            label: 'Not yet',
            kind: NrButtonKind.outlined,
            onPressed: _saving ? null : () => setState(() => _opened = false),
          ),
        ),
      ],
    );
  }
}

Future<void> showJobDetails(
  BuildContext context,
  Map<String, dynamic> job, {
  VoidCallback? onReview,
}) {
  FocusManager.instance.primaryFocus?.unfocus();
  final messenger = ScaffoldMessenger.maybeOf(context);
  final router = GoRouter.maybeOf(context);
  return showNrSheet<void>(
    context,
    builder: (_) => _JobSheet(
      job: job,
      messenger: messenger,
      router: router,
      onReview: onReview,
    ),
  );
}

/// What the owner can do about one job, then why it was found.
class _JobSheet extends StatelessWidget {
  const _JobSheet({
    required this.job,
    required this.messenger,
    required this.router,
    required this.onReview,
  });
  final Map<String, dynamic> job;
  final ScaffoldMessengerState? messenger;
  final GoRouter? router;
  final VoidCallback? onReview;

  @override
  Widget build(BuildContext context) {
    void close() => Navigator.pop(context);
    final isReviewJob =
        jobText(job, 'need').isNotEmpty || phoneHandoffUrl(job) != null;
    final needsReview = jobNeedsReview(job);
    final settled = !isReviewJob && !needsReview;
    final uncertain = const {
      'form_unconfirmed',
      'form_submitted',
    }.contains(jobState(job));
    final extra = <Widget>[
      if (!isReviewJob && jobState(job) == 'retryable')
        const SheetBand(
          title: 'Not sent yet',
          text: 'Something went wrong before the application was sent, so nothing was confirmed. Wait for the site\'s pause to end, then retry.',
          tone: NrTone.needsYou,
        ),
      if (!isReviewJob && uncertain)
        const SheetBand(
          title: 'Check if sent',
          text: 'The site did not confirm this application. Check the employer site before applying again.',
          tone: NrTone.needsYou,
        ),
      if (!isReviewJob &&
          jobId(job) != null &&
          int.tryParse(jobText(job, 'application_task_id')) != null &&
          jobText(job, 'active_run_id').isEmpty &&
          jobHasUncertainOutcome(job))
        Padding(
          padding: const EdgeInsets.all(s16),
          child: ApplicationOutcomeReview(
            jobId: jobId(job)!,
            taskId: int.parse(jobText(job, 'application_task_id')),
            messenger: messenger,
            onRecorded: close,
          ),
        ),
    ];
    // Its own answers come first. Without a question the reasons are open.
    final asks =
        otherListing(job) == null &&
        jobText(job, 'need') == 'answer' &&
        editableQuestions(job).isNotEmpty;
    Widget sheet(BuildContext context, ReviewParts parts) {
      final veryLarge = nrVeryLargeText(context);
      final second = parts.second;
      final run = jobText(job, 'active_run_id');
      // A waiting job that is being worked on right now.
      final running =
          !settled &&
          run.isNotEmpty &&
          jobPrimaryAction(job).action == 'progress';
      void openRun() {
        close();
        router?.push('/runs/${Uri.encodeComponent(run)}');
      }

      final main = running && parts.main == null
          ? NrButton(label: 'View progress', onPressed: openRun)
          : parts.main;
      // Only the main button stays with very large text.
      final below = second != null && veryLarge && main != null;
      final place = [
        jobText(job, 'company'),
        jobText(job, 'location'),
      ].where((s) => s.isNotEmpty).join(', ');
      return NrSheet(
        title: jobText(job, 'title', 'Untitled role'),
        subtitle: place.isEmpty ? null : place,
        bodyPadding: EdgeInsets.zero,
        footerNote: parts.note == null || !veryLarge
            ? parts.note
            : Padding(
                padding: const EdgeInsets.fromLTRB(s16, 0, s16, s16),
                child: parts.note,
              ),
        footer: main == null && second == null
            ? null
            : Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: s8,
                children: [?main, if (!below) ?second],
              ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            ...parts.body,
            if (running && parts.main != null)
              NrListRow(icon: 'loader', title: 'View progress', onTap: openRun),
            ...extra,
            if (parts.body.isNotEmpty || extra.isNotEmpty)
              const Divider(indent: s16, endIndent: s16),
            _WhyRow(
              job: job,
              open: !asks,
              settled: settled,
              isReviewJob: isReviewJob,
              onLeave: close,
            ),
            if (below)
              Padding(
                padding: const EdgeInsets.fromLTRB(s16, s8, s16, s8),
                child: second,
              ),
          ],
        ),
      );
    }

    if (isReviewJob) {
      return ReviewWhatsNeededSection(
        job: job,
        messenger: messenger,
        router: router,
        onActionDone: close,
        layout: sheet,
      );
    }
    if (needsReview && jobId(job) != null) {
      return _JobReviewBridge(
        job: job,
        messenger: messenger,
        router: router,
        onActionDone: close,
        layout: sheet,
      );
    }
    return sheet(context, _settledParts(context, settled, close));
  }

  ReviewParts _settledParts(
    BuildContext context,
    bool settled,
    VoidCallback close,
  ) {
    final activeRun = jobText(job, 'active_run_id');
    final primary = jobPrimaryAction(job);
    final opensSite = primary.action == 'open_site' && primary.url.isNotEmpty;
    final posting = jobText(job, 'url');
    final standing = settled ? jobStandingMessage(job) : '';
    final state = effectiveJobState(job);
    final outcome = job['application_outcome'];
    // Only a result the site confirmed is green.
    final confirmed = const {'applied', 'already_applied'}.contains(state);
    final at = outcome is Map && confirmed ? nrWhen(outcome['at']) : '';
    final evidence = outcome is Map && confirmed
        ? '${outcome['evidence'] ?? ''}'.trim()
        : '';
    final site = [
      _rowSource(job),
      if (_foundDay(job) case final found when found.isNotEmpty) 'found $found',
    ].where((s) => s.isNotEmpty).join(', ');
    final plain = const {'new', 'scored', 'ready'}.contains(state);
    final main = activeRun.isNotEmpty
        ? NrButton(
            label: 'View progress',
            onPressed: () {
              close();
              router?.push('/runs/${Uri.encodeComponent(activeRun)}');
            },
          )
        : !settled
        ? null
        : opensSite
        ? _CompanySiteActions(
            job: job,
            url: primary.url,
            messenger: messenger,
            onRecorded: close,
          )
        : onReview != null
        ? NrButton(
            label: 'Apply',
            onPressed: () {
              close();
              onReview!();
            },
          )
        : null;
    final showPosting = settled && !opensSite && posting.isNotEmpty;
    void openPosting() => openJobPosting(context, posting);
    final beside = main != null && showPosting && !nrLargeText(context);
    return (
      body: [
        SheetBand(
          title: jobDisplay(job) == null
              ? statusLabel(state)
              : applicationLabel(job),
          text: [
            if (standing.isNotEmpty) standing,
            if (evidence.isNotEmpty && !standing.contains(evidence)) evidence,
            if (at.isNotEmpty) at,
          ].join('\n'),
          note: site,
          tone: confirmed
              ? NrTone.success
              : const {'failed', 'error'}.contains(state)
              ? NrTone.danger
              : const {'retryable', 'company_site', 'sign_in'}.contains(state)
              ? NrTone.needsYou
              : NrTone.neutral,
          icon: confirmed
              ? 'circle-check'
              : state == 'previewed'
              ? 'shield-check'
              : const {'running', 'queued', 'in_progress'}.contains(state)
              ? 'loader'
              : null,
          quiet: plain,
        ),
      ],
      note: null,
      main: beside
          ? Row(
              spacing: s8,
              children: [
                Expanded(child: main),
                NrIconButton(
                  icon: 'external-link',
                  tooltip: 'Open company site',
                  onPressed: openPosting,
                ),
              ],
            )
          : main,
      second: showPosting && !beside
          ? NrButton(
              label: 'Open company site',
              kind: main == null ? NrButtonKind.tonal : NrButtonKind.plain,
              onPressed: openPosting,
            )
          : null,
    );
  }
}

/// How the job stands, as a band at the top of the sheet's card. Without a
/// colour of its own it is plain text on the card.
class SheetBand extends StatelessWidget {
  const SheetBand({
    super.key,
    required this.title,
    required this.text,
    this.note = '',
    this.tone = NrTone.neutral,
    this.icon,
    this.quiet = false,
    this.children = const [],
  });

  /// More lines that belong to the same message.
  final List<Widget> children;
  final String title;

  /// The words of the site or the server, in full.
  final String text;

  /// Where and when the job was found.
  final String note;
  final NrTone tone;
  final String? icon;

  /// No status worth a heading, such as a job that is only ready.
  final bool quiet;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final (fill, ink) = nrToneColors(context, tone);
    final flat = tone == NrTone.neutral;
    final body = nrType(context, NrType.text);
    return Container(
      color: flat ? null : fill,
      padding: const EdgeInsets.all(s16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: s4,
        children: [
          if (!quiet)
            Row(
              children: [
                if (icon != null) ...[
                  LucideIcon(icon!, size: s24, color: ink),
                  const SizedBox(width: s8),
                ],
                Expanded(
                  child: Text(
                    title,
                    style: nrType(
                      context,
                      NrType.text,
                      strong: true,
                      color: flat ? c.text : ink,
                    ),
                  ),
                ),
              ],
            ),
          if (text.isNotEmpty) Text(text, style: body),
          ...children,
          if (note.isNotEmpty)
            Text(
              note,
              style: nrType(
                context,
                NrType.small,
                color: flat ? c.text2 : c.text,
              ),
            ),
        ],
      ),
    );
  }
}

/// "93%, Strong match": opens to what the score is made of and to more ways to
/// use the job.
class _WhyRow extends StatefulWidget {
  const _WhyRow({
    required this.job,
    required this.open,
    required this.settled,
    required this.isReviewJob,
    required this.onLeave,
  });
  final Map<String, dynamic> job;
  final bool open;
  final bool settled;
  final bool isReviewJob;
  final VoidCallback onLeave;

  @override
  State<_WhyRow> createState() => _WhyRowState();
}

class _WhyRowState extends State<_WhyRow> {
  late bool _open = widget.open;

  @override
  Widget build(BuildContext context) {
    final job = widget.job;
    final c = NrColors.of(context);
    final score = job['score'];
    final percent = score is num ? score.clamp(0, 100).round() : null;
    final motion = nrMotion(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Semantics(
          expanded: _open,
          child: NrListRow(
            leading: percent == null
                ? null
                : ConstrainedBox(
                    constraints: const BoxConstraints(minWidth: 40),
                    child: Text(
                      '$percent%',
                      semanticsLabel: '$percent% match',
                      style: nrType(
                        context,
                        NrType.text,
                        strong: true,
                        color: MatchPercent.colorFor(context, percent),
                      ),
                    ),
                  ),
            title: percent == null ? 'About this job' : jobFitLabel(job),
            subtitle: _open ? null : 'Tap to see why',
            onTap: () => setState(() => _open = !_open),
            trailing: AnimatedRotation(
              turns: _open ? .5 : 0,
              duration: motion,
              child: LucideIcon('chevron-down', size: s16, color: c.text2),
            ),
          ),
        ),
        if (_open) ..._reasons(context, percent != null),
      ],
    );
  }

  List<Widget> _reasons(BuildContext context, bool scored) {
    final job = widget.job;
    final c = NrColors.of(context);
    final matched = job['matched'] as List? ?? const [];
    final experience = jobExperienceLine(job);
    Widget fact(String title, List<String> lines) => Padding(
      padding: const EdgeInsets.fromLTRB(s16, 0, s16, s16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            title,
            style: nrType(context, NrType.small, strong: true, color: c.text2),
          ),
          for (final line in lines)
            Text(line, style: nrType(context, NrType.text)),
        ],
      ),
    );
    return [
      if (experience.isNotEmpty) fact('Experience', [experience]),
      if (matched.isNotEmpty) fact('Matching skills', [matched.join(', ')]),
      if (widget.settled) fact('How it applies', [jobMethod(job)]),
      if (!widget.isReviewJob && job['application_outcome'] is Map)
        fact('Latest attempt', [
          if (job['application_dry_run'] is bool)
            job['application_dry_run'] == true
                ? 'Practice attempt: nothing was sent'
                : 'Real attempt',
          ...latestAttemptLines(job),
        ]),
      if (scored)
        Padding(
          padding: const EdgeInsets.fromLTRB(s16, 0, s16, s16),
          child: Text(
            'The match is a guide to what to read first, not a promise that you qualify.',
            style: nrType(context, NrType.small, color: c.text2),
          ),
        ),
      if (jobId(job) != null) ...[
        const Divider(indent: s16, endIndent: s16),
        ResumeMatchPanel(jobId: jobId(job)!),
      ],
      const Divider(indent: s16, endIndent: s16),
      NrDisclosure(
        title: 'More ways to reach out',
        icon: 'mail-plus',
        children: [
          for (final (tool, label, icon) in const [
            ('compose_email', 'Draft application email', 'mail'),
            ('find_contact', 'Find a contact', 'user-search'),
            (
              'generate_linkedin_pitch',
              'Draft LinkedIn introduction',
              'message-circle',
            ),
          ])
            NrListRow(
              title: label,
              icon: icon,
              onTap: jobId(job) == null
                  ? null
                  : () {
                      widget.onLeave();
                      context.push(
                        '/tools/$tool',
                        extra: {'job_id': jobId(job)},
                      );
                    },
            ),
        ],
      ),
    ];
  }
}

String applicationRouteSummary(List<Map<String, dynamic>> jobs) {
  var phone = 0, missing = 0, routed = 0;
  for (final job in jobs) {
    if (phoneHandoffUrl(job) != null) {
      phone++;
    } else if (jobText(job, 'route_issue').isNotEmpty) {
      missing++;
    } else if (const {
      'career',
      'linkedin',
      'naukri',
    }.contains(job['application_method'])) {
      routed++;
    }
  }
  final unchecked = jobs.length - phone - missing - routed;
  return [
    if (routed > 0) '$routed with an application link',
    if (missing > 0) '$missing blocked',
    if (phone > 0) '$phone to finish on phone',
    if (unchecked > 0) '$unchecked awaiting a link check',
  ].join(' · ');
}

/// Returns `false` for "Apply now", `true` for "Practice first (sends
/// nothing)", or `null` when dismissed.
Future<bool?> reviewApplications(
  BuildContext context,
  List<Map<String, dynamic>> jobs, {
  bool preview = true,
}) => showNrSheet<bool>(
  context,
  builder: (sheetContext) {
    final others = [
      NrButton(
        key: const ValueKey('test-first-button'),
        onPressed: () => Navigator.pop(sheetContext, true),
        kind: NrButtonKind.tonal,
        label: 'Practice first (sends nothing)',
      ),
      NrButton(
        onPressed: () => Navigator.pop(sheetContext),
        kind: NrButtonKind.plain,
        label: 'Cancel',
      ),
    ];
    final veryLarge = nrVeryLargeText(sheetContext);
    return NrSheet(
      title:
          'Apply to ${jobs.length == 1 ? 'this job' : '${jobs.length} jobs'}',
      subtitle: jobs.length > 1 ? applicationRouteSummary(jobs) : null,
      bodyPadding: EdgeInsets.zero,
      // Stays in view next to the button that really sends.
      footerNote: Padding(
        padding: veryLarge
            ? const EdgeInsets.fromLTRB(s16, 0, s16, s16)
            : EdgeInsets.zero,
        child: Text(
          'Apply now submits using your saved resume and answers. Practice first fills the form without sending anything.',
          textAlign: veryLarge ? null : TextAlign.center,
          style: nrType(sheetContext, NrType.small),
        ),
      ),
      footer: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: s8,
        children: [
          NrButton(
            key: const ValueKey('apply-now-button'),
            onPressed: () => Navigator.pop(sheetContext, false),
            label: 'Apply now',
          ),
          // Only the button that sends stays with very large text; practice
          // is the first thing to see above it.
          if (!veryLarge) ...others,
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final (i, job) in jobs.indexed) ...[
            if (i > 0)
              Divider(
                indent: nrVeryLargeText(sheetContext) ? s16 : 72,
                endIndent: s16,
              ),
            NrListRow(
              leading: NrMonogram(jobText(job, 'company')),
              title: jobText(job, 'title', 'Untitled role'),
              subtitle: [
                [
                  jobText(job, 'company', 'Company not provided'),
                  if (jobText(job, 'location').isNotEmpty)
                    jobText(job, 'location'),
                ].join(', '),
                if (phoneHandoffUrl(job) != null)
                  'Finish on your phone'
                else if (jobText(job, 'route_issue').isNotEmpty)
                  jobText(job, 'route_issue')
                else
                  jobMethod(job),
                if (const {
                      'failed',
                      'error',
                      'retryable',
                    }.contains(jobState(job)) &&
                    jobUsefulReason(job, detailFirst: true).isNotEmpty)
                  'Last failure: ${jobUsefulReason(job, detailFirst: true)}',
              ].join('\n'),
            ),
          ],
          if (veryLarge)
            Padding(
              padding: const EdgeInsets.all(s16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: s8,
                children: others,
              ),
            ),
        ],
      ),
    );
  },
);
