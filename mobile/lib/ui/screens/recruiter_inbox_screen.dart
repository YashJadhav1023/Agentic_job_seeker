import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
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
        scrollable: true,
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
    var dismiss = false;
    await showNrSheet<void>(
      context,
      builder: (sheet) => RecruiterReplySheet(
        reply: reply,
        onDismiss: !canDismissReply(reply)
            ? null
            : () {
                dismiss = true;
                Navigator.pop(sheet);
              },
      ),
    );
    if (!mounted) return;
    ref.invalidate(recruiterInboxProvider);
    if (dismiss) await _dismiss(reply);
  }

  Future<void> _rowMenu(
    BuildContext button,
    Map<String, dynamic> reply,
  ) async {
    final box = button.findRenderObject()! as RenderBox;
    final overlay =
        Navigator.of(button).overlay!.context.findRenderObject()! as RenderBox;
    final corner = box.localToGlobal(
      box.size.bottomRight(Offset.zero),
      ancestor: overlay,
    );
    final picked = await showMenu<String>(
      context: button,
      position: RelativeRect.fromLTRB(
        corner.dx,
        corner.dy,
        overlay.size.width - corner.dx,
        0,
      ),
      items: [
        for (final (value, label) in const [
          ('open', 'Read and reply'),
          ('dismiss', 'Dismiss'),
        ])
          PopupMenuItem(
            value: value,
            child: Text(label, style: nrType(context, NrType.text)),
          ),
      ],
    );
    if (!mounted) return;
    if (picked == 'open') await _open(reply);
    if (picked == 'dismiss') await _dismiss(reply);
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
    final replies = ref.watch(recruiterInboxProvider(_status));
    void retry() => ref.invalidate(recruiterInboxProvider(_status));
    return Scaffold(
      extendBody: true,
      bottomNavigationBar: NrActionBar(
        child: NrButton(
          label: _scanning ? 'Checking your inbox…' : 'Check inbox',
          icon: 'mail',
          busy: _scanning,
          onPressed: _scan,
        ),
      ),
      body: NrPage(
        header: const NrHeader(title: 'Recruiter inbox'),
        onRefresh: () async {
          try {
            await ref
                .refresh(recruiterInboxProvider(_status).future)
                .then<void>((_) {});
          } catch (_) {
            // The page shows the failure and a way to try again.
          }
        },
        children: [
          NrTabs<String>(
            items: const [
              NrChipItem(_everything, 'All'),
              NrChipItem('pending_review', 'To review'),
              NrChipItem('sent', 'Sent'),
            ],
            selected: _status ?? _everything,
            onSelected: (v) =>
                setState(() => _status = v == _everything ? null : v),
          ),
          const SizedBox(height: nrBlockGap),
          if (_notice != null) ...[
            InfoNotice(message: _notice!, attention: _error),
            const SizedBox(height: nrBlockGap),
          ],
          if (gmailKnownMissing) ...[
            const InfoNotice(
              attention: true,
              message: 'Connect Gmail in Settings to scan your inbox.',
            ),
            const SizedBox(height: nrBlockGap),
          ],
          ...replies.when(
            skipLoadingOnRefresh: true,
            loading: () => const [
              NrSkeletonList(rows: 5, padding: EdgeInsets.zero),
            ],
            error: (error, _) => [ErrorPanel(error: error, onRetry: retry)],
            data: (rows) => [
              if (rows.isEmpty)
                const NrCard(
                  child: NrEmpty(
                    kind: NrIllustrationKind.quiet,
                    title: 'No replies here',
                    message: 'Tap Check inbox to look for recruiter messages. You decide what is sent.',
                  ),
                )
              else
                NrGroup(
                  children: [
                    for (final reply in rows)
                      _ReplyRow(
                        reply: reply,
                        onOpen: () => _open(reply),
                        onMenu: canDismissReply(reply) && !_dismissing
                            ? (button) => _rowMenu(button, reply)
                            : null,
                      ),
                  ],
                ),
              if (rows.length >= 50)
                Padding(
                  padding: const EdgeInsets.only(top: nrBlockGap),
                  child: Text(
                    'Only the latest 50 replies are shown.',
                    textAlign: TextAlign.center,
                    style: nrType(
                      context,
                      NrType.small,
                      color: AppTheme.textSecondaryOf(context),
                    ),
                  ),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

/// One word for what the message is about, or '' when it says nothing new.
String _topic(String raw) => switch (raw.toLowerCase()) {
  '' || 'ignored' => '',
  'interview_invite' => 'Interview',
  'ctc_inquiry' => 'Salary',
  'rejection' => 'Rejection',
  'status_update' => 'Update',
  _ => '${raw[0].toUpperCase()}${raw.substring(1).replaceAll('_', ' ')}',
};

/// True only when the recruiter asked for something and no answer went out.
bool _replyNeeded(String status, String topic) =>
    status == 'pending_review' &&
    (topic.startsWith('interview') || topic == 'ctc_inquiry');

/// What the message is about and what happened to it.
class _ReplyState extends StatelessWidget {
  const _ReplyState(this.reply);
  final Map<String, dynamic> reply;

  @override
  Widget build(BuildContext context) {
    String text(String key) => '${reply[key] ?? ''}'.trim().toLowerCase();
    final status = text('status').isEmpty ? 'pending_review' : text('status');
    final topic = _topic(text('classification'));
    return Wrap(
      spacing: s16,
      children: [
        if (topic.isNotEmpty) NrStatusPill(topic),
        if (_replyNeeded(status, text('classification')))
          const NrStatusPill('Reply needed', tone: NrTone.needsYou)
        else if (status == 'pending_review')
          const NrStatusPill('To review')
        else
          StatusChip(status),
      ],
    );
  }
}

/// Subject, sender and what the message is about. Tapping it opens the reply.
class _ReplyRow extends StatelessWidget {
  const _ReplyRow({
    required this.reply,
    required this.onOpen,
    required this.onMenu,
  });

  final Map<String, dynamic> reply;
  final VoidCallback onOpen;

  /// Null when nothing can be done from the row.
  final void Function(BuildContext button)? onMenu;

  @override
  Widget build(BuildContext context) {
    String text(String key) => '${reply[key] ?? ''}'.trim();
    final sender = [
      text('from_name'),
      text('from_email'),
    ].firstWhere((s) => s.isNotEmpty, orElse: () => 'Sender not provided');
    // The server stamps a reply when it reads it, not when it was written.
    final found = nrDay(text('created_at'));
    return NrListRow(
      leading: NrMonogram(sender),
      title: text('subject').isEmpty ? 'No subject' : text('subject'),
      subtitle: found.isEmpty ? sender : '$sender, found $found',
      lines: [_ReplyState(reply)],
      onTap: onOpen,
      trailing: onMenu == null
          ? null
          : Builder(
              builder: (button) => NrIconButton(
                icon: 'ellipsis-vertical',
                tooltip: 'More for this message',
                onPressed: () => onMenu!(button),
              ),
            ),
    );
  }
}

class RecruiterReplySheet extends ConsumerStatefulWidget {
  const RecruiterReplySheet({super.key, required this.reply, this.onDismiss});
  final Map<String, dynamic> reply;

  /// Closes the sheet and asks before the message is hidden.
  final VoidCallback? onDismiss;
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
              const SizedBox(height: s8),
              Text('Subject: $_subject'),
              const SizedBox(height: s8),
              Text(
                attach ? 'Attachment: your current resume' : 'No attachment',
              ),
              const Divider(height: s32),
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
    final large = nrLargeText(context);
    final save = NrButton(
      label: 'Save draft',
      kind: NrButtonKind.tonal,
      expand: large,
      onPressed: locked ? null : _save,
    );
    final send = NrButton(
      label: 'Review and send',
      height: s48,
      busy: _busy,
      onPressed: locked ? null : _send,
    );
    final small = nrType(
      context,
      NrType.small,
      color: AppTheme.textSecondaryOf(context),
    );
    return NrSheet(
      title: '${widget.reply['subject'] ?? 'Recruiter message'}',
      subtitle: 'From $_recipient',
      card: false,
      footerNote: _blocked
          ? null
          : Text(_attachResume ? 'Resume attached' : 'No attachment'),
      // The longer name needs more than half of the width.
      footer: large
          ? NrPair(send, save)
          : Row(
              spacing: s8,
              children: [
                save,
                Expanded(child: send),
              ],
            ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: s8),
            child: _ReplyState(widget.reply),
          ),
          const SizedBox(height: s8),
          NrCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (long && !_fullMessage)
                  Text(
                    body,
                    maxLines: 7,
                    overflow: TextOverflow.ellipsis,
                    style: nrType(context, NrType.text),
                  )
                else
                  SelectableText(
                    body.isEmpty ? 'The message text is not available.' : body,
                    style: nrType(context, NrType.text),
                  ),
                if (long)
                  Align(
                    alignment: AlignmentDirectional.centerStart,
                    child: NrLink(
                      _fullMessage ? 'Show less' : 'Read the whole message',
                      onPressed: () =>
                          setState(() => _fullMessage = !_fullMessage),
                    ),
                  ),
              ],
            ),
          ),
          NrSection(
            title: 'Your reply',
            child: TextField(
              controller: _draft,
              enabled: !locked,
              minLines: 6,
              maxLines: 18,
              style: nrType(context, NrType.text),
              decoration: const InputDecoration(hintText: 'Write your reply'),
            ),
          ),
          const SizedBox(height: s8),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: s8),
            child: Text(
              'Check names, salary, availability and other facts before sending.',
              style: small,
            ),
          ),
          const SizedBox(height: nrBlockGap),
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
              if (widget.onDismiss != null)
                NrListRow(
                  icon: 'x',
                  title: 'Dismiss this message',
                  subtitle: 'Hides it from your list. Nothing is sent.',
                  onTap: _busy ? null : widget.onDismiss,
                ),
            ],
          ),
          if (_blocked) ...[
            const SizedBox(height: nrBlockGap),
            InfoNotice(
              attention: widget.reply['status'] != 'sent',
              message: widget.reply['status'] == 'sent'
                  ? 'This reply has already been sent.'
                  : 'This reply is being sent, or we could not confirm that it was. Refresh the inbox before you try again.',
            ),
          ],
          if (_error != null) ...[
            const SizedBox(height: nrBlockGap),
            InfoNotice(message: _error!, attention: true),
          ],
          if (_saved != null) ...[
            const SizedBox(height: nrBlockGap),
            InfoNotice(message: _saved!),
          ],
        ],
      ),
    );
  }
}
