import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/attention_banner.dart';
import '../widgets/common.dart';
import '../widgets/job_widgets.dart' show openJobPosting;
import '../widgets/lucide_icon.dart';
import '../widgets/multi_item_input.dart';
import '../widgets/nextrole.dart';
import '../widgets/review_widgets.dart' show questionScopeLabel, reviewProvider;
import 'tool_run_screen.dart' show requireClientFrom;

/// Every question that waits for the owner: first those a form waits for right
/// now, then the ones that stopped an application, the exact list behind
/// Home's "N pending" counts.
class PendingQuestionsScreen extends ConsumerStatefulWidget {
  const PendingQuestionsScreen({super.key, this.attentionId});

  /// The live request an alert was about.
  final int? attentionId;

  @override
  ConsumerState<PendingQuestionsScreen> createState() =>
      _PendingQuestionsScreenState();
}

class _PendingQuestionsScreenState
    extends ConsumerState<PendingQuestionsScreen> {
  /// The request of the alert was here. When it goes, the owner answered it.
  bool _shown = false;

  Future<void> _refresh() async {
    ref.invalidate(attentionProvider);
    ref.invalidate(pendingQuestionsProvider);
    await ref
        .read(pendingQuestionsProvider.future)
        .then<void>((_) {}, onError: (_) {});
  }

  /// The question a form waits for can also be in the saved list. It is shown
  /// once, where it can still reach the form.
  static bool _sameQuestion(Map<String, dynamic> live, Map<String, dynamic> q) {
    // Newer servers put the live ones in both lists.
    if (q['attention_id'] case final id?) return id == live['id'];
    String plain(Object? v) =>
        '${v ?? ''}'.toLowerCase().replaceAll(RegExp(r'[\s*:?]+'), ' ').trim();
    final key = '${live['qkey'] ?? ''}'.trim();
    final asked = plain(key.isEmpty ? live['reason'] : key);
    final employer = plain('${live['job'] ?? ''}'.split(' @ ').last);
    return asked.isNotEmpty &&
        asked == plain(q['original_question'] ?? q['question']) &&
        ('${q['scope'] ?? ''}'.isEmpty || employer == plain(q['company']));
  }

  @override
  Widget build(BuildContext context) {
    final questions = ref.watch(pendingQuestionsProvider);
    final attention = ref.watch(attentionProvider);
    final live = [
      for (final r in attention.value ?? const <Map<String, dynamic>>[])
        if (r['needs_value'] == true) r,
    ];
    // After a refused access code nothing works until the code is right.
    final loaded = questions.hasError && !questions.keepsOldValue
        ? null
        : questions.value;
    final items = loaded
        ?.where((q) => !live.any((r) => _sameQuestion(r, q)))
        .toList();
    final total = live.length + (items?.length ?? 0);
    final asked = widget.attentionId;
    if (live.any((r) => r['id'] == asked)) _shown = true;
    final closed =
        asked != null &&
        !_shown &&
        attention.hasValue &&
        !attention.isLoading &&
        !attention.hasError;
    void again() {
      ref.invalidate(attentionProvider);
      ref.invalidate(pendingQuestionsProvider);
    }

    return Scaffold(
      body: NrPage(
        header: NrHeader(
          title: 'Questions',
          actions: [
            NrIconButton(
              key: const ValueKey('questions-refresh'),
              icon: 'refresh-cw',
              tooltip: 'Refresh',
              onPressed: again,
            ),
          ],
        ),
        onRefresh: _refresh,
        children: [
          if (closed)
            const Padding(
              key: ValueKey('questions-alert-closed'),
              padding: EdgeInsets.only(bottom: nrBlockGap),
              child: InfoNotice(
                message: 'The question from this alert is closed. It was answered or skipped, or its time ran out.',
              ),
            ),
          // One error is enough when nothing at all could be loaded.
          if (!questions.hasError || items != null || !attention.hasError)
            AttentionBanner(
              key: const ValueKey('questions-live'),
              answersOnly: true,
              firstId: asked,
            ),
          if (questions.hasError && items != null)
            Padding(
              key: const ValueKey('questions-old'),
              padding: const EdgeInsets.only(bottom: s8),
              child: NrPartError(staleListNote, onRetry: again),
            ),
          if (questions.hasError && items == null)
            ErrorPanel(error: questions.error!, onRetry: again)
          else if (items == null ||
              (total == 0 && !attention.hasValue && !attention.hasError))
            const NrSkeletonList(leading: false, padding: EdgeInsets.zero)
          else if (total == 0 && attention.hasError)
            const SizedBox.shrink() // The card above says what is not known.
          else if (total == 0)
            NrEmpty(
              kind: NrIllustrationKind.done,
              title: 'All caught up',
              message: 'No form is waiting for an answer right now.',
              actionKey: const ValueKey('questions-back'),
              actionLabel: 'Back to Jobs',
              onAction: () => context.go('/jobs'),
            )
          else if (items.isNotEmpty) ...[
            Semantics(
              header: true,
              child: Text(
                '${items.length} question${items.length == 1 ? '' : 's'} to answer',
                key: const ValueKey('questions-count'),
                style: nrType(
                  context,
                  NrType.text,
                  strong: true,
                  color: AppTheme.warnOf(context),
                ),
              ),
            ),
            const SizedBox(height: s4),
            Text(
              'Answer once. Your answer is reused only for the company or country shown, or everywhere when it says All companies.',
              style: nrType(
                context,
                NrType.small,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
            for (final q in items)
              Padding(
                key: ValueKey('question-card-${q['id']}'),
                padding: const EdgeInsets.only(top: nrBlockGap),
                child: _QuestionCard(
                  key: ValueKey('pending-question-${q['id']}'),
                  question: q,
                ),
              ),
          ],
        ],
      ),
    );
  }
}

class _QuestionCard extends ConsumerStatefulWidget {
  const _QuestionCard({super.key, required this.question});
  final Map<String, dynamic> question;

  @override
  ConsumerState<_QuestionCard> createState() => _QuestionCardState();
}

class _QuestionCardState extends ConsumerState<_QuestionCard> {
  final _controller = TextEditingController();
  final _country = TextEditingController();
  final _selected = <String>{};
  List<String> _chipItems = [];
  bool get _isChipList =>
      _options.isEmpty && isChipListQuestion(widget.question);
  bool get _needsCountry => widget.question['requires_country'] == true;
  bool get _isMulti =>
      widget.question['multi'] == true ||
      widget.question['qtype'] == 'checkbox_group';
  bool _saving = false;
  late final _drafts = ref.read(answerDraftsProvider);

  /// The owner wants to type instead of picking one of the offered answers.
  bool _typing = false;

  @override
  void initState() {
    super.initState();
    if (_isChipList) {
      _chipItems = parseMultiItems('${widget.question['answer'] ?? ''}');
    }
    final draft = _drafts.read(
      'question',
      widget.question['id'],
      widget.question['question'],
    );
    if (draft != null) {
      _controller.text = draft.text;
      _country.text = draft.country;
      if (_isChipList) {
        _chipItems = [...draft.picked];
      } else {
        _selected.addAll(draft.picked.where(_options.contains));
      }
      _typing = draft.text.isNotEmpty && !_options.contains(draft.text);
    }
    _controller.addListener(_changed);
    _country.addListener(_changed);
  }

  /// Another question under the same number, as after a No to a suggested
  /// answer: what was chosen for the old words is no answer to the new ones.
  @override
  void didUpdateWidget(_QuestionCard old) {
    super.didUpdateWidget(old);
    if ('${old.question['question']}' == '${widget.question['question']}' &&
        '${old.question['options']}' == '${widget.question['options']}') {
      return;
    }
    // Not during the build: the fields tell their listeners.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _clear();
    });
  }

  void _clear() {
    _selected.clear();
    _chipItems = [];
    _typing = false;
    _controller.clear();
    _changed();
  }

  void _changed([VoidCallback? change]) {
    setState(change ?? () {});
    _drafts.write(
      'question',
      widget.question['id'],
      widget.question['question'],
      AnswerDraft(
        text: _controller.text,
        picked: _isChipList ? _chipItems : [..._selected],
        country: _country.text,
      ),
    );
  }

  @override
  void dispose() {
    _controller.dispose();
    _country.dispose();
    super.dispose();
  }

  List<String> get _options => [
    for (final o in (widget.question['options'] as List? ?? const []))
      if ('$o'.trim().isNotEmpty) '$o'.trim(),
  ];

  String get _effectiveAnswer {
    if (_isChipList) {
      return encodeMultiItems(_chipItems, pendingText: _controller.text);
    }
    if (_isMulti && _options.isNotEmpty) {
      final ordered = [
        for (final o in _options)
          if (_selected.contains(o)) o,
      ];
      return ordered.isEmpty ? '' : jsonEncode(ordered);
    }
    return _controller.text.trim();
  }

  Future<void> _save() async {
    final answer = _effectiveAnswer;
    final id = widget.question['id'];
    if (answer.isEmpty ||
        id is! int ||
        _saving ||
        (_needsCountry && _country.text.trim().isEmpty)) {
      return;
    }
    setState(() => _saving = true);
    final messenger = ScaffoldMessenger.of(context);
    try {
      final saved = await saveFormAnswer(
        ref,
        id,
        answer,
        country: _needsCountry ? _country.text.trim() : null,
      );
      if (!mounted) return;
      _country.clear();
      _clear();
      ref.invalidate(pendingQuestionsProvider);
      ref.invalidate(memoryVaultProvider);
      ref.invalidate(reviewProvider);
      ref.invalidate(statusProvider);
      messenger.showSnackBar(
        SnackBar(
          content: Text(
            saved
                ? 'Answer saved — reused only for matching forms.'
                : answerStillOpen,
          ),
        ),
      );
    } catch (error) {
      // The list may have changed: the next Save starts from what is true now.
      if (mounted) ref.invalidate(pendingQuestionsProvider);
      messenger.showSnackBar(
        SnackBar(content: Text('Could not save the answer: $error')),
      );
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _remove() async {
    final id = widget.question['id'];
    if (id is! int || _saving) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        scrollable: true,
        title: const Text('Remove question?'),
        content: const Text(
          'Remove this pending question? Use this for a duplicate or leftover row when a country-specific answer already exists.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Remove'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    setState(() => _saving = true);
    final messenger = ScaffoldMessenger.of(context);
    try {
      final removed = await requireClientFrom(ref).deleteFormQuestion(id);
      if (!removed) throw StateError('The server did not remove the question.');
      ref.invalidate(pendingQuestionsProvider);
      ref.invalidate(memoryVaultProvider);
      ref.invalidate(reviewProvider);
      ref.invalidate(statusProvider);
      messenger.showSnackBar(
        const SnackBar(content: Text('Question removed.')),
      );
    } catch (error) {
      messenger.showSnackBar(
        SnackBar(content: Text('Could not remove the question: $error')),
      );
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  /// Strict http(s) URL with a host and no whitespace, else null.
  static Uri? _postingUri(Object? raw) {
    if (raw is! String || raw.isEmpty || raw.contains(RegExp(r'\s'))) {
      return null;
    }
    final uri = Uri.tryParse(raw);
    if (uri == null ||
        !(uri.scheme == 'http' || uri.scheme == 'https') ||
        uri.host.isEmpty) {
      return null;
    }
    return uri;
  }

  @override
  Widget build(BuildContext context) {
    final q = widget.question;
    final postingUri = _postingUri(q['source_job_url']);
    // Without a real posting its name is not shown either.
    final sourceTitle = postingUri == null
        ? ''
        : '${q['source_job_title'] ?? ''}'.trim();
    final id = q['id'];
    final text = '${q['question'] ?? ''}'.trim();
    final group = '${q['context'] ?? ''}'.trim();
    final location = '${q['location'] ?? ''}'.trim();
    final seen = q['seen'] is num ? (q['seen'] as num).toInt() : 0;
    final options = _options;
    final muted = AppTheme.textSecondaryOf(context);
    final quiet = nrType(context, NrType.small, color: muted);
    final where = [
      questionScopeLabel(q),
      if (!_needsCountry && location.isNotEmpty) location,
      if (seen > 1) 'asked on $seen applications',
    ].join(', ');
    const gap = SizedBox(height: s16);
    PopupMenuItem<VoidCallback> action(
      String key,
      String label,
      String icon,
      VoidCallback run, {
      Color? color,
    }) => PopupMenuItem(
      key: ValueKey(key),
      value: run,
      child: Row(
        children: [
          LucideIcon(icon, size: s24, color: color ?? muted),
          const SizedBox(width: s16),
          Flexible(
            child: Text(
              label,
              style: nrType(context, NrType.text, color: color),
            ),
          ),
        ],
      ),
    );
    return NrCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    if (group.isNotEmpty) Text(group, style: quiet),
                    Text(text, style: nrType(context, NrType.title)),
                    const SizedBox(height: s4),
                    Text(where, style: quiet),
                    if (sourceTitle.isNotEmpty) Text(sourceTitle, style: quiet),
                  ],
                ),
              ),
              Transform.translate(
                offset: const Offset(s8, -s8),
                child: PopupMenuButton<VoidCallback>(
                  key: ValueKey('pending-more-$id'),
                  tooltip: 'More for this question',
                  enabled: !_saving,
                  icon: LucideIcon(
                    'ellipsis-vertical',
                    size: s24,
                    color: muted,
                  ),
                  onSelected: (run) => run(),
                  itemBuilder: (_) => [
                    if (postingUri != null)
                      action(
                        'pending-open-$id',
                        'Open posting',
                        'external-link',
                        () => openJobPosting(context, postingUri.toString()),
                      ),
                    action(
                      'pending-remove-$id',
                      'Remove question',
                      'trash-2',
                      _remove,
                      color: AppTheme.errorOf(context),
                    ),
                  ],
                ),
              ),
            ],
          ),
          if (_needsCountry) ...[
            gap,
            Text(
              'Check the posting first. This answer will be used only for this employer in the country you enter.',
              style: nrType(context, NrType.text),
            ),
            gap,
            NrLabelled(
              'Country of employment',
              child: TextField(
                key: ValueKey('pending-country-$id'),
                controller: _country,
                enabled: !_saving,
              ),
            ),
          ],
          gap,
          if (options.isNotEmpty && _isMulti) ...[
            Text('Select one or more', style: quiet),
            const SizedBox(height: s8),
            NrChoiceGrid<String>(
              multi: true,
              choices: [
                for (final o in options)
                  NrChoice(o, o, key: ValueKey('pending-option-$id-$o')),
              ],
              selected: _selected,
              onSelected: _saving
                  ? null
                  : (o) => _changed(() {
                      if (!_selected.remove(o)) _selected.add(o);
                    }),
            ),
          ] else if (_isChipList)
            MultiItemChipField(
              controller: _controller,
              items: _chipItems,
              enabled: !_saving,
              onChanged: (items) => _changed(() => _chipItems = items),
            )
          else ...[
            if (options.isNotEmpty) ...[
              NrChoiceGrid<String>(
                choices: [
                  for (final o in options)
                    NrChoice(o, o, key: ValueKey('pending-option-$id-$o')),
                ],
                selected: {_controller.text.trim()},
                onSelected: _saving
                    ? null
                    : (o) => setState(() {
                        _typing = false;
                        _controller.text = o;
                      }),
              ),
              if (!_typing)
                Align(
                  alignment: Alignment.centerLeft,
                  child: NrLink(
                    'Something else',
                    key: ValueKey('pending-type-$id'),
                    onPressed: _saving
                        ? null
                        : () => setState(() {
                            _typing = true;
                            _controller.clear();
                          }),
                  ),
                ),
            ],
            if (options.isEmpty || _typing)
              Padding(
                padding: EdgeInsets.only(top: options.isEmpty ? 0 : s8),
                child: NrLabelled(
                  'Your answer',
                  child: TextField(
                    key: ValueKey('pending-answer-$id'),
                    controller: _controller,
                    autofocus: _typing,
                    enabled: !_saving,
                    minLines: 1,
                    maxLines: 3,
                    textInputAction: TextInputAction.done,
                    onSubmitted: (_) => _save(),
                  ),
                ),
              ),
          ],
          // Appears with the answer, so an unanswered card stays short.
          if (_effectiveAnswer.isNotEmpty || _saving)
            TweenAnimationBuilder(
              tween: Tween(begin: 0.0, end: 1.0),
              duration: nrMotion(context, 180),
              builder: (context, opacity, child) =>
                  Opacity(opacity: opacity, child: child),
              child: Padding(
                padding: const EdgeInsets.only(top: s16),
                child: NrButton(
                  key: ValueKey('pending-save-$id'),
                  label: 'Save answer',
                  busy: _saving,
                  onPressed:
                      _saving || (_needsCountry && _country.text.trim().isEmpty)
                      ? null
                      : _save,
                ),
              ),
            ),
        ],
      ),
    );
  }
}
