import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/job_widgets.dart' show openJobPosting;
import '../widgets/multi_item_input.dart';
import '../widgets/nextrole.dart';
import '../widgets/review_widgets.dart'
    show questionScopeLabel, reviewProvider;
import 'tool_run_screen.dart' show requireClientFrom;

/// Every screening question still waiting for a one-time answer: the exact
/// list behind Home's "N pending" counts.
class PendingQuestionsScreen extends ConsumerWidget {
  const PendingQuestionsScreen({super.key});

  Future<void> _refresh(WidgetRef ref) async {
    ref.invalidate(pendingQuestionsProvider);
    await ref.read(pendingQuestionsProvider.future).then<void>((_) {}, onError: (_) {});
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
            icon: const Icon(Icons.refresh_rounded),
            onPressed: () => ref.invalidate(pendingQuestionsProvider),
          ),
        ],
      ),
      body: ContentFrame(
        maxWidth: 720,
        child: RefreshIndicator(
          onRefresh: () => _refresh(ref),
          child: questions.when(
            skipLoadingOnRefresh: true,
            loading: () => ListView(
              physics: const AlwaysScrollableScrollPhysics(),
              padding: nrScreenPadding,
              children: const [
                SizedBox(height: 64),
                Center(child: CircularProgressIndicator(strokeWidth: 2.5)),
              ],
            ),
            error: (e, _) => ListView(
              physics: const AlwaysScrollableScrollPhysics(),
              padding: nrScreenPadding,
              children: [
                InfoNotice(
                  attention: true,
                  message: 'Could not load pending questions. $e',
                  action: TextButton(
                    onPressed: () => ref.invalidate(pendingQuestionsProvider),
                    child: const Text('Retry'),
                  ),
                ),
              ],
            ),
            data: (items) => items.isEmpty
                ? ListView(
                    physics: const AlwaysScrollableScrollPhysics(),
                    padding: nrScreenPadding,
                    children: [
                      EmptyState(
                        icon: Icons.check_circle_outline_rounded,
                        title: 'All caught up',
                        message:
                            'No screening question needs an answer right now.',
                        action: FilledButton(
                          key: const ValueKey('questions-back'),
                          onPressed: () => context.go('/jobs'),
                          child: const Text('Back to Jobs'),
                        ),
                      ),
                    ],
                  )
                : ListView(
                    physics: const AlwaysScrollableScrollPhysics(),
                    padding: nrScreenPadding,
                    children: [
                      NrContextPanel(
                        icon: Icons.question_answer_outlined,
                        children: [
                          Text(
                            '${items.length} pending question${items.length == 1 ? '' : 's'}',
                            key: const ValueKey('questions-count'),
                            style: nrText(
                              context,
                              size: 15,
                              weight: FontWeight.w800,
                            ),
                          ),
                          const SizedBox(height: 4),
                          Text(
                            'Answer once. Saved only for the matching company, country, or general field.',
                            style: nrText(
                              context,
                              size: 12,
                              color: AppTheme.textMutedOf(context),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 12),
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
  bool get _isChipList => _options.isEmpty && isChipListQuestion(widget.question);
  bool get _needsCountry => widget.question['requires_country'] == true;
  bool get _isMulti =>
      widget.question['multi'] == true ||
      widget.question['qtype'] == 'checkbox_group';
  bool _saving = false;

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
      final ordered = [for (final o in _options) if (_selected.contains(o)) o];
      return ordered.isEmpty ? '' : jsonEncode(ordered);
    }
    return _controller.text.trim();
  }

  Future<void> _save() async {
    final answer = _effectiveAnswer;
    final id = widget.question['id'];
    if (answer.isEmpty || id is! int || _saving || (_needsCountry && _country.text.trim().isEmpty)) return;
    setState(() => _saving = true);
    final messenger = ScaffoldMessenger.of(context);
    try {
      final saved = await requireClientFrom(ref).answerFormQuestion(
        id, answer, country: _needsCountry ? _country.text.trim() : null,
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
      messenger.showSnackBar(const SnackBar(content: Text('Question removed.')));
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
    if (raw is! String || raw.isEmpty || raw.contains(RegExp(r'\s'))) return null;
    final uri = Uri.tryParse(raw);
    if (uri == null || !(uri.scheme == 'http' || uri.scheme == 'https') || uri.host.isEmpty) {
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
    return NrCard(
      leftAccent: AppTheme.warnAccentOf(context),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  questionScopeLabel(q),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: nrText(
                    context,
                    size: 11.5,
                    weight: FontWeight.w700,
                    color: AppTheme.primaryTextOf(context),
                  ),
                ),
              ),
              if (seen > 1) ...[
                const SizedBox(width: 8),
                Flexible(
                  child: Text(
                    'Asked on $seen applications',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: nrText(context, size: 11, color: muted),
                  ),
                ),
              ],
            ],
          ),
          if (_needsCountry) ...[
            const SizedBox(height: 10),
            const Text('Check the posting first. This answer will be used only for this employer in the country you enter.'),
            TextField(
              key: ValueKey('pending-country-$id'),
              controller: _country,
              enabled: !_saving,
              decoration: const InputDecoration(labelText: 'Country of employment'),
            ),
          ] else if (location.isNotEmpty) ...[
            const SizedBox(height: 4),
            Row(
              children: [
                Icon(Icons.location_on_outlined, size: 13, color: muted),
                const SizedBox(width: 4),
                Expanded(
                  child: Text(
                    location,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: nrText(context, size: 11.5, color: muted),
                  ),
                ),
              ],
            ),
          ],
          const SizedBox(height: 6),
          if (group.isNotEmpty) ...[
            Text(group, style: nrText(context, size: 11.5, color: muted)),
            const SizedBox(height: 2),
          ],
          Text(
            text,
            style: nrText(context, size: 13.5, weight: FontWeight.w800),
          ),
          if (postingUri != null) ...[
            const SizedBox(height: 6),
            if (sourceTitle.isNotEmpty)
              Text(
                sourceTitle,
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: nrText(context, size: 11.5, color: muted),
              ),
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton.icon(
                key: ValueKey('pending-open-$id'),
                icon: const Icon(Icons.open_in_new_rounded, size: 16),
                label: const Text('Open posting'),
                onPressed: () => openJobPosting(context, postingUri.toString()),
              ),
            ),
          ],
          if (options.isNotEmpty && _isMulti) ...[
            const SizedBox(height: 10),
            Text('Select one or more', style: nrText(context, size: 11.5, color: muted)),
            const SizedBox(height: 6),
            Wrap(
              spacing: 8,
              runSpacing: 4,
              children: [
                for (final o in options)
                  ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 260),
                    child: FilterChip(
                      key: ValueKey('pending-option-$id-$o'),
                      label: Text(o, maxLines: 2, overflow: TextOverflow.ellipsis),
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
                  ),
              ],
            ),
          ] else if (_isChipList) ...[
            const SizedBox(height: 10),
            MultiItemChipField(
              controller: _controller,
              items: _chipItems,
              enabled: !_saving,
              onChanged: (items) => setState(() => _chipItems = items),
            ),
          ] else ...[
            if (options.isNotEmpty) ...[
              const SizedBox(height: 10),
              Wrap(
                spacing: 8,
                runSpacing: 4,
                children: [
                  for (final o in options)
                    ConstrainedBox(
                      constraints: const BoxConstraints(maxWidth: 260),
                      child: ChoiceChip(
                        key: ValueKey('pending-option-$id-$o'),
                        label: Text(o, maxLines: 2, overflow: TextOverflow.ellipsis),
                        selected: _controller.text.trim() == o,
                        onSelected: _saving ? null : (_) => _controller.text = o,
                      ),
                    ),
                ],
              ),
            ],
            const SizedBox(height: 10),
            TextField(
              key: ValueKey('pending-answer-$id'),
              controller: _controller,
              enabled: !_saving,
              minLines: 1,
              maxLines: 3,
              textInputAction: TextInputAction.done,
              onSubmitted: (_) => _save(),
              decoration: InputDecoration(
                isDense: true,
                labelText: options.isEmpty ? 'Your answer' : 'Or type your own answer',
              ),
            ),
          ],
          const SizedBox(height: 10),
          SizedBox(
            width: double.infinity,
            child: FilledButton(
              key: ValueKey('pending-save-$id'),
              onPressed: _effectiveAnswer.isEmpty || _saving ||
                  (_needsCountry && _country.text.trim().isEmpty) ? null : _save,
              child: _saving
                  ? const SizedBox(
                      width: 16,
                      height: 16,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Text('Save answer'),
            ),
          ),
          Align(
            alignment: Alignment.centerRight,
            child: TextButton.icon(
              key: ValueKey('pending-remove-$id'),
              icon: const Icon(Icons.delete_outline_rounded, size: 16),
              label: const Text('Remove'),
              onPressed: _saving ? null : _remove,
            ),
          ),        ],
      ),
    );
  }
}
