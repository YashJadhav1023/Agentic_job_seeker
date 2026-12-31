import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../api/client.dart';
import '../../models/automation_status.dart';
import '../../state/decisions.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/decision_widgets.dart' show openGmail;
import '../widgets/nextrole.dart';
import '../widgets/review_widgets.dart' show reviewProvider;
import 'recruiter_inbox_screen.dart' show recruiterInboxProvider;

/// What only the owner can decide: messages that may or may not have gone out,
/// and old jobs that failed only because a service was down.
class DecisionsScreen extends ConsumerWidget {
  const DecisionsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    if (ref.watch(clientProvider) == null) {
      return const Scaffold(
        body: NrPage(
          header: NrHeader(title: 'Please check'),
          maxWidth: 640,
          children: [
            NotConnectedCard(
              message: 'Connect your server to see what needs your answer.',
            ),
          ],
        ),
      );
    }
    final waiting = ref.watch(waitingDecisionsProvider);
    return Scaffold(
      body: NrPage(
        header: const NrHeader(title: 'Please check'),
        maxWidth: 640,
        onRefresh: () async {
          try {
            await ref
                .refresh(waitingDecisionsProvider.future)
                .then<void>((_) {});
          } catch (_) {
            // The page shows the failure and a way to try again.
          }
        },
        children: waiting.page(
          loading: () => const [
            NrSkeleton(height: 152, radius: AppTheme.radiusObject),
          ],
          onRetry: () => ref.invalidate(waitingDecisionsProvider),
          data: (data) => [
            if (data.messages.isEmpty && data.outageJobs.isEmpty)
              const NrCard(
                child: NrEmpty(
                  key: ValueKey('decisions-empty'),
                  kind: NrIllustrationKind.done,
                  title: 'Nothing to check',
                  message:
                      'If a message may not have been sent, it shows up here.',
                ),
              ),
            if (data.messages.isNotEmpty) ...[
              Text(
                'The connection ended while '
                '${data.messages.length == 1 ? 'this message was' : 'these messages were'} '
                'going out. Look where the message would be, then tell us. '
                'Your answer sends nothing.',
                style: nrType(context, NrType.text),
              ),
              const SizedBox(height: s16),
              for (final message in data.messages)
                Padding(
                  padding: const EdgeInsets.only(bottom: nrBlockGap),
                  child: _MessageCard(
                    message,
                    key: ValueKey('unsure-${message.kind}-${message.id}'),
                  ),
                ),
            ],
            if (data.outageJobs.isNotEmpty) _OutageJobs(data.outageJobs),
          ],
        ),
      ),
    );
  }
}

/// Everything a decision can change on other pages. Takes the app and not the
/// card, which is gone when the owner left the page before the server answered.
void _refreshAfter(ProviderContainer app) {
  app.invalidate(waitingDecisionsProvider);
  app.invalidate(jobsProvider);
  app.invalidate(reviewProvider);
  app.invalidate(contactsProvider);
  app.invalidate(recruiterInboxProvider);
}

void _say(ScaffoldMessengerState messenger, String text) {
  if (!messenger.mounted) return;
  messenger.clearSnackBars();
  messenger.showSnackBar(SnackBar(content: Text(text), showCloseIcon: true));
}

class _MessageCard extends ConsumerStatefulWidget {
  const _MessageCard(this.message, {super.key});
  final UnsureMessage message;

  @override
  ConsumerState<_MessageCard> createState() => _MessageCardState();
}

class _MessageCardState extends ConsumerState<_MessageCard> {
  /// The answer that is being saved.
  bool? _saving;

  /// The answer the server has. Until the list is read again the card asks no
  /// more.
  bool? _noted;

  UnsureMessage get _m => widget.message;

  String get _notSentMeans => switch (_m.kind) {
    'reply' => 'it goes back to the Recruiter inbox, under To review. It is sent only if you approve it there.',
    'whatsapp' =>
      'the contact goes back in line and can get a new message later.',
    _ => 'the job goes back in line and a new email can be sent later.',
  };

  Future<void> _decide(bool sent) async {
    final client = ref.read(clientProvider);
    if (_saving != null || _noted != null || client == null) return;
    final messenger = ScaffoldMessenger.of(context);
    final app = ProviderScope.containerOf(context, listen: false);
    if (!sent) {
      final sure = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          scrollable: true,
          title: const Text('Are you sure it was not sent?'),
          content: Text(
            'Then $_notSentMeans\n\n'
                    'If it was sent after all, '
                    '${_m.to.isEmpty ? 'this person' : _m.to} can get it twice. '
                    '${_m.check}'
                .trim(),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('Go back'),
            ),
            FilledButton(
              key: const ValueKey('unsure-confirm'),
              onPressed: () => Navigator.pop(context, true),
              child: const Text('It was not sent'),
            ),
          ],
        ),
      );
      if (sure != true || !mounted) return;
    }
    setState(() => _saving = sent);
    try {
      final r = await client.call('decide_message', {
        'kind': _m.kind,
        'id': _m.id,
        'sent': sent,
      });
      final result = r.result;
      if (r.isError || result is! Map || result['ok'] != true) {
        throw ApiException(
          r.error ?? 'Your answer was not saved. Please try again.',
        );
      }
      if (mounted) setState(() => _noted = sent);
      _say(
        messenger,
        sent
            ? 'Noted as sent. It is not sent again.'
            : _m.kind == 'reply'
            ? 'Noted as not sent. The reply is back in the Recruiter inbox.'
            : 'Noted as not sent. It is back in line.',
      );
      _refreshAfter(app);
    } catch (error) {
      // Another phone may have answered, or the answer arrived after all.
      _refreshAfter(app);
      _say(messenger, stopRefusalMessage(error) ?? '$error');
    } finally {
      if (mounted) setState(() => _saving = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    final text = nrType(context, NrType.text);
    final small = nrType(
      context,
      NrType.small,
      color: NrColors.of(context).text2,
    );
    final at = nrWhen(_m.at);
    Widget means(String answer, String what) => Text.rich(
      TextSpan(
        children: [
          TextSpan(
            text: '$answer: ',
            style: nrType(context, NrType.small, strong: true),
          ),
          TextSpan(text: what),
        ],
      ),
      style: small,
    );
    return NrCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            'We don\'t know if this was sent',
            style: nrType(context, NrType.title),
          ),
          const SizedBox(height: s8),
          Text(
            [_m.what, if (_m.to.isNotEmpty) 'to ${_m.to}'].join(' '),
            style: text,
          ),
          if (_m.subject.isNotEmpty)
            Text('Subject: ${_m.subject}', style: text),
          if (at.isNotEmpty) Text(at, style: small),
          if (_m.check.isNotEmpty) ...[
            const SizedBox(height: s16),
            Text(_m.check, style: nrType(context, NrType.text, strong: true)),
          ],
          if (_m.kind != 'whatsapp')
            Align(
              alignment: Alignment.centerLeft,
              child: NrLink('Open Gmail', onPressed: () => openGmail(context)),
            )
          else
            const SizedBox(height: s16),
          means('Sent', 'it is noted as sent and is not sent again.'),
          const SizedBox(height: s4),
          means('Not sent', _notSentMeans),
          const SizedBox(height: s16),
          if (_noted case final sent?)
            Text(
              sent ? 'Noted as sent.' : 'Noted as not sent.',
              style: nrType(context, NrType.text, strong: true),
            )
          else
            NrPair(
              NrButton(
                key: ValueKey('sent-${_m.kind}-${_m.id}'),
                label: 'Sent',
                kind: NrButtonKind.tonal,
                busy: _saving == true,
                onPressed: _saving == null ? () => _decide(true) : null,
              ),
              NrButton(
                key: ValueKey('not-sent-${_m.kind}-${_m.id}'),
                label: 'Not sent',
                kind: NrButtonKind.outlined,
                busy: _saving == false,
                onPressed: _saving == null ? () => _decide(false) : null,
              ),
            ),
        ],
      ),
    );
  }
}

class _OutageJobs extends ConsumerStatefulWidget {
  const _OutageJobs(this.jobs);
  final List<OutageJob> jobs;

  @override
  ConsumerState<_OutageJobs> createState() => _OutageJobsState();
}

class _OutageJobsState extends ConsumerState<_OutageJobs> {
  static const _page = 20;

  /// The server takes at most this many at once.
  static const _most = 100;
  int _shown = _page;

  /// The jobs that are being put back, or empty.
  Set<int> _busy = const {};

  /// Back in line, but still in the list until it is read again.
  Set<int> _gone = const {};

  @override
  void didUpdateWidget(_OutageJobs old) {
    super.didUpdateWidget(old);
    if (!identical(old.jobs, widget.jobs)) _gone = const {};
  }

  /// What may still hold the work back after a retry.
  String _held() {
    final status = ref.read(statusProvider).value;
    if (status == null) return '';
    if (AutomationStatus(status).paused) {
      return '\n\nAutomatic mode is off now. Nothing goes out until you turn it on.';
    }
    if (status['dry_run_default'] == true) {
      return '\n\nPractice mode is on for scheduled runs. Nothing goes out until you change that in your profile, under Sending for real, or start a real run yourself.';
    }
    return '';
  }

  Future<void> _retry(List<OutageJob> jobs) async {
    final client = ref.read(clientProvider);
    if (_busy.isNotEmpty || jobs.isEmpty || client == null) return;
    final messenger = ScaffoldMessenger.of(context);
    final app = ProviderScope.containerOf(context, listen: false);
    final one = jobs.length == 1;
    final job = jobs.first;
    final name = [job.title, job.company].where((s) => s.isNotEmpty).join(', ');
    final sure = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        scrollable: true,
        title: Text(one ? 'Retry this job?' : 'Retry ${jobs.length} jobs?'),
        content: Text(
          [
                if (one && name.isNotEmpty) name,
                if (one && job.maybeSent)
                  'The first email may have arrived. Look in Gmail\'s Sent folder first'
                      '${job.to.isEmpty ? '' : ' for ${job.to}'}. '
                      'If it is there, a retry can send it twice.',
                one
                    ? 'This is a real application or email, not practice. The job goes back in line, and a later run sends it within your daily limits.'
                    : 'These are real applications or emails, not practice. The jobs go back in line, and later runs send them within your daily limits.',
              ].join('\n\n') +
              _held(),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Go back'),
          ),
          FilledButton(
            key: const ValueKey('outage-confirm'),
            onPressed: () => Navigator.pop(context, true),
            child: Text(one ? 'Retry' : 'Retry all ${jobs.length}'),
          ),
        ],
      ),
    );
    if (sure != true || !mounted) return;
    final ids = [for (final j in jobs) j.jobId];
    setState(() => _busy = ids.toSet());
    var done = 0;
    var left = 0;
    try {
      for (var i = 0; i < ids.length; i += _most) {
        final r = await client.call('retry_outage_jobs', {
          'job_ids': ids.skip(i).take(_most).toList(),
        });
        final result = r.result;
        if (r.isError || result is! Map || result['done'] is! List) {
          throw ApiException(r.error ?? 'The jobs were not put back in line.');
        }
        done += (result['done'] as List).length;
        if (mounted) {
          _gone = {..._gone, ...(result['done'] as List).whereType<int>()};
        }
        left += (result['skipped'] as List? ?? const []).length;
      }
      _say(
        messenger,
        done == 0
            ? 'Nothing was put back in line. ${one ? 'This job' : 'These jobs'} changed in the meantime.'
            : '${done == 1 ? '1 job is' : '$done jobs are'} back in line.'
                  '${left > 0 ? ' $left changed in the meantime and ${left == 1 ? 'was' : 'were'} left alone.' : ''}',
      );
      _refreshAfter(app);
    } catch (error) {
      _refreshAfter(app);
      _say(
        messenger,
        done == 0
            ? '$error'
            : '${done == 1 ? '1 job is' : '$done jobs are'} back in line. For the others: $error',
      );
    } finally {
      if (mounted) setState(() => _busy = const {});
    }
  }

  @override
  Widget build(BuildContext context) {
    // An alert opens this page without Home: the question before a retry needs
    // to know what holds the work back.
    ref.listen(statusProvider, (_, _) {});
    final jobs = [
      for (final job in widget.jobs)
        if (!_gone.contains(job.jobId)) job,
    ];
    if (jobs.isEmpty) return const SizedBox.shrink();
    final safe = [
      for (final job in jobs)
        if (!job.maybeSent) job,
    ];
    final shown = jobs.take(_shown);
    return NrSection(
      title: jobs.length == 1
          ? '1 job stopped by an outage'
          : '${jobs.length} jobs stopped by an outage',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: s16,
        children: [
          Text(
            'These failed only because email did not work at that time. You can try them again.',
            style: nrType(context, NrType.text),
          ),
          if (safe.length > 1)
            NrButton(
              key: const ValueKey('outage-retry-all'),
              label: safe.length == jobs.length
                  ? 'Retry all ${jobs.length}'
                  : 'Retry the ${safe.length} not sent',
              kind: NrButtonKind.tonal,
              busy: _busy.length > 1,
              onPressed: _busy.isEmpty ? () => _retry(safe) : null,
            ),
          NrGroup(
            children: [
              for (final job in shown)
                NrListRow(
                  key: ValueKey('outage-${job.jobId}'),
                  title: job.title.isEmpty ? 'Job ${job.jobId}' : job.title,
                  subtitle: [
                    job.company,
                    nrDay(job.at),
                  ].where((s) => s.isNotEmpty).join(', '),
                  lines: [
                    if (job.maybeSent)
                      Text(
                        'May have been sent. Check first.',
                        style: nrType(
                          context,
                          NrType.small,
                          strong: true,
                          color: NrColors.of(context).needsYouText,
                        ),
                      ),
                  ],
                  trailing: NrButton(
                    key: ValueKey('outage-retry-${job.jobId}'),
                    label: 'Retry',
                    kind: NrButtonKind.outlined,
                    expand: false,
                    busy: _busy.length == 1 && _busy.contains(job.jobId),
                    onPressed: _busy.isEmpty ? () => _retry([job]) : null,
                  ),
                ),
              if (jobs.length > _shown)
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: s16),
                  child: Align(
                    alignment: Alignment.centerLeft,
                    child: NrLink(
                      'Show more (${jobs.length - _shown} left)',
                      onPressed: () => setState(() => _shown += _page),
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
