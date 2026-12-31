import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/account_widgets.dart';
import '../widgets/common.dart';
import '../widgets/direct_update.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
import 'link_account_screen.dart' show BackToHome;
import 'phone_alerts_screen.dart';
import 'resume_ats_screen.dart';
import 'site_logins_screen.dart';
import 'tool_run_screen.dart';
import 'whatsapp_screen.dart' show whatsappProvider;

export 'profile_screen.dart' show ProfileEditorScreen;

const _appBuildNumber = String.fromEnvironment(
  'APP_BUILD_NUMBER',
  defaultValue: 'local',
);
const _appBuildSha = String.fromEnvironment(
  'APP_BUILD_SHA',
  defaultValue: 'local',
);

const _siteLabels = {
  'linkedin': 'LinkedIn',
  'naukri': 'Naukri',
  'indeed': 'Indeed',
};

const _telegram = (
  name: 'telegram_bot_token',
  title: 'Telegram bot token',
  help: 'Create a bot with @BotFather and paste its token. Add your chat ID in your server profile under notifications.',
);

/// Asks for the Telegram bot token and says where the chat ID goes.
Future<void> linkTelegram(BuildContext context, WidgetRef ref) =>
    _saveSecret(context, ref, _telegram.name, _telegram.title, _telegram.help);

/// Asks for a key and saves it on the server. It is never shown again.
Future<void> _saveSecret(
  BuildContext context,
  WidgetRef ref,
  String name,
  String title,
  String help, {
  bool envOverridden = false,
}) async {
  final messenger = ScaffoldMessenger.of(context);
  void say(String text) =>
      messenger.showSnackBar(SnackBar(content: Text(text)));
  try {
    final v = await showDialog<String>(
      context: context,
      builder: (_) => _SecretInputDialog(title: title, help: help),
    );
    if (v == null || v.isEmpty || !context.mounted) return;
    await requireClientFrom(ref).setSecret(name, v);
    if (!context.mounted) return;
    say(
      envOverridden
          ? '$title saved in secret file — update server .env to override'
          : name.endsWith('_api_key')
          ? '$title saved — any cooldown cleared'
          : '$title saved on the server',
    );
    ref.invalidate(statusProvider);
  } on ApiException catch (e) {
    if (!context.mounted) return;
    say(
      e.status == 422
          ? 'Invalid $title format.'
          : 'Could not save $title (HTTP ${e.status ?? "error"}).',
    );
  } catch (_) {
    if (context.mounted) say('Could not save $title.');
  }
}

/// Server connection, linked accounts, alerts, safety rules and API keys.
/// With [resumeOnly] it is the Resume screen instead.
class SettingsScreen extends ConsumerStatefulWidget {
  const SettingsScreen({
    super.key,
    this.resumeOnly = false,
    this.focusServer = false,
    this.focusToken = false,
    this.focusAppearance = false,
  });
  final bool resumeOnly;

  /// Opened from a connection error: focus the web address field.
  final bool focusServer;

  /// Opened from a rejected code: focus the access code field.
  final bool focusToken;

  /// Opens at Appearance (`/settings?focus=appearance`).
  final bool focusAppearance;

  @override
  ConsumerState<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends ConsumerState<SettingsScreen> {
  bool _uploadingResume = false;
  bool _mutating = false;
  bool _keysOpen = false;

  /// The connection form stands open on the page because it is needed. It then
  /// stays, so it never closes under the owner's fingers when a later check
  /// succeeds.
  bool _serverPinned = false;
  int _resumeRevision = 0;
  ApiClient? _healthClient;
  Future<Map<String, dynamic>>? _healthFuture;

  void _snack(String m) {
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(m)));
    }
  }

  Future<void> _uploadResume({bool naukriLinked = false}) async {
    if (_uploadingResume) return;
    final picked = await FilePicker.pickFiles(
      type: FileType.custom,
      allowedExtensions: ['pdf'],
    );
    final file = picked.singleOrNull;
    if (file == null || !mounted) return;
    var reviewProfile = true;
    var syncNaukri = false;
    final go = await showDialog<bool>(
      context: context,
      builder: (c) => StatefulBuilder(
        builder: (c, setD) => AlertDialog(
          title: const Text('Use this resume'),
          scrollable: true,
          content: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                file.name,
                style: nrType(
                  context,
                  NrType.small,
                  color: AppTheme.textSecondaryOf(context),
                ),
              ),
              const SizedBox(height: 8),
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                value: reviewProfile,
                onChanged: (v) => setD(() => reviewProfile = v ?? false),
                title: Text(
                  'Review profile suggestions after upload',
                  style: nrType(context, NrType.text),
                ),
                subtitle: Text(
                  'Open your profile to review extracted facts before saving changes.',
                  style: nrType(context, NrType.small),
                ),
              ),
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                value: syncNaukri,
                onChanged: naukriLinked
                    ? (v) => setD(() => syncNaukri = v ?? false)
                    : null,
                title: Text(
                  'Also replace my Naukri profile resume',
                  style: nrType(context, NrType.text),
                ),
                subtitle: Text(
                  naukriLinked
                      ? 'Naukri applies with the resume on your Naukri profile.'
                      : 'Link Naukri first.',
                  style: nrType(context, NrType.small),
                ),
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(c, false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(c, true),
              child: const Text('Upload'),
            ),
          ],
        ),
      ),
    );
    if (go != true || !mounted) return;
    setState(() => _uploadingResume = true);
    try {
      final r = await requireClientFrom(ref).uploadResume(
        await file.readAsBytes(),
        file.name,
        updateProfile: false,
        replaceSearch: false,
        syncNaukri: syncNaukri,
      );
      if (!mounted) return;
      setState(() => _resumeRevision++);
      final changed =
          ((r['profile_update'] as Map?)?['changed'] as Map?)?.keys.join(
            ', ',
          ) ??
          '';
      final sync = r['naukri_sync'] is Map
          ? ((r['naukri_sync'] as Map)['error'] ?? 'Naukri update started')
          : null;
      _snack(
        'Resume uploaded (${(r['bytes'] / 1024).toStringAsFixed(1)} KB)'
        '${changed.isEmpty ? '' : ' · profile updated: $changed'}${sync == null ? '' : ' · $sync'}',
      );
      ref.invalidate(statusProvider);
      if (reviewProfile) context.push('/settings/profile');
    } catch (e) {
      _snack('$e');
    } finally {
      if (mounted) setState(() => _uploadingResume = false);
    }
  }

  static const _byokPresets =
      <String, ({String label, String url, String model})>{
        'openai': (
          label: 'OpenAI',
          url: 'https://api.openai.com/v1',
          model: 'gpt-4.1-mini',
        ),
        'gemini': (
          label: 'Gemini',
          url: 'https://generativelanguage.googleapis.com/v1beta/openai',
          model: 'gemini-2.5-flash',
        ),
        'grok': (
          label: 'Grok (xAI)',
          url: 'https://api.x.ai/v1',
          model: 'grok-3-mini',
        ),
        'groq': (
          label: 'Groq',
          url: 'https://api.groq.com/openai/v1',
          model: 'openai/gpt-oss-120b',
        ),
      };

  Future<void> _selectAiProvider(
    String currentDisplay,
    String currentModel,
  ) async {
    if (_mutating) return;
    setState(() => _mutating = true);
    var selected = _byokPresets.containsKey(currentDisplay.toLowerCase())
        ? currentDisplay.toLowerCase()
        : 'gemini';
    final modelCtrl = TextEditingController(
      text: currentModel.isNotEmpty && currentModel != '(default)'
          ? currentModel
          : _byokPresets[selected]!.model,
    );
    try {
      final result = await showDialog<(String, String)>(
        context: context,
        builder: (c) => StatefulBuilder(
          builder: (c, setLocal) => AlertDialog(
            scrollable: true,
            title: const Text('AI provider'),
            content: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Pick your provider and model, then save your API key in the row below.',
                  style: nrType(context, NrType.text),
                ),
                const SizedBox(height: s16),
                NrLabelled(
                  'Provider',
                  child: DropdownButtonFormField<String>(
                    initialValue: selected,
                    isExpanded: true,
                    items: _byokPresets.entries
                        .map(
                          (e) => DropdownMenuItem(
                            value: e.key,
                            child: Text(e.value.label),
                          ),
                        )
                        .toList(),
                    onChanged: (v) {
                      if (v == null) return;
                      setLocal(() {
                        selected = v;
                        modelCtrl.text = _byokPresets[v]!.model;
                      });
                    },
                  ),
                ),
                const SizedBox(height: s16),
                NrLabelled('Model', child: TextField(controller: modelCtrl)),
              ],
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(c),
                child: const Text('Cancel'),
              ),
              FilledButton(
                onPressed: () =>
                    Navigator.pop(c, (selected, modelCtrl.text.trim())),
                child: const Text('Save'),
              ),
            ],
          ),
        ),
      );
      if (result == null || !mounted) return;
      final preset = _byokPresets[result.$1]!;
      final model = result.$2.isNotEmpty ? result.$2 : preset.model;
      await requireClientFrom(ref).patchProfile({
        'llm': {
          'provider': 'openai',
          'byok_provider': result.$1,
          'base_url': preset.url,
          'model': model,
        },
      });
      if (!mounted) return;
      _snack('AI provider updated to ${preset.label} ($model)');
      ref.invalidate(statusProvider);
    } catch (e) {
      if (!mounted) return;
      _snack('Could not update AI provider: $e');
    } finally {
      modelCtrl.dispose();
      if (mounted) setState(() => _mutating = false);
    }
  }

  Future<void> _setSecret(
    String name,
    String title,
    String help, {
    bool envOverridden = false,
  }) async {
    if (_mutating) return;
    setState(() => _mutating = true);
    try {
      await _saveSecret(
        context,
        ref,
        name,
        title,
        help,
        envOverridden: envOverridden,
      );
    } finally {
      if (mounted) setState(() => _mutating = false);
    }
  }

  void _signIn(String platform) =>
      context.push('/tools/login_platform', extra: {'platform': platform});

  Future<void> _manageSite(String platform) async {
    final again = await showNrSheet<bool>(
      context,
      builder: (c) => NrSheet(
        title: _siteLabels[platform]!,
        subtitle: 'Your sign-in is saved on your server.',
        card: false,
        child: NrGroup(
          children: [
            NrListRow(
              icon: 'log-in',
              title: 'Sign in again',
              subtitle: 'Use this if the site signed you out.',
              onTap: () => Navigator.pop(c, true),
            ),
            NrListRow(
              icon: 'log-out',
              title: 'Disconnect',
              subtitle: 'Deletes the saved sign-in from your server.',
              danger: true,
              onTap: () => Navigator.pop(c, false),
            ),
          ],
        ),
      ),
    );
    if (again == null || !mounted) return;
    again ? _signIn(platform) : await _unlink(platform);
  }

  Future<void> _unlink(String platform) async {
    if (_mutating) return;
    setState(() => _mutating = true);
    try {
      final ok = await showDialog<bool>(
        context: context,
        builder: (c) => AlertDialog(
          scrollable: true,
          title: Text('Disconnect ${_siteLabels[platform] ?? platform}?'),
          content: const Text(
            'The saved login session is deleted from your server. You can link it again any time.',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(c, false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(c, true),
              child: const Text('Disconnect'),
            ),
          ],
        ),
      );
      if (ok != true || !mounted) return;
      final r = await requireClientFrom(ref)
          .call('unlink_platform', {'platform': platform});
      if (!mounted) return;
      _snack(
        r.isError
            ? (r.error ?? 'failed')
            : '${_siteLabels[platform] ?? platform} disconnected',
      );
      ref
        ..invalidate(statusProvider)
        ..invalidate(siteAccountsProvider);
    } catch (e) {
      _snack('$e');
    } finally {
      if (mounted) setState(() => _mutating = false);
    }
  }

  Future<void> _setGmail(String currentUser) async {
    if (_mutating) return;
    setState(() => _mutating = true);
    try {
      final res = await showDialog<({String email, String pass})>(
        context: context,
        builder: (_) => _GmailLinkDialog(
          initialEmail: currentUser.contains('example') ? '' : currentUser,
        ),
      );
      if (res == null || res.email.isEmpty || !mounted) return;
      await requireClientFrom(ref).linkGmail(res.email, res.pass);
      if (!mounted) return;
      _snack(
        res.pass.isEmpty
            ? 'Gmail address saved'
            : 'Gmail linked and login tested',
      );
      ref.invalidate(statusProvider);
    } catch (e) {
      _snack('$e');
    } finally {
      if (mounted) setState(() => _mutating = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = ref.watch(settingsProvider);
    final client = ref.watch(clientProvider);
    if (!identical(client, _healthClient)) {
      _healthClient = client;
      // Shown at the end of the page, so nobody may be listening when it fails.
      _healthFuture = client?.health()?..ignore();
    }
    final connected = client != null;
    final statusSnapshot = ref.watch(statusProvider);
    final status = statusSnapshot.value;
    final verified = statusSnapshot.hasValue && !statusSnapshot.hasError;
    final router = GoRouter.maybeOf(context);
    final canPop = widget.resumeOnly || router == null || router.canPop();
    return PopScope(
      canPop: canPop,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop && !widget.resumeOnly && router != null) {
          router.go('/menu');
        }
      },
      child: Scaffold(
        body: NrPage(
          header: NrHeader(
            title: widget.resumeOnly ? 'Resume' : 'Settings',
            onBack: () {
              if (router != null) {
                router.canPop() ? router.pop() : router.go('/menu');
              } else {
                Navigator.maybeOf(context)?.maybePop();
              }
            },
          ),
          children: widget.resumeOnly
              ? _resumeChildren(statusSnapshot, status, connected, verified)
              : _settingsChildren(
                  s.value,
                  statusSnapshot,
                  status,
                  connected,
                  verified,
                ),
        ),
      ),
    );
  }

  static Map<String, dynamic> _map(Object? value) =>
      ((value as Map?) ?? const {}).cast<String, dynamic>();

  /// Resume & ATS owns resume upload and the keyword check.
  List<Widget> _resumeChildren(
    AsyncValue<Map<String, dynamic>> snapshot,
    Map<String, dynamic>? status,
    bool connected,
    bool verified,
  ) {
    if (!connected) {
      return const [
        NotConnectedCard(
          message:
              'Connect your server to upload a resume or check its ATS score.',
        ),
      ];
    }
    final res = _map(status?['resume']);
    final sessions = _map(status?['login_sessions_saved']);
    final known = verified && res['exists'] is bool;
    final saved = known && res['exists'] == true;
    final uploaded = nrDay(res['uploaded_at']);
    final details = !known
        ? snapshot.isLoading && !snapshot.hasError
              ? 'Checking your saved resume…'
              : 'Could not verify your saved resume. Check the server connection.'
        : saved
        ? '${(((res['bytes'] as num?) ?? 0) / 1024).toStringAsFixed(0)} KB'
              '${uploaded.isEmpty ? '' : ', uploaded $uploaded'}'
              '\nUsed for job search, scoring, emails and applications'
        : 'No resume on the server yet. Upload one to start.';
    void upload() => _uploadResume(naukriLinked: sessions['naukri'] == true);
    return [
      NrGroup(
        children: [
          NrListRow(
            icon: 'file-text',
            tint: NrTint.profile,
            title: _uploadingResume
                ? 'Uploading resume…'
                : saved
                ? '${res['original_filename'] ?? res['attachment_name'] ?? 'Your resume'}'
                : 'Upload your resume (PDF)',
            subtitle: details,
            subtitleColor: known && !saved
                ? NrColors.of(context).needsYouText
                : null,
            trailing: _uploadingResume
                ? const SizedBox.square(
                    dimension: s24,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : _ActionCue.beside(context, saved ? 'Replace' : 'Upload'),
            lines: _uploadingResume
                ? const []
                : _ActionCue.below(context, saved ? 'Replace' : 'Upload'),
            onTap: _uploadingResume ? null : upload,
          ),
        ],
      ),
      const SizedBox(height: nrBlockGap),
      ResumeAtsPanel(
        enabled: !_uploadingResume,
        savedResumeAvailable: known ? saved : null,
        savedResumeVersion: (
          _resumeRevision,
          res['sha256'],
          res['uploaded_at'],
        ),
        showDetails: false,
      ),
      BackToHome(done: saved),
    ];
  }

  List<Widget> _settingsChildren(
    ServerSettings? settings,
    AsyncValue<Map<String, dynamic>> snapshot,
    Map<String, dynamic>? status,
    bool connected,
    bool verified,
  ) {
    final creds = _map(status?['credentials']);
    final sessions = _map(status?['login_sessions_saved']);
    final telegramReady =
        creds['telegram_ready'] == true ||
        (creds['telegram_ready'] == null &&
            creds['telegram_bot_token'] == true);
    final telegramTokenOnly =
        creds['telegram_ready'] == false && creds['telegram_bot_token'] == true;
    final gmailUser = '${creds['gmail_user'] ?? ''}';
    final gmailLinked = creds['gmail_app_password'] == true;
    final wa = connected ? ref.watch(whatsappProvider).asData?.value : null;
    final waLinked = wa?['linked'] == true;

    // Without a good status check the app does not know what is linked.
    _LinkState stateOf(bool linked, {bool? known}) => !connected
        ? _LinkState.offline
        : linked
        ? _LinkState.linked
        : known ?? verified
        ? _LinkState.notLinked
        : snapshot.isLoading && !snapshot.hasError
        ? _LinkState.checking
        : _LinkState.unknown;

    // Site logins knows whether a sign-in was seen working; the status check
    // only knows that one is saved.
    final logins = connected ? ref.watch(siteLoginsProvider).value : null;
    Widget jobSite(String id, {String? note}) {
      final login = logins?.where((l) => l.board == id).firstOrNull;
      final linked = sessions[id] == true;
      final (
        words,
        tone,
      ) = login != null && login.state != SiteLoginState.unknown
          ? (login.stateLabel, login.tone)
          : linked
          ? siteLoginWords(SiteLoginState.saved)
          : verified
          ? siteLoginWords(SiteLoginState.needsSignIn, never: true)
          : snapshot.isLoading && !snapshot.hasError
          ? ('Checking', NrTone.neutral)
          : siteLoginWords(SiteLoginState.unknown);
      return _AccountRow(
        key: ValueKey('settings-$id'),
        icon: 'globe',
        title: _siteLabels[id]!,
        subtitle: note,
        words: connected ? words : null,
        tone: tone,
        onTap: !connected
            ? null
            : () =>
                  linked ||
                      (login?.hasHadSignIn ?? false) && !login!.neverSignedIn
                  ? _manageSite(id)
                  : _signIn(id),
      );
    }

    void linkTelegram() =>
        _setSecret(_telegram.name, _telegram.title, _telegram.help);

    // Opens by itself when something must be typed.
    if (widget.focusServer ||
        widget.focusToken ||
        (settings != null && !connected) ||
        (connected && !verified && snapshot.hasError)) {
      _serverPinned = true;
    }
    final server = NrSection(
      key: const ValueKey('settings-server-section'),
      title: 'Server',
      child: _serverBlock(settings, snapshot, connected, verified),
    );
    const appearance = NrSection(
      key: ValueKey('settings-appearance'),
      title: 'Appearance',
      child: _Appearance(),
    );
    final indent = nrVeryLargeText(context) ? s16 : 72.0;
    return [
      if (_serverPinned && !widget.focusAppearance) ...[
        server,
        BackToHome(done: connected && verified),
        appearance,
      ] else ...[
        appearance,
        server,
      ],
      NrSection(
        title: 'Job sites',
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (!connected) ...[
              Text(
                'Connect your server first, then link your accounts here.',
                style: nrType(
                  context,
                  NrType.small,
                  color: AppTheme.textSecondaryOf(context),
                ),
              ),
              const SizedBox(height: s8),
            ],
            NrGroup(
              dividerIndent: indent,
              children: [
                jobSite('linkedin'),
                jobSite('naukri', note: 'You finish applying on your phone'),
                jobSite('indeed'),
                const _AccountRow(
                  key: ValueKey('settings-glassdoor'),
                  icon: 'globe',
                  title: 'Glassdoor',
                  subtitle: 'Search only. No sign-in supported',
                ),
              ],
            ),
            const SizedBox(height: nrBlockGap),
            const SignInHelp(),
          ],
        ),
      ),
      NrSection(
        title: 'Email and alerts',
        child: NrGroup(
          dividerIndent: indent,
          children: [
            _LinkedRow(
              key: const ValueKey('settings-gmail'),
              icon: 'mail',
              title: 'Gmail',
              subtitle: gmailLinked && gmailUser.isNotEmpty
                  ? gmailUser
                  : 'Sends your emails and reads recruiter replies',
              state: stateOf(gmailLinked),
              onTap: () => _setGmail(gmailUser),
            ),
            _LinkedRow(
              key: const ValueKey('settings-whatsapp'),
              icon: 'message-circle',
              title: 'WhatsApp',
              subtitle: waLinked
                  ? 'Instant alerts and outreach'
                  : 'Optional. Instant alerts and quick replies',
              state: stateOf(waLinked, known: wa != null),
              onTap: () => context.push('/whatsapp'),
            ),
            _LinkedRow(
              key: const ValueKey('settings-telegram'),
              icon: 'send',
              title: 'Telegram',
              subtitle: telegramTokenOnly
                  ? 'Token saved \u00B7 add chat ID in profile'
                  : telegramReady
                  ? 'Run updates in a chat'
                  : 'Optional. Run updates in a chat',
              state: connected && telegramTokenOnly
                  ? _LinkState.unfinished
                  : stateOf(telegramReady),
              onTap: linkTelegram,
            ),
            NrListRow(
              icon: 'bell-ring',
              title: 'Phone alerts',
              subtitle: 'Pop-ups on this phone when you are needed',
              onTap: !connected
                  ? null
                  : () => Navigator.of(context).push(
                      MaterialPageRoute<void>(
                        builder: (_) => const PhoneAlertsScreen(),
                      ),
                    ),
            ),
          ],
        ),
      ),
      NrSection(
        title: 'Safety and keys',
        child: NrGroup(
          dividerIndent: indent,
          children: [
            _safetyRules(status),
            _keysBlock(status, creds, connected),
          ],
        ),
      ),
      const SizedBox(height: nrBlockGap),
      const DirectUpdatePanel(settings: true),
      const SizedBox(height: nrBlockGap),
      _buildInfo(connected),
    ];
  }

  Widget _serverBlock(
    ServerSettings? settings,
    AsyncValue<Map<String, dynamic>> snapshot,
    bool connected,
    bool verified,
  ) {
    final host = Uri.tryParse(settings?.baseUrl ?? '')?.host.trim() ?? '';
    // A rejected code means the server answered, so it is not unreachable.
    final error = snapshot.error;
    final failed = connected && !verified && snapshot.hasError;
    final tokenRejected = error is ApiException && error.unauthorized;
    final title = verified && connected
        ? 'Server connected'
        : !connected
        ? 'Connect your server'
        : !failed
        ? 'Checking your server…'
        : tokenRejected
        ? 'Access code not accepted'
        : isUnreachableError(error!)
        ? 'Server not reached'
        : 'Server check failed';
    void connectedTo(Map<String, dynamic> health) => setState(() {
      _healthFuture = Future.value(health);
    });
    void change() => showNrSheet<void>(
      context,
      builder: (_) => NrSheet(
        title: 'Server',
        subtitle: host.isEmpty ? null : host,
        child: _ServerForm(settings: settings, onConnected: connectedTo),
      ),
    );
    return NrGroup(
      children: [
        NrListRow(
          key: const ValueKey('settings-server'),
          leading: NrIconTile(
            failed || !connected ? 'wifi-off' : 'server',
            bare: true,
            foreground: verified && connected
                ? AppTheme.successOf(context)
                : failed
                ? AppTheme.errorOf(context)
                : null,
          ),
          title: title,
          subtitle: connected && host.isNotEmpty
              ? host
              : 'Enter the web address and access code from your server setup.',
          onTap: _serverPinned ? null : change,
          trailing: _serverPinned ? null : _ActionCue.beside(context, 'Change'),
          lines: _serverPinned ? const [] : _ActionCue.below(context, 'Change'),
        ),
        if (_serverPinned)
          Padding(
            padding: const EdgeInsets.all(s16),
            child: _ServerForm(
              settings: settings,
              onConnected: connectedTo,
              focusAddress: widget.focusServer,
              focusCode: widget.focusToken,
              problem: !failed || host.isEmpty
                  ? null
                  : tokenRejected
                  ? '$host did not accept this access code. Enter the current code and tap Test and connect.'
                  : 'Could not connect to $host. If your server moved, enter the new web address and tap Test and connect. Your access code is only sent to a host you confirm.',
            ),
          ),
      ],
    );
  }

  Widget _safetyRules(Map<String, dynamic>? status) {
    final dryRun = status?['dry_run_default'];
    final allowed = status?['real_actions_allowed'];
    final mode = dryRun == true
        ? 'practice mode, nothing is sent'
        : dryRun != false || allowed == null
        ? 'mode not known'
        : allowed == true
        ? 'real applications and emails are sent'
        : 'real sends are blocked';
    final window = status == null
        ? 'Not known yet'
        : '${status['send_window'] ?? 'any time, every day'}'.split(' (').first;
    final tasks = status == null
        ? 'Not known yet'
        : 'Up to ${_map(status['runs'])['max_parallel'] ?? 4}';
    return NrDisclosure(
      key: const ValueKey('settings-safety'),
      icon: 'shield-check',
      title: 'Safety rules',
      subtitle: 'Scheduled runs: $mode',
      childrenPadding: EdgeInsets.only(
        left: nrVeryLargeText(context) ? 0 : s56,
        bottom: s8,
      ),
      children: [
        const NrListRow(
          title: 'Alarms can differ',
          subtitle: 'Each alarm can use its own mode instead of the default.',
        ),
        NrListRow(
          title: 'Daily limit',
          subtitle: 'How many applications a day. Set it in your profile.',
          onTap: status == null
              ? null
              : () => context.push('/settings/profile?section=limits'),
        ),
        const NrListRow(
          title: 'One email per company',
          subtitle: 'Every 60 days. Opt-outs and bounces are respected.',
        ),
        NrListRow(title: 'Email hours', subtitle: window),
        NrListRow(title: 'Tasks at the same time', subtitle: tasks),
        const NrListRow(
          title: 'Pause everything',
          subtitle: 'Use the Automatic mode switch on Home.',
        ),
      ],
    );
  }

  Widget _keysBlock(
    Map<String, dynamic>? status,
    Map<String, dynamic> creds,
    bool connected,
  ) {
    final cooldowns = _map(status?['key_cooldowns']);
    final overrides = _map(status?['key_env_overrides']);
    String cooldown(String id) => '${cooldowns[id] ?? ''}'.trim();
    final blocked = const [
      'firecrawl',
      'jina',
      'openwebninja',
      'serpapi',
    ].any((id) => cooldown(id).isNotEmpty);
    final llm = _map(status?['llm']);
    final byok = (llm['byok_provider'] ?? '').toString();
    final preset = _byokPresets[byok];
    final keyName = preset == null ? 'llm_api_key' : '${byok}_api_key';
    final keySaved = preset == null
        ? creds['llm_api_key'] == true
        : llm['byok_saved'] == true;
    final engine = (llm['provider'] ?? '').toString().toLowerCase();
    final provider = _providerName(llm['display_provider'] ?? llm['provider']);
    VoidCallback? tap(VoidCallback action) => connected ? action : null;

    Widget searchKey(
      String id,
      String title, {
      required String saved,
      required String empty,
      required String help,
    }) {
      final wait = cooldown(id);
      final env = overrides[id] == true;
      final has = creds['${id}_api_key'] == true;
      final cue = has || wait.isNotEmpty ? 'Swap' : 'Add';
      return NrListRow(
        key: ValueKey('settings-$id-key'),
        icon: wait.isNotEmpty ? 'circle-alert' : 'key',
        tint: wait.isNotEmpty ? NrTint.needsYou : NrTint.neutral,
        subtitleColor: wait.isNotEmpty
            ? NrColors.of(context).needsYouText
            : null,
        title: title,
        subtitle: env
            ? (wait.isNotEmpty
                  ? '$wait, set in server .env (update .env to replace)'
                  : 'Set in server .env. Update .env to replace.')
            : wait.isNotEmpty
            ? '$wait, tap to swap key'
            : has
            ? saved
            : empty,
        trailing: _ActionCue.beside(context, cue),
        lines: _ActionCue.below(context, cue),
        onTap: tap(
          () => _setSecret(
            '${id}_api_key',
            title,
            env
                ? 'Server .env currently overrides this key. Saving here only updates the secret file; update .env on the server to switch the active key.'
                : help,
            envOverridden: env,
          ),
        ),
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Semantics(
          button: true,
          expanded: _keysOpen,
          child: NrListRow(
            key: const ValueKey('settings-advanced-ai'),
            icon: blocked ? 'circle-alert' : 'key',
            tint: blocked ? NrTint.needsYou : NrTint.neutral,
            subtitleColor: blocked ? NrColors.of(context).needsYouText : null,
            title: 'AI and search keys',
            subtitle: blocked
                ? 'Action needed: swap API key'
                : 'Advanced. Your AI provider and API keys',
            trailing: AnimatedRotation(
              turns: _keysOpen ? .5 : 0,
              duration: nrMotion(context),
              child: LucideIcon(
                'chevron-down',
                size: s16,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
            onTap: () => setState(() => _keysOpen = !_keysOpen),
          ),
        ),
        AnimatedSize(
          duration: nrMotion(context),
          curve: Curves.easeOutCubic,
          alignment: Alignment.topCenter,
          child: !_keysOpen
              ? const SizedBox(width: double.infinity)
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    NrListRow(
                      icon: 'brain',
                      title: 'Smart assistant: $provider',
                      subtitle: llm['ready'] == true
                          ? 'Ready. Helps read job posts, forms, and resumes.'
                          : '${llm['reason'] ?? 'Not set up'} · Configured in your server profile',
                    ),
                    if (engine == 'ollama') ...[
                      NrListRow(
                        icon: 'server',
                        title: 'Local AI on server (Ollama)',
                        subtitle:
                            'Model: ${llm['model'] ?? 'qwen2.5:0.5b'} · Runs on your server with no API fee',
                      ),
                      NrListRow(
                        icon: 'zap',
                        title: 'Cloud backup key (Groq)',
                        subtitle: creds['llm_api_key'] == true
                            ? 'Key saved on server'
                            : 'Optional cloud backup key',
                        onTap: tap(
                          () => _setSecret(
                            'llm_api_key',
                            'Groq API Key',
                            'Optional key for fast cloud backup when needed.',
                          ),
                        ),
                      ),
                    ] else if (engine == 'kiro')
                      NrListRow(
                        icon: 'key',
                        title: 'Kiro API key',
                        subtitle: creds['kiro_api_key'] == true
                            ? 'Saved on server'
                            : 'Used when your server profile selects Kiro (Kiro Pro and above)',
                        onTap: tap(
                          () => _setSecret(
                            'kiro_api_key',
                            'Kiro API key',
                            'Generate an API key in your Kiro account settings. Used only to analyse posts and forms.',
                          ),
                        ),
                      )
                    else ...[
                      if (llm.containsKey('byok_provider'))
                        NrListRow(
                          key: const ValueKey('settings-ai-provider'),
                          icon: 'sliders-horizontal',
                          title: 'AI provider and model',
                          subtitle: '$provider · ${llm['model'] ?? 'default'}',
                          onTap: tap(
                            () => _selectAiProvider(
                              (llm['display_provider'] ?? '').toString(),
                              (llm['model'] ?? '').toString(),
                            ),
                          ),
                        ),
                      NrListRow(
                        icon: 'zap',
                        title: 'AI API key',
                        subtitle: keySaved
                            ? 'Saved on server'
                            : 'Enter the key for ${preset?.label ?? "your selected provider"}',
                        onTap: tap(
                          () => _setSecret(
                            keyName,
                            '${preset?.label ?? "AI"} API key',
                            'Used only for the selected AI provider.',
                          ),
                        ),
                      ),
                    ],
                    searchKey(
                      'firecrawl',
                      'Firecrawl API key',
                      saved:
                          'Saved on server · tap to swap when out of credits',
                      empty: 'Optional · reads public company career pages',
                      help: 'Paste a Firecrawl key (fc-...). When credits run out, swap it here to lift cooldown automatically.',
                    ),
                    searchKey(
                      'jina',
                      'Jina Reader API key',
                      saved:
                          'Saved on server · tap to swap when out of credits',
                      empty: 'Optional \u00B7 page reader (used before Firecrawl if set)',
                      help: 'Paste a Jina Reader key (jina_...). When credits run out, swap it here to lift cooldown automatically.',
                    ),
                    searchKey(
                      'openwebninja',
                      'OpenWeb Ninja API key',
                      saved: 'Saved on server · primary for Google Jobs & Glassdoor',
                      empty:
                          'Optional · primary API for Google Jobs & Glassdoor',
                      help: 'Paste your OpenWeb Ninja Real-Time Jobs Data X-API-Key. Used first for Google Jobs and Glassdoor.',
                    ),
                    searchKey(
                      'serpapi',
                      'SerpApi API key',
                      saved: 'Saved on server · fallback for Google Jobs',
                      empty: 'Optional · automatic fallback if OpenWeb Ninja fails',
                      help: 'Paste your SerpApi private API key. Used automatically when OpenWeb Ninja is unset or out of quota.',
                    ),
                    const SizedBox(height: 8),
                  ],
                ),
        ),
      ],
    );
  }

  static String _providerName(Object? raw) {
    final name = '${raw ?? ''}'.trim();
    if (name.isEmpty || name == 'none') return 'none';
    return _byokPresets[name.toLowerCase()]?.label ??
        name[0].toUpperCase() + name.substring(1);
  }

  Widget _buildInfo(bool connected) {
    final style = nrType(
      context,
      NrType.small,
      color: AppTheme.textSecondaryOf(context),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          'App build: ${_appBuildNumber.isEmpty ? 'local' : _appBuildNumber} '
          '(${_appBuildSha.isEmpty ? 'local' : _appBuildSha})',
          style: style,
        ),
        FutureBuilder<Map<String, dynamic>>(
          future: _healthFuture,
          builder: (context, snapshot) {
            final String commit;
            if (!connected) {
              commit = 'not connected';
            } else if (snapshot.connectionState == ConnectionState.waiting &&
                !snapshot.hasData) {
              commit = 'checking...';
            } else if (snapshot.hasError) {
              commit = 'unknown';
            } else {
              final raw = '${snapshot.data?['commit'] ?? ''}'.trim();
              commit = raw.isEmpty ? 'unknown' : raw;
            }
            return Text('Server commit: $commit', style: style);
          },
        ),
      ],
    );
  }
}

enum _LinkState { offline, checking, unknown, linked, unfinished, notLinked }

/// One job site: its state in words, and what else to know about it.
class _AccountRow extends StatelessWidget {
  const _AccountRow({
    super.key,
    required this.icon,
    required this.title,
    this.words,
    this.tone = NrTone.neutral,
    this.subtitle,
    this.cue,
    this.onTap,
  });

  final String icon;
  final String title;

  /// Null while the app is not connected: then it claims nothing.
  final String? words;
  final NrTone tone;
  final String? subtitle;
  final String? cue;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => MergeSemantics(
    child: Semantics(
      button: true,
      enabled: onTap != null,
      child: NrListRow(
        icon: icon,
        title: title,
        lines: [
          if (words != null) StateWords(words!, tone: tone),
          if (subtitle != null)
            Text(
              subtitle!,
              style: nrType(
                context,
                NrType.small,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
          if (cue != null) ..._ActionCue.below(context, cue!),
        ],
        trailing: cue == null ? null : _ActionCue.beside(context, cue!),
        onTap: onTap,
      ),
    ),
  );
}

/// One account that is linked once: "Linked" is not proof that it works, so it
/// is never green.
class _LinkedRow extends StatelessWidget {
  const _LinkedRow({
    super.key,
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.state,
    required this.onTap,
  });

  final String icon;
  final String title;
  final String subtitle;
  final _LinkState state;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => _AccountRow(
    icon: icon,
    title: title,
    subtitle: subtitle,
    words: switch (state) {
      _LinkState.offline => null,
      _LinkState.checking => 'Checking',
      _LinkState.unknown => 'Not checked',
      _LinkState.linked => 'Linked',
      _LinkState.unfinished => 'On, not linked yet',
      _LinkState.notLinked => 'Not linked',
    },
    tone: state == _LinkState.unfinished ? NrTone.needsYou : NrTone.neutral,
    cue: state == _LinkState.unfinished || state == _LinkState.notLinked
        ? 'Link'
        : null,
    onTap: state == _LinkState.offline ? null : onTap,
  );
}

/// Names what a tap on the whole row does. Not a separate target.
class _ActionCue extends StatelessWidget {
  const _ActionCue(this.label);
  final String label;

  /// At the end of the row; with large text it stands under the words, which
  /// need the width.
  static Widget beside(BuildContext context, String label) =>
      nrLargeText(context) ? const SizedBox.shrink() : _ActionCue(label);
  static List<Widget> below(BuildContext context, String label) => [
    if (nrLargeText(context)) _ActionCue(label),
  ];

  @override
  Widget build(BuildContext context) => Text(
    label,
    style: nrType(
      context,
      NrType.text,
      strong: true,
      color: AppTheme.primaryTextOf(context),
    ),
  );
}

/// The two themes, light or dark, and the bars. One tap changes the whole app
/// and is saved.
class _Appearance extends ConsumerWidget {
  const _Appearance();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = ref.watch(paletteProvider);
    final mode = ref.watch(themeModeProvider) == ThemeMode.dark
        ? ThemeMode.dark
        : ThemeMode.light;
    final bars = ref.watch(seeThroughBarsProvider);
    final contrast = MediaQuery.highContrastOf(context);
    Widget pair(List<Widget> two) => nrVeryLargeText(context)
        ? Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              two.first,
              const SizedBox(height: s8),
              two.last,
            ],
          )
        : IntrinsicHeight(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Expanded(child: two.first),
                const SizedBox(width: s8),
                Expanded(child: two.last),
              ],
            ),
          );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        pair([
          for (final p in NrPalette.values)
            _LookChoice(
              key: ValueKey('palette:${p.name}'),
              label: p.label,
              spoken: '${p.label}, theme',
              selected: p == palette,
              picture: _ThemePicture(
                NrColors.forTheme(p, Theme.of(context).brightness),
              ),
              onTap: () => ref.read(paletteProvider.notifier).setPalette(p),
            ),
        ]),
        const SizedBox(height: nrBlockGap),
        KeyedSubtree(
          key: const ValueKey('theme-mode-toggle'),
          child: pair([
            for (final (m, icon, label) in const [
              (ThemeMode.light, 'sun', 'Light'),
              (ThemeMode.dark, 'moon', 'Dark'),
            ])
              _LookChoice(
                key: ValueKey('theme:${m.name}'),
                label: label,
                spoken: label,
                selected: m == mode,
                icon: icon,
                onTap: () => ref.read(themeModeProvider.notifier).setMode(m),
              ),
          ]),
        ),
        const SizedBox(height: nrBlockGap),
        NrGroup(
          children: [
            NrSwitchRow(
              switchKey: const ValueKey('see-through-bars'),
              icon: 'layout-grid',
              title: 'See-through bars',
              subtitle: contrast
                  ? 'Solid while high contrast is on'
                  : bars == SeeThroughBars.slow
                  ? 'Off. This phone was slow with them.'
                  : 'Turn off for solid bars',
              value: !contrast && bars.glass,
              onChanged: contrast
                  ? null
                  : (on) => ref
                        .read(seeThroughBarsProvider.notifier)
                        .setBars(on ? SeeThroughBars.on : SeeThroughBars.off),
            ),
          ],
        ),
      ],
    );
  }
}

/// One choice of the look: a theme with its [picture], or Light and Dark with
/// an [icon].
class _LookChoice extends StatelessWidget {
  const _LookChoice({
    super.key,
    required this.label,
    required this.spoken,
    required this.selected,
    required this.onTap,
    this.picture,
    this.icon,
  });

  final String label;
  final String spoken;
  final bool selected;
  final VoidCallback onTap;
  final Widget? picture;
  final String? icon;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final ink = selected && picture == null ? c.link : c.text;
    final name = Text(
      label,
      style: nrType(
        context,
        NrType.text,
        strong: selected || picture == null,
        color: ink,
      ),
    );
    final edge = BorderSide(
      color: selected ? c.selectedEdge : c.controlEdge,
      width: selected ? 2 : 1,
    );
    final tick = LucideIcon('check', size: s16, color: c.link);
    void tap() {
      HapticFeedback.selectionClick();
      onTap();
    }

    return Semantics(
      container: true,
      button: true,
      selected: selected,
      inMutuallyExclusiveGroup: true,
      label: spoken,
      onTap: tap,
      excludeSemantics: true,
      child: Material(
        color: picture != null
            ? c.card
            : selected
            ? c.selected
            : Colors.transparent,
        shape: picture == null
            ? StadiumBorder(side: edge)
            : RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(AppTheme.radiusObject),
                side: edge,
              ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: tap,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              ?picture,
              ConstrainedBox(
                constraints: const BoxConstraints(minHeight: s48),
                child: Padding(
                  padding: const EdgeInsets.all(s8),
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: picture == null
                        ? [
                            LucideIcon(icon!, size: s24, color: ink),
                            const SizedBox(width: s8),
                            Flexible(child: name),
                            if (selected) ...[const SizedBox(width: s8), tick],
                          ]
                        : [
                            Expanded(child: name),
                            if (selected) ...[const SizedBox(width: s4), tick],
                          ],
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// A small page in the colours of a theme: its light, a card with two lines
/// and a button.
class _ThemePicture extends StatelessWidget {
  const _ThemePicture(this.colors);
  final NrColors colors;

  @override
  Widget build(BuildContext context) {
    Widget bar(double width, double height, Color color) => Container(
      width: width,
      height: height,
      decoration: BoxDecoration(
        color: color,
        borderRadius: BorderRadius.circular(s8),
      ),
    );
    return CustomPaint(
      painter: _ThemeLight(colors),
      child: SizedBox(
        height: 96,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(s8, s24, s8, s16),
          child: DecoratedBox(
            decoration: BoxDecoration(
              color: colors.card,
              borderRadius: BorderRadius.circular(AppTheme.radiusTile),
            ),
            child: Padding(
              padding: const EdgeInsets.all(s8),
              child: Stack(
                children: [
                  Positioned(left: 0, top: 0, child: bar(s64, s8, colors.text)),
                  Positioned(
                    left: 0,
                    top: s16,
                    child: bar(40, s8, colors.barOther),
                  ),
                  Positioned(
                    right: 0,
                    bottom: 0,
                    child: bar(40, s16, colors.button),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _ThemeLight extends CustomPainter {
  const _ThemeLight(this.colors);
  final NrColors colors;

  @override
  void paint(Canvas canvas, Size size) {
    final area = Offset.zero & size;
    canvas
      ..clipRect(area)
      ..drawRect(area, Paint()..color = colors.ground);
    for (final (x, rx, ry, color, share) in [
      (size.width, 112.0, 80.0, colors.lightFill, .7),
      (0.0, 144.0, 96.0, colors.lightKey, 1.0),
    ]) {
      final strength = colors.lightRunning * share;
      canvas
        ..save()
        ..translate(x, 0)
        ..scale(rx, ry)
        ..drawCircle(
          Offset.zero,
          1,
          Paint()
            ..shader = RadialGradient(
              colors: [
                color.withValues(alpha: strength),
                color.withValues(alpha: strength * .62),
                color.withValues(alpha: 0),
              ],
              stops: const [0, .4, 1],
            ).createShader(Rect.fromCircle(center: Offset.zero, radius: 1)),
        )
        ..restore();
    }
  }

  @override
  bool shouldRepaint(_ThemeLight old) => old.colors != colors;
}

/// Web address and access code, with the check that they work. The code goes to
/// another address only after the owner agrees.
class _ServerForm extends ConsumerStatefulWidget {
  const _ServerForm({
    required this.settings,
    required this.onConnected,
    this.focusAddress = false,
    this.focusCode = false,
    this.problem,
  });

  /// Null while they are being read from the phone.
  final ServerSettings? settings;
  final ValueChanged<Map<String, dynamic>> onConnected;
  final bool focusAddress;
  final bool focusCode;

  /// Why the saved connection does not work.
  final String? problem;

  @override
  ConsumerState<_ServerForm> createState() => _ServerFormState();
}

class _ServerFormState extends ConsumerState<_ServerForm> {
  final _url = TextEditingController();
  final _urlFocus = FocusNode();
  final _token = TextEditingController();
  final _tokenFocus = FocusNode();
  bool _obscure = true;
  bool _testing = false;
  bool _asking = false;
  bool _loaded = false;
  String? _testMsg;

  /// The technical line of a failed test, closed until asked for.
  String? _testDetail;
  String? _urlError;
  String? _tokenError;
  bool _testSuccess = false;

  @override
  void initState() {
    super.initState();
    _load();
    if (widget.focusAddress || widget.focusCode) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        final field = widget.focusCode ? _token : _url;
        (widget.focusCode ? _tokenFocus : _urlFocus).requestFocus();
        field.selection = TextSelection(
          baseOffset: 0,
          extentOffset: field.text.length,
        );
      });
    }
  }

  @override
  void didUpdateWidget(_ServerForm old) {
    super.didUpdateWidget(old);
    _load();
  }

  void _load() {
    final saved = widget.settings;
    if (_loaded || saved == null) return;
    _loaded = true;
    _url.text = saved.baseUrl;
    _token.text = saved.token;
  }

  @override
  void dispose() {
    _urlFocus.dispose();
    _url.dispose();
    _tokenFocus.dispose();
    _token.dispose();
    super.dispose();
  }

  String? _validUrl(String raw) {
    var u = raw.trim();
    if (u.isEmpty) return null;
    if (!u.contains('://')) u = 'https://$u';
    final p = Uri.tryParse(u);
    if (p == null || p.scheme != 'https' || p.host.isEmpty) return null;
    return u.replaceAll(RegExp(r'/+$'), '');
  }

  Future<void> _saveAndTest() async {
    if (_testing || _asking) return;
    final url = _validUrl(_url.text);
    if (url == null) {
      setState(() {
        _urlError = 'Please enter a valid https:// server address.';
        _tokenError = null;
        _testMsg = null;
        _testSuccess = false;
      });
      return;
    }
    if (_token.text.trim().length < 32) {
      setState(() {
        _urlError = null;
        _tokenError = 'The access code must be at least 32 characters.';
        _testMsg = null;
        _testSuccess = false;
      });
      return;
    }
    // The result appears below the button, where the keyboard would hide it.
    FocusManager.instance.primaryFocus?.unfocus();
    final saved = ref.read(settingsProvider).value ?? const ServerSettings();
    final token = _token.text.trim();
    final savedUri = Uri.tryParse(saved.baseUrl);
    final newUri = Uri.tryParse(url);
    String originOf(Uri? u) {
      if (u == null || u.host.isEmpty) return '';
      final port = u.hasPort
          ? u.port
          : (u.scheme.toLowerCase() == 'https' ? 443 : 80);
      return '${u.scheme.toLowerCase()}://${u.host.toLowerCase()}:$port';
    }

    final savedOrigin = originOf(savedUri);
    final newOrigin = originOf(newUri);
    if (savedOrigin.isNotEmpty &&
        newOrigin.isNotEmpty &&
        savedOrigin != newOrigin &&
        saved.token.isNotEmpty &&
        token == saved.token) {
      setState(() => _asking = true);
      final bool? confirm;
      try {
        confirm = await showDialog<bool>(
          context: context,
          builder: (dialogContext) => AlertDialog(
            scrollable: true,
            title: const Text('Server address changed'),
            content: Text(
              'Your saved server changed from $savedOrigin to $newOrigin.\n\n'
              'For safety, confirm before sending your existing access code to $newOrigin.',
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(dialogContext, false),
                child: const Text('Cancel'),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(dialogContext, true),
                child: const Text('Send and connect'),
              ),
            ],
          ),
        );
      } finally {
        if (mounted) setState(() => _asking = false);
      }
      if (confirm != true || !mounted) return;
    }
    setState(() {
      _testing = true;
      _urlError = null;
      _tokenError = null;
      _testMsg = null;
      _testDetail = null;
    });
    final c = ApiClient(
      baseUrl: url,
      token: token,
      httpClient: ref.read(httpClientProvider),
    );
    try {
      final h = await c.health();
      if (!mounted) return;
      final tools = await c.tools();
      if (!mounted) return;
      await ref
          .read(settingsProvider.notifier)
          .save(saved.copyWith(baseUrl: url, token: token));
      if (!mounted) return;
      ref
        ..invalidate(toolsProvider)
        ..invalidate(statusProvider)
        ..invalidate(runsProvider);
      widget.onConnected(h);
      setState(() {
        _testSuccess = true;
        _testMsg =
            'Connected to server v${h['version']} with ${tools.length} tools available.';
      });
    } catch (e) {
      if (!mounted) return;
      final triedHost = Uri.tryParse(url)?.host ?? url;
      setState(() {
        _testSuccess = false;
        _testDetail = technicalDetail(e);
        _testMsg = e is ApiException && e.unauthorized
            ? 'The server answered, but it did not accept this access code. Check the code and try again.'
            : isUnreachableError(e)
            ? 'Could not reach $triedHost. If your server moved, update the web address above and confirm your access code. Your code is never forwarded to another host automatically.'
            : e is ApiException && e.status != null && e.status != 404
            ? 'The server answered with an error. Wait a moment and try again.'
            : 'This address answered, but not like a NextRole server. Check the web address and try again.';
      });
    } finally {
      c.close();
      if (mounted) setState(() => _testing = false);
    }
  }

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      NrLabelled(
        'Web address',
        child: TextField(
          key: const ValueKey('server-url-field'),
          controller: _url,
          focusNode: _urlFocus,
          keyboardType: TextInputType.url,
          autocorrect: false,
          onChanged: (_) {
            if (_urlError != null) setState(() => _urlError = null);
          },
          decoration: InputDecoration(
            hintText: 'https://your-server.example.com',
            helperText: 'Web address of your NextRole server.',
            helperMaxLines: 4,
            errorMaxLines: 3,
            errorText: _urlError,
          ),
        ),
      ),
      const SizedBox(height: s16),
      NrLabelled(
        'Access code',
        child: TextField(
          controller: _token,
          focusNode: _tokenFocus,
          obscureText: _obscure,
          autocorrect: false,
          enableSuggestions: false,
          onChanged: (_) {
            if (_tokenError != null) setState(() => _tokenError = null);
          },
          decoration: InputDecoration(
            helperText: 'Private code from your server setup, 32+ characters.',
            helperMaxLines: 4,
            errorMaxLines: 3,
            errorText: _tokenError,
            suffixIcon: IconButton(
              tooltip: _obscure ? 'Show access code' : 'Hide access code',
              icon: Icon(
                _obscure
                    ? Icons.visibility_outlined
                    : Icons.visibility_off_outlined,
              ),
              onPressed: () => setState(() => _obscure = !_obscure),
            ),
          ),
        ),
      ),
      const SizedBox(height: s16),
      NrButton(
        label: _testing ? 'Connecting…' : 'Test and connect',
        icon: 'link',
        busy: _testing,
        onPressed: _saveAndTest,
      ),
      if (widget.problem != null && _testMsg == null) ...[
        const SizedBox(height: s16),
        NrNotice(
          key: const ValueKey('settings-host-hint'),
          tone: NrTone.needsYou,
          widget.problem!,
        ),
      ],
      if (_testMsg != null) ...[
        const SizedBox(height: s16),
        NrNotice(
          _testMsg!,
          tone: _testSuccess ? NrTone.success : NrTone.danger,
        ),
        if (!_testSuccess && _testDetail != null)
          NrErrorDetails(_testDetail!, host: ''),
      ],
    ],
  );
}

class _SecretInputDialog extends StatefulWidget {
  const _SecretInputDialog({required this.title, required this.help});
  final String title;
  final String help;

  @override
  State<_SecretInputDialog> createState() => _SecretInputDialogState();
}

class _SecretInputDialogState extends State<_SecretInputDialog> {
  final _ctl = TextEditingController();
  String? _error;

  @override
  void dispose() {
    _ctl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: Text(widget.title),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(widget.help, style: nrType(context, NrType.text)),
            const SizedBox(height: s16),
            NrLabelled(
              'Value',
              child: TextField(
                controller: _ctl,
                obscureText: true,
                autofocus: true,
                onChanged: (_) {
                  if (_error != null) setState(() => _error = null);
                },
                decoration: InputDecoration(
                  errorText: _error,
                  prefixIcon: const Icon(Icons.key_rounded),
                ),
              ),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Cancel'),
        ),
        FilledButton(
          onPressed: () {
            final v = _ctl.text.trim();
            if (v.isEmpty) {
              setState(() => _error = 'Enter a value before saving.');
              return;
            }
            Navigator.pop(context, v);
          },
          child: const Text('Save'),
        ),
      ],
    );
  }
}

class _GmailLinkDialog extends StatefulWidget {
  const _GmailLinkDialog({required this.initialEmail});
  final String initialEmail;

  @override
  State<_GmailLinkDialog> createState() => _GmailLinkDialogState();
}

class _GmailLinkDialogState extends State<_GmailLinkDialog> {
  late final TextEditingController _mail = TextEditingController(
    text: widget.initialEmail,
  );
  final _pw = TextEditingController();
  String? _emailError;

  @override
  void dispose() {
    _mail.dispose();
    _pw.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Link Gmail'),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Applications and recruiter emails are sent from this Gmail account with your resume attached.\n'
              'Create a 16-character App Password at myaccount.google.com → Security → App passwords '
              '(2-step verification must be on). It is stored on your server only and never shown again.',
              style: nrType(context, NrType.text),
            ),
            const SizedBox(height: s16),
            NrLabelled(
              'Gmail address',
              child: TextField(
                controller: _mail,
                keyboardType: TextInputType.emailAddress,
                onChanged: (_) {
                  if (_emailError != null) setState(() => _emailError = null);
                },
                decoration: InputDecoration(
                  errorText: _emailError,
                  prefixIcon: const Icon(Icons.alternate_email_rounded),
                ),
              ),
            ),
            const SizedBox(height: s16),
            NrLabelled(
              'App password (16 characters)',
              child: TextField(
                controller: _pw,
                obscureText: true,
                decoration: const InputDecoration(
                  prefixIcon: Icon(Icons.key_rounded),
                ),
              ),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Cancel'),
        ),
        FilledButton(
          onPressed: () {
            final trimmedEmail = _mail.text.trim();
            if (trimmedEmail.isEmpty) {
              setState(() => _emailError = 'Enter your Gmail address.');
              return;
            }
            if (!RegExp(r'^\S+@\S+\.\S+$').hasMatch(trimmedEmail)) {
              setState(() => _emailError = 'Enter a valid email address.');
              return;
            }
            Navigator.pop(context, (
              email: trimmedEmail,
              pass: _pw.text.trim(),
            ));
          },
          child: const Text('Test and save'),
        ),
      ],
    );
  }
}
