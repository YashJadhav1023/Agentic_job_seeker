import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../models/application_launch.dart';
import '../../state/providers.dart';
import '../theme.dart';
import 'common.dart';
import 'conversion.dart';
import 'job_widgets.dart';
import 'multi_item_input.dart';

final reviewProvider = FutureProvider.autoDispose<Map<String, dynamic>>(
  (ref) => requireClient(ref).review(),
);

/// Single source of truth for "N jobs need review" on Home, Jobs tab and nav dot.
int? reviewNeedsCount(Map<String, dynamic>? reviewData) {
  if (reviewData == null) return null;
  final items = reviewData['items'];
  if (items is List) return items.whereType<Map>().length;
  final counts = reviewData['counts'];
  if (counts is Map) {
    return counts.values.whereType<num>().fold<int>(0, (a, b) => a + b.toInt());
  }
  return 0;
}

Future<Map<String, int>?> confirmNotSent(
  BuildContext context,
  List<Map<String, dynamic>> jobs,
) async {
  final attempts = <String, int>{};
  for (final job in jobs) {
    final id = jobId(job);
    final task = job['task_id'];
    if (id == null || task is! int || task <= 0) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Refresh review and check the latest attempt first.'),
        ),
      );
      return null;
    }
    attempts['$id'] = task;
  }
  final confirmed = await showDialog<bool>(
    context: context,
    builder: (context) => AlertDialog(
      title: const Text('Confirm not sent?'),
      scrollable: true,
      content: Text(
        [
          'This removes duplicate protection and allows a future application. '
              'A missing email alone does not prove the application failed. '
              'Check the employer’s site first.',
          for (final job in jobs)
            '${jobText(job, 'title')} · ${jobText(job, 'company')} (#${jobId(job)})',
        ].join('\n\n'),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context, false),
          child: const Text('Still unsure'),
        ),
        FilledButton(
          onPressed: () => Navigator.pop(context, true),
          child: const Text('Confirm not sent'),
        ),
      ],
    ),
  );
  return confirmed == true ? attempts : null;
}

const reviewNeedOrder = <String>[
  'answer',
  'check_sent',
  'naukri_phone',
  'indeed_phone',
  'company_site',
  'human_check',
  'sign_in',
  'error',
];

String _titleCase(String s) => s
    .split(RegExp(r'\s+'))
    .where((w) => w.isNotEmpty)
    .map((w) => w[0].toUpperCase() + w.substring(1))
    .join(' ');

/// Where an answer to [q] will be reused: `company · country`, `company`
/// or every company.
String questionScopeLabel(Map<String, dynamic> q) {
  final scope = '${q['scope'] ?? ''}'.trim();
  final company = '${q['company'] ?? ''}'.trim();
  if (scope == '__unknown_company__') return 'Company unknown';
  if (scope.contains('@')) {
    final at = scope.indexOf('@');
    final compPart = scope.substring(0, at).trim();
    final locPart = scope.substring(at + 1).trim();
    final displayCompany = company.isNotEmpty ? company : _titleCase(compPart);
    if (locPart.isEmpty || locPart == '__unknown_location__') {
      return '$displayCompany · Location unknown';
    }
    return '$displayCompany · ${_titleCase(locPart)}';
  }
  if (company.isNotEmpty) return company;
  if (scope.isEmpty) return 'All companies';
  return scope;
}

/// One sentence telling the user exactly where the answers below are saved.
String answerScopeSummary(
  List<Map<String, dynamic>> questions,
  Map<String, dynamic> job,
) {
  const mixed =
      'Each answer is saved only for its matching company, country, or general field.';
  if (questions.isEmpty || !questions.every((q) => q.containsKey('scope'))) {
    return mixed;
  }
  final scopes = [for (final q in questions) '${q['scope'] ?? ''}'.trim()];
  final company = jobText(job, 'company', 'this company');
  if (scopes.every((s) => s.isEmpty)) {
    return 'Saved for every later form that asks the same thing.';
  }
  if (scopes.any((s) => s.isEmpty) || scopes.toSet().length != 1) return mixed;
  if (scopes.first.endsWith('@__unknown_location__')) {
    return 'Saved for $company only — location unknown, so this answer will not be reused on other countries.';
  }
  final scope = scopes.first;
  if (scope.contains('@')) {
    final qCompany = '${questions.first['company'] ?? ''}'.trim();
    final label = questionScopeLabel({
      'scope': scope,
      'company': qCompany.isNotEmpty ? qCompany : jobText(job, 'company'),
    });
    return 'Saved only for $label.';
  }
  if (scope == '__unknown_company__') return mixed;
  return 'Saved only for $company (not shared with other companies).';
}

String reviewNeedLabel(String need) => switch (need) {
  'answer' => 'Answer questions',
  'check_sent' => 'Check if it was sent',
  'naukri_phone' => 'Apply on Naukri',
  'indeed_phone' => 'Apply on Indeed',
  'company_site' => 'Apply on company site',
  'human_check' => 'Human check',
  'sign_in' => 'Sign in',
  'error' => 'Errors',
  _ => need.replaceAll('_', ' '),
};

String retryBlockedReason(Map<String, dynamic> job) {
  final after = DateTime.tryParse(jobText(job, 'retry_after'));
  if (after != null && !after.isAfter(DateTime.now())) return '';
  return jobText(job, 'retry_blocked_reason');
}

/// B46: a no-form, account-needed or human-check result repeats the same stop when retried; the owner finishes it
/// on the site, so it has no Retry.
bool reviewCanRetry(Map<String, dynamic> job) =>
    !const {
      'open_site',
      'solve_on_site',
    }.contains('${jobDisplay(job)?['action'] ?? ''}') &&
    jobPrimaryAction(job).action != 'open_site' &&
    job['manual_employer_link'] != true &&
    retryBlockedReason(job).isEmpty;

/// Company-site jobs (excluding phone handoffs, unverified external links, and
/// active cooldowns) can still be retried explicitly by the owner after bot fixes.
bool canRetryCompanySite(Map<String, dynamic> job) =>
    (job['need'] == 'company_site' ||
        (job['need'] == 'answer' && editableQuestions(job).isEmpty) ||
        '${jobDisplay(job)?['action'] ?? ''}' == 'open_site') &&
    '${jobDisplay(job)?['action'] ?? ''}' != 'solve_on_site' &&
    job['need'] != 'check_sent' &&
    job['need'] != 'human_check' &&
    phoneHandoffUrl(job) == null &&
    job['manual_employer_link'] != true &&
    retryBlockedReason(job).isEmpty;

bool canRetryReviewSelection(Iterable<Map<String, dynamic>> jobs) =>
    jobs.isNotEmpty &&
    jobs.every(
      (j) =>
          (reviewCanRetry(j) || canRetryCompanySite(j)) &&
          j['need'] != 'check_sent' &&
          j['manual_employer_link'] != true &&
          phoneHandoffUrl(j) == null &&
          retryBlockedReason(j).isEmpty,
    );

bool canMarkNotSentSelection(Iterable<Map<String, dynamic>> jobs) =>
    jobs.isNotEmpty && jobs.every((j) => j['need'] == 'check_sent');

String formatReviewActionResult(
  Map<String, dynamic> result, {
  String? action,
}) {
  final done = (result['done'] as List? ?? const []).length;
  final skipped = (result['skipped'] as List? ?? const [])
      .whereType<Map>()
      .toList();
  final started =
      action == 'retry' ||
      ApplicationLaunch.fromResult(result, const []).runIds.isNotEmpty;
  final lead = started
      ? (done == 0 ? '0 started' : 'Applying $done job${done == 1 ? '' : 's'}')
      : '$done done';
  if (skipped.isEmpty) return lead;
  final reasons = skipped
      .map((item) => item['reason']?.toString().trim() ?? '')
      .where((r) => r.isNotEmpty)
      .toSet()
      .join(', ');
  final skippedText = reasons.isEmpty
      ? '${skipped.length} skipped'
      : '${skipped.length} skipped: $reasons';
  return '$lead, $skippedText';
}

void showReviewActionFeedback(
  BuildContext context,
  Map<String, dynamic> result, {
  String? action,
  ScaffoldMessengerState? messenger,
  GoRouter? router,
}) {
  final runIds = ApplicationLaunch.fromResult(result, const []).runIds;
  final targetRouter = router ?? GoRouter.maybeOf(context);
  final targetMessenger = messenger ?? ScaffoldMessenger.of(context);
  final doneCount = (result['done'] as List?)?.length ?? 0;
  targetMessenger.clearSnackBars();
  targetMessenger.showSnackBar(
    SnackBar(
      persist: false,
      duration: Duration(seconds: doneCount == 0 ? 6 : 4),
      content: Text(formatReviewActionResult(result, action: action)),
      action: runIds.length > 1
          ? SnackBarAction(
              label: 'View progress',
              onPressed: () {
                targetMessenger.hideCurrentSnackBar();
                targetRouter?.go('/runs');
              },
            )
          : runIds.length == 1
          ? SnackBarAction(
              label: 'View progress',
              onPressed: () {
                targetMessenger.hideCurrentSnackBar();
                targetRouter?.push(
                  '/runs/${Uri.encodeComponent(runIds.single)}',
                );
              },
            )
          : null,
    ),
  );
}

class ReviewWhatsNeededSection extends ConsumerStatefulWidget {
  const ReviewWhatsNeededSection({
    super.key,
    required this.job,
    required this.onActionDone,
    this.messenger,
    this.router,
  });

  final Map<String, dynamic> job;
  final VoidCallback onActionDone;
  final ScaffoldMessengerState? messenger;
  final GoRouter? router;

  @override
  ConsumerState<ReviewWhatsNeededSection> createState() =>
      _ReviewWhatsNeededSectionState();
}

class _ReviewWhatsNeededSectionState
    extends ConsumerState<ReviewWhatsNeededSection> {
  final Map<int, TextEditingController> _controllers = {};
  final Map<int, String> _chipAnswers = {};
  final Map<int, List<String>> _multiAnswers = {};
  bool _busy = false;
  bool _confirmingNaukri = false;
  bool _confirmingCompanySite = false;
  bool _emailNotFound = false;
  Timer? _retryTimer;

  List<Map<String, dynamic>> get _questions => editableQuestions(widget.job);

  List<String> _optionsFor(Map<String, dynamic> q) =>
      (q['options'] as List? ?? const [])
          .map((o) => '$o')
          .where((o) => o.isNotEmpty)
          .toList();

  @override
  void initState() {
    super.initState();
    _scheduleRetryTimer();
    _syncAnswerFields();
  }

  // Refreshes can add questions while the user is still editing a draft.
  void _syncAnswerFields() {
    for (final q in _questions) {
      final id = int.tryParse('${q['id'] ?? ''}');
      if (id == null) continue;
      final options = _optionsFor(q);
      final existing = q['answer']?.toString() ?? '';
      final multiple = options.isEmpty
          ? isChipListQuestion(q)
          : q['multi'] == true || q['qtype'] == 'checkbox_group';
      if (multiple) {
        _multiAnswers.putIfAbsent(id, () {
          if (options.isNotEmpty &&
              existing.isNotEmpty &&
              !existing.trimLeft().startsWith('[')) {
            final exact = options.where(
              (o) => o.toLowerCase() == existing.trim().toLowerCase(),
            );
            if (exact.isNotEmpty) return [exact.first];
          }
          return parseMultiItems(existing);
        });
      } else {
        _multiAnswers.remove(id);
      }
      if (options.isEmpty) {
        _chipAnswers.remove(id);
        _controllers.putIfAbsent(
          id,
          () => TextEditingController(text: multiple ? '' : existing),
        );
      } else {
        _controllers.remove(id)?.dispose();
        if (!multiple) _chipAnswers.putIfAbsent(id, () => existing);
      }
    }
  }

  void _scheduleRetryTimer() {
    _retryTimer?.cancel();
    _retryTimer = null;
    final after = DateTime.tryParse(jobText(widget.job, 'retry_after'));
    if (after != null && after.isAfter(DateTime.now())) {
      _retryTimer = Timer(after.difference(DateTime.now()), () {
        if (!mounted) return;
        setState(() {});
        ref.invalidate(reviewProvider);
      });
    }
  }

  @override
  void didUpdateWidget(covariant ReviewWhatsNeededSection oldWidget) {
    super.didUpdateWidget(oldWidget);
    _syncAnswerFields();
    if (jobText(oldWidget.job, 'retry_after') !=
        jobText(widget.job, 'retry_after')) {
      _scheduleRetryTimer();
    }
  }

  @override
  void dispose() {
    _retryTimer?.cancel();
    for (final c in _controllers.values) {
      c.dispose();
    }
    super.dispose();
  }

  String _answerFor(int id) {
    final items = _multiAnswers[id];
    final text = _controllers[id]?.text ?? '';
    return items == null
        ? (_chipAnswers[id] ?? text).trim()
        : encodeMultiItems(items, pendingText: text);
  }

  Future<void> _saveAnswersOnly() async {
    if (_busy) return;
    final messenger = widget.messenger ?? ScaffoldMessenger.of(context);
    setState(() => _busy = true);
    var saved = 0;
    try {
      final client = ref.read(clientProvider);
      if (client == null) {
        throw Exception('Server not configured - open Settings');
      }
      for (final q in _questions) {
        final qId = int.tryParse('${q['id'] ?? ''}');
        if (qId == null) continue;
        final answer = _answerFor(qId);
        if (answer.isNotEmpty) {
          await client.answerFormQuestion(qId, answer);
          saved++;
        }
      }
      if (!mounted) return;
      ref.invalidate(reviewProvider);
      ref.invalidate(jobsProvider);
      if (messenger.mounted) {
        messenger.showSnackBar(
          SnackBar(
            content: Text(
              saved == 0
                  ? 'Type or choose an answer to save.'
                  : 'Saved $saved answer${saved == 1 ? '' : 's'}.',
            ),
          ),
        );
      }
    } catch (error) {
      if (mounted) {
        showLaunchError(
          context,
          error,
          messenger: messenger.mounted ? messenger : null,
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _runAction(String action, {bool saveAnswers = false}) async {
    final id = jobId(widget.job);
    if (_busy || id == null) return;
    final messenger = widget.messenger ?? ScaffoldMessenger.of(context);
    final router = widget.router ?? GoRouter.maybeOf(context);
    bool? preview;
    Map<String, int>? attempts;
    if (action == 'not_applied') {
      attempts = await confirmNotSent(context, [widget.job]);
      if (!mounted || attempts == null) return;
    }
    if (action == 'retry') {
      // Same choice as the list's Retry: preview or a live application.
      preview = await reviewApplications(context, [widget.job]);
      if (!mounted || preview == null) return;
    }
    setState(() => _busy = true);
    try {
      final client = ref.read(clientProvider);
      if (client == null) {
        throw Exception('Server not configured - open Settings');
      }
      if (saveAnswers) {
        for (final q in _questions) {
          final qId = int.tryParse('${q['id'] ?? ''}');
          if (qId == null) continue;
          final answer = _answerFor(qId);
          if (answer.isNotEmpty) {
            await client.answerFormQuestion(qId, answer);
          }
        }
      }
      final result = await client.reviewAction(
        action,
        [id],
        dryRun: preview,
        taskIds: attempts,
      );
      if (!mounted) return;
      ref.invalidate(reviewProvider);
      ref.invalidate(conversionProvider);
      ref.invalidate(jobsProvider);
      ref.invalidate(attentionProvider);
      ref.invalidate(runsProvider);
      ref.invalidate(queueProvider);
      showReviewActionFeedback(
        context,
        result,
        action: action,
        messenger: messenger.mounted ? messenger : null,
        router: router,
      );
      widget.onActionDone();
    } catch (error) {
      if (mounted) {
        showLaunchError(
          context,
          error,
          messenger: messenger.mounted ? messenger : null,
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _openCompanySite(String url) async {
    if (_busy) return;
    final opened = await openJobPosting(context, url);
    if (!mounted) return;
    if (opened) {
      setState(() => _confirmingCompanySite = true);
    }
  }

  Future<void> _openNaukri(String url) async {
    if (_busy) return;
    setState(() => _busy = true);
    final client = ref.read(clientProvider);
    final container = ProviderScope.containerOf(context, listen: false);
    final taskId = int.tryParse('${widget.job['task_id'] ?? ''}');
    final opened = await openJobPosting(context, url);
    if (opened && client != null && taskId != null) {
      // A slow or older server must never block the owner's confirmation.
      unawaited(
        client
            .phoneHandoffOpened(taskId)
            .then<void>((_) {
              container.invalidate(conversionProvider);
            })
            .catchError((Object _) {}),
      );
    }
    if (!mounted) return;
    setState(() {
      _busy = false;
      _confirmingNaukri = opened;
    });
  }

  Future<void> _copyLink(String url, String platform) async {
    final messenger = widget.messenger ?? ScaffoldMessenger.of(context);
    try {
      await Clipboard.setData(ClipboardData(text: url));
      if (messenger.mounted) {
        messenger.showSnackBar(
          SnackBar(content: Text('$platform link copied.')),
        );
      }
    } on PlatformException {
      if (messenger.mounted) {
        messenger.showSnackBar(
          const SnackBar(content: Text('Could not copy the link.')),
        );
      }
    }
  }

  Widget _phoneActions(BuildContext context, String url, String platform) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          _confirmingNaukri
              ? 'Did you submit this application?'
              : 'Apply on your phone',
          style: Theme.of(context).textTheme.titleMedium,
        ),
        const SizedBox(height: 8),
        Text(
          _confirmingNaukri
              ? 'Only mark it applied if $platform or the employer confirmed it.'
              : 'Nothing was sent. Open this posting in the $platform app or your browser, then come back to record the result.',
        ),
        const SizedBox(height: 14),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            if (_confirmingNaukri) ...[
              FilledButton(
                onPressed: _busy ? null : () => _runAction('mark_applied'),
                child: const Text('Yes, mark applied'),
              ),
              OutlinedButton(
                onPressed: _busy
                    ? null
                    : () => setState(() => _confirmingNaukri = false),
                child: const Text('Not yet'),
              ),
            ] else ...[
              FilledButton.icon(
                onPressed: _busy ? null : () => _openNaukri(url),
                icon: const Icon(Icons.open_in_new_rounded, size: 18),
                label: Text('Open in $platform'),
              ),
              OutlinedButton.icon(
                onPressed: _busy ? null : () => _copyLink(url, platform),
                icon: const Icon(Icons.copy_rounded, size: 18),
                label: const Text('Copy link'),
              ),
              TextButton(
                onPressed: _busy
                    ? null
                    : () => setState(() => _confirmingNaukri = true),
                child: const Text('I already applied'),
              ),
              TextButton(
                onPressed: _busy ? null : () => _runAction('skip'),
                child: const Text('Skip job'),
              ),
            ],
          ],
        ),
      ],
    );
  }

  Future<void> _checkEmails() async {
    if (_busy) return;
    final messenger = widget.messenger ?? ScaffoldMessenger.of(context);
    setState(() => _busy = true);
    try {
      final client = ref.read(clientProvider);
      if (client == null) {
        throw Exception('Server not configured - open Settings');
      }
      final res = await client.confirmReviewEmails();
      if (!mounted) return;
      final confirmed = (res['confirmed'] as List?)?.length ?? 0;
      final reason = '${res['reason'] ?? ''}'.trim();
      final msg = confirmed > 0
          ? 'Confirmed $confirmed application${confirmed == 1 ? '' : 's'} from email.'
          : reason.isNotEmpty
          ? 'Email check skipped: $reason.'
          : 'No confirmation email found yet.';
      if (confirmed > 0) {
        _emailNotFound = false;
        ref.invalidate(reviewProvider);
        ref.invalidate(attentionProvider);
        ref.invalidate(jobsProvider);
        widget.onActionDone();
      } else if (reason.isEmpty && mounted) {
        setState(() => _emailNotFound = true);
      }
      if (messenger.mounted) {
        messenger.showSnackBar(SnackBar(content: Text(msg)));
      }
    } catch (error) {
      if (mounted) {
        showLaunchError(
          context,
          error,
          messenger: messenger.mounted ? messenger : null,
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _retryAfterEmailNotFound() async {
    final id = jobId(widget.job);
    if (_busy || id == null) return;
    final messenger = widget.messenger ?? ScaffoldMessenger.of(context);
    final router = widget.router ?? GoRouter.maybeOf(context);
    final attempts = await confirmNotSent(context, [widget.job]);
    if (!mounted || attempts == null) return;
    final preview = await reviewApplications(context, [widget.job]);
    if (!mounted || preview == null) return;
    setState(() => _busy = true);
    try {
      final client = ref.read(clientProvider);
      if (client == null) {
        throw Exception('Server not configured - open Settings');
      }
      final notSentRes = await client.reviewAction(
        'not_applied',
        [id],
        taskIds: attempts,
      );
      if (!mounted) return;
      final cleared = (notSentRes['done'] as List? ?? const []).contains(id);
      if (!cleared) {
        showReviewActionFeedback(
          context,
          notSentRes,
          action: 'not_applied',
          messenger: messenger.mounted ? messenger : null,
          router: router,
        );
        return;
      }
      final result = await client.reviewAction('retry', [id], dryRun: preview);
      if (!mounted) return;
      ref.invalidate(reviewProvider);
      ref.invalidate(conversionProvider);
      ref.invalidate(jobsProvider);
      ref.invalidate(attentionProvider);
      ref.invalidate(runsProvider);
      ref.invalidate(queueProvider);
      showReviewActionFeedback(
        context,
        result,
        action: 'retry',
        messenger: messenger.mounted ? messenger : null,
        router: router,
      );
      widget.onActionDone();
    } catch (error) {
      if (mounted) {
        showLaunchError(
          context,
          error,
          messenger: messenger.mounted ? messenger : null,
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget? _buildScreenshot(String raw) {
    final value = raw.trim();
    if (value.isEmpty) return null;
    if (value.startsWith('data:image/')) {
      final comma = value.indexOf(',');
      if (comma != -1) {
        try {
          final bytes = base64Decode(value.substring(comma + 1));
          return _screenshotBox(
            Image.memory(
              Uint8List.fromList(bytes),
              fit: BoxFit.contain,
              errorBuilder: (_, _, _) => const Text('Screenshot unavailable'),
            ),
          );
        } catch (_) {
          return null;
        }
      }
    }
    final client = ref.read(clientProvider);
    final url = value.startsWith('http://') || value.startsWith('https://')
        ? value
        : client == null
        ? ''
        : '${client.baseUrl}/${value.replaceFirst(RegExp(r'^/+'), '')}';
    if (url.isEmpty) return null;
    final resolvedUri = Uri.tryParse(url);
    final baseUri = client == null ? null : Uri.tryParse(client.baseUrl);
    final sameOrigin =
        client != null &&
        resolvedUri != null &&
        baseUri != null &&
        resolvedUri.host.isNotEmpty &&
        resolvedUri.scheme == baseUri.scheme &&
        resolvedUri.host == baseUri.host &&
        resolvedUri.port == baseUri.port;
    return _screenshotBox(
      Image.network(
        url,
        headers: sameOrigin
            ? {'Authorization': 'Bearer ${client.token}'}
            : null,
        fit: BoxFit.contain,
        errorBuilder: (_, _, _) => const Text('Screenshot unavailable'),
      ),
    );
  }

  Widget _screenshotBox(Widget child) => ClipRRect(
    borderRadius: BorderRadius.circular(12),
    child: ConstrainedBox(
      constraints: const BoxConstraints(maxHeight: 220),
      child: child,
    ),
  );

  @override
  Widget build(BuildContext context) {
    final phoneUrl = phoneHandoffUrl(widget.job);
    if (phoneUrl != null) {
      return _phoneActions(context, phoneUrl, phoneHandoffPlatform(widget.job));
    }
    final need = jobText(widget.job, 'need');
    final rawReason = jobText(widget.job, 'reason');
    final reason =
        need == 'answer' &&
            _questions.isEmpty &&
            rawReason.toLowerCase() ==
                'the bot needs your answers to finish this form.'
        ? ''
        : rawReason;
    final detail = jobText(widget.job, 'detail');
    final retryBlocked = retryBlockedReason(widget.job);
    final manualEmployer = widget.job['manual_employer_link'] == true;
    final canRetry = !manualEmployer && reviewCanRetry(widget.job);
    final screenshot = widget.job['screenshot']?.toString() ?? '';
    final primary = jobPrimaryAction(widget.job);
    final applyUrl = primary.url.isNotEmpty
        ? primary.url
        : jobText(widget.job, 'apply_url', jobText(widget.job, 'url'));
    final isCompanySite =
        primary.action == 'open_site' ||
        (!canRetry &&
            need != 'check_sent' &&
            !(need == 'answer' && _questions.isNotEmpty));
    final questions = _questions;
    final location = jobText(widget.job, 'location');
    final parsedApplyUri = Uri.tryParse(applyUrl);
    final hasApplyUrl =
        !applyUrl.contains(RegExp(r'\s')) &&
        parsedApplyUri != null &&
        const {'http', 'https'}.contains(parsedApplyUri.scheme) &&
        parsedApplyUri.host.isNotEmpty;
    final screenshotWidget = _buildScreenshot(screenshot);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text("What's needed", style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 8),
        if (need == 'answer') ...[
          Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(
                Icons.location_on_outlined,
                size: 16,
                color: location.isEmpty
                    ? Theme.of(context).colorScheme.error
                    : null,
              ),
              const SizedBox(width: 6),
              Flexible(
                child: Text(
                  location.isNotEmpty
                      ? location
                      : (hasApplyUrl
                            ? 'Location not listed — open company site to confirm'
                            : 'Location not listed — verify before answering'),
                  style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                    color: location.isEmpty
                        ? Theme.of(context).colorScheme.error
                        : null,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
        ],
        if (widget.job['score'] is num) ...[
          Builder(
            builder: (context) {
              final score = (widget.job['score'] as num).round();
              final band = '${widget.job['fit_band'] ?? (score >= 70 ? 'strong' : score >= 50 ? 'maybe' : 'low')}';
              final label = band == 'strong'
                  ? 'Strong fit · $score'
                  : band == 'maybe'
                  ? 'Maybe · $score'
                  : 'Low fit · $score';
              final color = band == 'strong'
                  ? AppTheme.successOf(context)
                  : band == 'maybe'
                  ? AppTheme.warnOf(context)
                  : AppTheme.errorOf(context);
              return Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: Container(
                  padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                  decoration: BoxDecoration(
                    color: color.withValues(alpha: 0.12),
                    borderRadius: BorderRadius.circular(14),
                  ),
                  child: Text(
                    label,
                    style: TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                      color: color,
                    ),
                  ),
                ),
              );
            },
          ),
        ],
        if (reason.isNotEmpty) ...[
          InfoNotice(message: reason, attention: true),
          const SizedBox(height: 16),
        ],
        if (manualEmployer) ...[
          Text(
            'Check the employer and role on ${() {
              final host = Uri.tryParse(applyUrl)?.host ?? '';
              return host.isEmpty ? 'the company site' : host;
            }()} before applying.',
            style: Theme.of(context).textTheme.bodyMedium,
          ),
          const SizedBox(height: 16),
        ],
        if (retryBlocked.isNotEmpty) ...[
          InfoNotice(message: retryBlocked),
          const SizedBox(height: 16),
        ],
        if (need == 'answer' && questions.isEmpty) ...[
          if (widget.job['can_reopen_form'] == true &&
              retryBlocked.isEmpty &&
              !manualEmployer) ...[
            const InfoNotice(
              message: 'The form timed out before submission. Reopen it to review the question again.',
            ),
            OutlinedButton.icon(
              onPressed: _busy ? null : () => _runAction('retry'),
              icon: const Icon(Icons.refresh),
              label: const Text('Reopen form'),
            ),
          ],
          if (widget.job['can_reopen_form'] != true &&
              !reason.toLowerCase().contains('waited for your answer')) ...[
            const InfoNotice(
              message: 'No question could be read from this form. Open the company site to finish applying.',
            ),
            const SizedBox(height: 12),
          ],
          if (detail.isNotEmpty) ...[
            Text(detail, style: Theme.of(context).textTheme.bodyMedium),
            const SizedBox(height: 16),
          ],
        ],
        if (need == 'answer' && questions.isNotEmpty) ...[
          for (final q in questions) ...[
            Builder(
              builder: (context) {
                final qId = int.tryParse('${q['id'] ?? ''}');
                final questionText = '${q['question'] ?? ''}'.trim().isEmpty
                    ? 'Question'
                    : questionLabel(q);
                final options = _optionsFor(q);
                final items = _multiAnswers[qId];
                return Padding(
                  padding: const EdgeInsets.only(bottom: 14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        questionText,
                        style: Theme.of(context).textTheme.titleSmall,
                      ),
                      const SizedBox(height: 8),
                      if (qId != null && items != null && options.isNotEmpty)
                        MultiSelectChipGroup(
                          options: options,
                          selected: items,
                          enabled: !_busy,
                          onChanged: (value) =>
                              setState(() => _multiAnswers[qId] = value),
                        )
                      else if (options.isNotEmpty && qId != null)
                        Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          children: [
                            for (final option in options)
                              ChoiceChip(
                                label: Text(option),
                                selected: _chipAnswers[qId] == option,
                                onSelected: _busy
                                    ? null
                                    : (isSelected) => setState(() {
                                        _chipAnswers[qId] = isSelected
                                            ? option
                                            : '';
                                      }),
                              ),
                          ],
                        )
                      else if (qId != null && items != null)
                        MultiItemChipField(
                          items: items,
                          controller: _controllers[qId]!,
                          enabled: !_busy,
                          onChanged: (value) =>
                              setState(() => _multiAnswers[qId] = value),
                        )
                      else
                        TextField(
                          key: qId != null
                              ? ValueKey('review-question-answer-$qId')
                              : null,
                          controller: qId != null ? _controllers[qId] : null,
                          enabled: !_busy,
                          minLines: 1,
                          maxLines: 3,
                          decoration: const InputDecoration(
                            hintText: 'Type your answer',
                          ),
                        ),
                    ],
                  ),
                );
              },
            ),
          ],
          Text(
            answerScopeSummary(questions, widget.job),
            style: Theme.of(context).textTheme.bodySmall,
          ),
          const SizedBox(height: 12),
          if (canRetry)
            FilledButton.icon(
              onPressed: _busy
                  ? null
                  : () => _runAction('retry', saveAnswers: true),
              icon: const Icon(Icons.save_outlined),
              label: const Text('Save and apply'),
            )
          else
            FilledButton.tonalIcon(
              onPressed: _busy ? null : _saveAnswersOnly,
              icon: const Icon(Icons.save_outlined),
              label: const Text('Save answers'),
            ),
          const SizedBox(height: 12),
        ],
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            if (isCompanySite) ...[
              if (_confirmingCompanySite) ...[
                FilledButton(
                  onPressed: _busy ? null : () => _runAction('mark_applied'),
                  child: const Text('I applied'),
                ),
                OutlinedButton(
                  onPressed: _busy
                      ? null
                      : () => setState(() => _confirmingCompanySite = false),
                  child: const Text('Not yet'),
                ),
              ] else ...[
                if (hasApplyUrl && jobId(widget.job) != null)
                  FilledButton.icon(
                    key: ValueKey('review-copilot-${jobId(widget.job)}'),
                    onPressed: _busy
                        ? null
                        : () => context.push(
                            '/copilot',
                            extra: {
                              'job_id': jobId(widget.job),
                              'task_id': (widget.job['task_id'] as num?)?.toInt(),
                              'url': applyUrl,
                              'title': jobText(widget.job, 'title'),
                              'company': jobText(widget.job, 'company'),
                            },
                          ),
                    icon: const Icon(Icons.auto_fix_high_rounded, size: 18),
                    label: const Text('Open & Autofill'),
                  ),
                OutlinedButton.icon(
                  onPressed: _busy ? null : () => _openCompanySite(applyUrl),
                  icon: const Icon(Icons.open_in_new_rounded, size: 18),
                  label: const Text('Open company site'),
                ),
                if (canRetryCompanySite(widget.job))
                  OutlinedButton.icon(
                    onPressed: _busy ? null : () => _runAction('retry'),
                    icon: const Icon(Icons.refresh_rounded, size: 18),
                    label: const Text('Retry'),
                  ),
                OutlinedButton(
                  onPressed: _busy ? null : () => _runAction('skip'),
                  child: const Text('Skip job'),
                ),
              ],
            ] else if (need == 'check_sent') ...[
              FilledButton.icon(
                onPressed: _busy ? null : _checkEmails,
                icon: const Icon(Icons.mark_email_read_outlined, size: 18),
                label: const Text('Check email'),
              ),
              if (_emailNotFound)
                OutlinedButton.icon(
                  onPressed: _busy ? null : _retryAfterEmailNotFound,
                  icon: const Icon(Icons.refresh_rounded, size: 18),
                  label: const Text('Retry applying'),
                ),
              OutlinedButton(
                onPressed: _busy ? null : () => _runAction('not_applied'),
                child: const Text('Not sent'),
              ),
            ] else if (need == 'answer' && questions.isNotEmpty) ...[
              OutlinedButton(
                onPressed: _busy ? null : () => _runAction('skip'),
                child: const Text('Skip job'),
              ),
            ] else if (canRetry) ...[
              FilledButton.icon(
                onPressed: _busy ? null : () => _runAction('retry'),
                icon: const Icon(Icons.refresh_rounded, size: 18),
                label: const Text('Retry'),
              ),
              OutlinedButton(
                onPressed: _busy ? null : () => _runAction('skip'),
                child: const Text('Skip job'),
              ),
            ] else ...[
              OutlinedButton(
                onPressed: _busy ? null : () => _runAction('skip'),
                child: const Text('Skip job'),
              ),
            ],
          ],
        ),
        if ((detail.isNotEmpty && !(need == 'answer' && questions.isEmpty)) ||
            screenshotWidget != null) ...[
          const SizedBox(height: 12),
          ExpansionTile(
            tilePadding: EdgeInsets.zero,
            title: const Text('Details'),
            childrenPadding: const EdgeInsets.only(bottom: 12),
            children: [
              if (detail.isNotEmpty && !(need == 'answer' && questions.isEmpty))
                Align(
                  alignment: Alignment.centerLeft,
                  child: Text(
                    detail,
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                ),
              if (detail.isNotEmpty &&
                  !(need == 'answer' && questions.isEmpty) &&
                  screenshotWidget != null)
                const SizedBox(height: 12),
              ?screenshotWidget,
            ],
          ),
        ],
      ],
    );
  }
}
