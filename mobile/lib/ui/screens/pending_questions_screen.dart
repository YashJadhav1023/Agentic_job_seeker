import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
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
                        'Answer once — saved only for the matching company, country, or general field.',
                        style: nrText(
                          context,
                          size: 12,
                          color: AppTheme.textMutedOf(context),
                        ),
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
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    _controller.addListener(() => setState(() {}));
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final answer = _controller.text.trim();
    final id = widget.question['id'];
    if (answer.isEmpty || id is! int || _saving) return;
    setState(() => _saving = true);
    final messenger = ScaffoldMessenger.of(context);
    try {
      final saved = await requireClientFrom(ref).answerFormQuestion(id, answer);
      if (!saved) throw StateError('The server did not save the answer.');
      if (!mounted) return;
      _controller.clear();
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

  @override
  Widget build(BuildContext context) {
    final q = widget.question;
    final id = q['id'];
    final text = '${q['question'] ?? ''}'.trim();
    final group = '${q['context'] ?? ''}'.trim();
    final location = '${q['location'] ?? ''}'.trim();
    final seen = q['seen'] is num ? (q['seen'] as num).toInt() : 0;
    final options = [
      for (final o in (q['options'] as List? ?? const []))
        if ('$o'.trim().isNotEmpty) '$o'.trim(),
    ];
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
          if (location.isNotEmpty) ...[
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
          const SizedBox(height: 10),
          SizedBox(
            width: double.infinity,
            child: FilledButton(
              key: ValueKey('pending-save-$id'),
              onPressed: _controller.text.trim().isEmpty || _saving ? null : _save,
              child: _saving
                  ? const SizedBox(
                      width: 16,
                      height: 16,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Text('Save answer'),
            ),
          ),
        ],
      ),
    );
  }
}
