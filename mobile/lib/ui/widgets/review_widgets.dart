import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../models/application_launch.dart';
import '../../state/decisions.dart';
import '../../state/providers.dart';
import '../theme.dart';
import 'common.dart';
import 'conversion.dart';
import 'decision_widgets.dart';
import 'job_widgets.dart';
import 'lucide_icon.dart';
import 'multi_item_input.dart';
import 'nextrole.dart';

final reviewProvider = FutureProvider.autoDispose<Map<String, dynamic>>(
  (ref) => requireClient(ref).review(),
);

/// Every form question without an answer, the same number on Home and in the
/// Jobs list. Null until the list has loaded, or when it did not. A question a
/// form waits for right now is not one of them: it stands above as a request,
/// and newer servers put it in both lists.
int? openQuestionCount(WidgetRef ref) => ref
    .watch(pendingQuestionsProvider)
    .value
    ?.where(
      (q) =>
          q['attention_id'] == null && '${q['answer'] ?? ''}'.trim().isEmpty,
    )
    .length;

/// Single source of truth for "N jobs need you" on Home, Jobs tab and nav dot.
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
            '${jobText(job, 'title')}, ${jobText(job, 'company')} (#${jobId(job)})',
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

/// One sentence telling the user exactly where the answers below are saved, or
/// will be: before the server has them it never says "Saved".
String answerScopeSummary(
  List<Map<String, dynamic>> questions,
  Map<String, dynamic> job, {
  bool saved = false,
}) {
  final verb = saved ? 'Saved' : 'Will be saved';
  final mixed =
      'Each answer ${saved ? 'is' : 'will be'} saved only for its matching company, country, or general field.';
  if (questions.isEmpty || !questions.every((q) => q.containsKey('scope'))) {
    return mixed;
  }
  final scopes = [for (final q in questions) '${q['scope'] ?? ''}'.trim()];
  final company = jobText(job, 'company', 'this company');
  if (scopes.every((s) => s.isEmpty)) {
    return '$verb for every later form that asks the same thing.';
  }
  if (scopes.any((s) => s.isEmpty) || scopes.toSet().length != 1) return mixed;
  if (scopes.first.endsWith('@__unknown_location__')) {
    return '$verb for $company only — location unknown, so this answer will not be reused on other countries.';
  }
  final scope = scopes.first;
  if (scope.contains('@')) {
    final qCompany = '${questions.first['company'] ?? ''}'.trim();
    final label = questionScopeLabel({
      'scope': scope,
      'company': qCompany.isNotEmpty ? qCompany : jobText(job, 'company'),
    });
    return '$verb only for $label.';
  }
  if (scope == '__unknown_company__') return mixed;
  return '$verb only for $company (not shared with other companies).';
}

String reviewNeedLabel(String need) => switch (need) {
  'answer' => 'Answer questions',
  'check_sent' => 'Check if it was sent',
  'naukri_phone' => 'Apply on Naukri',
  'indeed_phone' => 'Apply on Indeed',
  'company_site' => 'Apply on company site',
  'human_check' => 'Human check',
  'sign_in' => 'Sign in',
  'error' => 'Something went wrong',
  _ => need.replaceAll('_', ' '),
};

String retryBlockedReason(Map<String, dynamic> job) {
  final after = DateTime.tryParse(jobText(job, 'retry_after'));
  if (after != null && !after.isAfter(DateTime.now())) return '';
  return jobText(job, 'retry_blocked_reason');
}

/// Questions the form still needed when it stopped before anything was sent.
List<String> missingAnswers(Map<String, dynamic> job) => [
  if (job['not_sent'] == true)
    for (final item in job['missing'] as List? ?? const [])
      if ('$item'.trim().isNotEmpty) '$item'.trim(),
];

/// The site a link opens, as the owner knows it.
String pageHost(String url) =>
    (Uri.tryParse(url)?.host ?? '').replaceFirst('www.', '');

/// B46: a no-form, account-needed or human-check result repeats the same stop when retried; the owner finishes it
/// on the site, so it has no Retry.
bool reviewCanRetry(Map<String, dynamic> job) =>
    !const {
      'open_site',
      'solve_on_site',
    }.contains('${jobDisplay(job)?['action'] ?? ''}') &&
    jobPrimaryAction(job).action != 'open_site' &&
    otherListing(job) == null &&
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
    otherListing(job) == null &&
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

String formatReviewActionResult(Map<String, dynamic> result, {String? action}) {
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
  // After Skip, "skipped" would say the opposite of what happened.
  final word = action == 'skip' ? 'not skipped' : 'skipped';
  final skippedText = reasons.isEmpty
      ? '${skipped.length} $word'
      : '${skipped.length} $word: $reasons';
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

/// The parts of one job's sheet: [body] in the card that scrolls, then at the
/// foot [note], the only filled button [main] and the quiet [second] one.
typedef ReviewParts = ({
  List<Widget> body,
  Widget? note,
  Widget? main,
  Widget? second,
});

typedef ReviewLayout = Widget Function(BuildContext context, ReviewParts parts);

/// All parts under each other, where there is no foot to pin them to.
Widget reviewColumn(BuildContext context, ReviewParts parts) => Column(
  crossAxisAlignment: CrossAxisAlignment.stretch,
  spacing: s8,
  children: [...parts.body, ?parts.note, ?parts.main, ?parts.second],
);

class ReviewWhatsNeededSection extends ConsumerStatefulWidget {
  const ReviewWhatsNeededSection({
    super.key,
    required this.job,
    required this.onActionDone,
    this.messenger,
    this.router,
    this.layout = reviewColumn,
  });

  /// Where the parts go. The answers live here, so they stay in place when the
  /// parts are laid out again.
  final ReviewLayout layout;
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

  /// The words each answer above was given to.
  final Map<int, String> _asked = {};
  bool _busy = false;
  bool _confirmingNaukri = false;
  bool _confirmingCompanySite = false;
  bool _emailNotFound = false;

  /// Questions the server has the answer of since this sheet is open. What the
  /// job says about missing answers is older than that.
  final Set<int> _saved = {};
  final Map<int, String> _sent = {};
  Timer? _retryTimer;

  late final _drafts = ref.read(answerDraftsProvider);

  /// The questions of this job. One that offers a saved answer is shown as the
  /// Questions page shows it, with its Yes and No: the server reads the answer
  /// as a reply to exactly that.
  List<Map<String, dynamic>> get _questions {
    final offered = {
      for (final q
          in ref.read(pendingQuestionsProvider).value ??
              const <Map<String, dynamic>>[])
        if (q['suggestion'] is Map) '${q['id']}': q,
    };
    return [
      for (final q in editableQuestions(widget.job))
        if (offered['${q['id']}'] case final shown?
            when '${q['answer'] ?? ''}'.isEmpty)
          {...q, 'question': shown['question'], 'options': shown['options']}
        else
          q,
    ];
  }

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
      // The same number can ask something else after a refresh.
      final words = '${q['question']} $options';
      if (_asked[id] case final before? when before != words) {
        _controllers.remove(id)?.dispose();
        _chipAnswers.remove(id);
        _multiAnswers.remove(id);
      }
      _asked[id] = words;
      final draft = _drafts.read('review', id, words);
      final multiple = options.isEmpty
          ? isChipListQuestion(q)
          : q['multi'] == true || q['qtype'] == 'checkbox_group';
      if (multiple) {
        _multiAnswers.putIfAbsent(id, () {
          if (draft != null) return [...draft.picked];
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
          // The foot says how many questions are still open.
          () => TextEditingController(
            text: draft?.text ?? (multiple ? '' : existing),
          )..addListener(() => _changed(id)),
        );
      } else {
        _controllers.remove(id)?.dispose();
        if (!multiple) {
          _chipAnswers.putIfAbsent(id, () => draft?.text ?? existing);
        }
      }
    }
  }

  void _changed(int id, [VoidCallback? change]) {
    if (!mounted) return;
    setState(() {
      change?.call();
      // Moving the cursor is no new answer.
      if (_sent[id] != _answerFor(id)) _saved.remove(id);
    });
    _drafts.write(
      'review',
      id,
      _asked[id],
      AnswerDraft(
        text: _controllers[id]?.text ?? _chipAnswers[id] ?? '',
        picked: _multiAnswers[id] ?? const [],
      ),
    );
  }

  /// Saves every answer given here. Throws when one was not saved, and when a
  /// question is still open after it: then nothing may go on without it.
  Future<int> _saveAnswers() async {
    var saved = 0;
    // The sheet can be closed while the answer is on its way.
    final app = ProviderScope.containerOf(context, listen: false);
    for (final q in _questions) {
      final id = int.tryParse('${q['id'] ?? ''}');
      final answer = id == null ? '' : _answerFor(id);
      if (id == null || answer.isEmpty) continue;
      final closed = await saveFormAnswer(ref, id, answer);
      _drafts.write('review', id, _asked[id], null);
      // Home and the Jobs list count the questions that are still open.
      app.invalidate(pendingQuestionsProvider);
      if (!mounted) return saved;
      if (!closed) {
        ref.invalidate(reviewProvider);
        setState(() {
          _controllers[id]?.clear();
          _chipAnswers.remove(id);
          _multiAnswers.remove(id);
          _syncAnswerFields();
        });
        throw ApiException(answerStillOpen);
      }
      setState(() {
        _sent[id] = answer;
        _saved.add(id);
      });
      saved++;
    }
    return saved;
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
    try {
      final saved = await _saveAnswers();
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
        await _saveAnswers();
        if (!mounted) return;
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
        // It may have been done: show what the server has now.
        ref.invalidate(reviewProvider);
        ref.invalidate(jobsProvider);
        ref.invalidate(runsProvider);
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

  /// Opens the other listing of this vacancy, the one that holds the application.
  Future<void> _openOtherListing(Map<String, dynamic> other) async {
    final id = jobId(other);
    if (_busy || id == null) return;
    setState(() => _busy = true);
    var job = <String, dynamic>{
      'id': id,
      'title': jobText(other, 'title', 'Job #$id'),
      'company': jobText(other, 'company'),
      'reason': jobText(other, 'message'),
    };
    try {
      final res = await ref.read(clientProvider)?.call('list_jobs', {
        'job_ids': [id],
      });
      final result = res?.result;
      if (res != null && !res.isError && result is Map) {
        final jobs = (result['jobs'] as List? ?? const []).whereType<Map>().map(
          (j) => j.cast<String, dynamic>(),
        );
        job = jobs.where((j) => jobId(j) == id).firstOrNull ?? job;
      }
    } catch (_) {
      // The short version above still says what happened.
    } finally {
      if (mounted) setState(() => _busy = false);
    }
    if (mounted) await showJobDetails(context, job);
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

  /// One thing the owner can do besides the main button.
  Widget _row(String title, String icon, VoidCallback onTap, {Key? key}) =>
      NrListRow(
        key: key,
        title: title,
        icon: icon,
        onTap: () {
          if (!_busy) onTap();
        },
      );

  Widget _skipRow() => _row('Skip this job', 'ban', () => _runAction('skip'));

  Widget _padded(Widget child) => Padding(
    padding: const EdgeInsets.fromLTRB(s16, 0, s16, s16),
    child: child,
  );

  ReviewParts _phoneParts(String url, String platform) => (
    body: [
      SheetBand(
        title: _confirmingNaukri
            ? 'Did you submit this application?'
            : 'Apply on your phone',
        text: _confirmingNaukri
            ? 'Only mark it applied if $platform or the employer confirmed it.'
            : 'Nothing was sent. Open this posting in the $platform app or your browser, then come back to record the result.',
        tone: NrTone.needsYou,
      ),
      if (!_confirmingNaukri) ...[
        _row(
          'I already applied',
          'check',
          () => setState(() => _confirmingNaukri = true),
        ),
        _rowLine(context),
        _row('Copy link', 'copy', () => _copyLink(url, platform)),
        _rowLine(context),
        _skipRow(),
      ],
    ],
    note: null,
    main: _confirmingNaukri
        ? NrButton(
            label: 'Yes, mark applied',
            busy: _busy,
            onPressed: () => _runAction('mark_applied'),
          )
        : NrButton(
            label: 'Open in $platform',
            icon: 'external-link',
            busy: _busy,
            onPressed: () => _openNaukri(url),
          ),
    second: _confirmingNaukri
        ? NrButton(
            label: 'Not yet',
            kind: NrButtonKind.plain,
            onPressed: _busy
                ? null
                : () => setState(() => _confirmingNaukri = false),
          )
        : null,
  );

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
      final notSentRes = await client.reviewAction('not_applied', [
        id,
      ], taskIds: attempts);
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
    borderRadius: BorderRadius.circular(AppTheme.radiusTile),
    child: ConstrainedBox(
      constraints: const BoxConstraints(maxHeight: 220),
      child: child,
    ),
  );

  /// What the owner can do next: the main button, then the other ways as rows.
  /// With [answering] the main button is already "Save and apply".
  ({Widget? main, Widget? second, List<Widget> rows}) _actions({
    required String need,
    required bool isCompanySite,
    required bool canRetry,
    required bool hasApplyUrl,
    required String applyUrl,
    required String employerHost,
    required bool answering,
  }) {
    final job = widget.job;
    final other = otherListing(job);
    if (other != null) {
      return (
        main: NrButton(
          label: 'View the other listing',
          busy: _busy,
          onPressed: () => _openOtherListing(other),
        ),
        second: null,
        rows: [_skipRow()],
      );
    }
    if (isCompanySite) {
      if (_confirmingCompanySite) {
        return (
          main: NrButton(
            label: 'I applied',
            busy: _busy,
            onPressed: () => _runAction('mark_applied'),
          ),
          second: NrButton(
            label: 'Not yet',
            kind: NrButtonKind.plain,
            onPressed: _busy
                ? null
                : () => setState(() => _confirmingCompanySite = false),
          ),
          rows: const [],
        );
      }
      final canFill = hasApplyUrl && jobId(job) != null;
      final fillKey = ValueKey('review-copilot-${jobId(job)}');
      final fillLabel = employerHost.isEmpty
          ? 'Open and autofill'
          : 'Autofill on $employerHost';
      void fill() => context.push(
        '/copilot',
        extra: {
          'job_id': jobId(job),
          'task_id': (job['task_id'] as num?)?.toInt(),
          'url': applyUrl,
          'title': jobText(job, 'title'),
          'company': jobText(job, 'company'),
        },
      );
      final openLabel = employerHost.isEmpty
          ? 'Open company site'
          : 'Open $employerHost';
      final board = jobText(job, 'board_url');
      return (
        main: canFill
            ? NrButton(
                key: fillKey,
                label: fillLabel,
                icon: 'square-pen',
                busy: _busy,
                onPressed: fill,
              )
            : NrButton(
                label: openLabel,
                icon: 'external-link',
                busy: _busy,
                onPressed: () => _openCompanySite(applyUrl),
              ),
        second: null,
        rows: [
          if (canFill && answering)
            _row(fillLabel, 'square-pen', fill, key: fillKey),
          if (canFill || answering)
            _row(openLabel, 'external-link', () => _openCompanySite(applyUrl)),
          if (employerHost.isNotEmpty && board.isNotEmpty)
            _row(
              'See the posting on ${pageHost(board)}',
              'globe',
              () => openJobPosting(context, board),
            ),
          if (canRetryCompanySite(job))
            _row('Retry', 'refresh-cw', () => _runAction('retry')),
          if (!answering) _skipRow(),
        ],
      );
    }
    if (need == 'check_sent') {
      return (
        main: NrButton(
          label: 'Check email',
          icon: 'mail',
          // The question about the mail has the filled button.
          kind: asksAboutReceipt(job, ref.read(refusedReceiptsProvider))
              ? NrButtonKind.tonal
              : NrButtonKind.primary,
          busy: _busy,
          onPressed: _checkEmails,
        ),
        second: null,
        rows: [
          if (_emailNotFound)
            _row('Retry applying', 'refresh-cw', _retryAfterEmailNotFound),
          _row('Not sent', 'x', () => _runAction('not_applied')),
        ],
      );
    }
    return (
      main: canRetry
          ? NrButton(
              label: 'Retry',
              icon: 'refresh-cw',
              busy: _busy,
              onPressed: () => _runAction('retry'),
            )
          : null,
      second: null,
      rows: [if (!answering) _skipRow()],
    );
  }

  /// Why the job stopped is written once, in one band with every line that
  /// belongs to it.
  List<Widget> _stopped(
    BuildContext context, {
    required String need,
    required String reason,
    required String detail,
    required String applyUrl,
    required bool duplicate,
    required bool confirming,
  }) {
    final job = widget.job;
    final missing = missingAnswers(job);
    final retryBlocked = retryBlockedReason(job);
    final manualEmployer = job['manual_employer_link'] == true;
    final noQuestions = need == 'answer' && !duplicate;
    final canReopen =
        noQuestions &&
        job['can_reopen_form'] == true &&
        retryBlocked.isEmpty &&
        !manualEmployer;
    final unreadable =
        noQuestions &&
        job['can_reopen_form'] != true &&
        missing.isEmpty &&
        !reason.toLowerCase().contains('waited for your answer');
    final host = pageHost(applyUrl);
    final notes = [
      if (manualEmployer && !duplicate)
        'Check the employer and role on ${host.isEmpty ? 'the company site' : host} before applying.',
      retryBlocked,
      if (canReopen) 'The form timed out before submission. Reopen it to review the question again.',
      if (unreadable) 'No question could be read from this form. Open the company site to finish applying.',
      if (noQuestions) detail,
    ].where((s) => s.isNotEmpty);
    return [
      SheetBand(
        title: confirming
            ? 'Did you send this application?'
            : applicationLabel(job),
        text: confirming ? '' : reason,
        tone: need == 'error' && !confirming ? NrTone.danger : NrTone.needsYou,
        children: confirming
            ? const []
            : [
                if (!duplicate)
                  for (final question in missing)
                    Text('• $question', style: nrType(context, NrType.text)),
                for (final note in notes)
                  Text(note, style: nrType(context, NrType.text)),
              ],
      ),
      if (canReopen && !confirming)
        _row('Reopen form', 'refresh-cw', () => _runAction('retry')),
    ];
  }

  Widget _details(String detail, Widget? screenshot) => NrDisclosure(
    title: 'Details',
    icon: 'file-text',
    childrenPadding: const EdgeInsets.fromLTRB(s16, 0, s16, s16),
    children: [
      if (detail.isNotEmpty)
        Align(
          alignment: Alignment.centerLeft,
          child: Text(detail, style: nrType(context, NrType.small)),
        ),
      if (detail.isNotEmpty && screenshot != null) const SizedBox(height: s16),
      ?screenshot,
    ],
  );

  Widget _rowLine(BuildContext context) =>
      Divider(indent: nrVeryLargeText(context) ? s16 : 72, endIndent: s16);

  static bool _countsMissing(String reason) =>
      RegExp(r'^Not sent: \d+ answers? missing\.$').hasMatch(reason);

  static bool _countOnly(String reason, int count) =>
      count > 0 &&
      RegExp('^The bot needs $count answers? to finish this form\\.\$')
          .hasMatch(reason);

  Widget _question(BuildContext context, Map<String, dynamic> q) {
    final id = int.tryParse('${q['id'] ?? ''}');
    final options = _optionsFor(q);
    final items = _multiAnswers[id];
    final Widget field;
    if (id != null && items != null) {
      void changed(List<String> value) =>
          _changed(id, () => _multiAnswers[id] = value);
      field = options.isNotEmpty
          ? MultiSelectChipGroup(
              options: options,
              selected: items,
              enabled: !_busy,
              onChanged: changed,
            )
          : MultiItemChipField(
              items: items,
              controller: _controllers[id]!,
              enabled: !_busy,
              onChanged: changed,
            );
    } else if (id != null && options.isNotEmpty) {
      field = NrChoiceGrid<String>(
        choices: [for (final option in options) NrChoice(option, option)],
        selected: {_chipAnswers[id] ?? ''},
        onSelected: _busy
            ? null
            : (option) => _changed(
                id,
                () =>
                    _chipAnswers[id] = _chipAnswers[id] == option ? '' : option,
              ),
      );
    } else {
      field = TextField(
        key: id != null ? ValueKey('review-question-answer-$id') : null,
        controller: id != null ? _controllers[id] : null,
        enabled: !_busy,
        minLines: 1,
        maxLines: 3,
        decoration: const InputDecoration(hintText: 'Type your answer'),
      );
    }
    return Padding(
      padding: const EdgeInsets.fromLTRB(s16, 0, s16, s24),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: s16,
        children: [
          Text(
            '${q['question'] ?? ''}'.trim().isEmpty
                ? 'Question'
                : questionLabel(q),
            style: nrType(context, NrType.title),
          ),
          field,
        ],
      ),
    );
  }

  /// The questions of the form, the warning about an unknown place first.
  List<Widget> _askedBlock(
    BuildContext context, {
    required List<Map<String, dynamic>> questions,
    required int open,
    required String reason,
    required bool hasApplyUrl,
  }) {
    final c = NrColors.of(context);
    final small = nrType(context, NrType.small);
    // Orange says "needs you": it goes when every question has its answer.
    final asks = open > 0 ? c.needsYouText : c.text2;
    final n = questions.length;
    final missing = missingAnswers(widget.job);
    final retryBlocked = retryBlockedReason(widget.job);
    Widget line(String icon, InlineSpan text, Color color) => Padding(
      padding: const EdgeInsets.fromLTRB(s16, 0, s16, s16),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: s8,
        children: [
          LucideIcon(icon, size: s16, color: color),
          Expanded(child: Text.rich(text, style: small)),
        ],
      ),
    );
    return [
      const SizedBox(height: s16),
      line(
        'message-circle',
        TextSpan(
          children: [
            TextSpan(
              text: '$n question${n == 1 ? '' : 's'}.',
              style: nrType(context, NrType.small, strong: true, color: asks),
            ),
            const TextSpan(text: ' We never guess your answers.'),
          ],
        ),
        asks,
      ),
      if (jobText(widget.job, 'location').isEmpty)
        line(
          'map-pin',
          TextSpan(
            text: hasApplyUrl
                ? 'Location not listed — open company site to confirm'
                : 'Location not listed — verify before answering',
            style: TextStyle(color: c.needsYouText),
          ),
          c.needsYouText,
        ),
      if (_saved.isEmpty && missing.length > n)
        _padded(
          Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              for (final question in missing) Text('• $question', style: small),
            ],
          ),
        ),
      if (retryBlocked.isNotEmpty) _padded(InfoNotice(message: retryBlocked)),
      for (final q in questions) _question(context, q),
      // Under the questions: they come first, also with very large text.
      if (reason.isNotEmpty) _padded(Text(reason, style: small)),
    ];
  }

  @override
  Widget build(BuildContext context) {
    if (editableQuestions(widget.job).isNotEmpty) {
      ref.listen(pendingQuestionsProvider, (_, next) {
        if (next.hasValue) setState(_syncAnswerFields);
      });
    }
    final refused = ref.watch(refusedReceiptsProvider);
    final job = withoutRefusedReceipt(widget.job, refused);
    final phoneUrl = phoneHandoffUrl(job);
    if (phoneUrl != null && otherListing(job) == null) {
      return widget.layout(
        context,
        _phoneParts(phoneUrl, phoneHandoffPlatform(job)),
      );
    }
    final need = jobText(job, 'need');
    final rawReason = jobText(job, 'reason');
    // The line above the questions already says this.
    final reason =
        need == 'answer' &&
            (rawReason.toLowerCase() ==
                    'the bot needs your answers to finish this form.' ||
                _countOnly(rawReason, _questions.length))
        ? ''
        : rawReason;
    final detail = jobText(job, 'detail');
    final manualEmployer = job['manual_employer_link'] == true;
    final canRetry = !manualEmployer && reviewCanRetry(job);
    final primary = jobPrimaryAction(job);
    // The employer page the server found comes before the board posting.
    final employerUrl = jobText(job, 'employer_url');
    final applyUrl = employerUrl.isNotEmpty
        ? employerUrl
        : primary.url.isNotEmpty
        ? primary.url
        : jobText(job, 'apply_url', jobText(job, 'url'));
    final duplicate = otherListing(job) != null;
    final isCompanySite =
        primary.action == 'open_site' ||
        (!canRetry &&
            need != 'check_sent' &&
            !(need == 'answer' && _questions.isNotEmpty));
    final questions = duplicate ? const <Map<String, dynamic>>[] : _questions;
    final ids = questions.map((q) => int.tryParse('${q['id'] ?? ''}')).nonNulls;
    final allSaved = ids.isNotEmpty && ids.every(_saved.contains);
    final parsedApplyUri = Uri.tryParse(applyUrl);
    final hasApplyUrl =
        !applyUrl.contains(RegExp(r'\s')) &&
        parsedApplyUri != null &&
        const {'http', 'https'}.contains(parsedApplyUri.scheme) &&
        parsedApplyUri.host.isNotEmpty;
    final screenshot = _buildScreenshot(job['screenshot']?.toString() ?? '');

    final answering = need == 'answer' && questions.isNotEmpty;
    final actions = _actions(
      need: need,
      isCompanySite: isCompanySite,
      canRetry: canRetry,
      hasApplyUrl: hasApplyUrl,
      applyUrl: applyUrl,
      employerHost: employerUrl.isEmpty ? '' : pageHost(employerUrl),
      answering: answering,
    );
    final confirming = isCompanySite && _confirmingCompanySite && !duplicate;
    final showDetail = detail.isNotEmpty && !(need == 'answer' && !answering);
    final asked = ids.length;
    final open = ids.where((id) => _answerFor(id).isEmpty).length;
    Widget note(int open) => Text.rich(
      TextSpan(
        children: [
          if (open > 0)
            TextSpan(
              text: '$open question${open == 1 ? '' : 's'} still open. ',
              style: nrType(
                context,
                NrType.small,
                strong: true,
                color: NrColors.of(context).needsYouText,
              ),
            ),
          TextSpan(text: answerScopeSummary(questions, job, saved: allSaved)),
        ],
      ),
      textAlign: nrVeryLargeText(context) ? null : TextAlign.center,
      style: nrType(context, NrType.small),
    );
    final asking = answering && !confirming;
    return widget.layout(context, (
      body: [
        if (asking)
          ..._askedBlock(
            context,
            questions: questions,
            open: open,
            // The job was read before these answers were saved.
            reason: allSaved
                ? canRetry
                      ? 'Your answers are saved. Nothing was sent yet. Tap Save and apply to go on.'
                      : 'Your answers are saved. Nothing was sent yet.'
                : _saved.isNotEmpty && _countsMissing(reason)
                ? ''
                : reason,
            hasApplyUrl: hasApplyUrl,
          )
        else if (asksAboutReceipt(job, refused) && !duplicate)
          Padding(
            padding: const EdgeInsets.fromLTRB(s16, s16, s16, s8),
            child: ReceiptQuestion(
              job: job,
              showJob: false,
              messenger: widget.messenger,
              onAnswered: widget.onActionDone,
            ),
          )
        else
          ..._stopped(
            context,
            need: need,
            reason: reason,
            detail: detail,
            applyUrl: applyUrl,
            duplicate: duplicate,
            confirming: confirming,
          ),
        for (final (i, row) in [
          ...actions.rows,
          if (showDetail || screenshot != null)
            _details(showDetail ? detail : '', screenshot),
        ].indexed) ...[if (i > 0) _rowLine(context), row],
      ],
      note: asking
          ? Stack(
              alignment: Alignment.topCenter,
              children: [
                // Keeps the room of the longer line. The sheet would shrink
                // on the last answer and move the buttons under the finger.
                if (open < asked)
                  Visibility(
                    visible: false,
                    maintainSize: true,
                    maintainAnimation: true,
                    maintainState: true,
                    child: note(asked),
                  ),
                note(open),
              ],
            )
          : null,
      main: asking && allSaved && !canRetry
          ? NrButton(label: 'Done', busy: _busy, onPressed: widget.onActionDone)
          : asking
          ? NrButton(
              label: canRetry ? 'Save and apply' : 'Save answers',
              kind: open > 0
                  ? NrButtonKind.primaryOutlined
                  : NrButtonKind.primary,
              busy: _busy,
              onPressed: canRetry
                  ? () => _runAction('retry', saveAnswers: true)
                  : _saveAnswersOnly,
            )
          : actions.main,
      second: asking
          ? NrButton(
              label: 'Skip this job',
              kind: NrButtonKind.plain,
              onPressed: _busy ? null : () => _runAction('skip'),
            )
          : actions.second,
    ));
  }
}
