import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../state/decisions.dart';
import '../../state/providers.dart';
import '../theme.dart';
import 'attention_banner.dart' show WarmLink;
import 'common.dart';
import 'conversion.dart';
import 'job_widgets.dart';
import 'nextrole.dart';
import 'review_widgets.dart';

/// Opens Gmail. Nothing about the mail is in the address.
Future<bool> openGmail(BuildContext context) =>
    openJobPosting(context, 'https://mail.google.com/mail/');

/// [item] as the owner left it: after a No the mail is no longer spoken of.
Map<String, dynamic> withoutRefusedReceipt(
  Map<String, dynamic> item,
  Set<String> refused,
) => maybeReceipt(item) == null || asksAboutReceipt(item, refused)
    ? item
    : ({...item}
        ..remove('maybe_receipt')
        ..['reason'] =
            'The form was sent, but the site did not confirm it. You said that the mail we found is not for this job.');

/// "Is this for this job?" about a mail that is probably, but not surely, the
/// receipt. Only a Yes marks the job as applied.
class ReceiptQuestion extends ConsumerStatefulWidget {
  const ReceiptQuestion({
    super.key,
    required this.job,
    this.showJob = true,
    this.messenger,
    this.onAnswered,
  });
  final Map<String, dynamic> job;

  /// False where the job already stands above.
  final bool showJob;
  final ScaffoldMessengerState? messenger;

  /// After a Yes the server took, or a No.
  final VoidCallback? onAnswered;

  @override
  ConsumerState<ReceiptQuestion> createState() => _ReceiptQuestionState();
}

class _ReceiptQuestionState extends ConsumerState<ReceiptQuestion> {
  bool _busy = false;

  /// The next question takes the place of the answered one: the second tap of
  /// a double tap must not answer it unread.
  bool _fresh = true;
  late final Timer _read;

  @override
  void initState() {
    super.initState();
    _read = Timer(
      const Duration(milliseconds: 500),
      () => _fresh = false,
    );
  }

  @override
  void dispose() {
    _read.cancel();
    super.dispose();
  }

  Future<void> _yes() async {
    final id = jobId(widget.job);
    final client = ref.read(clientProvider);
    if (_busy || _fresh || id == null || client == null) return;
    final messenger = widget.messenger ?? ScaffoldMessenger.of(context);
    setState(() => _busy = true);
    try {
      final result = await client.reviewAction('mark_applied', [id]);
      final why = (result['skipped'] as List? ?? const [])
          .whereType<Map>()
          .map((s) => '${s['reason'] ?? ''}'.trim())
          .where((s) => s.isNotEmpty)
          .join(', ');
      // The first Yes arrived and only its reply was lost, or the job was
      // marked elsewhere.
      final before = why == 'already applied';
      final done =
          before || (result['done'] as List? ?? const []).contains(id);
      if (!mounted) return;
      ref.invalidate(reviewProvider);
      ref.invalidate(conversionProvider);
      ref.invalidate(jobsProvider);
      ref.invalidate(attentionProvider);
      if (messenger.mounted) {
        messenger.clearSnackBars();
        messenger.showSnackBar(
          SnackBar(
            content: Text(
              before
                  ? 'This job was already marked as applied.'
                  : done
                  ? 'This job is now marked as applied.'
                  : 'Not marked as applied${why.isEmpty ? '. Try again.' : ': $why'}',
            ),
          ),
        );
      }
      if (done) widget.onAnswered?.call();
    } catch (error) {
      if (mounted) {
        ref.invalidate(reviewProvider);
        ref.invalidate(jobsProvider);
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

  void _no() {
    if (_busy || _fresh) return;
    final messenger = widget.messenger ?? ScaffoldMessenger.of(context);
    final done = widget.onAnswered;
    ref.read(refusedReceiptsProvider.notifier).refuse(widget.job);
    messenger.clearSnackBars();
    messenger.showSnackBar(
      const SnackBar(
        content: Text(
          'Nothing was changed. The job stays under Check if it was sent.',
        ),
      ),
    );
    done?.call();
  }

  @override
  Widget build(BuildContext context) {
    final mail = maybeReceipt(widget.job) ?? const {};
    final small = nrType(context, NrType.small);
    final from = '${mail['from'] ?? ''}'.trim();
    final subject = '${mail['subject'] ?? ''}'.trim();
    final at = nrWhen(mail['at'], assumeUtc: true);
    final place = [
      jobText(widget.job, 'title'),
      jobText(widget.job, 'company'),
    ].where((s) => s.isNotEmpty).join(', ');
    final strong = nrType(context, NrType.text, strong: true);
    return NrCard(
      color: NrColors.of(context).needsYouSoft,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text('Is this for this job?', style: nrType(context, NrType.title)),
          const SizedBox(height: s8),
          Text(
            'This mail looks like the answer to your application. '
            'Yes marks the job as applied. No keeps it open.',
            style: small,
          ),
          const SizedBox(height: s16),
          if (widget.showJob && place.isNotEmpty) ...[
            Text('Job: $place', style: strong),
            const SizedBox(height: s8),
          ],
          Text(
            'Mail: ${subject.isEmpty ? 'no subject' : subject}',
            style: strong,
          ),
          if (from.isNotEmpty) Text('From $from', style: small),
          if (at.isNotEmpty) Text(at, style: small),
          Align(
            alignment: Alignment.centerLeft,
            child: WarmLink(
              'Look at the mail',
              key: const ValueKey('receipt-look'),
              onPressed: () => _showMail(context, mail),
            ),
          ),
          const SizedBox(height: s8),
          NrPair(
            NrButton(
              key: const ValueKey('receipt-yes'),
              label: 'Yes',
              kind: NrButtonKind.needsYou,
              busy: _busy,
              onPressed: _yes,
            ),
            NrButton(
              key: const ValueKey('receipt-no'),
              label: 'No',
              kind: NrButtonKind.needsYouPlain,
              onPressed: _busy ? null : _no,
            ),
          ),
        ],
      ),
    );
  }
}

/// What the app knows about the mail, and the way to the full one.
void _showMail(BuildContext context, Map<String, dynamic> mail) {
  final subject = '${mail['subject'] ?? ''}'.trim();
  final from = '${mail['from'] ?? ''}'.trim();
  final at = nrWhen(mail['at'], assumeUtc: true);
  showNrSheet<void>(
    context,
    builder: (context) => NrSheet(
      title: 'The mail',
      footer: NrButton(
        key: const ValueKey('receipt-gmail'),
        label: subject.isEmpty ? 'Open Gmail' : 'Copy the subject, open Gmail',
        icon: 'external-link',
        onPressed: () async {
          if (subject.isNotEmpty) {
            try {
              await Clipboard.setData(ClipboardData(text: subject));
            } on PlatformException {
              // Gmail still opens; the subject stands on the sheet.
            }
          }
          if (context.mounted) await openGmail(context);
        },
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: s8,
        children: [
          Text(
            subject.isEmpty ? 'No subject' : subject,
            style: nrType(context, NrType.title),
          ),
          if (from.isNotEmpty)
            Text('From $from', style: nrType(context, NrType.text)),
          if (at.isNotEmpty)
            Text('Received $at', style: nrType(context, NrType.text)),
          Text(
            'The app keeps only this. To read the whole mail, open Gmail and search for the subject.',
            style: nrType(
              context,
              NrType.small,
              color: NrColors.of(context).text2,
            ),
          ),
        ],
      ),
    ),
  );
}

/// The jobs of [review] with an open mail question.
List<Map<String, dynamic>> openReceipts(
  Map<String, dynamic>? review,
  Set<String> refused,
) => [
  for (final item in (review?['items'] as List? ?? const []).whereType<Map>())
    if (asksAboutReceipt(item.cast<String, dynamic>(), refused))
      item.cast<String, dynamic>(),
];

String unsureTitle(int messages) => messages == 1
    ? 'Was this message sent?'
    : 'Were these $messages messages sent?';

/// Rows to the page where the owner decides. Empty with nothing to decide.
List<Widget> decisionRows(
  BuildContext context,
  WaitingDecisions? waiting, {
  VoidCallback? before,
  bool withMessages = true,
}) {
  final messages = withMessages ? waiting?.messages.length ?? 0 : 0;
  final jobs = waiting?.outageJobs.length ?? 0;
  void open() {
    final router = GoRouter.of(context);
    before?.call();
    router.push('/decisions');
  }

  return [
    if (messages > 0)
      NrListRow(
        key: const ValueKey('decide-messages'),
        icon: 'mail',
        tint: NrTint.needsYou,
        title: unsureTitle(messages),
        subtitle: 'We don\'t know. Look and tell us.',
        onTap: open,
      ),
    if (jobs > 0)
      NrListRow(
        key: const ValueKey('decide-outage'),
        icon: 'refresh-cw',
        title: jobs == 1
            ? '1 job stopped by an outage'
            : '$jobs jobs stopped by an outage',
        subtitle: 'You can try ${jobs == 1 ? 'it' : 'them'} again.',
        onTap: open,
      ),
  ];
}
