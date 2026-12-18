import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import 'common.dart';

/// Records a user's verified outcome without starting a new application.
class ApplicationOutcomeReview extends ConsumerStatefulWidget {
  const ApplicationOutcomeReview({
    super.key,
    required this.jobId,
    required this.taskId,
    this.onRecorded,
    this.messenger,
  });

  final int jobId;
  final int taskId;
  final VoidCallback? onRecorded;
  final ScaffoldMessengerState? messenger;

  @override
  ConsumerState<ApplicationOutcomeReview> createState() =>
      _ApplicationOutcomeReviewState();
}

class _ApplicationOutcomeReviewState
    extends ConsumerState<ApplicationOutcomeReview> {
  final _note = TextEditingController();
  bool _busy = false;
  bool _recorded = false;
  String? _error;

  @override
  void dispose() {
    _note.dispose();
    super.dispose();
  }

  Future<void> _record(String outcome) async {
    if (_busy || _recorded) return;
    final messenger = widget.messenger ?? ScaffoldMessenger.of(context);
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      var checked = false;
      final applied = outcome == 'applied';
      final note = await showDialog<String>(
        context: context,
        builder: (dialogContext) => StatefulBuilder(
          builder: (context, setDialogState) => AlertDialog(
            title: Text(
              applied
                  ? 'Record an existing submission?'
                  : 'Record no submission?',
            ),
            scrollable: true,
            content: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  applied
                      ? 'Use this after you find the application in your employer account or a submission confirmation. It records the earlier attempt.'
                      : 'Use this only after you verify that the employer did not receive this application. You can review a fresh attempt separately.',
                ),
                const SizedBox(height: 16),
                CheckboxListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text(
                    'I checked the original posting and my application history.',
                  ),
                  value: checked,
                  onChanged: (value) =>
                      setDialogState(() => checked = value == true),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: _note,
                  minLines: 2,
                  maxLines: 4,
                  maxLength: 2000,
                  decoration: const InputDecoration(
                    labelText: 'What did you verify? (optional)',
                  ),
                ),
                const SizedBox(height: 8),
                const Text(
                  'This updates your record. It does not send or retry an application.',
                ),
              ],
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(dialogContext),
                child: const Text('Keep checking'),
              ),
              FilledButton(
                key: const ValueKey('confirm-reviewed-outcome'),
                onPressed: checked
                    ? () => Navigator.pop(dialogContext, _note.text.trim())
                    : null,
                child: Text(
                  applied ? 'Confirm submitted' : 'Confirm not submitted',
                ),
              ),
            ],
          ),
        ),
      );
      if (!mounted || note == null) return;
      final client = ref.read(clientProvider);
      if (client == null) {
        throw ApiException(
          'Connect to your server before updating an outcome.',
        );
      }
      final result = await client.call('review_application', {
        'job_id': widget.jobId,
        'task_id': widget.taskId,
        'outcome': outcome,
        if (note.isNotEmpty) 'note': note,
      });
      if (!mounted) return;
      if (result.isError ||
          result.result is! Map ||
          (result.result as Map)['reviewed'] != true) {
        throw ApiException(
          result.error ??
              'The outcome was not saved. Refresh and review it again.',
        );
      }
      setState(() => _recorded = true);
      ref.invalidate(jobsProvider);
      ref.invalidate(trackerProvider);
      ref.invalidate(statusProvider);
      ref.invalidate(runsProvider);
      final targetMessenger = messenger.mounted
          ? messenger
          : ScaffoldMessenger.of(context);
      targetMessenger.showSnackBar(
        SnackBar(
          content: Text(
            applied
                ? 'Recorded the existing submission you verified.'
                : 'Recorded as not submitted. No new application was started.',
          ),
        ),
      );
      widget.onRecorded?.call();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Text(
        'Verify the outcome',
        style: Theme.of(context).textTheme.titleMedium,
      ),
      const SizedBox(height: 8),
      const Text(
        'Open the original posting and check your application history before recording what happened.',
      ),
      if (_error != null) ...[
        const SizedBox(height: 12),
        InfoNotice(message: _error!, attention: true),
      ],
      const SizedBox(height: 12),
      Wrap(
        spacing: 10,
        runSpacing: 10,
        children: [
          OutlinedButton.icon(
            onPressed: _busy || _recorded ? null : () => _record('applied'),
            icon: const Icon(Icons.task_alt_rounded),
            label: const Text('I found a submitted application'),
          ),
          OutlinedButton.icon(
            onPressed: _busy || _recorded
                ? null
                : () => _record('not_submitted'),
            icon: const Icon(Icons.assignment_return_outlined),
            label: const Text('I confirmed it was not submitted'),
          ),
        ],
      ),
    ],
  );
}
