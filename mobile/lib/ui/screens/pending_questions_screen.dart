import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/job_widgets.dart' show openJobPosting;
import '../widgets/lucide_icon.dart';
import '../widgets/multi_item_input.dart';
import '../widgets/nextrole.dart';
import '../widgets/review_widgets.dart' show questionScopeLabel, reviewProvider;
import 'tool_run_screen.dart' show requireClientFrom;

/// Every screening question still waiting for a one-time answer: the exact
/// list behind Home's "N pending" counts.
class PendingQuestionsScreen extends ConsumerWidget {
  const PendingQuestionsScreen({super.key});

  Future<void> _refresh(WidgetRef ref) async {
    ref.invalidate(pendingQuestionsProvider);
    await ref
        .read(pendingQuestionsProvider.future)
        .then<void>((_) {}, onError: (_) {});
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final questions = ref.watch(pendingQuestionsProvider);
    return Scaffold(
      appBar: AppBar(
        title: const Text('Questions'),
        actions: [
          IconButton(
            key: const ValueKey('questions-refresh'),
            tooltip: 'Refresh',
            icon: const LucideIcon('refresh-cw', size: 20),
            onPressed: () => ref.invalidate(pendingQuestionsProvider),
          ),
          const SizedBox(width: 8),
        ],
      ),
      body: ContentFrame(
        maxWidth: 720,
        child: RefreshIndicator(
          onRefresh: () => _refresh(ref),
          child: questions.when(
            skipLoadingOnRefresh: true,
            loading: () => const NrSkeletonList(leading: false),
            error: (e, _) => ListView(
              physics: const AlwaysScrollableScrollPhysics(),
              padding: nrPagePadding(context, top: 8),
              children: [
                ErrorPanel(
                  error: e,
                  onRetry: () => ref.invalidate(pendingQuestionsProvider),
                ),
              ],
            ),
            data: (items) => items.isEmpty
                ? ListView(
                    physics: const AlwaysScrollableScrollPhysics(),
                    padding: nrPagePadding(context, top: 8),
                    children: [
                      NrEmpty(
                        kind: NrIllustrationKind.done,
                        title: 'All caught up',
                        message: 'No form is waiting for an answer right now.',
                        actionKey: const ValueKey('questions-back'),
                        actionLabel: 'Back to Jobs',
                        onAction: () => context.go('/jobs'),
                      ),
                    ],
                  )
                : ListView(
                    physics: const AlwaysScrollableScrollPhysics(),
                    padding: nrPagePadding(context, top: 8),
                    children: [
                      Text(
                        '${items.length} question${items.length == 1 ? '' : 's'} to answer',
                        key: const ValueKey('questions-count'),
                        style: nrText(
                          context,
                          size: 22,
                          weight: FontWeight.w800,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        'Answer once. Your answer is reused only for the company or country shown, or everywhere when it says All companies.',
                        style: nrText(
                          context,
                          size: 14,
                          color: AppTheme.textMutedOf(context),
                        ),
                      ),
                      const SizedBox(height: 20),
                      for (final q in items)
                        Padding(
                          padding: const EdgeInsets.only(bottom: 12),
                          child: _QuestionCard(
                            key: ValueKey('pending-question-${q['id']}'),
                            question: q,
                          ),
                        ),
                    ],
                  ),
          ),
        ),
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

  /// The owner wants to type instead of picking one of the offered answers.
  bool _typing = false;

  @override
  void initState() {
    super.initState();
    if (_isChipList) {
      _chipItems = parseMultiItems('${widget.question['answer'] ?? ''}');
    }
    _controller.addListener(() => setState(() {}));
    _country.addListener(() => setState(() {}));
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
      final saved = await requireClientFrom(ref).answerFormQuestion(
        id,
        answer,
        country: _needsCountry ? _country.text.trim() : null,
      );
      if (!saved) throw StateError('The server did not save the answer.');
      if (!mounted) return;
      _controller.clear();
      _selected.clear();
      _chipItems = [];
      ref.invalidate(pendingQuestionsProvider);
      ref.invalidate(memoryVaultProvider);
      ref.invalidate(reviewProvider);
      ref.invalidate(statusProvider);
      messenger.showSnackBar(
        const SnackBar(
          content: Text('Answer saved — reused only for matching forms.'),
        ),
      );
    } catch (error) {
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
    final sourceTitle = '${q['source_job_title'] ?? ''}'.trim();
    final id = q['id'];
    final text = '${q['question'] ?? ''}'.trim();
    final group = '${q['context'] ?? ''}'.trim();
    final location = '${q['location'] ?? ''}'.trim();
    final seen = q['seen'] is num ? (q['seen'] as num).toInt() : 0;
    final options = _options;
    final muted = AppTheme.textMutedOf(context);
    final quiet = nrText(context, size: 13, color: muted);
    final where = [
      questionScopeLabel(q),
      if (!_needsCountry && location.isNotEmpty) location,
    ];
    return NrCard(
      padding: const EdgeInsets.fromLTRB(16, 2, 16, 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.only(top: 12),
                  child: Wrap(
                    spacing: 10,
                    runSpacing: 2,
                    children: [
                      for (final part in where)
                        Text(
                          part,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: nrText(
                            context,
                            size: 13,
                            weight: part == where.first
                                ? FontWeight.w700
                                : FontWeight.w400,
                            color: part == where.first
                                ? AppTheme.primaryTextOf(context)
                                : muted,
                          ),
                        ),
                      if (seen > 1)
                        Text(
                          'Asked on $seen applications',
                          maxLines: nrLargeText(context) ? 2 : 1,
                          overflow: TextOverflow.ellipsis,
                          style: quiet,
                        ),
                    ],
                  ),
                ),
              ),
              IconButton(
                key: ValueKey('pending-remove-$id'),
                tooltip: 'Remove question',
                icon: LucideIcon('trash-2', size: 18, color: muted),
                onPressed: _saving ? null : _remove,
              ),
            ],
          ),
          if (group.isNotEmpty) Text(group, style: quiet),
          Text(
            text,
            style: nrText(
              context,
              size: 17,
              weight: FontWeight.w700,
              height: 1.35,
            ),
          ),
          if (postingUri != null)
            Wrap(
              spacing: 4,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                if (sourceTitle.isNotEmpty)
                  Text(
                    sourceTitle,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: quiet,
                  ),
                TextButton.icon(
                  key: ValueKey('pending-open-$id'),
                  style: TextButton.styleFrom(
                    padding: const EdgeInsets.symmetric(horizontal: 4),
                  ),
                  icon: const LucideIcon('external-link', size: 16),
                  label: const Text('Open posting'),
                  onPressed: () =>
                      openJobPosting(context, postingUri.toString()),
                ),
              ],
            ),
          if (_needsCountry) ...[
            const SizedBox(height: 12),
            Text(
              'Check the posting first. This answer will be used only for this employer in the country you enter.',
              style: nrText(
                context,
                size: 14,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
            const SizedBox(height: 10),
            TextField(
              key: ValueKey('pending-country-$id'),
              controller: _country,
              enabled: !_saving,
              decoration: const InputDecoration(
                labelText: 'Country of employment',
              ),
            ),
          ],
          const SizedBox(height: 10),
          if (options.isNotEmpty && _isMulti) ...[
            Text('Select one or more', style: quiet),
            const SizedBox(height: 4),
            Wrap(
              spacing: 8,
              children: [
                for (final o in options)
                  FilterChip(
                    key: ValueKey('pending-option-$id-$o'),
                    label: Text(
                      o,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                    ),
                    selected: _selected.contains(o),
                    onSelected: _saving
                        ? null
                        : (on) => setState(() {
                            if (on) {
                              _selected.add(o);
                            } else {
                              _selected.remove(o);
                            }
                          }),
                  ),
              ],
            ),
          ] else if (_isChipList)
            MultiItemChipField(
              controller: _controller,
              items: _chipItems,
              enabled: !_saving,
              onChanged: (items) => setState(() => _chipItems = items),
            )
          else ...[
            if (options.isNotEmpty)
              Wrap(
                spacing: 8,
                children: [
                  for (final o in options)
                    ChoiceChip(
                      key: ValueKey('pending-option-$id-$o'),
                      label: Text(
                        o,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                      ),
                      selected: _controller.text.trim() == o,
                      onSelected: _saving
                          ? null
                          : (_) => setState(() {
                              _typing = false;
                              _controller.text = o;
                            }),
                    ),
                  if (!_typing)
                    TextButton(
                      key: ValueKey('pending-type-$id'),
                      onPressed: _saving
                          ? null
                          : () => setState(() {
                              _typing = true;
                              _controller.clear();
                            }),
                      child: const Text('Something else'),
                    ),
                ],
              ),
            if (options.isEmpty || _typing)
              Padding(
                padding: EdgeInsets.only(top: options.isEmpty ? 0 : 8),
                child: TextField(
                  key: ValueKey('pending-answer-$id'),
                  controller: _controller,
                  autofocus: _typing,
                  enabled: !_saving,
                  minLines: 1,
                  maxLines: 3,
                  textInputAction: TextInputAction.done,
                  onSubmitted: (_) => _save(),
                  decoration: const InputDecoration(labelText: 'Your answer'),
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
                padding: const EdgeInsets.only(top: 12),
                child: FilledButton(
                  key: ValueKey('pending-save-$id'),
                  onPressed:
                      _saving || (_needsCountry && _country.text.trim().isEmpty)
                      ? null
                      : _save,
                  child: _saving
                      ? const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Text('Save answer'),
                ),
              ),
            ),
        ],
      ),
    );
  }
}
