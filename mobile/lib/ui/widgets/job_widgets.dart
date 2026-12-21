import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../models/application_launch.dart';
import '../theme.dart';
import 'application_outcome_review.dart';
import 'common.dart';
import 'match_ring.dart';
import 'resume_match_panel.dart';
import 'review_widgets.dart';

String jobText(Map<String, dynamic> job, String key, [String fallback = '']) {
  final value = job[key]?.toString().trim() ?? '';
  return value.isEmpty ? fallback : value;
}

int? jobId(Map<String, dynamic> job) =>
    int.tryParse('${job['id'] ?? job['job_id'] ?? ''}');

String jobState(Map<String, dynamic> job) {
  final status = jobText(job, 'status');
  final state = jobText(job, 'application_state');
  if (status == 'applied') return status;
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

bool jobNeedsReview(Map<String, dynamic> job) => const {
  'form_unconfirmed',
  'form_submitted',
  'requires_input',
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
    jobText(job, 'active_run_id').isEmpty &&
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

String jobSource(Map<String, dynamic> job) {
  final source = jobText(job, 'source', jobText(job, 'platform'));
  if (source.isEmpty) return 'Source not provided';
  return switch (source.replaceAll('jobspy-', '').toLowerCase()) {
    'linkedin' => 'LinkedIn',
    'naukri' => 'Naukri',
    'indeed' => 'Indeed',
    'glassdoor' => 'Glassdoor',
    'google' => 'Google Jobs',
    _ => source.replaceAll('_', ' '),
  };
}

void showApplicationLaunchFeedback(
  BuildContext context,
  ApplicationLaunch launch,
  List<Map<String, dynamic>> jobs, {
  required bool preview,
  String? runId,
}) {
  ScaffoldMessenger.of(context).showSnackBar(
    SnackBar(
      content: Text(
        launch.message(preview: preview),
        maxLines: 5,
        overflow: TextOverflow.ellipsis,
      ),
      action: launch.skipped.isNotEmpty
          ? SnackBarAction(
              label: 'Review skipped',
              onPressed: () {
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
                if (context.mounted) {
                  context.go('/runs');
                }
              },
            )
          : (launch.runIds.singleOrNull ?? runId) != null
          ? SnackBarAction(
              label: 'View progress',
              onPressed: () {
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
                    onPressed: () => context.push(
                      '/runs/${Uri.encodeComponent(runIds[i])}',
                    ),
                    child: Text('View task ${i + 1}'),
                  ),
              ],
            )
          : TextButton(
              onPressed: () => context.push(
                '/runs/${Uri.encodeComponent(runIds.single)}',
              ),
              child: Text(singleActionLabel),
            ),
    );
  }
}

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
    final matches = (job['matched'] as List? ?? const [])
        .map((e) => '$e')
        .take(4);
    final state = jobState(job);
    final eligible = canApplyToJob(job);
    final canSelect = canSelectJob(job);
    return Card(
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(22),
        side: BorderSide(
          color: selected
              ? AppTheme.primaryOf(context)
              : AppTheme.borderOf(context),
          width: selected ? 1.6 : 1,
        ),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(22),
        onTap: () => showJobDetails(
          context,
          job,
          onReview: eligible && !busy ? onReview : null,
        ),
        child: Padding(
          padding: const EdgeInsets.all(20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Container(
                    width: 42,
                    height: 42,
                    alignment: Alignment.center,
                    decoration: BoxDecoration(
                      color: AppTheme.primarySoftOf(context),
                      borderRadius: BorderRadius.circular(13),
                    ),
                    child: Text(
                      company.characters.first.toUpperCase(),
                      style: TextStyle(
                        color: AppTheme.primaryTextOf(context),
                        fontSize: 19,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          title,
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                        const SizedBox(height: 4),
                        Text(
                          company,
                          style: Theme.of(context).textTheme.bodyMedium,
                        ),
                      ],
                    ),
                  ),
                  if (score != null) ...[
                    MatchRing(score: score, size: 40),
                    const SizedBox(width: 6),
                  ],
                  if (onSelect != null)
                    Checkbox(
                      semanticLabel: 'Select $title at $company',
                      value: selected,
                      onChanged: canSelect && !busy
                          ? (value) => onSelect!(value ?? false)
                          : null,
                    ),
                ],
              ),
              const SizedBox(height: 16),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  StatusChip(state),
                  if (score != null)
                    _MetaLabel(
                      Icons.auto_awesome_outlined,
                      '${score.round()} / 100 match',
                    ),
                  _MetaLabel(Icons.public, jobSource(job)),
                  if (jobText(job, 'location').isNotEmpty)
                    _MetaLabel(Icons.place_outlined, jobText(job, 'location')),
                ],
              ),
              if (matches.isNotEmpty) ...[
                const SizedBox(height: 14),
                Text(
                  'Matching skills',
                  style: Theme.of(context).textTheme.bodySmall,
                ),
                const SizedBox(height: 6),
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    for (final skill in matches)
                      Chip(
                        label: Text(skill),
                        visualDensity: VisualDensity.compact,
                      ),
                  ],
                ),
              ],
              if (jobNeedsReview(job)) ...[
                const SizedBox(height: 12),
                Container(
                  width: double.infinity,
                  padding: const EdgeInsets.all(11),
                  decoration: BoxDecoration(
                    color: AppTheme.warnSoftOf(context),
                    borderRadius: BorderRadius.circular(12),
                  ),
                  child: Text(
                    jobText(
                      job,
                      'reason',
                      state == 'form_unconfirmed' || state == 'form_submitted'
                          ? 'The site did not confirm submission. Check the original posting before trying again.'
                          : 'Open the details to resolve the next step.',
                    ),
                    style: TextStyle(
                      color: AppTheme.warnOf(context),
                      fontSize: 12.5,
                      height: 1.4,
                    ),
                  ),
                ),
              ],
              const SizedBox(height: 16),
              Wrap(
                spacing: 10,
                runSpacing: 4,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  if (jobNeedsReview(job))
                    FilledButton.tonalIcon(
                      onPressed: busy
                          ? null
                          : () => showJobDetails(
                              context,
                              job,
                              onReview: eligible && !busy ? onReview : null,
                            ),
                      icon: const Icon(Icons.fact_check_outlined, size: 18),
                      label: const Text('Review application'),
                    )
                  else if (onReview != null && eligible)
                    FilledButton.tonalIcon(
                      onPressed: busy ? null : onReview,
                      icon: const Icon(Icons.fact_check_outlined, size: 18),
                      label: const Text('Review application'),
                    )
                  else if (jobText(job, 'active_run_id').isNotEmpty)
                    TextButton.icon(
                      onPressed: () => context.push(
                        '/runs/${Uri.encodeComponent(jobText(job, 'active_run_id'))}',
                      ),
                      icon: const Icon(Icons.timelapse_rounded, size: 18),
                      label: const Text('View progress'),
                    ),
                  TextButton(
                    onPressed: () => showJobDetails(
                      context,
                      job,
                      onReview: eligible && !busy ? onReview : null,
                    ),
                    child: const Text('View details'),
                  ),
                ],
              ),
            ],
          ),
        ),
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
        ],
        if (onOpenReview != null)
          FilledButton.tonalIcon(
            onPressed: onOpenReview,
            icon: const Icon(Icons.fact_check_outlined),
            label: const Text('Open in Review'),
          ),
      ],
    );
  }
}

class _MetaLabel extends StatelessWidget {
  const _MetaLabel(this.icon, this.label);
  final IconData icon;
  final String label;
  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      Icon(icon, size: 15, color: AppTheme.textMutedOf(context)),
      const SizedBox(width: 5),
      Flexible(
        child: Text(label, style: Theme.of(context).textTheme.bodySmall),
      ),
    ],
  );
}

Future<void> openJobPosting(BuildContext context, String url) async {
  final uri = Uri.tryParse(url);
  if (uri == null ||
      !const {'http', 'https'}.contains(uri.scheme) ||
      uri.host.isEmpty) {
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(
        content: Text('This job does not have a valid posting link.'),
      ),
    );
    return;
  }
  try {
    if (!await launchUrl(uri, mode: LaunchMode.externalApplication) &&
        context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('The posting could not be opened.')),
      );
    }
  } catch (error) {
    if (context.mounted) {
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text('Could not open posting: $error')));
    }
  }
}

Future<void> showJobDetails(
  BuildContext context,
  Map<String, dynamic> job, {
  VoidCallback? onReview,
}) {
  final messenger = ScaffoldMessenger.maybeOf(context);
  final router = GoRouter.maybeOf(context);
  return showModalBottomSheet<void>(
  context: context,
  isScrollControlled: true,
  showDragHandle: true,
  useSafeArea: true,
  builder: (sheetContext) => DraggableScrollableSheet(
    expand: false,
    initialChildSize: 0.8,
    minChildSize: 0.4,
    maxChildSize: 0.95,
    builder: (_, controller) {
      final isReviewJob = jobText(job, 'need').isNotEmpty;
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
        const SizedBox(height: 16),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [StatusChip(jobState(job)), StatusChip(jobSource(job))],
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
            onOpenReview: router == null
                ? null
                : () {
                    Navigator.pop(sheetContext);
                    router.push('/review?job_id=${jobId(job)}');
                  },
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
            jobText(job, 'reason').isNotEmpty) ...[
          InfoNotice(
            message: jobText(job, 'reason'),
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
                  ? 'Preview attempt — nothing submitted'
                  : 'Live attempt',
            ),
          for (final entry in (job['application_outcome'] as Map).entries)
            if (const {
                  'status',
                  'state',
                  'reason',
                  'message',
                  'evidence',
                  'method',
                }.contains(entry.key) &&
                entry.value != null &&
                entry.value.toString().trim().isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: Text('${entry.key}: ${entry.value}'),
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
        if (!isReviewJob && onReview != null) ...[
          FilledButton.icon(
            onPressed: () {
              Navigator.pop(sheetContext);
              onReview();
            },
            icon: const Icon(Icons.fact_check_outlined),
            label: const Text('Review application'),
          ),
          const SizedBox(height: 10),
        ],
        if (!isReviewJob)
          OutlinedButton.icon(
            onPressed: () => openJobPosting(context, jobText(job, 'url')),
            icon: const Icon(Icons.open_in_new_rounded, size: 18),
            label: const Text('Open original posting'),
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
              ('find_contact', 'Find a contact', Icons.alternate_email_rounded),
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

/// Returns the explicit dry-run choice, or null when the review is dismissed.
Future<bool?> reviewApplications(
  BuildContext context,
  List<Map<String, dynamic>> jobs, {
  bool preview = true,
}) => showModalBottomSheet<bool>(
  context: context,
  isScrollControlled: true,
  showDragHandle: true,
  useSafeArea: true,
  builder: (sheetContext) => StatefulBuilder(
    builder: (context, setSheetState) => DraggableScrollableSheet(
      expand: false,
      initialChildSize: 0.8,
      maxChildSize: 0.95,
      minChildSize: 0.4,
      builder: (_, controller) => ListView(
        controller: controller,
        padding: const EdgeInsets.fromLTRB(24, 4, 24, 32),
        children: [
          Text(
            'Review your next move',
            style: Theme.of(context).textTheme.headlineSmall,
          ),
          const SizedBox(height: 8),
          Text(
            '${jobs.length} selected application${jobs.length == 1 ? '' : 's'}. Your saved resume and profile will be used.',
          ),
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
                '${jobText(job, 'company', 'Company not provided')}\n${jobMethod(job)}',
              ),
              isThreeLine: true,
            ),
            const Divider(),
          ],
          const SizedBox(height: 16),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Preview before submitting'),
            subtitle: Text(
              preview
                  ? 'Prepare drafts and inspect forms. Nothing is sent or submitted.'
                  : 'Live mode can submit forms and send application emails from your accounts.',
            ),
            value: preview,
            onChanged: (value) => setSheetState(() => preview = value),
          ),
          const SizedBox(height: 12),
          InfoNotice(
            attention: !preview,
            message: preview
                ? 'If a form needs an answer, you can review it before continuing. Unknown personal facts should stay unanswered.'
                : 'Confirm that your resume and saved answers are accurate. The server checks each application route and reports its actual outcome.',
          ),
          const SizedBox(height: 20),
          FilledButton.icon(
            key: const ValueKey('confirm-application'),
            onPressed: () => Navigator.pop(sheetContext, preview),
            icon: Icon(
              preview ? Icons.visibility_outlined : Icons.send_outlined,
            ),
            label: Text(preview ? 'Start preview' : 'Confirm and apply'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(sheetContext),
            child: const Text('Keep reviewing'),
          ),
        ],
      ),
    ),
  ),
);
