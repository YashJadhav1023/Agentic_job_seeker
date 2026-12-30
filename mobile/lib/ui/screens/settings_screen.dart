import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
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
import 'phone_alerts_screen.dart';
import 'resume_ats_screen.dart';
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

/// Server connection, linked accounts, alerts, safety rules and API keys.
/// With [resumeOnly] it is the Resume screen instead.
class SettingsScreen extends ConsumerStatefulWidget {
  const SettingsScreen({
    super.key,
    this.resumeOnly = false,
    this.focusServer = false,
    this.focusToken = false,
  });
  final bool resumeOnly;

  /// Opened from a connection error: focus the Server URL field.
  final bool focusServer;

  /// Opened from a rejected token: focus the API Token field.
  final bool focusToken;

  @override
  ConsumerState<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends ConsumerState<SettingsScreen> {
  final _url = TextEditingController();
  final _urlFocus = FocusNode();
  final _token = TextEditingController();
  final _tokenFocus = FocusNode();
  bool _obscure = true;
  bool _testing = false;
  String? _testMsg;
  String? _urlError;
  String? _tokenError;
  bool _testSuccess = false;
  bool _loaded = false;
  bool _uploadingResume = false;
  bool _mutating = false;
  bool _keysOpen = false;
  bool _serverOpen = false;

  /// The connection form opened because it is needed, so it cannot be closed.
  bool _serverPinned = false;
  int _resumeRevision = 0;
  ApiClient? _healthClient;
  Future<Map<String, dynamic>>? _healthFuture;

  @override
  void initState() {
    super.initState();
    if (widget.focusServer || widget.focusToken) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        final field = widget.focusToken ? _token : _url;
        (widget.focusToken ? _tokenFocus : _urlFocus).requestFocus();
        field.selection = TextSelection(
          baseOffset: 0,
          extentOffset: field.text.length,
        );
      });
    }
  }

  @override
  void dispose() {
    _urlFocus.dispose();
    _url.dispose();
    _tokenFocus.dispose();
    _token.dispose();
    super.dispose();
  }

  void _snack(String m) {
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(m)));
    }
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
    if (_testing || _mutating) return;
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
        _tokenError = 'The API token must be at least 32 characters.';
        _testMsg = null;
        _testSuccess = false;
      });
      return;
    }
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
      setState(() => _mutating = true);
      final bool? confirm;
      try {
        confirm = await showDialog<bool>(
          context: context,
          builder: (dialogContext) => AlertDialog(
            title: const Text('Server address changed'),
            content: Text(
              'Your saved server changed from $savedOrigin to $newOrigin.\n\n'
              'For safety, confirm before sending your existing API token to $newOrigin.',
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
        if (mounted) setState(() => _mutating = false);
      }
      if (confirm != true || !mounted) return;
    }
    setState(() {
      _testing = true;
      _urlError = null;
      _tokenError = null;
      _testMsg = null;
    });
    final c = ApiClient(baseUrl: url, token: token);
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
      setState(() {
        _healthFuture = Future.value(h);
        _testSuccess = true;
        _testMsg =
            'Connected to server v${h['version']} with ${tools.length} tools available.';
      });
    } catch (e) {
      if (!mounted) return;
      final triedHost = Uri.tryParse(url)?.host ?? url;
      setState(() {
        _testSuccess = false;
        _testMsg = isUnreachableError(e)
            ? 'Could not reach $triedHost: $e\nIf your server moved, update Server URL above and confirm your API token. Your token is never forwarded to another host automatically.'
            : 'Connection failed: $e';
      });
    } finally {
      c.close();
      if (mounted) setState(() => _testing = false);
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
            children: [
              Text(
                file.name,
                style: TextStyle(
                  fontSize: 13,
                  color: AppTheme.textSecondaryOf(context),
                ),
              ),
              const SizedBox(height: 8),
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                value: reviewProfile,
                onChanged: (v) => setD(() => reviewProfile = v ?? false),
                title: const Text(
                  'Review profile suggestions after upload',
                  style: TextStyle(fontSize: 15),
                ),
                subtitle: const Text(
                  'Open your profile to review extracted facts before saving changes.',
                  style: TextStyle(fontSize: 13),
                ),
              ),
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                value: syncNaukri,
                onChanged: naukriLinked
                    ? (v) => setD(() => syncNaukri = v ?? false)
                    : null,
                title: const Text(
                  'Also replace my Naukri profile resume',
                  style: TextStyle(fontSize: 15),
                ),
                subtitle: Text(
                  naukriLinked
                      ? 'Naukri applies with the resume on your Naukri profile.'
                      : 'Link Naukri first.',
                  style: const TextStyle(fontSize: 13),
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
                const Text(
                  'Pick your provider and model, then save your API key in the row below.',
                  style: TextStyle(fontSize: 14),
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  initialValue: selected,
                  isExpanded: true,
                  decoration: const InputDecoration(labelText: 'Provider'),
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
                const SizedBox(height: 12),
                TextField(
                  controller: modelCtrl,
                  decoration: const InputDecoration(labelText: 'Model'),
                ),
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
      final v = await showDialog<String>(
        context: context,
        builder: (_) => _SecretInputDialog(title: title, help: help),
      );
      if (v == null || v.isEmpty || !mounted) return;
      await requireClientFrom(ref).setSecret(name, v);
      if (!mounted) return;
      _snack(
        envOverridden
            ? '$title saved in secret file — update server .env to override'
            : name.endsWith('_api_key')
            ? '$title saved — any cooldown cleared'
            : '$title saved on the server',
      );
      ref.invalidate(statusProvider);
    } on ApiException catch (e) {
      if (!mounted) return;
      _snack(
        e.status == 422
            ? 'Invalid $title format.'
            : 'Could not save $title (HTTP ${e.status ?? "error"}).',
      );
    } catch (_) {
      if (!mounted) return;
      _snack('Could not save $title.');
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
      ref.invalidate(statusProvider);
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
    if (!_loaded && s.hasValue) {
      _url.text = s.value!.baseUrl;
      _token.text = s.value!.token;
      _loaded = true;
    }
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
        appBar: AppBar(
          leading: BackButton(
            onPressed: () {
              if (router != null) {
                router.canPop() ? router.pop() : router.go('/menu');
              } else {
                Navigator.maybeOf(context)?.maybePop();
              }
            },
          ),
          title: Text(widget.resumeOnly ? 'Resume' : 'Settings'),
        ),
        body: ContentFrame(
          maxWidth: 720,
          child: ListView(
            padding: nrPagePadding(context, top: 8),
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
              '${uploaded.isEmpty ? '' : ' · Uploaded $uploaded'}'
              '\nUsed for job search, scoring, emails and applications'
        : 'No resume on the server yet. Upload one to start.';
    return [
      NrGroup(
        children: [
          StatusRow(
            leading: LucideIcon(
              'file-text',
              size: 22,
              color: AppTheme.textMutedOf(context),
            ),
            title: _uploadingResume
                ? 'Uploading resume…'
                : saved
                ? '${res['original_filename'] ?? res['attachment_name'] ?? 'Your resume'}'
                : 'Upload your resume (PDF)',
            subtitle: details,
            trailing: _uploadingResume
                ? const SizedBox.square(
                    dimension: 20,
                    child: CircularProgressIndicator(strokeWidth: 2.2),
                  )
                : _ActionCue(saved ? 'Replace' : 'Upload'),
            onTap: _uploadingResume
                ? null
                : () => _uploadResume(naukriLinked: sessions['naukri'] == true),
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

    Widget jobSite(String id, String short, Color color, String subtitle) {
      final linked = sessions[id] == true;
      return _AccountRow(
        key: ValueKey('settings-$id'),
        mark: short,
        color: color,
        title: _siteLabels[id]!,
        subtitle: subtitle,
        state: stateOf(linked),
        onTap: () => linked ? _manageSite(id) : _signIn(id),
      );
    }

    void linkTelegram() => _setSecret(
      'telegram_bot_token',
      'Telegram bot token',
      'Create a bot with @BotFather and paste its token. Add your chat ID in your server profile under notifications.',
    );

    return [
      _serverBlock(settings, snapshot, connected, verified),
      NrSection(
        title: 'Job sites',
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (!connected) ...[
              Text(
                'Connect your server first, then link your accounts here.',
                style: nrText(
                  context,
                  size: 14,
                  color: AppTheme.textSecondaryOf(context),
                ),
              ),
              const SizedBox(height: 12),
            ],
            NrGroup(
              dividerIndent: 70,
              children: [
                jobSite(
                  'linkedin',
                  'In',
                  const Color(0xFF0A66C2),
                  'Easy Apply and hiring posts',
                ),
                jobSite(
                  'naukri',
                  'N',
                  const Color(0xFF2563EB),
                  'You finish applying on your phone',
                ),
                jobSite(
                  'indeed',
                  'Id',
                  const Color(0xFF475569),
                  'Optional job board',
                ),
                const _AccountRow(
                  key: ValueKey('settings-glassdoor'),
                  mark: 'G',
                  color: Color(0xFF047857),
                  title: 'Glassdoor',
                  subtitle: 'Search only. No sign-in supported',
                  state: _LinkState.searchOnly,
                ),
              ],
            ),
          ],
        ),
      ),
      NrSection(
        title: 'Email and alerts',
        child: NrGroup(
          dividerIndent: 70,
          children: [
            _AccountRow(
              key: const ValueKey('settings-gmail'),
              mark: 'M',
              color: const Color(0xFFC5221F),
              title: 'Gmail',
              subtitle: gmailLinked && gmailUser.isNotEmpty
                  ? gmailUser
                  : 'Sends your emails and reads recruiter replies',
              state: stateOf(gmailLinked),
              onTap: () => _setGmail(gmailUser),
            ),
            _AccountRow(
              key: const ValueKey('settings-whatsapp'),
              mark: 'W',
              color: const Color(0xFF15803D),
              title: 'WhatsApp',
              subtitle: waLinked
                  ? 'Instant alerts and outreach'
                  : 'Optional. Instant alerts and quick replies',
              state: stateOf(waLinked, known: wa != null),
              onTap: () => context.push('/whatsapp'),
            ),
            _AccountRow(
              key: const ValueKey('settings-telegram'),
              mark: 'T',
              color: const Color(0xFF0369A1),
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
              leading: SizedBox.square(
                dimension: 40,
                child: Center(
                  child: LucideIcon(
                    'bell-ring',
                    size: 22,
                    color: AppTheme.textMutedOf(context),
                  ),
                ),
              ),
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
          children: [
            _safetyRules(status),
            _keysBlock(status, creds, connected),
          ],
        ),
      ),
      const SizedBox(height: 16),
      const DirectUpdatePanel(settings: true),
      const SizedBox(height: 20),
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
    // A rejected token means the server answered, so it is not unreachable.
    final error = snapshot.error;
    final failed = connected && !verified && snapshot.hasError;
    final tokenRejected = error is ApiException && error.unauthorized;
    // Opens by itself when something must be typed, and then stays open so it
    // never closes under the owner's fingers when a later check succeeds.
    if (!_serverOpen &&
        (widget.focusServer ||
            widget.focusToken ||
            (settings != null && !connected) ||
            failed)) {
      _serverOpen = _serverPinned = true;
    }
    final title = verified && connected
        ? 'Server connected'
        : !connected
        ? 'Connect your server'
        : !failed
        ? 'Checking your server…'
        : tokenRejected
        ? 'Access token not accepted'
        : isUnreachableError(error!)
        ? 'Server not reachable'
        : 'Server check failed';
    return NrGroup(
      children: [
        StatusRow(
          key: const ValueKey('settings-server'),
          leading: LucideIcon(
            failed || !connected ? 'wifi-off' : 'server',
            size: 22,
            color: verified && connected
                ? AppTheme.successOf(context)
                : failed
                ? AppTheme.errorOf(context)
                : AppTheme.textMutedOf(context),
          ),
          title: title,
          subtitle: connected && host.isNotEmpty
              ? host
              : 'Enter the address and access token from your server setup.',
          onTap: _serverPinned
              ? null
              : () => setState(() => _serverOpen = !_serverOpen),
          trailing: _serverPinned
              ? null
              : _ActionCue(_serverOpen ? 'Close' : 'Change'),
        ),
        if (_serverOpen)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 18, 16, 16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                TextField(
                  key: const ValueKey('server-url-field'),
                  controller: _url,
                  focusNode: _urlFocus,
                  keyboardType: TextInputType.url,
                  autocorrect: false,
                  onChanged: (_) {
                    if (_urlError != null) setState(() => _urlError = null);
                  },
                  decoration: InputDecoration(
                    labelText: 'Server URL',
                    hintText: 'https://your-server.example.com',
                    helperText: 'Web address of your Job Seeker server.',
                    helperMaxLines: 4,
                    errorMaxLines: 3,
                    errorText: _urlError,
                  ),
                ),
                const SizedBox(height: 16),
                TextField(
                  controller: _token,
                  focusNode: _tokenFocus,
                  obscureText: _obscure,
                  autocorrect: false,
                  enableSuggestions: false,
                  onChanged: (_) {
                    if (_tokenError != null) {
                      setState(() => _tokenError = null);
                    }
                  },
                  decoration: InputDecoration(
                    labelText: 'API Token',
                    helperText:
                        'Private code from your server setup, 32+ characters.',
                    helperMaxLines: 4,
                    errorMaxLines: 3,
                    errorText: _tokenError,
                    suffixIcon: IconButton(
                      tooltip: _obscure ? 'Show API token' : 'Hide API token',
                      icon: Icon(
                        _obscure
                            ? Icons.visibility_outlined
                            : Icons.visibility_off_outlined,
                      ),
                      onPressed: () => setState(() => _obscure = !_obscure),
                    ),
                  ),
                ),
                const SizedBox(height: 16),
                NrButton(
                  label: _testing ? 'Connecting…' : 'Test and connect',
                  icon: 'link',
                  busy: _testing,
                  onPressed: _saveAndTest,
                ),
                if (failed && host.isNotEmpty && _testMsg == null) ...[
                  const SizedBox(height: 12),
                  NrNotice(
                    key: const ValueKey('settings-host-hint'),
                    tone: NrTone.needsYou,
                    tokenRejected
                        ? '$host did not accept this API token. Enter the current token and tap Test and connect.'
                        : 'Could not connect to $host. If your server moved, enter the new Server URL and tap Test and connect. Your API token is only sent to a host you confirm.',
                  ),
                ],
                if (_testMsg != null) ...[
                  const SizedBox(height: 12),
                  NrNotice(
                    _testMsg!,
                    tone: _testSuccess ? NrTone.success : NrTone.danger,
                  ),
                ],
              ],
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
      childrenPadding: const EdgeInsets.fromLTRB(35, 0, 0, 8),
      children: [
        const NrListRow(
          title: 'Alarms can differ',
          subtitle: 'Each alarm can use its own mode instead of the default.',
        ),
        const NrListRow(
          title: 'Daily limits',
          subtitle: 'On applications and emails. Set them in your profile.',
        ),
        const NrListRow(
          title: 'One email per company',
          subtitle: 'Every 60 days. Opt-outs and bounces are respected.',
        ),
        NrListRow(title: 'Email hours', subtitle: window),
        NrListRow(title: 'Tasks at the same time', subtitle: tasks),
        const NrListRow(
          title: 'Pause everything',
          subtitle: 'Use the Autopilot switch on Home.',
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
      return StatusRow(
        key: ValueKey('settings-$id-key'),
        leading: LucideIcon(
          wait.isNotEmpty
              ? 'circle-alert'
              : has
              ? 'circle-check'
              : 'key',
          size: 21,
          color: wait.isNotEmpty
              ? AppTheme.warnOf(context)
              : has
              ? AppTheme.successOf(context)
              : AppTheme.textMutedOf(context),
        ),
        title: title,
        subtitle: env
            ? (wait.isNotEmpty
                  ? '$wait · set in server .env (update .env to replace)'
                  : 'Set in server .env. Update .env to replace.')
            : wait.isNotEmpty
            ? '$wait · tap to swap key'
            : has
            ? saved
            : empty,
        trailing: _ActionCue(has || wait.isNotEmpty ? 'Swap' : 'Add'),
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
            leading: LucideIcon(
              blocked ? 'circle-alert' : 'key',
              size: 21,
              color: blocked
                  ? AppTheme.warnOf(context)
                  : AppTheme.textMutedOf(context),
            ),
            title: 'AI and search keys',
            subtitle: blocked
                ? 'Action needed: swap API key'
                : 'Advanced. Your AI provider and API keys',
            trailing: AnimatedRotation(
              turns: _keysOpen ? .5 : 0,
              duration: nrMotion(context),
              child: LucideIcon(
                'chevron-down',
                size: 20,
                color: AppTheme.textMutedOf(context),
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
                      leading: LucideIcon(
                        'brain',
                        size: 21,
                        color: llm['ready'] == true
                            ? AppTheme.successOf(context)
                            : AppTheme.textMutedOf(context),
                      ),
                      title: 'Smart assistant: $provider',
                      subtitle: llm['ready'] == true
                          ? 'Ready. Helps read job posts, forms, and resumes.'
                          : '${llm['reason'] ?? 'Not set up'} · Configured in your server profile',
                      subtitleMaxLines: 5,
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
    final style = nrText(
      context,
      size: 12.5,
      color: AppTheme.textMutedOf(context),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          'App build: ${_appBuildNumber.isEmpty ? 'local' : _appBuildNumber} '
          '(${_appBuildSha.isEmpty ? 'local' : _appBuildSha})',
          style: style,
        ),
        const SizedBox(height: 2),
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

enum _LinkState {
  offline,
  checking,
  unknown,
  linked,
  unfinished,
  notLinked,
  searchOnly,
}

/// One account: what it is for, whether it is linked, and a single tap to
/// link or manage it.
class _AccountRow extends StatelessWidget {
  const _AccountRow({
    super.key,
    required this.mark,
    required this.color,
    required this.title,
    required this.subtitle,
    required this.state,
    this.onTap,
  });

  final String mark;
  final Color color;
  final String title;
  final String subtitle;
  final _LinkState state;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final tap = state == _LinkState.offline ? null : onTap;
    return MergeSemantics(
      child: Semantics(
        button: onTap != null,
        enabled: onTap == null ? null : tap != null,
        child: StatusRow(
          leading: AccountMark(
            mark,
            color: color,
            active: state == _LinkState.linked,
          ),
          title: title,
          subtitle: subtitle,
          onTap: tap,
          trailing: switch (state) {
            _LinkState.offline || _LinkState.searchOnly => null,
            _LinkState.checking => const NrStatusPill('Checking'),
            _LinkState.unknown => const NrStatusPill('Not checked'),
            _LinkState.linked => const NrStatusPill(
              'Linked',
              tone: NrTone.success,
              icon: 'check',
            ),
            _LinkState.unfinished => const NrStatusPill(
              'Not finished',
              tone: NrTone.needsYou,
            ),
            _LinkState.notLinked => const _ActionCue('Link'),
          },
        ),
      ),
    );
  }
}

/// Names what a tap on the whole row does. Not a separate target.
class _ActionCue extends StatelessWidget {
  const _ActionCue(this.label);
  final String label;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 7),
    decoration: ShapeDecoration(
      color: AppTheme.primarySoftOf(context),
      shape: const StadiumBorder(),
    ),
    child: Text(
      label,
      style: nrText(
        context,
        size: 13.5,
        weight: FontWeight.w700,
        height: 1.3,
        color: AppTheme.primaryTextOf(context),
      ),
    ),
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
            Text(
              widget.help,
              style: TextStyle(
                fontSize: 13,
                color: AppTheme.textSecondaryOf(context),
                height: 1.4,
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _ctl,
              obscureText: true,
              autofocus: true,
              onChanged: (_) {
                if (_error != null) setState(() => _error = null);
              },
              decoration: InputDecoration(
                labelText: 'Value',
                errorText: _error,
                prefixIcon: const Icon(Icons.key_rounded),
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
              style: TextStyle(
                fontSize: 12.5,
                color: AppTheme.textSecondaryOf(context),
                height: 1.4,
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _mail,
              keyboardType: TextInputType.emailAddress,
              onChanged: (_) {
                if (_emailError != null) setState(() => _emailError = null);
              },
              decoration: InputDecoration(
                labelText: 'Gmail address',
                errorText: _emailError,
                prefixIcon: const Icon(Icons.alternate_email_rounded),
              ),
            ),
            const SizedBox(height: 10),
            TextField(
              controller: _pw,
              obscureText: true,
              decoration: const InputDecoration(
                labelText: 'App password (16 characters)',
                prefixIcon: Icon(Icons.key_rounded),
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
