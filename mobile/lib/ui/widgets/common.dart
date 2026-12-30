import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import 'lucide_icon.dart';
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
  return 'STOP is on. Applications are paused. Turn Autopilot on from Home, then try again.';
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
            padding: const EdgeInsets.fromLTRB(16, 16, 44, 16),
            child: SelectableText(
              text,
              style: TextStyle(
                fontFamily: 'monospace',
                fontSize: 12.5,
                color: AppTheme.textOf(context),
                height: 1.4,
              ),
            ),
          ),
          Positioned(
            right: 4,
            top: 4,
            child: IconButton(
              tooltip: 'Copy',
              icon: Icon(
                Icons.copy,
                size: 18,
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

/// Loading / error / data wrapper with pull-to-retry for provider-backed screens.
class AsyncBody<T> extends StatelessWidget {
  const AsyncBody({
    super.key,
    required this.value,
    required this.data,
    required this.onRetry,
  });
  final AsyncValue<T> value;
  final Widget Function(T) data;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    return value.when(
      skipLoadingOnRefresh: true,
      data: data,
      loading: () => const NrSkeletonList(),
      error: (e, _) => ErrorPanel(error: e, onRetry: onRetry),
    );
  }
}

/// True for transport failures (timeout, DNS, refused, unreachable), as opposed
/// to the server answering with an error.
bool isUnreachableError(Object error) {
  if (error is ApiException && error.status != null) return false;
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

class ErrorPanel extends ConsumerWidget {
  const ErrorPanel({super.key, required this.error, required this.onRetry});
  final Object error;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final raw = '$error';
    final lower = raw.toLowerCase();
    final unauth =
        error is ApiException && (error as ApiException).unauthorized;
    final notConfigured = lower.contains('not configured');
    final timedOut = lower.contains('timeout') || lower.contains('timed out');
    final serverError =
        error is ApiException &&
        (error as ApiException).status != null &&
        (error as ApiException).status! >= 500;
    final unreachable =
        !notConfigured && !unauth && !serverError && isUnreachableError(error);
    // Show the host that was tried so a stale saved address is obvious. The
    // app never switches hosts on its own: the token only goes where the
    // owner points it.
    final baseUrl = ref.watch(savedBaseUrlProvider);
    final host = Uri.tryParse(baseUrl)?.host ?? '';
    final router = GoRouter.maybeOf(context);
    final hint = notConfigured
        ? 'Open Settings to enter your server address and access token.'
        : unauth
        ? 'Your API token does not match the server. Check or update it in Settings, then try again.'
        : unreachable && host.isNotEmpty
        ? 'This phone could not reach the saved server. If your server moved to a new address, change it in Settings.'
        : serverError
        ? 'The server hit an unexpected error. Wait a moment and try again.'
        : timedOut
        ? 'The server took too long to respond. Make sure it is running and reachable on your network, then try again.'
        : 'Check that your server is running and this device can reach it, then try again.';
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 16),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const NrIllustration(NrIllustrationKind.disconnected, width: 190),
            const SizedBox(height: 16),
            Text(
              notConfigured
                  ? 'Connect to your server first'
                  : unauth
                  ? 'The API token was rejected'
                  : unreachable
                  ? 'Server not reachable'
                  : serverError
                  ? 'Server error'
                  : 'Connection error',
              textAlign: TextAlign.center,
              style: nrText(context, size: 20, weight: FontWeight.w800),
            ),
            const SizedBox(height: 8),
            Text(
              hint,
              textAlign: TextAlign.center,
              style: TextStyle(
                color: AppTheme.textSecondaryOf(context),
                fontSize: 15,
                height: 1.45,
              ),
            ),
            if (unreachable && host.isNotEmpty) ...[
              const SizedBox(height: 12),
              Container(
                key: const ValueKey('error-tried-host'),
                padding: const EdgeInsets.symmetric(
                  horizontal: 12,
                  vertical: 8,
                ),
                decoration: BoxDecoration(
                  color: AppTheme.softOf(context),
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Text(
                  'Tried: $host',
                  textAlign: TextAlign.center,
                  style: TextStyle(
                    color: AppTheme.textOf(context),
                    fontSize: 13,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
            ],
            if (!unreachable) ...[
              const SizedBox(height: 8),
              Text(
                raw,
                textAlign: TextAlign.center,
                style: nrText(
                  context,
                  size: 13,
                  color: AppTheme.textMutedOf(context),
                ),
              ),
            ],
            const SizedBox(height: 20),
            if ((unreachable || unauth || notConfigured) && router != null) ...[
              FilledButton.icon(
                key: const ValueKey('change-server-address'),
                onPressed: () => router.push(
                  '/settings?focus=${unauth ? 'token' : 'server'}',
                ),
                icon: LucideIcon(
                  unauth ? 'key' : 'server',
                  size: 18,
                  color: Colors.white,
                ),
                label: Text(
                  notConfigured
                      ? 'Open server settings'
                      : unauth
                      ? 'Update API token'
                      : 'Change server address',
                ),
              ),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                onPressed: onRetry,
                icon: LucideIcon(
                  'refresh-cw',
                  size: 18,
                  color: AppTheme.primaryTextOf(context),
                ),
                label: const Text('Try again'),
              ),
              // The technical line helps whoever fixes it, not the owner.
              if (unreachable) _ErrorDetails(raw),
            ] else ...[
              FilledButton.icon(
                onPressed: onRetry,
                icon: const LucideIcon(
                  'refresh-cw',
                  size: 18,
                  color: Colors.white,
                ),
                label: const Text('Try again'),
              ),
              if (unreachable) _ErrorDetails(raw),
            ],
          ],
        ),
      ),
    );
  }
}

/// The technical line of an error, closed until asked for.
class _ErrorDetails extends StatefulWidget {
  const _ErrorDetails(this.text);
  final String text;

  @override
  State<_ErrorDetails> createState() => _ErrorDetailsState();
}

class _ErrorDetailsState extends State<_ErrorDetails> {
  bool _open = false;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: 4),
    child: _open
        ? SelectableText(
            widget.text,
            textAlign: TextAlign.center,
            style: nrText(
              context,
              size: 13,
              color: AppTheme.textMutedOf(context),
            ),
          )
        : TextButton(
            onPressed: () => setState(() => _open = true),
            child: const Text('Technical details'),
          ),
  );
}

/// Modern coloured pill label with indicator dot.
class StatusChip extends StatelessWidget {
  const StatusChip(this.label, {super.key, this.isMini = false});
  final String label;
  final bool isMini;

  @override
  Widget build(BuildContext context) {
    final l = label.toLowerCase();
    final (Color bg, Color fg, Color dot) = switch (l) {
      'applied' ||
      'emailed' ||
      'sent' ||
      'valid' ||
      'logged in' ||
      'replied' => (
        AppTheme.successSoftOf(context),
        AppTheme.isDark(context)
            ? AppTheme.successLight
            : AppTheme.lightSuccess,
        AppTheme.successOf(context),
      ),
      'running' || 'in_progress' => (
        AppTheme.primarySoftOf(context),
        AppTheme.primaryTextOf(context),
        AppTheme.primaryOf(context),
      ),
      'new' || 'queued' || 'ok' || 'high' || 'active' => (
        AppTheme.softOf(context),
        AppTheme.isDark(context)
            ? AppTheme.secondaryLight
            : AppTheme.lightTextSecondary,
        AppTheme.textMutedOf(context),
      ),
      'failed' || 'error' || 'invalid' || 'blocked' => (
        AppTheme.errorSoftOf(context),
        AppTheme.isDark(context) ? AppTheme.errorLight : AppTheme.lightError,
        AppTheme.errorOf(context),
      ),
      'dry_run' ||
      'dry-run' ||
      'preview' ||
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
      'login_required' => (
        AppTheme.warnSoftOf(context),
        AppTheme.isDark(context)
            ? AppTheme.warningLight
            : AppTheme.lightWarning,
        AppTheme.warnOf(context),
      ),
      _ => (
        AppTheme.softOf(context),
        AppTheme.textSecondaryOf(context),
        AppTheme.textMutedOf(context),
      ),
    };

    return Container(
      padding: EdgeInsets.symmetric(
        horizontal: isMini ? 8 : 10,
        vertical: isMini ? 2 : 4,
      ),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(999),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 6,
            height: 6,
            decoration: BoxDecoration(color: dot, shape: BoxShape.circle),
          ),
          const SizedBox(width: 6),
          Flexible(
            child: Text(
              statusLabel(label),
              style: TextStyle(
                color: fg,
                fontSize: isMini ? 12 : 12.5,
                height: 1.35,
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Section heading with an optional quiet icon and trailing action.
class SectionHeader extends StatelessWidget {
  const SectionHeader({
    super.key,
    required this.title,
    this.icon,
    this.trailing,
    this.padding = const EdgeInsets.symmetric(vertical: 8),
  });

  final String title;
  final IconData? icon;
  final Widget? trailing;
  final EdgeInsets padding;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: padding,
      child: Row(
        children: [
          if (icon != null) ...[
            Icon(icon, size: 20, color: AppTheme.textMutedOf(context)),
            const SizedBox(width: 8),
          ],
          Expanded(
            child: Text(
              title,
              style: TextStyle(
                fontSize: 18,
                height: 1.3,
                fontWeight: FontWeight.w700,
                color: AppTheme.textOf(context),
                letterSpacing: -0.2,
              ),
            ),
          ),
          if (trailing != null) const SizedBox(width: 8),
          ?trailing,
        ],
      ),
    );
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
  // B46: the same words as the backend display table (Jobs, Review and Runs).
  'form_unconfirmed' || 'form_submitted' || 'check_sent' => 'Check if sent',
  'requires_input' => 'Needs your answers',
  'human_check' => 'Human check on site',
  'company_site' => 'Apply on company site',
  'ready' => 'Ready to apply',
  'needs_review' || 'pending_review' => 'Needs review',
  'retryable' => 'Technical error · retry later',
  'closed' => 'Job closed',
  'previewed' => 'Tested, not sent',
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

/// Keeps content readable on tablets without limiting its scroll height.
class ContentFrame extends StatelessWidget {
  const ContentFrame({super.key, required this.child, this.maxWidth = 1120});
  final Widget child;
  final double maxWidth;

  @override
  Widget build(BuildContext context) => Align(
    alignment: Alignment.topCenter,
    heightFactor: 1,
    child: ConstrainedBox(
      constraints: BoxConstraints(maxWidth: maxWidth),
      child: SizedBox(width: double.infinity, child: child),
    ),
  );
}

/// Context for the controls which follow. Drop the decorative icon first
/// when space or the user's text scale makes the content column too narrow.
class NrContextPanel extends StatelessWidget {
  const NrContextPanel({super.key, required this.icon, required this.children});

  final IconData icon;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) {
      final roomForIcon =
          constraints.maxWidth >=
          22 * MediaQuery.textScalerOf(context).scale(15);
      return Container(
        decoration: BoxDecoration(
          color: AppTheme.primarySoftOf(context),
          borderRadius: BorderRadius.circular(AppTheme.radiusObject),
        ),
        padding: const EdgeInsets.all(16),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (roomForIcon) ...[
              Icon(icon, size: 22, color: AppTheme.primaryOf(context)),
              const SizedBox(width: 12),
            ],
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: children,
              ),
            ),
          ],
        ),
      );
    },
  );
}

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
      padding: const EdgeInsets.symmetric(vertical: 32),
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
              const SizedBox(height: 28),
              Text(
                title,
                textAlign: TextAlign.center,
                style: nrText(context, size: 22, weight: FontWeight.w800),
              ),
              const SizedBox(height: 8),
              Text(
                message,
                textAlign: TextAlign.center,
                style: nrText(
                  context,
                  size: 15,
                  color: AppTheme.textSecondaryOf(context),
                ),
              ),
              const SizedBox(height: 24),
              NrGradientButton(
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

class EmptyState extends StatelessWidget {
  const EmptyState({
    super.key,
    required this.icon,
    required this.title,
    required this.message,
    this.action,
  });
  final IconData icon;
  final String title;
  final String message;
  final Widget? action;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 40),
    child: Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 380),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              padding: const EdgeInsets.all(20),
              decoration: BoxDecoration(
                color: AppTheme.primarySoftOf(context),
                shape: BoxShape.circle,
              ),
              child: Icon(icon, size: 32, color: AppTheme.primaryOf(context)),
            ),
            const SizedBox(height: 20),
            Text(
              title,
              textAlign: TextAlign.center,
              style: Theme.of(context).textTheme.titleLarge,
            ),
            const SizedBox(height: 8),
            Text(
              message,
              textAlign: TextAlign.center,
              style: Theme.of(context).textTheme.bodyMedium,
            ),
            if (action != null) ...[const SizedBox(height: 20), action!],
          ],
        ),
      ),
    ),
  );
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
    padding: const EdgeInsets.all(16),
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
              size: 20,
              color: attention
                  ? AppTheme.warnOf(context)
                  : AppTheme.primaryOf(context),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Text(
                message,
                style: TextStyle(
                  color: attention
                      ? AppTheme.warnOf(context)
                      : AppTheme.textSecondaryOf(context),
                  height: 1.45,
                ),
              ),
            ),
          ],
        ),
        if (action != null) ...[const SizedBox(height: 8), action!],
      ],
    ),
  );
}

/// Daily count against its limit.
class MetricCard extends StatelessWidget {
  const MetricCard({
    super.key,
    required this.title,
    required this.value,
    required this.cap,
    required this.icon,
    required this.accentColor,
  });

  final String title;
  final num value;
  final num cap;
  final IconData icon;
  final Color accentColor;

  @override
  Widget build(BuildContext context) {
    final progress = cap == 0 ? 0.0 : (value / cap).clamp(0.0, 1.0).toDouble();

    return Expanded(
      child: Container(
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: AppTheme.softOf(context),
          borderRadius: BorderRadius.circular(AppTheme.radiusObject),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(icon, size: 18, color: accentColor),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    title,
                    style: TextStyle(
                      color: AppTheme.textSecondaryOf(context),
                      fontSize: 13,
                      fontWeight: FontWeight.w600,
                    ),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            FittedBox(
              fit: BoxFit.scaleDown,
              alignment: Alignment.centerLeft,
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.baseline,
                textBaseline: TextBaseline.alphabetic,
                children: [
                  Text(
                    '$value',
                    style: nrText(context, size: 34, weight: FontWeight.w800),
                  ),
                  Text(
                    ' / $cap',
                    style: nrText(
                      context,
                      size: 14,
                      weight: FontWeight.w600,
                      color: AppTheme.textMutedOf(context),
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 10),
            ClipRRect(
              borderRadius: BorderRadius.circular(999),
              child: LinearProgressIndicator(
                value: progress,
                minHeight: 6,
                backgroundColor: AppTheme.borderOf(context),
                valueColor: AlwaysStoppedAnimation<Color>(accentColor),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
