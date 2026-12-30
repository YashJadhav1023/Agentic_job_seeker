import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../widgets/common.dart';
import 'tool_run_screen.dart' show requireClientFrom;

final recruiterInboxProvider = FutureProvider.autoDispose
    .family<List<Map<String, dynamic>>, String?>(
      (ref, status) => requireClient(ref).recruiterReplies(status: status),
    );

/// A reply can be dismissed unless it was sent, is mid-send, needs a delivery
/// check, or is already ignored.
bool canDismissReply(Map<String, dynamic> reply) =>
    !const {
      'sent',
      'sending',
      'send_uncertain',
      'ignored',
    }.contains('${reply['status']}') &&
    reply['classification'] != 'ignored';

class RecruiterInboxScreen extends ConsumerStatefulWidget {
  const RecruiterInboxScreen({super.key});
  @override
  ConsumerState<RecruiterInboxScreen> createState() =>
      _RecruiterInboxScreenState();
}

class _RecruiterInboxScreenState extends ConsumerState<RecruiterInboxScreen> {
  String? _status;
  bool _scanning = false;
  bool _dismissing = false;
  String? _notice;
  bool _error = false;

  Future<void> _scan() async {
    if (_scanning) return;
    setState(() {
      _scanning = true;
      _notice = null;
    });
    try {
      final result = await requireClientFrom(ref).scanRecruiterInbox();
      if (!mounted) return;
      if (result['error'] != null) {
        throw ApiException(result['error'].toString());
      }
      ref.invalidate(recruiterInboxProvider);
      setState(() {
        _error = false;
        _notice = 'Inbox scan finished. Review any new replies below.';
      });
    } catch (error) {
      if (mounted) {
        setState(() {
          _error = true;
          _notice = '$error';
        });
      }
    } finally {
      if (mounted) setState(() => _scanning = false);
    }
  }

  Future<void> _dismiss(Map<String, dynamic> reply) async {
    final id = int.tryParse('${reply['id']}');
    if (_dismissing || id == null) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Dismiss this message?'),
        content: const Text(
          'It will be hidden from your to-review list. Nothing is sent.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: const Text('Keep'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(dialogContext, true),
            child: const Text('Dismiss'),
          ),
        ],
      ),
    );
    if (!mounted || confirmed != true) return;
    setState(() => _dismissing = true);
    try {
      final result = await requireClientFrom(ref).ignoreReply(id);
      if (!mounted) return;
      if (result['ok'] != true) {
        throw ApiException('${result['error'] ?? 'Could not dismiss.'}');
      }
      ref.invalidate(recruiterInboxProvider);
      setState(() {
        _error = false;
        _notice = 'Message dismissed. Nothing was sent.';
      });
    } catch (error) {
      if (mounted) {
        setState(() {
          _error = true;
          _notice = '$error';
        });
        ref.invalidate(recruiterInboxProvider);
      }
    } finally {
      if (mounted) setState(() => _dismissing = false);
    }
  }

  Future<void> _open(Map<String, dynamic> reply) async {
    await showModalBottomSheet<void>(
      context: context,
      useRootNavigator: true,
      isScrollControlled: true,
      useSafeArea: true,
      showDragHandle: true,
      builder: (_) => RecruiterReplySheet(reply: reply),
    );
    if (mounted) ref.invalidate(recruiterInboxProvider);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('Recruiter inbox'),
      actions: [
        IconButton(
          tooltip: 'Refresh replies',
          icon: const Icon(Icons.refresh_rounded),
          onPressed: () => ref.invalidate(recruiterInboxProvider),
        ),
      ],
    ),
    body: ContentFrame(
      maxWidth: 960,
      child: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 8, 20, 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Icon(Icons.forum_outlined, size: 21, color: Theme.of(context).colorScheme.primary),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(
                        'Keep the conversation moving.',
                        style: Theme.of(context).textTheme.titleMedium,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 6),
                Builder(
                  builder: (context) {
                    final status = ref.watch(statusProvider).value;
                    final creds = status?['credentials'] is Map
                        ? status!['credentials'] as Map
                        : const {};
                    final gmailLinked = creds['gmail_app_password'] == true &&
                        '${creds['gmail_user'] ?? ''}'.trim().isNotEmpty;
                    final gmailKnownMissing = status != null && !gmailLinked;
                    return Text(
                      gmailKnownMissing
                          ? 'Read replies and check every draft before sending. Connect Gmail in Settings to scan your inbox.'
                          : 'Read replies and review every draft before sending.',
                    );
                  },
                ),
                const SizedBox(height: 12),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    FilledButton.icon(
                      onPressed: _scanning ? null : _scan,
                      icon: _scanning
                          ? const SizedBox(
                              width: 18,
                              height: 18,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            )
                          : const Icon(Icons.sync_rounded),
                      label: Text(
                        _scanning ? 'Scanning inbox…' : 'Check inbox',
                      ),
                    ),
                    ChoiceChip(
                      label: const Text('All'),
                      selected: _status == null,
                      onSelected: (_) => setState(() => _status = null),
                    ),
                    ChoiceChip(
                      label: const Text('To review'),
                      selected: _status == 'pending_review',
                      onSelected: (_) =>
                          setState(() => _status = 'pending_review'),
                    ),
                    ChoiceChip(
                      label: const Text('Sent'),
                      selected: _status == 'sent',
                      onSelected: (_) => setState(() => _status = 'sent'),
                    ),
                  ],
                ),
                if (_notice != null) ...[
                  const SizedBox(height: 12),
                  InfoNotice(message: _notice!, attention: _error),
                ],
              ],
            ),
          ),
          Expanded(
            child: AsyncBody<List<Map<String, dynamic>>>(
              value: ref.watch(recruiterInboxProvider(_status)),
              onRetry: () => ref.invalidate(recruiterInboxProvider(_status)),
              data: (replies) => RefreshIndicator(
                onRefresh: () => ref
                    .refresh(recruiterInboxProvider(_status).future)
                    .then<void>((_) {}),
                child: ListView(
                  physics: const AlwaysScrollableScrollPhysics(),
                  padding: const EdgeInsets.fromLTRB(20, 8, 20, 32),
                  children: [
                    if (replies.isEmpty)
                      const EmptyState(
                        icon: Icons.mark_email_read_outlined,
                        title: 'No replies in this view',
                        message: 'Check your linked inbox to find recruiter messages. You decide which drafts to send.',
                      ),
                    if (replies.isNotEmpty)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 12),
                        child: Text(
                          'Latest ${replies.length} replies · up to 50 per view',
                          style: Theme.of(context).textTheme.bodySmall,
                        ),
                      ),
                    for (final reply in replies)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 12),
                        child: Card(
                          child: InkWell(
                            borderRadius: BorderRadius.circular(20),
                            onTap: () => _open(reply),
                            child: Padding(
                              padding: const EdgeInsets.all(20),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    '${reply['subject'] ?? 'No subject'}',
                                    style: Theme.of(context)
                                        .textTheme
                                        .titleMedium,
                                  ),
                                  const SizedBox(height: 6),
                                  Text(
                                    '${reply['from_name'] ?? reply['from_email'] ?? 'Sender not provided'}',
                                  ),
                                  const SizedBox(height: 12),
                                  Wrap(
                                    spacing: 8,
                                    runSpacing: 8,
                                    children: [
                                      StatusChip(
                                        '${reply['status'] ?? 'pending_review'}',
                                      ),
                                      if ('${reply['classification'] ?? ''}'.trim().isNotEmpty &&
                                          '${reply['classification']}'.trim().toLowerCase() !=
                                              '${reply['status'] ?? 'pending_review'}'.trim().toLowerCase())
                                        StatusChip(
                                          '${reply['classification']}',
                                        ),
                                    ],
                                  ),
                                  const SizedBox(height: 8),
                                  Wrap(
                                    spacing: 8,
                                    children: [
                                      TextButton.icon(
                                        onPressed: () => _open(reply),
                                        icon: const Icon(
                                          Icons.edit_note_rounded,
                                        ),
                                        label: Text(
                                          reply['status'] == 'sent'
                                              ? 'View conversation'
                                              : 'Review reply',
                                        ),
                                      ),
                                      if (canDismissReply(reply))
                                        TextButton.icon(
                                          onPressed: _dismissing
                                              ? null
                                              : () => _dismiss(reply),
                                          icon: const Icon(
                                            Icons.visibility_off_outlined,
                                          ),
                                          label: const Text('Dismiss'),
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
                ),
              ),
            ),
          ),
        ],
      ),
    ),
  );
}

class RecruiterReplySheet extends ConsumerStatefulWidget {
  const RecruiterReplySheet({super.key, required this.reply});
  final Map<String, dynamic> reply;
  @override
  ConsumerState<RecruiterReplySheet> createState() =>
      _RecruiterReplySheetState();
}

class _RecruiterReplySheetState extends ConsumerState<RecruiterReplySheet> {
  late final _draft = TextEditingController(
    text: '${widget.reply['draft_reply'] ?? ''}',
  );
  bool _attachResume = true;
  bool _busy = false;
  bool _checkBeforeRetry = false;
  String? _error;
  String? _saved;
  bool get _blocked =>
      const {
        'sent',
        'sending',
        'send_uncertain',
      }.contains(widget.reply['status']) ||
      _checkBeforeRetry;
  int? get _id => int.tryParse('${widget.reply['id']}');
  String get _recipient => '${widget.reply['from_email'] ?? ''}';
  String get _subject {
    final subject = '${widget.reply['subject'] ?? ''}';
    return subject.toLowerCase().startsWith('re:') ? subject : 'Re: $subject';
  }

  @override
  void dispose() {
    _draft.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (_busy || _blocked || _id == null) return;
    setState(() {
      _busy = true;
      _error = null;
      _saved = null;
    });
    try {
      await requireClientFrom(ref).saveReplyDraft(_id!, _draft.text.trim());
      if (mounted) {
        setState(() => _saved = 'Draft saved. It has not been sent.');
      }
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _send() async {
    if (_busy || _blocked || _id == null) return;
    if (_draft.text.trim().isEmpty) {
      setState(() => _error = 'Write a reply before sending.');
      return;
    }
    if (_recipient.trim().isEmpty) {
      setState(() => _error = 'The sender address is missing.');
      return;
    }
    final draft = _draft.text.trim();
    final attach = _attachResume;
    setState(() => _busy = true);
    try {
      final confirmed = await showDialog<bool>(
        context: context,
        builder: (dialogContext) => AlertDialog(
          title: const Text('Send this reply?'),
          scrollable: true,
          content: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('To: $_recipient'),
              const SizedBox(height: 8),
              Text('Subject: $_subject'),
              const SizedBox(height: 12),
              Text(
                attach ? 'Attachment: your current resume' : 'No attachment',
              ),
              const Divider(height: 28),
              SelectableText(draft),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialogContext, false),
              child: const Text('Keep editing'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(dialogContext, true),
              child: const Text('Confirm send'),
            ),
          ],
        ),
      );
      if (!mounted || confirmed != true) return;
      final result = await requireClientFrom(ref).sendRecruiterReply(
        _id!,
        draft: draft,
        attachResume: attach,
        expectedRecipient: _recipient,
      );
      if (!mounted) return;
      if (result['ok'] != true) {
        throw ApiException(
          '${result['error'] ?? 'The send result could not be confirmed.'}',
        );
      }
      ref.invalidate(recruiterInboxProvider);
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('Reply sent.')));
      Navigator.pop(context);
    } catch (error) {
      if (mounted) {
        setState(() {
          _error = '$error';
          _checkBeforeRetry =
              error is ApiException &&
              (error.status == null ||
                  error.message.toLowerCase().contains('uncertain'));
        });
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => DraggableScrollableSheet(
    expand: false,
    initialChildSize: 0.9,
    minChildSize: 0.5,
    maxChildSize: 0.97,
    builder: (_, controller) => ListView(
      controller: controller,
      padding: EdgeInsets.fromLTRB(
        24,
        4,
        24,
        MediaQuery.viewInsetsOf(context).bottom + 32,
      ),
      children: [
        Text(
          '${widget.reply['subject'] ?? 'Recruiter message'}',
          style: Theme.of(context).textTheme.headlineSmall,
        ),
        const SizedBox(height: 10),
        SelectableText('From: $_recipient'),
        const SizedBox(height: 12),
        Wrap(
          spacing: 8,
          children: [
            StatusChip('${widget.reply['status'] ?? 'pending_review'}'),
          ],
        ),
        const SizedBox(height: 12),
        ExpansionTile(
          tilePadding: EdgeInsets.zero,
          title: const Text('Original message'),
          children: [
            Align(
              alignment: Alignment.centerLeft,
              child: SelectableText(
                '${widget.reply['body'] ?? 'Message body not provided.'}',
              ),
            ),
          ],
        ),
        const SizedBox(height: 16),
        Text('Your reply', style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 8),
        TextField(
          controller: _draft,
          enabled: !_busy && !_blocked,
          minLines: 7,
          maxLines: 18,
          decoration: const InputDecoration(
            labelText: 'Review and edit draft',
            alignLabelWithHint: true,
            helperText: 'Check names, salary, availability and other facts before sending.',
            helperMaxLines: 3,
          ),
        ),
        const SizedBox(height: 12),
        CheckboxListTile(
          contentPadding: EdgeInsets.zero,
          title: const Text('Attach my current resume'),
          value: _attachResume,
          onChanged: _busy || _blocked
              ? null
              : (value) => setState(() => _attachResume = value ?? false),
        ),
        if (_blocked)
          InfoNotice(
            attention: widget.reply['status'] != 'sent',
            message: widget.reply['status'] == 'sent'
                ? 'This reply has already been sent.'
                : 'Sending is in progress or the result needs verification. Refresh the inbox before trying again.',
          ),
        if (_error != null) ...[
          const SizedBox(height: 12),
          InfoNotice(message: _error!, attention: true),
        ],
        if (_saved != null) ...[
          const SizedBox(height: 12),
          InfoNotice(message: _saved!),
        ],
        const SizedBox(height: 20),
        Wrap(
          spacing: 10,
          runSpacing: 10,
          children: [
            OutlinedButton.icon(
              onPressed: _busy || _blocked ? null : _save,
              icon: const Icon(Icons.save_outlined),
              label: const Text('Save draft'),
            ),
            FilledButton.icon(
              onPressed: _busy || _blocked ? null : _send,
              icon: _busy
                  ? const SizedBox(
                      width: 18,
                      height: 18,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.send_outlined),
              label: const Text('Review and send'),
            ),
          ],
        ),
      ],
    ),
  );
}
