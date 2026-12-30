import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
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
  static const _everything = 'all';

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
        _notice = 'Inbox checked. Any new replies are below.';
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
    await showNrSheet<void>(
      context,
      builder: (_) => RecruiterReplySheet(reply: reply),
    );
    if (mounted) ref.invalidate(recruiterInboxProvider);
  }

  @override
  Widget build(BuildContext context) {
    final status = ref.watch(statusProvider).value;
    final creds = status?['credentials'] is Map
        ? status!['credentials'] as Map
        : const {};
    final gmailLinked =
        creds['gmail_app_password'] == true &&
        '${creds['gmail_user'] ?? ''}'.trim().isNotEmpty;
    final gmailKnownMissing = status != null && !gmailLinked;
    return Scaffold(
      appBar: AppBar(
        title: const FittedBox(
          fit: BoxFit.scaleDown,
          child: Text('Recruiter inbox'),
        ),
        actions: [
          IconButton(
            tooltip: 'Refresh replies',
            icon: const LucideIcon('refresh-cw', size: 20),
            onPressed: () => ref.invalidate(recruiterInboxProvider),
          ),
          const SizedBox(width: 8),
        ],
      ),
      bottomNavigationBar: NrActionBar(
        child: NrButton(
          label: _scanning ? 'Checking your inbox…' : 'Check inbox',
          icon: 'mail',
          busy: _scanning,
          onPressed: _scan,
        ),
      ),
      body: ContentFrame(
        maxWidth: 720,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            NrChipBar<String>(
              items: const [
                NrChipItem(_everything, 'All'),
                NrChipItem('pending_review', 'To review'),
                NrChipItem('sent', 'Sent'),
              ],
              selected: _status ?? _everything,
              onSelected: (v) =>
                  setState(() => _status = v == _everything ? null : v),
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
                    padding: const EdgeInsets.only(top: 8, bottom: 24),
                    children: [
                      if (_notice != null)
                        Padding(
                          padding: const EdgeInsets.fromLTRB(
                            nrGutter,
                            0,
                            nrGutter,
                            8,
                          ),
                          child: InfoNotice(
                            message: _notice!,
                            attention: _error,
                          ),
                        ),
                      if (gmailKnownMissing)
                        const Padding(
                          padding: EdgeInsets.fromLTRB(
                            nrGutter,
                            0,
                            nrGutter,
                            8,
                          ),
                          child: InfoNotice(
                            attention: true,
                            message:
                                'Connect Gmail in Settings to scan your inbox.',
                          ),
                        ),
                      if (replies.isEmpty)
                        const Padding(
                          padding: EdgeInsets.symmetric(horizontal: nrGutter),
                          child: NrEmpty(
                            kind: NrIllustrationKind.quiet,
                            title: 'No replies here',
                            message: 'Tap Check inbox to look for recruiter messages. You decide what is sent.',
                          ),
                        ),
                      for (final (i, reply) in replies.indexed)
                        _ReplyRow(
                          reply: reply,
                          showDivider: i < replies.length - 1,
                          onOpen: () => _open(reply),
                          canDismiss: canDismissReply(reply),
                          onDismiss: _dismissing ? null : () => _dismiss(reply),
                        ),
                      if (replies.length >= 50)
                        Padding(
                          padding: const EdgeInsets.fromLTRB(
                            nrGutter,
                            16,
                            nrGutter,
                            0,
                          ),
                          child: Text(
                            'Only the latest 50 replies are shown.',
                            textAlign: TextAlign.center,
                            style: nrText(
                              context,
                              size: 13,
                              color: AppTheme.textMutedOf(context),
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
}

/// Sender, subject and what the message is about. Tapping it opens the reply.
class _ReplyRow extends StatelessWidget {
  const _ReplyRow({
    required this.reply,
    required this.showDivider,
    required this.onOpen,
    required this.canDismiss,
    required this.onDismiss,
  });

  final Map<String, dynamic> reply;
  final bool showDivider;
  final VoidCallback onOpen;

  final bool canDismiss;

  /// Null while another dismissal is being saved.
  final VoidCallback? onDismiss;

  @override
  Widget build(BuildContext context) {
    String text(String key) => '${reply[key] ?? ''}'.trim();
    final sender = [
      text('from_name'),
      text('from_email'),
    ].firstWhere((s) => s.isNotEmpty, orElse: () => 'Sender not provided');
    final status = text('status').isEmpty ? 'pending_review' : text('status');
    final topic = text('classification');
    // The server stamps a reply when it reads it, not when it was written.
    final found = nrDay(text('created_at'));
    return InkWell(
      onTap: onOpen,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: nrGutter),
        child: DecoratedBox(
          decoration: BoxDecoration(
            border: !showDivider
                ? null
                : Border(bottom: BorderSide(color: AppTheme.borderOf(context))),
          ),
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 14),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                NrMonogram(sender),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        text('subject').isEmpty
                            ? 'No subject'
                            : text('subject'),
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: nrText(
                          context,
                          size: 15,
                          weight: status == 'pending_review'
                              ? FontWeight.w700
                              : FontWeight.w500,
                          height: 1.35,
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        found.isEmpty ? sender : '$sender · found $found',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: nrText(
                          context,
                          size: 13,
                          color: AppTheme.textMutedOf(context),
                        ),
                      ),
                      const SizedBox(height: 8),
                      Wrap(
                        spacing: 6,
                        runSpacing: 6,
                        children: [
                          StatusChip(status, isMini: true),
                          if (topic.isNotEmpty &&
                              topic.toLowerCase() != status.toLowerCase())
                            StatusChip(
                              '${topic[0].toUpperCase()}${topic.substring(1)}',
                              isMini: true,
                            ),
                        ],
                      ),
                    ],
                  ),
                ),
                if (canDismiss)
                  IconButton(
                    tooltip: 'Dismiss',
                    onPressed: onDismiss,
                    alignment: Alignment.topRight,
                    icon: LucideIcon(
                      'x',
                      size: 19,
                      color: AppTheme.textMutedOf(context),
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
  bool _fullMessage = false;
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
  Widget build(BuildContext context) {
    final body = '${widget.reply['body'] ?? ''}'.trim();
    final long = body.length > 320 || '\n'.allMatches(body).length > 7;
    final locked = _busy || _blocked;
    final status = '${widget.reply['status'] ?? 'pending_review'}';
    return NrSheet(
      title: '${widget.reply['subject'] ?? 'Recruiter message'}',
      subtitle: 'From $_recipient',
      footer: LayoutBuilder(
        builder: (context, box) {
          final save = NrButton(
            label: 'Save draft',
            kind: NrButtonKind.tonal,
            onPressed: locked ? null : _save,
          );
          final send = NrButton(
            label: 'Review and send',
            busy: _busy,
            onPressed: locked ? null : _send,
          );
          return MediaQuery.textScalerOf(context).scale(15) * 21 > box.maxWidth
              ? Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [send, const SizedBox(height: 8), save],
                )
              : Row(
                  children: [
                    Expanded(flex: 2, child: save),
                    const SizedBox(width: 8),
                    Expanded(flex: 3, child: send),
                  ],
                );
        },
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Align(
            alignment: Alignment.centerLeft,
            child: StatusChip(status, isMini: true),
          ),
          const SizedBox(height: 12),
          Container(
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: AppTheme.softOf(context),
              borderRadius: BorderRadius.circular(AppTheme.radiusObject),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (long && !_fullMessage)
                  Text(
                    body,
                    maxLines: 7,
                    overflow: TextOverflow.ellipsis,
                    style: nrText(context, size: 15),
                  )
                else
                  SelectableText(
                    body.isEmpty ? 'The message text is not available.' : body,
                    style: nrText(context, size: 15),
                  ),
                if (long)
                  Align(
                    alignment: Alignment.centerLeft,
                    child: TextButton(
                      style: TextButton.styleFrom(padding: EdgeInsets.zero),
                      onPressed: () =>
                          setState(() => _fullMessage = !_fullMessage),
                      child: Text(
                        _fullMessage ? 'Show less' : 'Read the whole message',
                      ),
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(height: 24),
          const NrSectionTitle('Your reply'),
          const SizedBox(height: 10),
          TextField(
            controller: _draft,
            enabled: !locked,
            minLines: 6,
            maxLines: 18,
            style: nrText(context, size: 15),
            decoration: nrInputDecoration(
              context,
              hintText: 'Write your reply',
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(4, 8, 4, 12),
            child: Text(
              'Check names, salary, availability and other facts before sending.',
              style: nrText(
                context,
                size: 13,
                color: AppTheme.textMutedOf(context),
              ),
            ),
          ),
          NrGroup(
            children: [
              NrSwitchRow(
                icon: 'file-text',
                title: 'Attach my current resume',
                value: _attachResume,
                onChanged: locked
                    ? null
                    : (value) => setState(() => _attachResume = value),
              ),
            ],
          ),
          if (_blocked) ...[
            const SizedBox(height: 12),
            InfoNotice(
              attention: widget.reply['status'] != 'sent',
              message: widget.reply['status'] == 'sent'
                  ? 'This reply has already been sent.'
                  : 'This reply is being sent, or we could not confirm that it was. Refresh the inbox before you try again.',
            ),
          ],
          if (_error != null) ...[
            const SizedBox(height: 12),
            InfoNotice(message: _error!, attention: true),
          ],
          if (_saved != null) ...[
            const SizedBox(height: 12),
            InfoNotice(message: _saved!),
          ],
        ],
      ),
    );
  }
}
