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
  if (exp is Map) return '${exp['text'] ?? ''}'.trim();
  return '';
}

/// "Strong fit", "Maybe" or "Low fit": the server's band, else the score.
String jobFitLabel(Map<String, dynamic> job) {
  final score = job['score'] is num ? (job['score'] as num).round() : 0;
  final band =
      '${job['fit_band'] ?? (score >= 70
              ? 'strong'
              : score >= 50
              ? 'maybe'
              : 'low')}';
  return switch (band) {
    'strong' => 'Strong fit',
    'maybe' => 'Maybe a fit',
    _ => 'Low fit',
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
    _ => source.replaceAll('_', ' '),
  };
}

/// Groups skipped rows by reason: 12 · reason lines, most common first.
List<String> groupedSkipReasons(List<Map<String, dynamic>> skipped) {
  final counts = <String, int>{};
  for (final item in skipped) {
    final reason = '${item['reason'] ?? ''}'.trim();
    final key = reason.isEmpty ? 'Needs review' : reason;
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
            const SizedBox(height: 8),
            for (final line in groupedSkipReasons(launch.skipped))
              Padding(
                padding: const EdgeInsets.only(bottom: 6),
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
                            style: Theme.of(context).textTheme.titleMedium,
                          ),
                          const SizedBox(height: 6),
                          Text(
                            '${skipped['reason'] ?? 'Needs review before continuing.'}',
                          ),
                          const SizedBox(height: 18),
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
    this.icon = Icons.info_outline_rounded,
  });

  final List<String> runIds;
  final String singleMessage;
  final String singleActionLabel;
  final IconData icon;

  @override
  Widget build(BuildContext context) {
    final multi = runIds.length > 1;
    return InfoNotice(
      icon: icon,
      message: multi
          ? '${runIds.length} application tasks started. Follow each lane or open any job card.'
          : singleMessage,
      action: multi
          ? Wrap(
              spacing: 8,
              runSpacing: 4,
              children: [
                for (var i = 0; i < runIds.length; i++)
                  TextButton(
                    onPressed: () =>
                        context.push('/runs/${Uri.encodeComponent(runIds[i])}'),
                    child: Text('View task ${i + 1}'),
                  ),
              ],
            )
          : TextButton(
              onPressed: () =>
                  context.push('/runs/${Uri.encodeComponent(runIds.single)}'),
              child: Text(singleActionLabel),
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
  final warn = (AppTheme.warnAccentOf(context), AppTheme.warnSoftOf(context));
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
    return (
      applicationLabel(job),
      AppTheme.textSecondaryOf(context),
      AppTheme.softOf(context),
    );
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
    return (
      'Tested, not sent',
      AppTheme.lavenderOf(context),
      AppTheme.lavenderSoftOf(context),
    );
  }
  if (shown == 'failed') {
    return (
      applicationLabel(job),
      AppTheme.errorOf(context),
      AppTheme.errorSoftOf(context),
    );
  }
  if (need == 'answer' || state == 'requires_input') {
    return (
      editableQuestions(job).isEmpty
          ? 'Form needs review'
          : 'Needs your answer',
      warn.$1,
      warn.$2,
    );
  }
  if (const {'failed', 'error'}.contains(state) || need == 'error') {
    return ('Failed', AppTheme.errorOf(context), AppTheme.errorSoftOf(context));
  }
  if (need.isNotEmpty || jobNeedsReview(job)) {
    return (
      switch (need) {
        'check_sent' => 'Unconfirmed submission',
        'company_site' => 'Company site needed',
        'human_check' => 'Needs a human check',
        'sign_in' => 'Needs sign-in',
        '' => statusLabel(state),
        _ => 'Needs review',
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
    'previewed' => (
      'Tested, not sent',
      AppTheme.lavenderOf(context),
      AppTheme.lavenderSoftOf(context),
    ),
    'emailed' => (
      'Emailed',
      AppTheme.primaryTextOf(context),
      AppTheme.primarySoftOf(context),
    ),
    'applied' || 'already_applied' => (
      'Applied',
      AppTheme.successOf(context),
      AppTheme.successSoftOf(context),
    ),
    _ => (
      statusLabel(state),
      AppTheme.textSecondaryOf(context),
      AppTheme.softOf(context),
    ),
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
    'previewed' => 'Filled in as a test with your saved answers. Nothing was sent; apply to send it for real.',
    'emailed' =>
      'Autopilot emailed this application to a recruiter${jobText(job, 'contact').isEmpty ? '' : ' (${jobText(job, 'contact')})'}.',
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
  final state = jobState(job);
  final quiet = ink == AppTheme.textSecondaryOf(context);
  if (quiet && const {'new', 'scored', 'ready'}.contains(state)) return null;
  final icon = switch (state) {
    'applied' ||
    'already_applied' when ink == AppTheme.successOf(context) => 'check',
    'emailed' => 'mail',
    'running' || 'queued' => 'loader',
    _ => null,
  };
  return (label, ink, icon);
}

/// The one detail worth scanning for under the company line: the question to
/// answer, what went wrong, or where and when the job was found.
///
/// The found date is left out beside a status, where "Applied · 2d ago" would
/// read as the day it was applied. The details still give it.
String _rowDetail(Map<String, dynamic> job, {required bool hasStatus}) {
  final waiting = jobText(job, 'need').isNotEmpty || jobNeedsReview(job);
  if (waiting) {
    final questions = editableQuestions(job)
        .map(questionLabel)
        .where((q) => q.isNotEmpty)
        .toList();
    if (questions.isNotEmpty) {
      return questions.length == 1
          ? questions.first
          : '${questions.first} +${questions.length - 1} more';
    }
    if (phoneHandoffUrl(job) == null) {
      final why = jobUsefulReason(job);
      if (why.isNotEmpty) return why;
    }
  }
  if (jobState(job) == 'retryable') {
    final why = readableReason(jobText(job, 'detail', jobUsefulReason(job)));
    if (why.isNotEmpty) {
      return [jobSource(job), why].where((s) => s.isNotEmpty).join(' · ');
    }
  }
  return [
    jobSource(job),
    if (!hasStatus) jobRelativeDate(job),
  ].where((s) => s.isNotEmpty).join(' · ');
}

/// One job in a list: tap for details and actions, tick or long-press to
/// select. Sits straight on the page; the hairline below it is the separator.
class JobCard extends StatelessWidget {
  const JobCard({
    super.key,
    required this.job,
    this.selected = false,
    this.onSelect,
    this.onReview,
    this.busy = false,
  });
  final Map<String, dynamic> job;
  final bool selected;
  final ValueChanged<bool>? onSelect;
  final VoidCallback? onReview;
  final bool busy;

  @override
  Widget build(BuildContext context) {
    final title = jobText(job, 'title', 'Untitled role');
    final company = jobText(job, 'company', 'Company not provided');
    final score = job['score'] as num?;
    final canSelect = onSelect != null && canSelectJob(job);
    final status = _rowStatus(context, job);
    final detail = [
      _rowDetail(job, hasStatus: status != null),
      jobExperienceLine(job),
    ].where((s) => s.isNotEmpty).join(' · ');
    final muted = AppTheme.textMutedOf(context);
    final place = [
      company,
      jobText(job, 'location'),
    ].where((s) => s.isNotEmpty).join(' · ');
    void details() => showJobDetails(
      context,
      job,
      onReview: canApplyToJob(job) && !busy ? onReview : null,
    );
    Text line(
      String text, {
      Color? color,
      FontWeight? weight,
      int maxLines = 1,
    }) => Text(
      text,
      maxLines: maxLines,
      overflow: TextOverflow.ellipsis,
      style: nrText(
        context,
        size: 13,
        weight: weight ?? FontWeight.w400,
        color: color ?? muted,
      ),
    );
    final wrap = nrLargeText(context) ? 2 : 1;
    final motion = nrMotion(context, 160);
    return Stack(
      clipBehavior: Clip.none,
      children: [
        // Runs a little into the page margin so the text keeps its line.
        Positioned(
          left: -10,
          right: -10,
          top: 0,
          bottom: 1,
          child: AnimatedContainer(
            duration: motion,
            decoration: BoxDecoration(
              color: selected
                  ? AppTheme.primarySoftOf(context)
                  : AppTheme.primarySoftOf(context).withValues(alpha: 0),
              borderRadius: BorderRadius.circular(AppTheme.radiusObject),
            ),
          ),
        ),
        Material(
          type: MaterialType.transparency,
          child: InkWell(
            borderRadius: BorderRadius.circular(AppTheme.radiusObject),
            onTap: details,
            onLongPress: canSelect && !busy ? () => onSelect!(!selected) : null,
            child: DecoratedBox(
              decoration: BoxDecoration(
                border: Border(
                  bottom: BorderSide(color: AppTheme.borderOf(context)),
                ),
              ),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 11),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Padding(
                      padding: const EdgeInsets.only(top: 2),
                      child: NrMonogram(company),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            title,
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                            style: nrText(
                              context,
                              size: 15,
                              weight: FontWeight.w700,
                              height: 1.3,
                            ),
                          ),
                          const SizedBox(height: 2),
                          line(
                            place,
                            color: AppTheme.textSecondaryOf(context),
                            maxLines: wrap,
                          ),
                          if (status != null || detail.isNotEmpty) ...[
                            const SizedBox(height: 2),
                            Wrap(
                              spacing: 7,
                              crossAxisAlignment: WrapCrossAlignment.center,
                              children: [
                                if (status != null)
                                  Row(
                                    mainAxisSize: MainAxisSize.min,
                                    children: [
                                      if (status.$3 != null) ...[
                                        LucideIcon(
                                          status.$3!,
                                          size: 14,
                                          color: status.$2,
                                        ),
                                        const SizedBox(width: 4),
                                      ],
                                      Flexible(
                                        child: line(
                                          status.$1,
                                          maxLines: 2,
                                          color: status.$2,
                                          weight: FontWeight.w700,
                                        ),
                                      ),
                                    ],
                                  ),
                                if (detail.isNotEmpty)
                                  line(detail, maxLines: wrap),
                              ],
                            ),
                          ],
                        ],
                      ),
                    ),
                    const SizedBox(width: 4),
                    Column(
                      children: [
                        if (score != null) MatchPercent(score: score),
                        if (canSelect)
                          Checkbox(
                            semanticLabel: 'Select $title at $company',
                            value: selected,
                            onChanged: busy
                                ? null
                                : (value) => onSelect!(value ?? false),
                          ),
                      ],
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ],
    );
  }
}

class _JobReviewBridge extends ConsumerWidget {
  const _JobReviewBridge({
    required this.job,
    required this.messenger,
    required this.router,
    required this.onActionDone,
    required this.onOpenReview,
  });

  final Map<String, dynamic> job;
  final ScaffoldMessengerState? messenger;
  final GoRouter? router;
  final VoidCallback onActionDone;
  final VoidCallback? onOpenReview;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final targetId = jobId(job);
    final reviewAsync = ref.watch(reviewProvider);
    final match = reviewAsync.whenOrNull<Map<String, dynamic>?>(
      data: (data) => (data['items'] as List? ?? const [])
          .whereType<Map>()
          .map((item) => item.cast<String, dynamic>())
          .where((item) => jobId(item) == targetId)
          .firstOrNull,
    );
    if (match != null) {
      return ReviewWhatsNeededSection(
        job: match,
        messenger: messenger,
        router: router,
        onActionDone: onActionDone,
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
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (reviewAsync.isLoading) ...[
          const LinearProgressIndicator(),
          const SizedBox(height: 12),
        ],
        if (jobText(job, 'reason').isNotEmpty) ...[
          InfoNotice(message: jobText(job, 'reason'), attention: true),
          const SizedBox(height: 12),
        ] else if (!reviewAsync.isLoading && !reviewAsync.hasError) ...[
          const InfoNotice(message: 'Nothing is waiting for you on this job.'),
          const SizedBox(height: 12),
        ],
        if (reviewAsync.hasError) ...[
          OutlinedButton.icon(
            onPressed: () => ref.invalidate(reviewProvider),
            icon: const LucideIcon('refresh-cw', size: 18),
            label: const Text('Try loading again'),
          ),
          const SizedBox(height: 10),
        ],
        if (hasUrl) ...[
          if (jobId(job) != null) ...[
            FilledButton.icon(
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
              icon: const LucideIcon('square-pen', size: 18),
              label: const Text('Open and autofill'),
            ),
            const SizedBox(height: 8),
          ],
          // The owner finishes this one on the site, so ask for the result.
          if (primary.action == 'open_site')
            _CompanySiteActions(
              job: job,
              url: url,
              messenger: messenger,
              onRecorded: onActionDone,
              kind: NrButtonKind.tonal,
            )
          else
            OutlinedButton.icon(
              onPressed: () => openJobPosting(context, url),
              icon: const LucideIcon('external-link', size: 18),
              label: const Text('Open company site'),
            ),
        ],
      ],
    );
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

/// Sheet above the whole app, so its pinned buttons never sit under the
/// floating navigation.
Future<T?> _showJobSheet<T>(BuildContext context, WidgetBuilder builder) =>
    showModalBottomSheet<T>(
      context: context,
      useRootNavigator: true,
      isScrollControlled: true,
      showDragHandle: true,
      useSafeArea: true,
      // Always leaves a strip of the list showing, to tap and go back.
      constraints: BoxConstraints(
        maxWidth: 640,
        maxHeight: MediaQuery.sizeOf(context).height * 0.94,
      ),
      sheetAnimationStyle: MediaQuery.disableAnimationsOf(context)
          ? AnimationStyle.noAnimation
          : const AnimationStyle(
              duration: Duration(milliseconds: 240),
              reverseDuration: Duration(milliseconds: 180),
            ),
      builder: builder,
    );

Widget _sheetTitle(BuildContext context, String text) => Padding(
  padding: const EdgeInsets.only(top: 24, bottom: 8),
  child: NrSectionTitle(text, size: 16),
);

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
          style: nrText(context, size: 16, weight: FontWeight.w700),
        ),
        const SizedBox(height: 10),
        Row(
          children: [
            Expanded(
              child: NrButton(
                label: 'I applied',
                busy: _saving,
                onPressed: _markApplied,
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: NrButton(
                label: 'Not yet',
                kind: NrButtonKind.tonal,
                onPressed: _saving
                    ? null
                    : () => setState(() => _opened = false),
              ),
            ),
          ],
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
  return _showJobSheet<void>(context, (sheetContext) {
    void close() => Navigator.pop(sheetContext);
    final isReviewJob =
        jobText(job, 'need').isNotEmpty || phoneHandoffUrl(job) != null;
    final needsReview = jobNeedsReview(job);
    final settled = !isReviewJob && !needsReview;
    final score = job['score'];
    final matched = job['matched'] as List? ?? const [];
    final source = jobSource(job);
    final found = jobRelativeDate(job);
    final experience = jobExperienceLine(job);
    final standing = settled ? jobStandingMessage(job) : '';
    final activeRun = jobText(job, 'active_run_id');
    final primary = jobPrimaryAction(job);
    final opensSite = primary.action == 'open_site' && primary.url.isNotEmpty;
    final posting = jobText(job, 'url');

    // One main button, the next step for this job, pinned under the details.
    final Widget? main =
        activeRun.isNotEmpty && (settled || primary.action == 'progress')
        ? NrButton(
            label: 'View progress',
            icon: 'activity',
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
            icon: 'send',
            onPressed: () {
              close();
              onReview();
            },
          )
        : null;
    final showPosting = settled && !opensSite && posting.isNotEmpty;
    final postingButton = NrButton(
      label: 'Open company site',
      icon: 'external-link',
      kind: NrButtonKind.tonal,
      onPressed: () => openJobPosting(context, posting),
    );
    return NrSheet(
      title: jobText(job, 'title', 'Untitled role'),
      subtitle: [
        jobText(job, 'company'),
        jobText(job, 'location'),
      ].where((s) => s.isNotEmpty).join(' · '),
      footer: main == null && !showPosting
          ? null
          : Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                ?main,
                if (main != null && showPosting) const SizedBox(height: 8),
                if (showPosting) postingButton,
              ],
            ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            spacing: 6,
            runSpacing: 6,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              StatusChip(effectiveJobState(job)),
              if (source.isNotEmpty) NrStatusPill(source),
              if (found.isNotEmpty)
                NrStatusPill('Found ${found.toLowerCase()}'),
            ],
          ),
          if (isReviewJob) ...[
            const SizedBox(height: 20),
            ReviewWhatsNeededSection(
              job: job,
              messenger: messenger,
              router: router,
              onActionDone: close,
            ),
          ] else if (needsReview && jobId(job) != null) ...[
            const SizedBox(height: 20),
            _JobReviewBridge(
              job: job,
              messenger: messenger,
              router: router,
              onActionDone: close,
              onOpenReview: null,
            ),
          ] else if (standing.isNotEmpty) ...[
            const SizedBox(height: 16),
            Text(standing, style: nrText(context, size: 15)),
          ],
          if (score is num || experience.isNotEmpty) ...[
            const SizedBox(height: 24),
            Row(
              children: [
                if (score is num) ...[
                  MatchRing(score: score, size: 60),
                  const SizedBox(width: 14),
                ],
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      if (score is num)
                        Text(
                          jobFitLabel(job),
                          style: nrText(
                            context,
                            size: 16,
                            weight: FontWeight.w700,
                          ),
                        ),
                      if (experience.isNotEmpty)
                        Text(
                          experience,
                          style: nrText(
                            context,
                            size: 14,
                            weight: FontWeight.w600,
                            color: AppTheme.textSecondaryOf(context),
                          ),
                        ),
                      if (score is num)
                        Text(
                          'A guide to what to read first, not a promise that you qualify.',
                          style: nrText(
                            context,
                            size: 13,
                            color: AppTheme.textMutedOf(context),
                          ),
                        ),
                    ],
                  ),
                ),
              ],
            ),
          ],
          if (matched.isNotEmpty) ...[
            _sheetTitle(context, 'Matching skills'),
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: [for (final skill in matched) NrStatusPill('$skill')],
            ),
          ],
          if (settled) ...[
            _sheetTitle(context, 'How it applies'),
            Text(
              jobMethod(job),
              style: nrText(
                context,
                size: 15,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
          ],
          if (!isReviewJob && job['application_outcome'] is Map) ...[
            _sheetTitle(context, 'Latest attempt'),
            if (job['application_dry_run'] is bool)
              Text(
                job['application_dry_run'] == true
                    ? 'Practice attempt: nothing was sent'
                    : 'Real attempt',
              ),
            for (final line in latestAttemptLines(job))
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text(line),
              ),
          ],
          if (!isReviewJob && jobState(job) == 'retryable') ...[
            const SizedBox(height: 16),
            const InfoNotice(
              message: 'Something went wrong before the application was sent, so nothing was confirmed. Wait for the site\'s pause to end, then retry.',
              attention: true,
            ),
          ],
          if (!isReviewJob &&
              (jobState(job) == 'form_unconfirmed' ||
                  jobState(job) == 'form_submitted')) ...[
            const SizedBox(height: 16),
            const InfoNotice(
              attention: true,
              message: 'The site did not confirm this application. Check the employer site before applying again.',
            ),
          ],
          if (!isReviewJob &&
              jobId(job) != null &&
              int.tryParse(jobText(job, 'application_task_id')) != null &&
              activeRun.isEmpty &&
              jobHasUncertainOutcome(job)) ...[
            const SizedBox(height: 24),
            ApplicationOutcomeReview(
              jobId: jobId(job)!,
              taskId: int.parse(jobText(job, 'application_task_id')),
              messenger: messenger,
              onRecorded: close,
            ),
          ],
          if (jobId(job) != null) ResumeMatchPanel(jobId: jobId(job)!),
          const SizedBox(height: 24),
          NrGroup(
            children: [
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
                              close();
                              context.push(
                                '/tools/$tool',
                                extra: {'job_id': jobId(job)},
                              );
                            },
                    ),
                ],
              ),
            ],
          ),
        ],
      ),
    );
  });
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

/// Returns `false` for "Apply now", `true` for "Test first (sends nothing)",
/// or `null` when dismissed.
Future<bool?> reviewApplications(
  BuildContext context,
  List<Map<String, dynamic>> jobs, {
  bool preview = true,
}) => _showJobSheet<bool>(
  context,
  (sheetContext) => NrSheet(
    title: 'Apply to ${jobs.length == 1 ? 'this job' : '${jobs.length} jobs'}',
    subtitle: jobs.length > 1 ? applicationRouteSummary(jobs) : null,
    footer: Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // Stays in view next to the button that really sends.
        Text(
          'Apply now submits using your saved resume and answers. Test first fills the form without sending anything.',
          style: nrText(
            sheetContext,
            size: 13,
            color: AppTheme.textSecondaryOf(sheetContext),
          ),
        ),
        const SizedBox(height: 12),
        NrButton(
          key: const ValueKey('apply-now-button'),
          onPressed: () => Navigator.pop(sheetContext, false),
          icon: 'send',
          label: 'Apply now',
        ),
        const SizedBox(height: 8),
        NrButton(
          key: const ValueKey('test-first-button'),
          onPressed: () => Navigator.pop(sheetContext, true),
          icon: 'eye',
          kind: NrButtonKind.tonal,
          height: 48,
          label: 'Test first (sends nothing)',
        ),
        NrButton(
          onPressed: () => Navigator.pop(sheetContext),
          kind: NrButtonKind.plain,
          height: 48,
          label: 'Cancel',
        ),
      ],
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final (i, job) in jobs.indexed) ...[
          if (i > 0) const Divider(),
          NrListRow(
            padding: const EdgeInsets.symmetric(vertical: 10),
            leading: NrMonogram(jobText(job, 'company')),
            title: jobText(job, 'title', 'Untitled role'),
            subtitleMaxLines: 8,
            subtitle: [
              [
                jobText(job, 'company', 'Company not provided'),
                if (jobText(job, 'location').isNotEmpty)
                  jobText(job, 'location'),
              ].join(' · '),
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
      ],
    ),
  ),
);
