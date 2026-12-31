import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../state/decisions.dart';
import '../../state/providers.dart';
import '../theme.dart';
import 'attention_banner.dart' show WarmLink;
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

  /// After a Yes or a No that is saved.
  final VoidCallback? onAnswered;

  @override
  ConsumerState<ReceiptQuestion> createState() => _ReceiptQuestionState();
}

class _ReceiptQuestionState extends ConsumerState<ReceiptQuestion> {
  /// The answer that is being saved: true for Yes.
  bool? _saving;

  /// Why the last answer was not saved. It stands in the card, because a
  /// message at the bottom of the page is behind a sheet.
  String? _failed;
  bool _last = false;

  /// The next question takes the place of the answered one: the second tap of
  /// a double tap must not answer it unread.
  bool _fresh = true;
  late final Timer _read;

  @override
  void initState() {
    super.initState();
    _read = Timer(const Duration(milliseconds: 500), () => _fresh = false);
  }

  @override
  void dispose() {
    _read.cancel();
    super.dispose();
  }

  Future<void> _answer(bool yes) async {
    final job = widget.job;
    final id = jobId(job);
    final client = ref.read(clientProvider);
    if (_saving != null || _fresh || id == null || client == null) return;
    final messenger = widget.messenger ?? ScaffoldMessenger.of(context);
    // The owner can close the sheet before the server answers. What happened
    // is said all the same.
    final app = ProviderScope.containerOf(context, listen: false);
    final refused = ref.read(refusedReceiptsProvider.notifier);
    void say(String text) {
      if (!messenger.mounted) return;
      messenger.clearSnackBars();
      messenger.showSnackBar(SnackBar(content: Text(text)));
    }

    void reload() {
      app.invalidate(reviewProvider);
      app.invalidate(jobsProvider);
      if (!yes) return;
      app.invalidate(conversionProvider);
      app.invalidate(attentionProvider);
    }

    setState(() {
      _saving = yes;
      _last = yes;
      _failed = null;
    });
    String? problem;
    try {
      final result = await client.reviewAction(
        yes ? 'mark_applied' : 'not_this_mail',
        [id],
      );
      final why = (result['skipped'] as List? ?? const [])
          .whereType<Map>()
          .map((s) => '${s['reason'] ?? ''}'.trim())
          .where((s) => s.isNotEmpty)
          .join(', ');
      final done = (result['done'] as List? ?? const []).contains(id);
      // The first answer arrived and only its reply was lost, or the owner
      // answered elsewhere.
      final before =
          !done &&
          why == (yes ? 'already applied' : 'no mail is waiting for an answer');
      if (done || before) {
        if (!yes) refused.hide(job);
        say(switch ((yes, before)) {
          (true, false) => 'This job is now marked as applied.',
          (true, true) => 'This job was already marked as applied.',
          (false, false) => 'Noted. This mail is not for this job. The job stays open under Check if it was sent.',
          (false, true) => 'This mail question was already answered.',
        });
      } else {
        problem =
            '${yes ? 'Not marked as applied' : 'Your No was not saved'}'
            '${why.isEmpty ? '. Try again.' : ': $why'}';
      }
      reload();
    } on ApiException catch (error) {
      if (!yes && error.status == 422) {
        // An older server does not know this answer. The phone keeps it.
        await refused.refuse(job);
        say('Nothing was changed. The job stays under Check if it was sent.');
      } else {
        final answer = yes ? 'Yes' : 'No';
        problem = error.maybeDone
            ? 'Your server did not answer, so your $answer may not be saved. Try again.'
            : 'Your $answer was not saved. ${error.message}';
        // An answer that arrived after all takes the question away.
        if (error.maybeDone) reload();
      }
    } catch (_) {
      problem = 'Your ${yes ? 'Yes' : 'No'} was not saved. Try again.';
    }
    if (!mounted) {
      if (problem != null) say(problem);
      return;
    }
    setState(() {
      _saving = null;
      _failed = problem;
    });
    if (problem == null) widget.onAnswered?.call();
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
              // The answer closes the sheet on top, which must be its own.
              onPressed: () {
                if (_saving == null) _showMail(context, mail);
              },
            ),
          ),
          if (_failed case final failed?) ...[
            const SizedBox(height: s8),
            Semantics(
              liveRegion: true,
              child: Text(
                failed,
                key: const ValueKey('receipt-failed'),
                style: nrType(context, NrType.small, strong: true),
              ),
            ),
            Align(
              alignment: Alignment.centerLeft,
              child: WarmLink(
                'Try again',
                key: const ValueKey('receipt-again'),
                onPressed: () => _answer(_last),
              ),
            ),
          ],
          const SizedBox(height: s8),
          NrPair(
            NrButton(
              key: const ValueKey('receipt-yes'),
              label: 'Yes',
              kind: NrButtonKind.needsYou,
              busy: _saving == true,
              onPressed: _saving == false ? null : () => _answer(true),
            ),
            NrButton(
              key: const ValueKey('receipt-no'),
              label: 'No',
              kind: NrButtonKind.needsYouPlain,
              busy: _saving == false,
              onPressed: _saving == true ? null : () => _answer(false),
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
