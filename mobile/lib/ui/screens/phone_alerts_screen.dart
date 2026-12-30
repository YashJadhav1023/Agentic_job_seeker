import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../notifications/fcm_service.dart';
import '../theme.dart';
import '../widgets/account_widgets.dart';
import '../widgets/common.dart';
import '../widgets/device_registration_scope.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
import 'tool_run_screen.dart' show requireClientFrom;

Future<bool> _launch(Uri u) =>
    launchUrl(u, mode: LaunchMode.externalApplication);

/// Phone alerts: the free open-source ntfy app and Telegram, so bot questions pop up on the phone.
class PhoneAlertsScreen extends ConsumerStatefulWidget {
  const PhoneAlertsScreen({super.key, this.openUrl = _launch});

  /// Opens a link outside the app (url_launcher); replaced in tests.
  final Future<bool> Function(Uri) openUrl;

  @override
  ConsumerState<PhoneAlertsScreen> createState() => _PhoneAlertsScreenState();
}

class _PhoneAlertsScreenState extends ConsumerState<PhoneAlertsScreen>
    with WidgetsBindingObserver {
  FcmController? _device;
  NotificationPermission _permission = NotificationPermission.unknown;
  int _permissionRead = 0;
  Map<String, dynamic>? _status;
  String? _error;
  bool _busy = false;
  Map<String, dynamic>?
  _setup; // shown as the two-step card when the ntfy app did not open
  String? _testMsg;
  String? _testChannels;
  bool _testOk = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _load();
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    // Also runs on every registration change, so read only for a new controller.
    final device = DeviceRegistrationScope.maybeOf(context);
    if (identical(device, _device)) return;
    _device = device;
    _readPermission();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _readPermission();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  Future<void> _readPermission() async {
    final read = ++_permissionRead;
    final permission =
        await _device?.readNotificationPermission() ??
        NotificationPermission.unknown;
    // A slow earlier read must not replace a newer one.
    if (!mounted || read != _permissionRead) return;
    setState(() => _permission = permission);
  }

  Future<void> _load() async {
    try {
      final s = await requireClientFrom(ref).notificationStatus();
      if (!mounted) return;
      setState(() {
        _status = s;
        _error = null;
      });
    } catch (e) {
      if (mounted) setState(() => _error = 'Could not read alert status: $e');
    }
  }

  bool _on(String channel) =>
      (_status?[channel] as Map?)?['configured'] == true;

  int get _fcmDevices =>
      int.tryParse('${(_status?['fcm'] as Map?)?['devices'] ?? 0}') ?? 0;

  bool get _appOn => _on('fcm') && _fcmDevices > 0;

  String _fcmText() {
    final n = _fcmDevices;
    final devices = '$n ${n == 1 ? 'device' : 'devices'}';
    if (_status?.containsKey('fcm') != true) {
      return 'Not available on this server';
    }
    if (!_on('fcm')) {
      return n > 0
          ? 'Server key missing · $devices'
          : 'Not configured on the server';
    }
    return n > 0 ? 'Connected · $devices' : 'Waiting for device registration';
  }

  Future<void> _setUp() async {
    setState(() {
      _busy = true;
      _setup = null;
    });
    try {
      final r = await requireClientFrom(ref).setupNtfy();
      var opened = false;
      try {
        opened = await widget.openUrl(Uri.parse('${r['subscribe_url']}'));
      } catch (_) {
        opened = false;
      }
      if (!mounted) return;
      setState(() => _setup = opened ? null : r);
      await _load();
    } catch (e) {
      if (mounted) setState(() => _error = 'Setup failed: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  String _word(String channel, bool sent) {
    if (sent) return 'sent';
    if (_on(channel)) return 'failed';
    return channel == 'telegram' ? 'not linked' : 'not set up';
  }

  Future<void> _test() async {
    setState(() {
      _busy = true;
      _testMsg = null;
      _testChannels = null;
    });
    try {
      final r = await requireClientFrom(ref).testNotification();
      final ch = (r['channels'] as Map?) ?? const {};
      if (!mounted) return;
      setState(() {
        _testOk = r['sent'] == true;
        _testMsg = _testOk
            ? 'Sent. Check your phone.'
            : '${r['message'] ?? 'The alert could not be sent.'}';
        _testChannels =
            '${ch.containsKey('fcm') ? 'App push: ${_word('fcm', ch['fcm'] == true)}, ' : ''}'
            'ntfy: ${_word('ntfy', ch['ntfy'] == true)}, '
            'Telegram: ${_word('telegram', ch['telegram'] == true)}';
      });
    } catch (e) {
      if (mounted) {
        setState(() {
          _testOk = false;
          _testMsg = 'Test failed: $e';
        });
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _channel(String id, String icon, String name, String text, bool on) =>
      MergeSemantics(
        child: StatusRow(
          key: ValueKey('alert-channel:$id'),
          leading: LucideIcon(
            icon,
            size: 21,
            color: AppTheme.textMutedOf(context),
          ),
          title: name,
          subtitle: text,
          trailing: NrStatusPill(
            on ? 'On' : 'Off',
            tone: on ? NrTone.success : NrTone.neutral,
          ),
        ),
      );

  Widget _setupCard(Map<String, dynamic> r) {
    final topic = '${r['topic']}';
    final step = nrText(context, size: 15, weight: FontWeight.w600);
    return NrCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text('1. Install the free open-source app ntfy.', style: step),
          const SizedBox(height: 12),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              NrButton(
                label: 'Google Play',
                kind: NrButtonKind.tonal,
                height: 48,
                expand: false,
                onPressed: () =>
                    widget.openUrl(Uri.parse('${r['install_url']}')),
              ),
              NrButton(
                label: 'F-Droid',
                kind: NrButtonKind.tonal,
                height: 48,
                expand: false,
                onPressed: () =>
                    widget.openUrl(Uri.parse('${r['fdroid_url']}')),
              ),
            ],
          ),
          const SizedBox(height: 20),
          Text(
            '2. Open ntfy, tap +, choose Subscribe to topic, paste this topic.',
            style: step,
          ),
          const SizedBox(height: 12),
          Container(
            padding: const EdgeInsets.fromLTRB(14, 4, 4, 4),
            decoration: BoxDecoration(
              color: AppTheme.softOf(context),
              borderRadius: BorderRadius.circular(12),
            ),
            child: Row(
              children: [
                Expanded(
                  child: SelectableText(
                    topic,
                    style: nrText(context, size: 14),
                  ),
                ),
                const SizedBox(width: 8),
                TextButton.icon(
                  onPressed: () async {
                    await Clipboard.setData(ClipboardData(text: topic));
                    if (!mounted) return;
                    ScaffoldMessenger.of(context).showSnackBar(
                      const SnackBar(content: Text('Topic copied.')),
                    );
                  },
                  icon: LucideIcon(
                    'copy',
                    size: 18,
                    color: AppTheme.primaryTextOf(context),
                  ),
                  label: const Text('Copy'),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  /// This phone's own registration, which the server's device count can hide.
  Widget? _registration(FcmController? device) {
    if (device == null || device.value == PushRegistration.idle) return null;
    final (text, tone) = switch (device.value) {
      PushRegistration.registering => ('Registering this device…', NrTone.info),
      PushRegistration.retrying => (
        'This device is waiting to retry registration.',
        NrTone.info,
      ),
      PushRegistration.registered => (
        'This device token is registered with the server. Allow notifications in Android settings and send a test alert to confirm delivery.',
        NrTone.neutral,
      ),
      PushRegistration.rejected => (
        'Server rejected registration. Check the server address and API token in Settings.',
        NrTone.danger,
      ),
      _ => (
        'This device could not register. Check your connection and Google Play services.',
        NrTone.danger,
      ),
    };
    return NrNotice(
      text,
      tone: tone,
      actions: [
        if (device.value == PushRegistration.failed ||
            device.value == PushRegistration.retrying ||
            device.value == PushRegistration.rejected)
          NrButton(
            label: 'Retry registration',
            kind: NrButtonKind.tonal,
            height: 48,
            expand: false,
            onPressed: device.retry,
          ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final setup = _setup;
    final registration = _registration(
      DeviceRegistrationScope.maybeOf(context),
    );
    final anyOn = _appOn || _on('ntfy') || _on('telegram');
    const gap = SizedBox(height: 12);
    return Scaffold(
      appBar: AppBar(title: const Text('Phone alerts')),
      body: ContentFrame(
        maxWidth: 720,
        child: ListView(
          padding: nrPagePadding(context, top: 8),
          children: [
            Text(
              'Get a pop-up on this phone when your assistant has a question.',
              style: nrText(
                context,
                size: 15,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
            const SizedBox(height: 16),
            if (_permission == NotificationPermission.denied) ...[
              const NrNotice(
                'Notifications are off for NextRole on this device. Turn them on in Android settings.',
                tone: NrTone.needsYou,
              ),
              gap,
            ],
            if (_error != null) ...[
              NrNotice(
                _error!,
                tone: NrTone.danger,
                actions: [
                  NrButton(
                    label: 'Check again',
                    kind: NrButtonKind.danger,
                    height: 48,
                    expand: false,
                    onPressed: _busy ? null : _load,
                  ),
                ],
              ),
              gap,
            ],
            if (_status != null)
              NrGroup(
                dividerIndent: 51,
                children: [
                  _channel(
                    'fcm',
                    'smartphone',
                    'NextRole app',
                    _fcmText(),
                    _appOn,
                  ),
                  _channel(
                    'ntfy',
                    'bell-ring',
                    'ntfy',
                    'Backup alerts through a free app',
                    _on('ntfy'),
                  ),
                  _channel(
                    'telegram',
                    'send',
                    'Telegram',
                    'Works once a Telegram chat is linked',
                    _on('telegram'),
                  ),
                ],
              )
            else if (_error == null)
              const NrSkeletonList(rows: 3, padding: EdgeInsets.zero),
            if (registration != null) ...[gap, registration],
            const SizedBox(height: nrBlockGap),
            NrButton(
              label: 'Send test alert',
              icon: 'bell-ring',
              kind: anyOn ? NrButtonKind.primary : NrButtonKind.tonal,
              onPressed: _busy ? null : _test,
            ),
            if (_testMsg != null) ...[
              gap,
              NrNotice(
                _testMsg!,
                tone: _testOk ? NrTone.success : NrTone.danger,
              ),
            ],
            if (_testChannels != null) ...[
              const SizedBox(height: 8),
              Text(
                _testChannels!,
                style: nrText(
                  context,
                  size: 13,
                  color: AppTheme.textMutedOf(context),
                ),
              ),
            ],
            NrSection(
              title: 'If alerts arrive late',
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    'Some phones, like Samsung and Xiaomi, delay background apps. '
                    'ntfy is a free open-source app that adds backup pop-ups. It works on iPhone too.',
                    style: nrText(
                      context,
                      size: 14.5,
                      color: AppTheme.textSecondaryOf(context),
                    ),
                  ),
                  const SizedBox(height: 16),
                  NrButton(
                    label: 'Set up alerts on this phone',
                    icon: 'smartphone',
                    kind: anyOn ? NrButtonKind.tonal : NrButtonKind.primary,
                    onPressed: _busy ? null : _setUp,
                  ),
                  if (setup != null) ...[
                    const SizedBox(height: 16),
                    _setupCard(setup),
                  ],
                  const SizedBox(height: 16),
                  Text(
                    'On Android, set Battery → Unrestricted for NextRole and ntfy. '
                    'Every channel that is on gets the same question at the same time.',
                    style: nrText(
                      context,
                      size: 13,
                      color: AppTheme.textMutedOf(context),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
