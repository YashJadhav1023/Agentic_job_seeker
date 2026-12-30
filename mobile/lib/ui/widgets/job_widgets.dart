import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../models/application_launch.dart';
import '../../state/providers.dart';
import '../theme.dart';
import 'application_outcome_review.dart';
import 'common.dart';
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

int? jobId(Map<String, dynamic> job) =>
    int.tryParse('${job['id'] ?? job['job_id'] ?? ''}');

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
            : (label: 'Answer Once & Remember', action: 'answer', url: none),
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
        : (label: 'Answer Once & Remember', action: 'answer', url: none);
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
          : 'Needs 1-Time Answer',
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
        'human_check' => 'Needs a person',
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
      'Applied ✓',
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

String _jobCardMessage(Map<String, dynamic> job) {
  final state = jobState(job);
  if (jobText(job, 'need').isNotEmpty ||
      jobNeedsReview(job) ||
      phoneHandoffUrl(job) != null) {
    return jobNeedMessage(job);
  }
  final reason = jobUsefulReason(job);
  final matches = (job['matched'] as List? ?? const [])
      .map((e) => '$e')
      .take(4)
      .toList();
  return switch (state) {
    'previewed' => 'Filled in preview with your saved answers. Nothing was submitted; approve it to apply for real.',
    'emailed' =>
      'Autopilot emailed this application to a recruiter${jobText(job, 'contact').isEmpty ? '' : ' (${jobText(job, 'contact')})'}.',
    'applied' || 'already_applied' =>
      reason.isNotEmpty ? reason : 'The site confirmed this application.',
    'queued' || 'running' => 'An application task is working on this job.',
    // 'failed' and 'error' are handled above via jobNeedMessage().
    'retryable' =>
      readableReason(jobText(job, 'detail', reason)).isNotEmpty
          ? readableReason(jobText(job, 'detail', reason))
          : 'Last attempt failed. Open details to retry or apply manually.',
    _ when matches.isNotEmpty =>
      'Matching skills: ${matches.join(', ')}. ${jobMethod(job)}.',
    _ => reason.isNotEmpty ? reason : '${jobMethod(job)}.',
  };
}

/// Full-width `.btn-primary` that is still a [FilledButton] (tests and
/// accessibility tooling look for one).
class NrFilledGradientButton extends StatelessWidget {
  const NrFilledGradientButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.soft = false,
  });
  final String label;
  final VoidCallback? onPressed;
  final bool soft;

  @override
  Widget build(BuildContext context) {
    final enabled = onPressed != null;
    final style = FilledButton.styleFrom(
      minimumSize: const Size.fromHeight(42),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      backgroundColor: soft
          ? AppTheme.primarySoftOf(context)
          : Colors.transparent,
      disabledBackgroundColor: soft
          ? AppTheme.primarySoftOf(context)
          : Colors.transparent,
      foregroundColor: soft ? AppTheme.primaryTextOf(context) : Colors.white,
      disabledForegroundColor: soft
          ? AppTheme.primaryTextOf(context).withValues(alpha: 0.6)
          : Colors.white70,
      shadowColor: Colors.transparent,
      elevation: 0,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      textStyle: const TextStyle(
        fontFamily: AppTheme.fontFamily,
        fontSize: 12.5,
        fontWeight: FontWeight.w700,
      ),
    );
    final button = FilledButton(
      style: style,
      onPressed: onPressed,
      child: Text(label, maxLines: 2, textAlign: TextAlign.center),
    );
    if (soft) return SizedBox(width: double.infinity, child: button);
    return Opacity(
      opacity: enabled ? 1 : 0.6,
      child: DecoratedBox(
        decoration: BoxDecoration(
          gradient: AppTheme.buttonGradient,
          borderRadius: BorderRadius.circular(12),
          boxShadow: const [
            BoxShadow(
              color: Color(0x3D2563EB),
              blurRadius: 16,
              offset: Offset(0, 6),
            ),
          ],
        ),
        child: SizedBox(width: double.infinity, child: button),
      ),
    );
  }
}

class JobCard extends StatefulWidget {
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
  State<JobCard> createState() => _JobCardState();
}

class _JobCardState extends State<JobCard> {
  bool _openedCompanySite = false;
  bool _markingApplied = false;

  Future<void> _openSite(String url) async {
    final opened = await openJobPosting(context, url);
    if (mounted && opened) setState(() => _openedCompanySite = true);
  }

  Future<void> _markApplied(Map<String, dynamic> job) async {
    final id = jobId(job);
    if (_markingApplied || id == null) return;
    setState(() => _markingApplied = true);
    try {
      final container = ProviderScope.containerOf(context, listen: false);
      final client = container.read(clientProvider);
      if (client != null) {
        final res = await client.reviewAction('mark_applied', [id]);
        container.invalidate(reviewProvider);
        container.invalidate(jobsProvider);
        container.invalidate(attentionProvider);
        container.invalidate(runsProvider);
        container.invalidate(queueProvider);
        if (mounted) showReviewActionFeedback(context, res);
      }
    } catch (error) {
      if (mounted) showLaunchError(context, error);
    } finally {
      if (mounted) {
        setState(() {
          _markingApplied = false;
          _openedCompanySite = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final job = widget.job;
    final selected = widget.selected;
    final onSelect = widget.onSelect;
    final onReview = widget.onReview;
    final busy = widget.busy || _markingApplied;
    final title = jobText(job, 'title', 'Untitled role');
    final company = jobText(job, 'company', 'Company not provided');
    final score = job['score'] as num?;
    final state = jobState(job);
    final eligible = canApplyToJob(job);
    final canSelect = canSelectJob(job);
    final review = jobNeedsReview(job) || jobText(job, 'need').isNotEmpty;
    final (badge, badgeFg, badgeBg) = jobStageBadge(context, job);
    final activeRun = jobText(job, 'active_run_id');
    void details() => showJobDetails(
      context,
      job,
      onReview: eligible && !busy ? onReview : null,
    );
    final failed = const {'failed', 'error'}.contains(state);
    final done = const {
      'applied',
      'already_applied',
      'emailed',
    }.contains(state);
    final primary = jobDisplay(job) != null ? jobPrimaryAction(job) : null;
    final (
      String ctaLabel,
      VoidCallback? ctaAction,
      bool ctaSoft,
    ) = phoneHandoffUrl(job) != null
        ? ('Continue on phone', busy ? null : details, false)
        : primary != null
        ? (
            // B46: one main button, the backend's next action (same words as Runs and Review).
            primary.label,
            busy
                ? null
                : switch (primary.action) {
                    'open_site' => () => _openSite(primary.url),
                    'progress' when activeRun.isNotEmpty => () => context.push(
                      '/runs/${Uri.encodeComponent(activeRun)}',
                    ),
                    'review' when onReview != null && eligible => onReview,
                    _ => details,
                  },
            failed,
          )
        : review
        ? (
            jobText(job, 'need') == 'answer' || state == 'requires_input'
                ? editableQuestions(job).isEmpty
                      ? 'Open company site'
                      : 'Answer Once & Remember'
                : 'Review application',
            busy ? null : details,
            failed,
          )
        : onReview != null && eligible
        ? (
            // Opens the apply box (Apply now / Test first).
            'Apply',
            busy ? null : onReview,
            failed,
          )
        : activeRun.isNotEmpty
        ? (
            'View progress',
            () => context.push('/runs/${Uri.encodeComponent(activeRun)}'),
            true,
          )
        : ('View details', details, true);
    final meta = [
      company,
      jobText(job, 'location'),
      if (jobSource(job).isNotEmpty) jobSource(job),
      jobRelativeDate(job),
    ].where((s) => s.isNotEmpty).join(' · ');
    return NrCard(
      onTap: details,
      color: selected ? AppTheme.primarySoftOf(context) : null,
      borderColor: selected ? AppTheme.primaryOf(context) : null,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    NrBadge(
                      badge,
                      background: badgeBg,
                      foreground: badgeFg,
                      fontSize: 11,
                      radius: 8,
                    ),
                    const SizedBox(height: 7),
                    Text(
                      title,
                      style: nrText(
                        context,
                        size: 16,
                        weight: FontWeight.w800,
                        height: 1.375,
                      ),
                    ),
                    Text(
                      meta,
                      style: nrText(
                        context,
                        size: 12,
                        color: AppTheme.textSecondaryOf(context),
                      ),
                    ),
                    if (jobExperienceLine(job).isNotEmpty)
                      Text(
                        jobExperienceLine(job),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: nrText(
                          context,
                          size: 11.5,
                          weight: FontWeight.w600,
                          color: AppTheme.textSecondaryOf(context),
                        ),
                      ),
                  ],
                ),
              ),
              if (score != null) ...[
                const SizedBox(width: 12),
                MatchRing(score: score),
              ],
              if (onSelect != null)
                Checkbox(
                  semanticLabel: 'Select $title at $company',
                  value: selected,
                  visualDensity: VisualDensity.compact,
                  onChanged: canSelect && !busy
                      ? (value) => onSelect(value ?? false)
                      : null,
                ),
            ],
          ),
          const SizedBox(height: 12),
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(
              color: AppTheme.softOf(context),
              borderRadius: BorderRadius.circular(12),
            ),
            child: Text(
              _jobCardMessage(job),
              style: nrText(
                context,
                size: 11.5,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
          ),
          const SizedBox(height: 12),
          if (_openedCompanySite && primary?.action == 'open_site')
            Row(
              children: [
                Expanded(
                  child: FilledButton(
                    onPressed: busy ? null : () => _markApplied(job),
                    child: const Text('I applied'),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: OutlinedButton(
                    onPressed: busy
                        ? null
                        : () => setState(() => _openedCompanySite = false),
                    child: const Text('Not yet'),
                  ),
                ),
              ],
            )
          else
            NrFilledGradientButton(
              label: ctaLabel,
              onPressed: ctaAction,
              soft: ctaSoft || done,
            ),
        ],
      ),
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
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (reviewAsync.isLoading) ...[
          const LinearProgressIndicator(),
          const SizedBox(height: 12),
        ],
        if (jobText(job, 'reason').isNotEmpty) ...[
          InfoNotice(message: jobText(job, 'reason'), attention: true),
          const SizedBox(height: 12),
        ] else if (!reviewAsync.isLoading && !reviewAsync.hasError) ...[
          const InfoNotice(message: 'No pending review action right now.'),
          const SizedBox(height: 12),
        ],
        if (reviewAsync.hasError) ...[
          OutlinedButton.icon(
            onPressed: () => ref.invalidate(reviewProvider),
            icon: const Icon(Icons.refresh_rounded, size: 18),
            label: const Text('Retry loading review'),
          ),
          const SizedBox(height: 10),
        ],
        if (hasUrl)
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              if (jobId(job) != null)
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
                  icon: const Icon(Icons.auto_fix_high_rounded, size: 18),
                  label: const Text('Open & Autofill'),
                ),
              OutlinedButton.icon(
                onPressed: () => openJobPosting(context, url),
                icon: const Icon(Icons.open_in_new_rounded, size: 18),
                label: const Text('Open company site'),
              ),
            ],
          ),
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

Future<void> showJobDetails(
  BuildContext context,
  Map<String, dynamic> job, {
  VoidCallback? onReview,
}) {
  FocusManager.instance.primaryFocus?.unfocus();
  final messenger = ScaffoldMessenger.maybeOf(context);
  final router = GoRouter.maybeOf(context);
  return showModalBottomSheet<void>(
    context: context,
    useRootNavigator: true,
    isScrollControlled: true,
    showDragHandle: true,
    useSafeArea: true,
    builder: (sheetContext) => DraggableScrollableSheet(
      expand: false,
      initialChildSize: 0.8,
      minChildSize: 0.4,
      maxChildSize: 0.95,
      builder: (_, controller) {
        final isReviewJob =
            jobText(job, 'need').isNotEmpty || phoneHandoffUrl(job) != null;
        return ListView(
          controller: controller,
          padding: const EdgeInsets.fromLTRB(24, 4, 24, 32),
          children: [
            Text(
              jobText(job, 'title', 'Untitled role'),
              style: Theme.of(context).textTheme.headlineSmall,
            ),
            const SizedBox(height: 8),
            Text(
              [
                jobText(job, 'company'),
                jobText(job, 'location'),
              ].where((s) => s.isNotEmpty).join(' · '),
            ),
            if (jobExperienceLine(job).isNotEmpty) ...[
              const SizedBox(height: 6),
              Text(
                jobExperienceLine(job),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: nrText(
                  context,
                  size: 12.5,
                  weight: FontWeight.w600,
                  color: AppTheme.textSecondaryOf(context),
                ),
              ),
            ],
            const SizedBox(height: 16),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                StatusChip(effectiveJobState(job)),
                if (jobSource(job).isNotEmpty) StatusChip(jobSource(job)),
              ],
            ),
            const SizedBox(height: 24),
            if (isReviewJob) ...[
              ReviewWhatsNeededSection(
                job: job,
                messenger: messenger,
                router: router,
                onActionDone: () => Navigator.pop(sheetContext),
              ),
              const SizedBox(height: 24),
            ] else if (jobNeedsReview(job) && jobId(job) != null) ...[
              _JobReviewBridge(
                job: job,
                messenger: messenger,
                router: router,
                onActionDone: () => Navigator.pop(sheetContext),
                onOpenReview: null,
              ),
              const SizedBox(height: 24),
            ] else ...[
              Text(
                'Application path',
                style: Theme.of(context).textTheme.titleMedium,
              ),
              const SizedBox(height: 6),
              Text(jobMethod(job)),
              const SizedBox(height: 16),
            ],
            if (job['score'] is num) ...[
              Text(
                'Match score: ${(job['score'] as num).round()} / 100',
                style: Theme.of(context).textTheme.titleMedium,
              ),
              const SizedBox(height: 6),
              const Text(
                'A match score helps prioritize your review. It is not a guarantee of eligibility or an interview.',
              ),
              const SizedBox(height: 16),
            ],
            if ((job['matched'] as List? ?? const []).isNotEmpty) ...[
              Text(
                'Matching skills',
                style: Theme.of(context).textTheme.titleMedium,
              ),
              const SizedBox(height: 8),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: [
                  for (final skill in job['matched'] as List)
                    Chip(label: Text('$skill')),
                ],
              ),
              const SizedBox(height: 16),
            ],
            if (!isReviewJob &&
                !jobNeedsReview(job) &&
                jobUsefulReason(job).isNotEmpty) ...[
              InfoNotice(
                message: jobUsefulReason(job),
                attention: jobNeedsReview(job),
              ),
              const SizedBox(height: 16),
            ],
            if (jobId(job) != null) ...[
              ResumeMatchPanel(jobId: jobId(job)!),
              const SizedBox(height: 16),
            ],
            if (!isReviewJob && job['application_outcome'] is Map) ...[
              Text(
                'Latest attempt',
                style: Theme.of(context).textTheme.titleMedium,
              ),
              const SizedBox(height: 8),
              if (job['application_dry_run'] is bool)
                Text(
                  job['application_dry_run'] == true
                      ? 'Preview attempt: nothing submitted'
                      : 'Live attempt',
                ),
              for (final line in latestAttemptLines(job))
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: Text(line),
                ),
              const SizedBox(height: 16),
            ],
            if (!isReviewJob && jobState(job) == 'retryable') ...[
              const InfoNotice(
                message: 'A technical error occurred before submission. Retry after the route cooldown. No application was confirmed.',
                attention: true,
              ),
              const SizedBox(height: 16),
            ],
            if (!isReviewJob &&
                (jobState(job) == 'form_unconfirmed' ||
                    jobState(job) == 'form_submitted')) ...[
              const InfoNotice(
                attention: true,
                message: 'Submission was not confirmed. Check the employer site before repeating this application.',
              ),
              const SizedBox(height: 16),
            ],
            if (!isReviewJob &&
                jobId(job) != null &&
                int.tryParse(jobText(job, 'application_task_id')) != null &&
                jobText(job, 'active_run_id').isEmpty &&
                jobHasUncertainOutcome(job)) ...[
              ApplicationOutcomeReview(
                jobId: jobId(job)!,
                taskId: int.parse(jobText(job, 'application_task_id')),
                messenger: messenger,
                onRecorded: () => Navigator.pop(sheetContext),
              ),
              const SizedBox(height: 20),
            ],
            if (!isReviewJob &&
                !jobNeedsReview(job) &&
                jobPrimaryAction(job).action == 'open_site' &&
                jobPrimaryAction(job).url.isNotEmpty) ...[
              // B46: one main button, the same as the card's.
              FilledButton.icon(
                onPressed: () =>
                    openJobPosting(context, jobPrimaryAction(job).url),
                icon: const Icon(Icons.open_in_new_rounded),
                label: const Text('Open company site'),
              ),
              const SizedBox(height: 10),
            ] else if (!isReviewJob &&
                !jobNeedsReview(job) &&
                onReview != null) ...[
              FilledButton.icon(
                onPressed: () {
                  Navigator.pop(sheetContext);
                  onReview();
                },
                icon: const Icon(Icons.send_outlined),
                label: const Text('Apply'),
              ),
              const SizedBox(height: 10),
            ],
            if (!isReviewJob &&
                !jobNeedsReview(job) &&
                jobPrimaryAction(job).action != 'open_site' &&
                jobText(job, 'url').isNotEmpty)
              OutlinedButton.icon(
                onPressed: () => openJobPosting(context, jobText(job, 'url')),
                icon: const Icon(Icons.open_in_new_rounded, size: 18),
                label: const Text('Open company site'),
              ),
            const SizedBox(height: 20),
            ExpansionTile(
              tilePadding: EdgeInsets.zero,
              title: const Text('More ways to reach out'),
              children: [
                for (final action in const [
                  (
                    'compose_email',
                    'Draft application email',
                    Icons.edit_note_rounded,
                  ),
                  (
                    'find_contact',
                    'Find a contact',
                    Icons.alternate_email_rounded,
                  ),
                  (
                    'generate_linkedin_pitch',
                    'Draft LinkedIn introduction',
                    Icons.handshake_outlined,
                  ),
                ])
                  ListTile(
                    leading: Icon(action.$3),
                    title: Text(action.$2),
                    enabled: jobId(job) != null,
                    onTap: () {
                      Navigator.pop(sheetContext);
                      context.push(
                        '/tools/${action.$1}',
                        extra: {'job_id': jobId(job)},
                      );
                    },
                  ),
              ],
            ),
          ],
        );
      },
    ),
  );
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
}) => showModalBottomSheet<bool>(
  context: context,
  useRootNavigator: true,
  isScrollControlled: true,
  showDragHandle: true,
  useSafeArea: true,
  builder: (sheetContext) => DraggableScrollableSheet(
    expand: false,
    initialChildSize: 0.8,
    maxChildSize: 0.95,
    minChildSize: 0.4,
    builder: (_, controller) => ListView(
      controller: controller,
      padding: const EdgeInsets.fromLTRB(24, 4, 24, 32),
      children: [
        Text(
          'Apply to ${jobs.length == 1 ? 'this job' : '${jobs.length} jobs'}',
          style: Theme.of(context).textTheme.headlineSmall,
        ),
        const SizedBox(height: 8),
        Text(
          '${jobs.length} selected application${jobs.length == 1 ? '' : 's'}. Your saved resume and profile will be used.',
        ),
        if (jobs.length > 1) ...[
          const SizedBox(height: 8),
          Text(applicationRouteSummary(jobs)),
        ],
        const SizedBox(height: 20),
        for (final job in jobs) ...[
          ListTile(
            contentPadding: EdgeInsets.zero,
            leading: Icon(
              Icons.work_outline_rounded,
              color: AppTheme.primaryOf(context),
            ),
            title: Text(jobText(job, 'title', 'Untitled role')),
            subtitle: Text(
              [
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
            isThreeLine: true,
          ),
          const Divider(),
        ],
        const SizedBox(height: 16),
        const InfoNotice(
          message: 'Apply now submits using your saved resume and answers. Test first fills the form without sending anything.',
        ),
        const SizedBox(height: 20),
        FilledButton.icon(
          key: const ValueKey('apply-now-button'),
          onPressed: () => Navigator.pop(sheetContext, false),
          icon: const Icon(Icons.send_outlined),
          label: const Text('Apply now'),
        ),
        const SizedBox(height: 10),
        OutlinedButton.icon(
          key: const ValueKey('test-first-button'),
          onPressed: () => Navigator.pop(sheetContext, true),
          icon: const Icon(Icons.visibility_outlined),
          label: const Text('Test first (sends nothing)'),
        ),
        TextButton(
          onPressed: () => Navigator.pop(sheetContext),
          child: const Text('Cancel'),
        ),
      ],
    ),
  ),
);
