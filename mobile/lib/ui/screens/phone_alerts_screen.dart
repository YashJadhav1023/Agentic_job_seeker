import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../notifications/fcm_service.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/device_registration_scope.dart';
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

  String _fcmText() {
    if (_status?.containsKey('fcm') != true) return 'NextRole App Push: unavailable';
    if (!_on('fcm')) {
      return _fcmDevices > 0
          ? 'NextRole App Push (Firebase): Server key missing · $_fcmDevices device(s)'
          : 'NextRole App Push (Firebase): Not configured on server';
    }
    return _fcmDevices > 0
        ? 'NextRole App Push (Firebase) · Server: Connected · $_fcmDevices device(s)'
        : 'NextRole App Push (Firebase): Waiting for device registration';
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

  Widget _row(IconData icon, String text, bool on) => ListTile(
    leading: Icon(icon, color: on ? AppTheme.successOf(context) : AppTheme.textMutedOf(context)),
    title: Text(text),
  );

  Widget _setupCard(Map<String, dynamic> r) {
    final topic = '${r['topic']}';
    return Card(
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              '1. Install the free open-source app ntfy.',
              style: TextStyle(fontWeight: FontWeight.w600),
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              children: [
                OutlinedButton(
                  onPressed: () =>
                      widget.openUrl(Uri.parse('${r['install_url']}')),
                  child: const Text('Google Play'),
                ),
                OutlinedButton(
                  onPressed: () =>
                      widget.openUrl(Uri.parse('${r['fdroid_url']}')),
                  child: const Text('F-Droid'),
                ),
              ],
            ),
            const SizedBox(height: 12),
            const Text(
              '2. Open ntfy, tap +, choose Subscribe to topic, paste this topic.',
              style: TextStyle(fontWeight: FontWeight.w600),
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                Expanded(child: SelectableText(topic)),
                TextButton.icon(
                  onPressed: () async {
                    await Clipboard.setData(ClipboardData(text: topic));
                    if (!mounted) return;
                    ScaffoldMessenger.of(context).showSnackBar(
                      const SnackBar(content: Text('Topic copied.')),
                    );
                  },
                  icon: const Icon(Icons.copy_rounded, size: 18),
                  label: const Text('Copy'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final setup = _setup;
    final device = DeviceRegistrationScope.maybeOf(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Phone alerts')),
      body: ContentFrame(
        maxWidth: 960,
        child: ListView(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
          children: [
          Text(
            'Get a pop-up on this phone when the bot has a question. '
            'NextRole app push handles urgent and normal alerts. Adding ntfy '
            '(free open-source app) adds backup pop-ups on phones that delay '
            'background apps (like Samsung/Xiaomi) and works on iPhone too.',
            style: TextStyle(color: AppTheme.textSecondaryOf(context)),
          ),
          const SizedBox(height: 8),
          if (_error != null)
            Text(_error!, style: TextStyle(color: AppTheme.errorOf(context))),
          if (device != null && device.value != PushRegistration.idle) ...[
            Text(switch (device.value) {
              PushRegistration.registering => 'Registering this device…',
              PushRegistration.retrying => 'This device is waiting to retry registration.',
              PushRegistration.registered =>
                'This device token is registered with the server. Allow notifications in Android settings and send a test alert to confirm delivery.',
              PushRegistration.rejected => 'Server rejected registration. Check the server address and API token in Settings.',
              PushRegistration.failed => 'This device could not register. Check your connection and Google Play services.',
              PushRegistration.idle => '',
            }),
            if (device.value == PushRegistration.failed ||
                device.value == PushRegistration.retrying ||
                device.value == PushRegistration.rejected)
              TextButton(
                onPressed: device.retry,
                child: const Text('Retry registration'),
              ),
          ],
          if (_permission == NotificationPermission.denied)
            Semantics(
              liveRegion: true,
              child: Text(
                'Notifications are off for NextRole on this device. Turn them on in Android settings.',
                style: TextStyle(color: AppTheme.errorOf(context)),
              ),
            ),
          if (_status != null) ...[
            _row(
              Icons.phone_iphone_rounded,
              _fcmText(),
              _on('fcm') && _fcmDevices > 0,
            ),
            _row(
              Icons.notifications_active_rounded,
              _on('ntfy') ? 'ntfy app alerts: on' : 'ntfy app alerts: off',
              _on('ntfy'),
            ),
            _row(
              Icons.send_rounded,
              _on('telegram') ? 'Telegram alerts: on' : 'Telegram alerts: off',
              _on('telegram'),
            ),
          ],
          const SizedBox(height: 12),
          FilledButton.icon(
            onPressed: _busy ? null : _setUp,
            icon: const Icon(Icons.phone_android_rounded),
            label: const Text('Set up alerts on this phone'),
          ),
          if (setup != null) ...[const SizedBox(height: 12), _setupCard(setup)],
          const SizedBox(height: 12),
          OutlinedButton.icon(
            onPressed: _busy ? null : _test,
            icon: const Icon(Icons.campaign_rounded),
            label: const Text('Send test alert'),
          ),
          if (_testMsg != null) ...[
            const SizedBox(height: 8),
            Text(
              _testMsg!,
              style: TextStyle(
                color: _testOk ? AppTheme.successOf(context) : AppTheme.errorOf(context),
                fontWeight: FontWeight.w600,
              ),
            ),
          ],
          if (_testChannels != null) ...[
            const SizedBox(height: 4),
            Text(_testChannels!),
          ],
          const SizedBox(height: 16),
          Text(
            'Telegram alerts also work if a Telegram chat is linked. '
            'All channels send the same question at the same time.\n'
            'Tip: On Android, set Battery → Unrestricted for NextRole (and ntfy) '
            'so alerts arrive instantly.',
            style: TextStyle(fontSize: 12.5, color: AppTheme.textSecondaryOf(context)),
          ),
          ],
        ),
      ),
    );
  }
}
