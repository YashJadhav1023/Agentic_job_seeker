import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import 'nextrole.dart';

/// Convert the hub's pause refusal into the name of the switch in the app.
String? stopRefusalMessage(Object? reason) {
  final message = '$reason'.toLowerCase();
  if (!message.contains('applications are paused') &&
      !message.contains('kill-switch') &&
      !message.contains('kill switch') &&
      !message.contains('stop is on')) {
    return null;
  }
  return 'Automatic mode is off. Applications are paused. Turn it on from Home, then try again.';
}

void showLaunchError(
  BuildContext context,
  Object error, {
  ScaffoldMessengerState? messenger,
}) {
  final stop = stopRefusalMessage(error);
  final target = messenger ?? ScaffoldMessenger.of(context);
  target.hideCurrentSnackBar();
  target.showSnackBar(
    SnackBar(
      content: Text(stop ?? '$error'),
      duration: Duration(seconds: stop == null ? 4 : 30),
      showCloseIcon: true,
    ),
  );
}

/// Pretty, copyable JSON viewer for raw tool output.
class JsonView extends StatelessWidget {
  const JsonView(this.data, {super.key});
  final dynamic data;

  @override
  Widget build(BuildContext context) {
    final text = const JsonEncoder.withIndent('  ').convert(data);
    return Card(
      child: Stack(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(s16, s16, s56, s16),
            child: SelectableText(
              text,
              style: nrType(
                context,
                NrType.small,
              ).copyWith(fontFamily: 'monospace'),
            ),
          ),
          Positioned(
            right: s4,
            top: s4,
            child: IconButton(
              tooltip: 'Copy',
              icon: Icon(
                Icons.copy,
                size: s24,
                color: AppTheme.textSecondaryOf(context),
              ),
              onPressed: () {
                Clipboard.setData(ClipboardData(text: text));
                ScaffoldMessenger.of(context).showSnackBar(
                  const SnackBar(content: Text('Copied to clipboard')),
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}

/// True for transport failures (timeout, DNS, refused, unreachable), as opposed
/// to the server answering with an error.
bool isUnreachableError(Object error) {
  if (error is ApiException && error.status != null) return false;
  if (error is ApiException && error.maybeDone) return true;
  final lower = '$error'.toLowerCase();
  return const [
    'cannot reach server',
    'timeout',
    'timed out',
    'socketexception',
    'failed host lookup',
    'connection refused',
    'network is unreachable',
    'no route to host',
    'connection reset',
    'handshake',
  ].any(lower.contains);
}

/// Stands above a list whose last refresh failed.
const staleListNote = 'This list may be old. It could not be refreshed.';

/// A page while its list loads, fails or is there. A failed refresh never takes
/// away what is on screen, with an answer half typed in it: the last list stays
/// and a line says that it may be old. Only a refused access code replaces it,
/// because then nothing works until the code is right. Started answers stay in
/// [answerDraftsProvider].
extension NrAsyncPage<T> on AsyncValue<T> {
  bool get keepsOldValue {
    final error = this.error;
    return hasError &&
        hasValue &&
        !(error is ApiException && (error.unauthorized || error.lockedOut));
  }

  List<Widget> page({
    required List<Widget> Function() loading,
    required VoidCallback onRetry,
    required List<Widget> Function(T value) data,
  }) => when(
    skipLoadingOnRefresh: true,
    // After a failed refresh the list is asked for again by itself, several
    // times. That is no first load: what is on screen stays.
    skipLoadingOnReload: keepsOldValue,
    skipError: keepsOldValue,
    loading: loading,
    error: (error, _) => [ErrorPanel(error: error, onRetry: onRetry)],
    data: (value) => [
      if (keepsOldValue)
        Padding(
          key: const ValueKey('page-old'),
          padding: const EdgeInsets.only(bottom: s8),
          child: NrPartError(staleListNote, onRetry: onRetry),
        )
      else // Holds the place, so the parts below keep what is typed in them.
        const SizedBox.shrink(),
      ...data(value),
    ],
  );
}

/// The words of the system behind an error, for whoever fixes it.
String technicalDetail(Object error) =>
    error is ApiException ? error.detail ?? '$error' : '$error';

class ErrorPanel extends ConsumerStatefulWidget {
  const ErrorPanel({super.key, required this.error, required this.onRetry});
  final Object error;
  final VoidCallback onRetry;

  @override
  ConsumerState<ErrorPanel> createState() => _ErrorPanelState();
}

class _ErrorPanelState extends ConsumerState<ErrorPanel> {
  /// Runs while the next try is under way: the panel stays until it is over,
  /// and without a sign the tap seems to do nothing.
  Timer? _trying;

  void _retry() {
    _trying?.cancel();
    setState(() {
      _trying = Timer(const Duration(seconds: 15), _tried);
    });
    // The owner asks, so the server is asked, also after it refused the code.
    ref.read(clientProvider)?.askAgain();
    widget.onRetry();
  }

  void _tried() {
    _trying?.cancel();
    if (mounted) setState(() => _trying = null);
  }

  @override
  void didUpdateWidget(ErrorPanel old) {
    super.didUpdateWidget(old);
    if (!identical(old.error, widget.error)) {
      _trying?.cancel();
      _trying = null;
    }
  }

  @override
  void dispose() {
    _trying?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final error = widget.error;
    final raw = '$error';
    final lower = raw.toLowerCase();
    final unauth = error is ApiException && error.unauthorized;
    final notConfigured = lower.contains('not configured');
    final timedOut = lower.contains('timeout') || lower.contains('timed out');
    final serverError =
        error is ApiException && error.status != null && error.status! >= 500;
    final locked = error is ApiException && error.lockedOut;
    final opens = error is ApiException ? error.retryAfter : null;
    // It answered, so it runs and this phone reaches it.
    final refused =
        !unauth &&
        !serverError &&
        error is ApiException &&
        error.status != null;
    final unreachable =
        !notConfigured &&
        !unauth &&
        !serverError &&
        !refused &&
        isUnreachableError(error);
    // Show the host that was tried so a stale saved address is obvious. The
    // app never switches hosts on its own: the token only goes where the
    // owner points it.
    final baseUrl = ref.watch(savedBaseUrlProvider);
    final host = Uri.tryParse(baseUrl)?.host ?? '';
    final router = GoRouter.maybeOf(context);
    final hint = notConfigured
        ? 'Open Settings to enter your web address and access code.'
        : unauth
        ? 'Your access code does not match the server. Check or update it in Settings, then try again.'
        : locked
        ? 'A wrong access code was sent too many times, so your server answers nobody on this network until ${opens == null ? '15 minutes later' : TimeOfDay.fromDateTime(opens).format(context)}. Wait, check the code in Settings, then try again.'
        : refused
        ? 'Your server answered, but it could not do this. It gave this reason:'
        : unreachable && host.isNotEmpty
        ? 'This phone could not reach the saved server. If your server moved to a new address, change it in Settings.'
        : serverError
        ? 'The server hit an unexpected error. Wait a moment and try again.'
        : timedOut
        ? 'The server took too long to respond. Make sure it is running and reachable on your network, then try again.'
        : 'Check that your server is running and this device can reach it, then try again.';
    // Trying again cannot help while the address or the code is missing or
    // wrong, so Settings is then the main button.
    final settingsFirst = (unauth || notConfigured) && router != null;
    final settings = router == null || !(unreachable || locked || settingsFirst)
        ? null
        : NrButton(
            key: const ValueKey('change-server-address'),
            kind: settingsFirst ? NrButtonKind.primary : NrButtonKind.plain,
            onPressed: () => router.push(
              '/settings?focus=${unauth || locked ? 'token' : 'server'}',
            ),
            label: notConfigured
                ? 'Open server settings'
                : unauth
                ? 'Update access code'
                : locked
                ? 'Check access code'
                : 'Change server address',
          );
    final retry = NrButton(
      label: 'Try again',
      onPressed: _retry,
      busy: _trying != null,
      kind: settingsFirst ? NrButtonKind.plain : NrButtonKind.primary,
    );
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.symmetric(horizontal: s16, vertical: s16),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 420),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Center(
                child: NrIconTile('circle-alert', tint: NrTint.failed),
              ),
              const SizedBox(height: s16),
              Text(
                notConfigured
                    ? 'Connect to your server first'
                    : unauth
                    ? 'Your access code was not accepted'
                    : unreachable
                    ? 'Could not reach your server'
                    : locked
                    ? 'Locked after wrong access codes'
                    : serverError
                    ? 'Server error'
                    : 'Connection error',
                textAlign: TextAlign.center,
                style: nrType(context, NrType.title),
              ),
              const SizedBox(height: s8),
              Text(
                hint,
                textAlign: TextAlign.center,
                style: nrType(
                  context,
                  NrType.text,
                  color: AppTheme.textSecondaryOf(context),
                ),
              ),
              if (!unreachable && !locked) ...[
                const SizedBox(height: s8),
                Text(
                  raw,
                  textAlign: TextAlign.center,
                  style: nrType(
                    context,
                    NrType.small,
                    color: AppTheme.textSecondaryOf(context),
                  ),
                ),
              ],
              const SizedBox(height: s24),
              if (settingsFirst) ...[
                settings!,
                const SizedBox(height: s8),
                retry,
              ] else ...[
                retry,
                if (settings != null) ...[const SizedBox(height: s8), settings],
              ],
              // The technical line helps whoever fixes it, not the owner.
              if (unreachable)
                NrErrorDetails(technicalDetail(error), host: host),
            ],
          ),
        ),
      ),
    );
  }
}

/// The technical line of an error and the address that was tried, closed until
/// asked for.
class NrErrorDetails extends StatefulWidget {
  const NrErrorDetails(this.text, {super.key, required this.host});
  final String text;
  final String host;

  @override
  State<NrErrorDetails> createState() => _NrErrorDetailsState();
}

class _NrErrorDetailsState extends State<NrErrorDetails> {
  bool _open = false;

  @override
  Widget build(BuildContext context) {
    if (!_open) {
      return NrButton(
        label: 'Technical details',
        kind: NrButtonKind.plain,
        onPressed: () => setState(() => _open = true),
      );
    }
    return Padding(
      padding: const EdgeInsets.only(top: s16),
      child: Column(
        children: [
          if (widget.host.isNotEmpty)
            Text(
              'Tried: ${widget.host}',
              key: const ValueKey('error-tried-host'),
              textAlign: TextAlign.center,
              style: nrType(context, NrType.small, strong: true),
            ),
          SelectableText(
            widget.text,
            textAlign: TextAlign.center,
            style: nrType(
              context,
              NrType.small,
              color: AppTheme.textSecondaryOf(context),
            ),
          ),
        ],
      ),
    );
  }
}

/// Status of a job, email or sign-in in words. Only a result that was proven is
/// green; "practice" and "check if sent" never are.
class StatusChip extends StatelessWidget {
  const StatusChip(this.label, {super.key, this.isMini = false});
  final String label;

  /// Kept for old calls; every status has the same size.
  final bool isMini;

  @override
  Widget build(BuildContext context) {
    final (NrTone tone, String? icon) = switch (label.toLowerCase()) {
      'applied' || 'valid' || 'logged in' => (NrTone.success, 'check'),
      'emailed' || 'sent' || 'replied' => (NrTone.success, 'mail'),
      'running' || 'in_progress' => (NrTone.info, 'loader'),
      'failed' ||
      'error' ||
      'invalid' ||
      'blocked' => (NrTone.danger, 'circle-alert'),
      'dry_run' ||
      'dry-run' ||
      'preview' ||
      'previewed' => (NrTone.neutral, 'shield'),
      'medium' ||
      'warning' ||
      'retryable' ||
      'form_unconfirmed' ||
      'form_submitted' ||
      'requires_input' ||
      'human_check' ||
      'company_site' ||
      'check_sent' ||
      'sign_in' ||
      'needs_review' ||
      'pending_review' ||
      'send_uncertain' ||
      'login_required' => (NrTone.needsYou, null),
      _ => (NrTone.neutral, null),
    };
    return NrStatusPill(statusLabel(label), tone: tone, icon: icon);
  }
}

/// Question text to show for a saved/pending form question. A checkbox option
/// (e.g. "$36,000 to $45,000 per year") carries the group's prompt as
/// `context`; show both so it reads as a question, not a bare option.
String questionLabel(Map<dynamic, dynamic> q) {
  final question = '${q['question'] ?? ''}'.trim();
  final context = '${q['context'] ?? ''}'.trim();
  return context.isEmpty ? question : '$context: $question';
}

String statusLabel(String status) => switch (status.toLowerCase()) {
  'to_apply_group' => 'To apply',
  'applied_group' => 'Applied',
  'failed_group' => 'Failed or retryable',
  'archived_group' => 'Skipped',
  'new' => 'Discovered',
  'scored' => 'Ready to review',
  'applied' => 'Applied',
  'already_applied' => 'Already applied',
  'reviewed_not_submitted' => 'Verified not submitted',
  'emailed' || 'sent' => 'Email sent',
  'replied' => 'Reply received',
  // The same words on Jobs, Review and Activity.
  'form_unconfirmed' || 'form_submitted' || 'check_sent' => 'Check if sent',
  'requires_input' => 'Needs your answers',
  'human_check' => 'Human check on site',
  'company_site' => 'Apply on company site',
  'ready' => 'Ready to apply',
  'needs_review' || 'pending_review' => 'Needs you',
  'retryable' => 'Technical error · retry later',
  'closed' => 'Job closed',
  'previewed' => 'Practice, not sent',
  'send_uncertain' => 'Send needs verification',
  'sending' => 'Sending',
  'login_required' || 'sign_in' => 'Sign in needed',
  'dry_run' || 'dry-run' => 'Practice',
  'no_contact' => 'Contact unavailable',
  'skip' || 'skipped' => 'Skipped',
  'ok' || 'done' => 'Done',
  'waiting' => 'Waiting',
  'queued' => 'Queued',
  'running' || 'in_progress' => 'Running',
  'stopped' => 'Stopped',
  'failed' || 'error' => 'Failed',
  'cancelled' || 'canceled' => 'Cancelled',
  _ => status.replaceAll('_', ' '),
};

String friendlyPlatformName(Object rawKey) {
  final clean = '$rawKey'.trim().toLowerCase().replaceAll('_', ' ');
  return switch (clean) {
    'linkedin' => 'LinkedIn',
    'linkedin search' => 'LinkedIn search',
    'naukri' => 'Naukri',
    'naukri search' => 'Naukri search',
    'indeed' => 'Indeed',
    'indeed search' => 'Indeed search',
    _ =>
      clean.isEmpty ? 'Site' : '${clean[0].toUpperCase()}${clean.substring(1)}',
  };
}

String _cooldownSiteName(Object rawKey) {
  final clean = '$rawKey'.trim().toLowerCase().replaceAll('_', ' ');
  if (clean.contains('naukri')) return 'Naukri';
  if (clean.contains('linkedin')) return 'LinkedIn';
  if (clean.contains('indeed')) return 'Indeed';
  return friendlyPlatformName(rawKey);
}

final _cooldownRawCodeRx = RegExp(
  r'\b(?:BLOCKED|NAVIGATION_ERROR|ERR_[A-Z0-9_]+|HTTP_\d+|PLAYWRIGHT|[A-Z]{3,}_[A-Z0-9_]+)\b|navigation timeout|access denied|timed out',
  caseSensitive: false,
);
final _cooldownRetryTimeRx = RegExp(
  r'\b(?:resumes|until)\s+([0-9]{1,2}:[0-9]{2}(?:\s+(?:today|tomorrow|\d{1,2}\s+[A-Za-z]{3}))?)',
  caseSensitive: false,
);

/// Converts raw backend cooldown strings (e.g. `BLOCKED naukri navigation timeout`)
/// into plain calm sentences without technical codes.
String friendlyCooldownMessage(Object rawKey, Object? rawValue) {
  final text = '${rawValue ?? ''}'.trim();
  if (!_cooldownRawCodeRx.hasMatch(text)) {
    return text;
  }
  final site = _cooldownSiteName(rawKey);
  final keyLower = '$rawKey'.trim().toLowerCase();
  final isSearch = keyLower.contains('search');
  final timeMatch = _cooldownRetryTimeRx.firstMatch(text);
  final when = timeMatch != null ? timeMatch.group(1)!.trim() : 'later';
  if (isSearch) {
    return '$site blocks our server. Search $site on your phone. We try again $when.';
  }
  return '$site blocks our server. Open $site on your phone. We try again $when.';
}

bool isStandaloneCooldownMessage(String message) =>
    message.contains('blocks our server.');

/// Reusable disconnected state used consistently across all five main tabs.
/// Opens `/settings` on the root navigator so the active tab stays selected
/// and Back returns directly to it.
class NotConnectedCard extends StatelessWidget {
  const NotConnectedCard({
    super.key = const ValueKey('not-connected-card'),
    this.title = 'Connect your server',
    required this.message,
    this.buttonLabel = 'Connect your server',
    this.icon = 'wifi-off',
    this.focusServer = false,
    this.onConnect,
  });

  final String title;
  final String message;
  final String buttonLabel;

  /// Kept for callers; the shared illustration is drawn instead.
  final String icon;
  final bool focusServer;
  final VoidCallback? onConnect;

  @override
  Widget build(BuildContext context) {
    final router = GoRouter.maybeOf(context);
    final handleConnect =
        onConnect ??
        (router == null
            ? null
            : () => router.push(
                focusServer ? '/settings?focus=server' : '/settings',
              ));
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: s32),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 420),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Center(
                child: NrIllustration(NrIllustrationKind.disconnected),
              ),
              const SizedBox(height: s24),
              Text(
                title,
                textAlign: TextAlign.center,
                style: nrType(context, NrType.title),
              ),
              const SizedBox(height: s8),
              Text(
                message,
                textAlign: TextAlign.center,
                style: nrType(
                  context,
                  NrType.text,
                  color: AppTheme.textSecondaryOf(context),
                ),
              ),
              const SizedBox(height: s24),
              NrButton(
                key: const ValueKey('not-connected-connect'),
                label: buttonLabel,
                icon: 'link',
                onPressed: handleConnect,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class InfoNotice extends StatelessWidget {
  const InfoNotice({
    super.key,
    required this.message,
    this.icon = Icons.info_outline_rounded,
    this.attention = false,
    this.action,
  });
  final String message;
  final IconData icon;
  final bool attention;
  final Widget? action;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(s16),
    decoration: BoxDecoration(
      color: attention
          ? AppTheme.warnSoftOf(context)
          : AppTheme.softOf(context),
      borderRadius: BorderRadius.circular(AppTheme.radiusObject),
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(
              icon,
              size: s24,
              color: attention
                  ? AppTheme.warnOf(context)
                  : AppTheme.textSecondaryOf(context),
            ),
            const SizedBox(width: s16),
            Expanded(
              child: Text(message, style: nrType(context, NrType.small)),
            ),
          ],
        ),
        if (action != null) ...[const SizedBox(height: s8), action!],
      ],
    ),
  );
}
