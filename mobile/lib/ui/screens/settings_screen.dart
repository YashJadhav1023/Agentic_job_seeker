import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/direct_update.dart';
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

/// Modern Settings Screen: Server connection, candidate profile, resume upload, and credentials.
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
                child: const Text('Send & connect'),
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
                  style: TextStyle(fontSize: 13.5),
                ),
                subtitle: const Text(
                  'Open your profile to review extracted facts before saving changes.',
                  style: TextStyle(fontSize: 11.5),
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
                  style: TextStyle(fontSize: 13.5),
                ),
                subtitle: Text(
                  naukriLinked
                      ? 'Naukri applies with the resume on your Naukri profile.'
                      : 'Link Naukri first.',
                  style: const TextStyle(fontSize: 11.5),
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

  static const _byokPresets = <String, ({String label, String url, String model})>{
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

  Future<void> _selectAiProvider(String currentDisplay, String currentModel) async {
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
            title: const Text('AI provider (BYOK)'),
            content: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'Pick your provider and model, then save your API key in the row below.',
                  style: TextStyle(fontSize: 12),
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
                onPressed: () => Navigator.pop(c, (selected, modelCtrl.text.trim())),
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

  Future<void> _unlink(String platform) async {
    if (_mutating) return;
    setState(() => _mutating = true);
    try {
      final ok = await showDialog<bool>(
        context: context,
        builder: (c) => AlertDialog(
          title: Text('Disconnect $platform?'),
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
      _snack(r.isError ? (r.error ?? 'failed') : '$platform disconnected');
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
      _healthFuture = client?.health();
    }
    final connected = client != null;
    final statusSnapshot = ref.watch(statusProvider);
    final status = statusSnapshot.value;
    final verified = statusSnapshot.hasValue && !statusSnapshot.hasError;
    final creds = ((status?['credentials'] as Map?) ?? const {})
        .cast<String, dynamic>();
    final keyCooldowns = ((status?['key_cooldowns'] as Map?) ?? const {})
        .cast<String, dynamic>();
    final keyEnvOverrides = ((status?['key_env_overrides'] as Map?) ?? const {})
        .cast<String, dynamic>();
    final firecrawlEnv = keyEnvOverrides['firecrawl'] == true;
    final telegramReady =
        creds['telegram_ready'] == true ||
        (creds['telegram_ready'] == null && creds['telegram_bot_token'] == true);
    final telegramTokenOnly =
        creds['telegram_ready'] == false && creds['telegram_bot_token'] == true;
    final jinaEnv = keyEnvOverrides['jina'] == true;
    final openwebninjaEnv = keyEnvOverrides['openwebninja'] == true;
    final serpapiEnv = keyEnvOverrides['serpapi'] == true;
    final firecrawlCooldown = '${keyCooldowns['firecrawl'] ?? ''}'.trim();
    final jinaCooldown = '${keyCooldowns['jina'] ?? ''}'.trim();
    final openwebninjaCooldown = '${keyCooldowns['openwebninja'] ?? ''}'.trim();
    final serpapiCooldown = '${keyCooldowns['serpapi'] ?? ''}'.trim();
    final anyScraperCooldown =
        firecrawlCooldown.isNotEmpty ||
        jinaCooldown.isNotEmpty ||
        openwebninjaCooldown.isNotEmpty ||
        serpapiCooldown.isNotEmpty;
    final sessions = ((status?['login_sessions_saved'] as Map?) ?? const {})
        .cast<String, dynamic>();
    final res = ((status?['resume'] as Map?) ?? const {})
        .cast<String, dynamic>();
    final llm = ((status?['llm'] as Map?) ?? const {}).cast<String, dynamic>();
    final byok = (llm['byok_provider'] ?? '').toString();
    final preset = _byokPresets[byok];
    final keyName = preset == null ? 'llm_api_key' : '${byok}_api_key';
    final keySaved = preset == null ? creds['llm_api_key'] == true : llm['byok_saved'] == true;
    final runs = ((status?['runs'] as Map?) ?? const {})
        .cast<String, dynamic>();
    final gmailUser = '${creds['gmail_user'] ?? ''}';
    final waLinked = connected &&
        !widget.resumeOnly &&
        (ref.watch(whatsappProvider).asData?.value['linked'] == true);
    final uploadedAtRaw = res['uploaded_at'] != null ? '${res['uploaded_at']}' : '';
    final uploadedAtShort = (uploadedAtRaw.length >= 16
            ? uploadedAtRaw.substring(0, 16)
            : uploadedAtRaw)
        .replaceFirst('T', ' ');
    final resumeText = !verified || res['exists'] is! bool
        ? statusSnapshot.isLoading
            ? 'Checking your saved resume…'
            : 'Could not verify your saved resume. Check the server connection.'
        : res['exists'] == true
        ? '${res['original_filename'] ?? res['attachment_name']} · ${(((res['bytes'] as num?) ?? 0) / 1024).toStringAsFixed(0)} KB'
              '${uploadedAtShort.isNotEmpty ? ' · uploaded $uploadedAtShort' : ''}'
              '\nUsed for job search, scoring, emails and applications'
        : 'No resume on the server yet. Upload one to start.';

    final savedHost =
        Uri.tryParse(s.value?.baseUrl ?? '')?.host.trim() ?? '';
    final savedFailed =
        connected && !verified && statusSnapshot.hasError && savedHost.isNotEmpty;
    // A rejected token means the server answered, so it is not unreachable.
    final statusError = statusSnapshot.error;
    final tokenRejected = statusError is ApiException && statusError.unauthorized;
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
        title: Text(
          widget.resumeOnly ? 'Resume ATS score' : 'Settings & Linked Accounts',
        ),
      ),
      body: ContentFrame(
        maxWidth: 960,
        child: ListView(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          children: [
          if (!widget.resumeOnly) ...[
            // Connection status is distinct from the credential controls below.
            Container(
              decoration: BoxDecoration(
                color: verified ? AppTheme.successSoftOf(context) : AppTheme.surfaceOf(context),
                borderRadius: BorderRadius.circular(20),
                border: Border.all(
                  color: verified
                      ? AppTheme.successOf(context).withValues(alpha: 0.35)
                      : AppTheme.borderOf(context),
                ),
              ),
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Container(
                        padding: const EdgeInsets.all(8),
                        decoration: BoxDecoration(
                          color: verified
                              ? AppTheme.successSoftOf(context)
                              : AppTheme.softOf(context),
                          borderRadius: BorderRadius.circular(10),
                        ),
                        child: Icon(
                          verified
                              ? Icons.cloud_done_rounded
                              : Icons.cloud_off_rounded,
                          size: 20,
                          color: verified
                              ? AppTheme.successOf(context)
                              : AppTheme.textMutedOf(context),
                        ),
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              verified
                                  ? 'Server check succeeded'
                                  : connected
                                  ? 'Connection saved'
                                  : 'Connect your server',
                              style: TextStyle(
                                fontSize: 15,
                                fontWeight: FontWeight.w700,
                                color: AppTheme.textOf(context),
                              ),
                            ),
                            Text(
                              verified
                                  ? 'Last status check succeeded'
                                  : connected
                                  ? 'Tap Test & Connect to verify access'
                                  : 'Enter your server URL and access token below',
                              style: TextStyle(
                                fontSize: 12,
                                color: verified
                                    ? AppTheme.successOf(context)
                                    : AppTheme.textSecondaryOf(context),
                              ),
                            ),
                          ],
                        ),
                      ),
                      StatusChip(
                        verified
                            ? 'Connected'
                            : connected
                            ? 'Configured'
                            : 'Not connected',
                        isMini: true,
                      ),
                    ],
                  ),
                  const SizedBox(height: 16),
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
                      helperMaxLines: 2,
                      errorText: _urlError,
                      prefixIcon: const Icon(Icons.dns_rounded),
                    ),
                  ),
                  const SizedBox(height: 12),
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
                          'Private access code from server setup (32+ chars).',
                      helperMaxLines: 2,
                      errorText: _tokenError,
                      prefixIcon: const Icon(Icons.key_rounded),
                      suffixIcon: IconButton(
                        tooltip: _obscure ? 'Show API token' : 'Hide API token',
                        icon: Icon(
                          _obscure
                              ? Icons.visibility_rounded
                              : Icons.visibility_off_rounded,
                        ),
                        onPressed: () => setState(() => _obscure = !_obscure),
                      ),
                    ),
                  ),
                  const SizedBox(height: 14),
                  SizedBox(
                    width: double.infinity,
                    child: FilledButton.icon(
                      onPressed: _testing ? null : _saveAndTest,
                      icon: _testing
                          ? const SizedBox(
                              width: 16,
                              height: 16,
                              child: CircularProgressIndicator(
                                strokeWidth: 2,
                                color: Colors.white,
                              ),
                            )
                          : const Icon(Icons.link_rounded, size: 18),
                      label: Text(
                        _testing ? 'Connecting...' : 'Test & Connect',
                      ),
                    ),
                  ),
                  if (savedFailed && _testMsg == null) ...[
                    const SizedBox(height: 10),
                    Container(
                      key: const ValueKey('settings-host-hint'),
                      padding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 8,
                      ),
                      decoration: BoxDecoration(
                        color: AppTheme.warnSoftOf(context),
                        borderRadius: BorderRadius.circular(8),
                        border: Border.all(
                          color: AppTheme.warnOf(context).withValues(alpha: 0.3),
                        ),
                      ),
                      child: Text(
                        tokenRejected
                            ? '$savedHost did not accept this API token. Enter the current token and tap Test & Connect.'
                            : 'Could not connect to $savedHost. If your server moved, enter the new Server URL and tap Test & Connect. Your API token is only sent to a host you confirm.',
                        style: TextStyle(
                          fontSize: 12,
                          color: AppTheme.warnOf(context),
                          fontWeight: FontWeight.w500,
                          height: 1.35,
                        ),
                      ),
                    ),
                  ],
                  if (_testMsg != null) ...[
                    const SizedBox(height: 10),
                    Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 8,
                      ),
                      decoration: BoxDecoration(
                        color: _testSuccess
                            ? AppTheme.successSoftOf(context)
                            : AppTheme.errorSoftOf(context),
                        borderRadius: BorderRadius.circular(8),
                        border: Border.all(
                          color: _testSuccess
                              ? AppTheme.successOf(context).withValues(alpha: 0.35)
                              : AppTheme.errorOf(context).withValues(alpha: 0.35),
                        ),
                      ),
                      child: Row(
                        children: [
                          Icon(
                            _testSuccess
                                ? Icons.check_circle_rounded
                                : Icons.error_outline_rounded,
                            size: 16,
                            color: _testSuccess
                                ? AppTheme.successOf(context)
                                : AppTheme.errorOf(context),
                          ),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              _testMsg!,
                              style: TextStyle(
                                fontSize: 12,
                                color: _testSuccess
                                    ? AppTheme.successOf(context)
                                    : AppTheme.errorOf(context),
                                fontWeight: FontWeight.w500,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                  const SizedBox(height: 12),
                  Text(
                    'App build: ${_appBuildNumber.isEmpty ? 'local' : _appBuildNumber} '
                    '(${_appBuildSha.isEmpty ? 'local' : _appBuildSha})',
                    style: TextStyle(
                      fontSize: 12,
                      color: AppTheme.textMutedOf(context),
                    ),
                  ),
                  const SizedBox(height: 2),
                  FutureBuilder<Map<String, dynamic>>(
                    future: _healthFuture,
                    builder: (context, snapshot) {
                      final String commitText;
                      if (client == null) {
                        commitText = 'not connected';
                      } else if (snapshot.connectionState ==
                              ConnectionState.waiting &&
                          !snapshot.hasData) {
                        commitText = 'checking...';
                      } else if (snapshot.hasError) {
                        commitText = 'unknown';
                      } else {
                        final raw = '${snapshot.data?['commit'] ?? ''}'.trim();
                        commitText = raw.isEmpty ? 'unknown' : raw;
                      }
                      return Text(
                        'Server commit: $commitText',
                        style: TextStyle(
                          fontSize: 12,
                          color: AppTheme.textMutedOf(context),
                        ),
                      );
                    },
                  ),
                ],
              ),
            ),
            const DirectUpdatePanel(settings: true),
            const SizedBox(height: 18),
          ],
          // Resume & ATS owns resume upload and the keyword check.
          if (widget.resumeOnly && !connected)
            const NotConnectedCard(
              message: 'Connect your server to upload a resume or check its ATS score.',
            )
          else if (widget.resumeOnly) ...[
          SectionHeader(
            title: widget.resumeOnly
                ? 'Resume management'
                : 'Candidate Profile & Resume',
            icon: Icons.person_outline_rounded,
          ),
          Container(
            decoration: BoxDecoration(
              color: AppTheme.surfaceOf(context),
              borderRadius: BorderRadius.circular(16),
              border: Border.all(color: AppTheme.borderOf(context)),
            ),
            child: Column(
              children: [
                _SettingsTile(
                  enabled: connected && !_uploadingResume,
                  leading: Container(
                    padding: const EdgeInsets.all(8),
                    decoration: BoxDecoration(
                      color: AppTheme.primary.withValues(alpha: 0.12),
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: Icon(
                      Icons.picture_as_pdf_rounded,
                      size: 20,
                      color: AppTheme.primaryOf(context),
                    ),
                  ),
                  title: Text(
                    _uploadingResume
                        ? 'Uploading resume…'
                        : res['exists'] == true
                        ? 'Resume (replace)'
                        : 'Upload Resume (PDF)',
                    style: const TextStyle(
                      fontWeight: FontWeight.w700,
                      fontSize: 14,
                    ),
                  ),
                  subtitle: Text(
                    resumeText,
                    style: TextStyle(
                      fontSize: 12,
                      color: AppTheme.textSecondaryOf(context),
                    ),
                  ),
                  isThreeLine: res['exists'] == true,
                  trailing: Icon(
                    Icons.upload_file_rounded,
                    color: AppTheme.textSecondaryOf(context),
                    size: 20,
                  ),
                  onTap: () =>
                      _uploadResume(naukriLinked: sessions['naukri'] == true),
                ),
                const Divider(height: 1),
                Padding(
                  padding: const EdgeInsets.all(16),
                  child: ResumeAtsPanel(
                    enabled: connected && !_uploadingResume,
                    savedResumeAvailable: verified && res['exists'] is bool
                        ? res['exists'] as bool
                        : null,
                    savedResumeVersion: (
                      _resumeRevision,
                      res['sha256'],
                      res['uploaded_at'],
                    ),
                    showDetails: false,
                  ),
                ),
              ],
            ),
          ),
          ],
          if (!widget.resumeOnly) ...[
            const SectionHeader(
              title: 'Linked Accounts & Alerts',
              icon: Icons.link_rounded,
            ),
            Container(
              decoration: BoxDecoration(
                color: AppTheme.surfaceOf(context),
                borderRadius: BorderRadius.circular(18),
                border: Border.all(color: AppTheme.borderOf(context)),
              ),
              padding: const EdgeInsets.all(10),
              child: Column(
                children: [
                  _LinkedAccountRow(
                    key: const ValueKey('settings-linkedin'),
                    shortLabel: 'In',
                    brandColor: const Color(0xFF0A66C2),
                    title: 'LinkedIn',
                    subtitle: 'Easy Apply & Hiring Posts session',
                    linked: sessions['linkedin'] == true,
                    enabled: connected,
                    onTap: () => sessions['linkedin'] == true
                        ? _unlink('linkedin')
                        : context.push(
                            '/tools/login_platform',
                            extra: {'platform': 'linkedin'},
                          ),
                    onToggle: (v) => v
                        ? context.push(
                            '/tools/login_platform',
                            extra: {'platform': 'linkedin'},
                          )
                        : _unlink('linkedin'),
                  ),
                  const SizedBox(height: 8),
                  _LinkedAccountRow(
                    key: const ValueKey('settings-naukri'),
                    shortLabel: 'N',
                    brandColor: const Color(0xFF2563EB),
                    title: 'Naukri',
                    extraBadge: 'Phone apply',
                    subtitle: 'Phone apply · finish on your phone',
                    linked: sessions['naukri'] == true,
                    enabled: connected,
                    onTap: () => sessions['naukri'] == true
                        ? _unlink('naukri')
                        : context.push(
                            '/tools/login_platform',
                            extra: {'platform': 'naukri'},
                          ),
                    onToggle: (v) => v
                        ? context.push(
                            '/tools/login_platform',
                            extra: {'platform': 'naukri'},
                          )
                        : _unlink('naukri'),
                  ),
                  const SizedBox(height: 8),
                  _LinkedAccountRow(
                    key: const ValueKey('settings-indeed'),
                    shortLabel: 'Id',
                    brandColor: const Color(0xFF475569),
                    title: 'Indeed',
                    subtitle: 'Optional job-board auto-apply',
                    linked: sessions['indeed'] == true,
                    enabled: connected,
                    onTap: () => sessions['indeed'] == true
                        ? _unlink('indeed')
                        : context.push(
                            '/tools/login_platform',
                            extra: {'platform': 'indeed'},
                          ),
                    onToggle: (v) => v
                        ? context.push(
                            '/tools/login_platform',
                            extra: {'platform': 'indeed'},
                          )
                        : _unlink('indeed'),
                  ),
                  const SizedBox(height: 8),
                  _LinkedAccountRow(
                    key: const ValueKey('settings-glassdoor'),
                    shortLabel: 'G',
                    brandColor: const Color(0xFF047857),
                    title: 'Glassdoor',
                    subtitle: 'Search only · No sign-in supported',
                    linked: false,
                    enabled: false,
                    onTap: null,
                    onToggle: null,
                  ),
                  const SizedBox(height: 8),
                  _LinkedAccountRow(
                    key: const ValueKey('settings-gmail'),
                    shortLabel: 'M',
                    brandColor: const Color(0xFFC5221F),
                    title: 'Gmail',
                    subtitle: creds['gmail_app_password'] == true &&
                            gmailUser.isNotEmpty
                        ? '$gmailUser · Send & scan replies'
                        : 'Send & scan recruiter replies',
                    linked: creds['gmail_app_password'] == true,
                    enabled: connected,
                    onTap: () => _setGmail(gmailUser),
                    onToggle: (_) => _setGmail(gmailUser),
                  ),
                  const SizedBox(height: 8),
                  _LinkedAccountRow(
                    key: const ValueKey('settings-whatsapp'),
                    shortLabel: 'W',
                    brandColor: const Color(0xFF15803D),
                    title: 'WhatsApp',
                    subtitle: waLinked
                        ? 'Linked · Instant alerts & outreach'
                        : 'Optional · Instant alerts & quick reply',
                    linked: waLinked,
                    enabled: connected,
                    onTap: () => context.push('/whatsapp'),
                    onToggle: (_) => context.push('/whatsapp'),
                  ),
                  const SizedBox(height: 8),
                  _LinkedAccountRow(
                    key: const ValueKey('settings-telegram'),
                    shortLabel: 'T',
                    brandColor: const Color(0xFF0369A1),
                    title: 'Telegram',
                    subtitle: telegramTokenOnly
                        ? 'Token saved \u00B7 add chat ID in profile'
                        : 'Optional \u00B7 Bot run notifications',
                    linked: telegramReady,
                    enabled: connected,
                    onTap: () => _setSecret(
                      'telegram_bot_token',
                      'Telegram bot token',
                      'Create a bot with @BotFather and paste its token. Add your chat ID in your server profile under notifications.',
                    ),
                    onToggle: (_) => _setSecret(
                      'telegram_bot_token',
                      'Telegram bot token',
                      'Create a bot with @BotFather and paste its token. Add your chat ID in your server profile under notifications.',
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 14),
            Container(
              decoration: BoxDecoration(
                color: AppTheme.surfaceOf(context),
                borderRadius: BorderRadius.circular(16),
                border: Border.all(color: AppTheme.borderOf(context)),
              ),
              child: Column(
                children: [
                  Material(
                    type: MaterialType.transparency,
                    child: ExpansionTile(
                    key: const ValueKey('settings-advanced-ai'),
                    title: const Text(
                      'AI Settings (Advanced)',
                      style: TextStyle(
                        fontWeight: FontWeight.w700,
                        fontSize: 14,
                      ),
                    ),
                    subtitle: Text(
                      anyScraperCooldown
                          ? 'Action needed: swap API key'
                          : 'Smart assistant provider and API keys',
                      style: TextStyle(
                        fontSize: 12,
                        color: anyScraperCooldown
                            ? AppTheme.warnOf(context)
                            : AppTheme.textSecondaryOf(context),
                        fontWeight: anyScraperCooldown
                            ? FontWeight.w600
                            : FontWeight.normal,
                      ),
                    ),
                    children: [
                  _SettingsTile(
                    enabled: connected,
                    leading: Icon(
                      Icons.psychology_rounded,
                      color: llm['ready'] == true
                          ? AppTheme.successOf(context)
                          : AppTheme.textMutedOf(context),
                    ),
                    title: Text(
                      'Smart assistant: ${(llm['display_provider'] ?? llm['provider'] ?? 'none').toString().toUpperCase()}',
                      style: const TextStyle(
                        fontWeight: FontWeight.w700,
                        fontSize: 14,
                      ),
                    ),
                    subtitle: Text(
                      llm['ready'] == true
                          ? 'Ready. Helps read job posts, forms, and resumes.'
                          : '${llm['reason'] ?? 'Not set up'} · Configured in your server profile',
                      style: TextStyle(
                        fontSize: 12,
                        color: AppTheme.textSecondaryOf(context),
                      ),
                    ),
                  ),
                  const Divider(height: 1),
                  if ((llm['provider'] ?? '').toString().toLowerCase() ==
                      'ollama') ...[
                    _SettingsTile(
                      enabled: connected,
                      leading: Icon(
                        Icons.memory_rounded,
                        color: AppTheme.successOf(context),
                      ),
                      title: const Text(
                        'Local AI on server (Ollama)',
                        style: TextStyle(
                          fontWeight: FontWeight.w700,
                          fontSize: 14,
                        ),
                      ),
                      subtitle: Text(
                        'Model: ${llm['model'] ?? 'qwen2.5:0.5b'} · Runs on your server with no API fee',
                        style: TextStyle(
                          fontSize: 12,
                          color: AppTheme.textSecondaryOf(context),
                        ),
                      ),
                    ),
                    const Divider(height: 1),
                    _SettingsTile(
                      enabled: connected,
                      leading: Icon(
                        Icons.bolt_rounded,
                        color: AppTheme.primaryOf(context),
                      ),
                      title: const Text(
                        'Cloud backup key (Groq)',
                        style: TextStyle(
                          fontWeight: FontWeight.w700,
                          fontSize: 14,
                        ),
                      ),
                      subtitle: Text(
                        creds['llm_api_key'] == true
                            ? 'Key saved on server'
                            : 'Optional cloud backup key',
                        style: TextStyle(
                          fontSize: 12,
                          color: AppTheme.textSecondaryOf(context),
                        ),
                      ),
                      onTap: () => _setSecret(
                        'llm_api_key',
                        'Groq API Key',
                        'Optional key for fast cloud backup when needed.',
                      ),
                    ),
                  ] else if ((llm['provider'] ?? '').toString().toLowerCase() ==
                      'kiro') ...[
                    _SettingsTile(
                      enabled: connected,
                      leading: Icon(
                        Icons.vpn_key_rounded,
                        color: AppTheme.primaryOf(context),
                      ),
                      title: const Text(
                        'Kiro API key',
                        style: TextStyle(
                          fontWeight: FontWeight.w700,
                          fontSize: 14,
                        ),
                      ),
                      subtitle: Text(
                        creds['kiro_api_key'] == true
                            ? 'Saved on server'
                            : 'Used when your server profile selects Kiro (Kiro Pro and above)',
                        style: TextStyle(
                          fontSize: 12,
                          color: AppTheme.textSecondaryOf(context),
                        ),
                      ),
                      onTap: () => _setSecret(
                        'kiro_api_key',
                        'Kiro API key',
                        'Generate an API key in your Kiro account settings. Used only to analyse posts and forms.',
                      ),
                    ),
                  ] else ...[
                    if (llm.containsKey('byok_provider')) ...[
                      _SettingsTile(
                        key: const ValueKey('settings-ai-provider'),
                        enabled: connected,
                        leading: Icon(
                          Icons.tune_rounded,
                          color: AppTheme.primaryOf(context),
                        ),
                        title: const Text(
                          'AI provider & model (BYOK)',
                          style: TextStyle(
                            fontWeight: FontWeight.w700,
                            fontSize: 14,
                          ),
                        ),
                        subtitle: Text(
                          '${(llm['display_provider'] ?? llm['provider'] ?? 'openai').toString().toUpperCase()} · ${llm['model'] ?? 'default'} (OpenAI / Gemini / Grok / Groq)',
                          style: TextStyle(
                            fontSize: 12,
                            color: AppTheme.textSecondaryOf(context),
                          ),
                        ),
                        onTap: () => _selectAiProvider(
                          (llm['display_provider'] ?? '').toString(),
                          (llm['model'] ?? '').toString(),
                        ),
                      ),
                      const Divider(height: 1),
                    ],
                    _SettingsTile(
                      enabled: connected,
                      leading: Icon(
                        Icons.bolt_rounded,
                        color: AppTheme.primaryOf(context),
                      ),
                      title: const Text(
                        'AI API key (BYOK)',
                        style: TextStyle(
                          fontWeight: FontWeight.w700,
                          fontSize: 14,
                        ),
                      ),
                      subtitle: Text(
                        keySaved
                            ? 'Saved on server'
                            : 'Enter the key for ${preset?.label ?? "your selected provider"}',
                        style: TextStyle(
                          fontSize: 12,
                          color: AppTheme.textSecondaryOf(context),
                        ),
                      ),
                      onTap: () => _setSecret(
                        keyName,
                        '${preset?.label ?? "AI"} API key',
                        'Used only for the selected AI provider.',
                      ),
                    ),
                  ],
                  const Divider(height: 1),
                  _SettingsTile(
                    key: const ValueKey('settings-firecrawl-key'),
                    enabled: connected,
                    leading: Icon(
                      firecrawlCooldown.isNotEmpty
                          ? Icons.warning_amber_rounded
                          : Icons.travel_explore_rounded,
                      color: firecrawlCooldown.isNotEmpty
                          ? AppTheme.warnOf(context)
                          : creds['firecrawl_api_key'] == true
                          ? AppTheme.successOf(context)
                          : AppTheme.primaryOf(context),
                    ),
                    title: const Text(
                      'Firecrawl API key',
                      style: TextStyle(
                        fontWeight: FontWeight.w700,
                        fontSize: 14,
                      ),
                    ),
                    subtitle: Text(
                      firecrawlEnv
                          ? (firecrawlCooldown.isNotEmpty
                                ? '$firecrawlCooldown · set in server .env (update .env to replace)'
                                : 'Set in server .env. Update .env to replace.')
                          : firecrawlCooldown.isNotEmpty
                          ? '$firecrawlCooldown · tap to swap key'
                          : creds['firecrawl_api_key'] == true
                          ? 'Saved on server · tap to swap when out of credits'
                          : 'Optional · reads public company career pages',
                      style: TextStyle(
                        fontSize: 12,
                        color: firecrawlCooldown.isNotEmpty
                            ? AppTheme.warnOf(context)
                            : AppTheme.textSecondaryOf(context),
                      ),
                    ),
                    trailing: Text(
                      creds['firecrawl_api_key'] == true ||
                              firecrawlCooldown.isNotEmpty
                          ? 'Swap'
                          : 'Add',
                      style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                        color: AppTheme.primaryTextOf(context),
                      ),
                    ),
                    onTap: () => _setSecret(
                      'firecrawl_api_key',
                      'Firecrawl API key',
                      firecrawlEnv
                          ? 'Server .env currently overrides this key. Saving here only updates the secret file; update .env on the server to switch the active key.'
                          : 'Paste a Firecrawl key (fc-...). When credits run out, swap it here to lift cooldown automatically.',
                      envOverridden: firecrawlEnv,
                    ),
                  ),
                  const Divider(height: 1),
                  _SettingsTile(
                    key: const ValueKey('settings-jina-key'),
                    enabled: connected,
                    leading: Icon(
                      jinaCooldown.isNotEmpty
                          ? Icons.warning_amber_rounded
                          : Icons.menu_book_rounded,
                      color: jinaCooldown.isNotEmpty
                          ? AppTheme.warnOf(context)
                          : creds['jina_api_key'] == true
                          ? AppTheme.successOf(context)
                          : AppTheme.primaryOf(context),
                    ),
                    title: const Text(
                      'Jina Reader API key',
                      style: TextStyle(
                        fontWeight: FontWeight.w700,
                        fontSize: 14,
                      ),
                    ),
                    subtitle: Text(
                      jinaEnv
                          ? (jinaCooldown.isNotEmpty
                                ? '$jinaCooldown · set in server .env (update .env to replace)'
                                : 'Set in server .env. Update .env to replace.')
                          : jinaCooldown.isNotEmpty
                          ? '$jinaCooldown · tap to swap key'
                          : creds['jina_api_key'] == true
                          ? 'Saved on server · tap to swap when out of credits'
                          : 'Optional \u00B7 page reader (used before Firecrawl if set)',
                      style: TextStyle(
                        fontSize: 12,
                        color: jinaCooldown.isNotEmpty
                            ? AppTheme.warnOf(context)
                            : AppTheme.textSecondaryOf(context),
                      ),
                    ),
                    trailing: Text(
                      creds['jina_api_key'] == true || jinaCooldown.isNotEmpty
                          ? 'Swap'
                          : 'Add',
                      style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                        color: AppTheme.primaryTextOf(context),
                      ),
                    ),
                    onTap: () => _setSecret(
                      'jina_api_key',
                      'Jina Reader API key',
                      jinaEnv
                          ? 'Server .env currently overrides this key. Saving here only updates the secret file; update .env on the server to switch the active key.'
                          : 'Paste a Jina Reader key (jina_...). When credits run out, swap it here to lift cooldown automatically.',
                      envOverridden: jinaEnv,
                    ),
                  ),
                  const Divider(height: 1),
                  _SettingsTile(
                    key: const ValueKey('settings-openwebninja-key'),
                    enabled: connected,
                    leading: Icon(
                      openwebninjaCooldown.isNotEmpty
                          ? Icons.warning_amber_rounded
                          : Icons.public_rounded,
                      color: openwebninjaCooldown.isNotEmpty
                          ? AppTheme.warnOf(context)
                          : creds['openwebninja_api_key'] == true
                          ? AppTheme.successOf(context)
                          : AppTheme.primaryOf(context),
                    ),
                    title: const Text(
                      'OpenWeb Ninja API key',
                      style: TextStyle(
                        fontWeight: FontWeight.w700,
                        fontSize: 14,
                      ),
                    ),
                    subtitle: Text(
                      openwebninjaEnv
                          ? (openwebninjaCooldown.isNotEmpty
                                ? '$openwebninjaCooldown · set in server .env (update .env to replace)'
                                : 'Set in server .env. Update .env to replace.')
                          : openwebninjaCooldown.isNotEmpty
                          ? '$openwebninjaCooldown · tap to swap key'
                          : creds['openwebninja_api_key'] == true
                          ? 'Saved on server · primary for Google Jobs & Glassdoor'
                          : 'Optional · primary API for Google Jobs & Glassdoor',
                      style: TextStyle(
                        fontSize: 12,
                        color: openwebninjaCooldown.isNotEmpty
                            ? AppTheme.warnOf(context)
                            : AppTheme.textSecondaryOf(context),
                      ),
                    ),
                    trailing: Text(
                      creds['openwebninja_api_key'] == true ||
                              openwebninjaCooldown.isNotEmpty
                          ? 'Swap'
                          : 'Add',
                      style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                        color: AppTheme.primaryTextOf(context),
                      ),
                    ),
                    onTap: () => _setSecret(
                      'openwebninja_api_key',
                      'OpenWeb Ninja API key',
                      openwebninjaEnv
                          ? 'Server .env currently overrides this key. Saving here only updates the secret file; update .env on the server to switch the active key.'
                          : 'Paste your OpenWeb Ninja Real-Time Jobs Data X-API-Key. Used first for Google Jobs and Glassdoor.',
                      envOverridden: openwebninjaEnv,
                    ),
                  ),
                  const Divider(height: 1),
                  _SettingsTile(
                    key: const ValueKey('settings-serpapi-key'),
                    enabled: connected,
                    leading: Icon(
                      serpapiCooldown.isNotEmpty
                          ? Icons.warning_amber_rounded
                          : Icons.saved_search_rounded,
                      color: serpapiCooldown.isNotEmpty
                          ? AppTheme.warnOf(context)
                          : creds['serpapi_api_key'] == true
                          ? AppTheme.successOf(context)
                          : AppTheme.primaryOf(context),
                    ),
                    title: const Text(
                      'SerpApi API key',
                      style: TextStyle(
                        fontWeight: FontWeight.w700,
                        fontSize: 14,
                      ),
                    ),
                    subtitle: Text(
                      serpapiEnv
                          ? (serpapiCooldown.isNotEmpty
                                ? '$serpapiCooldown · set in server .env (update .env to replace)'
                                : 'Set in server .env. Update .env to replace.')
                          : serpapiCooldown.isNotEmpty
                          ? '$serpapiCooldown · tap to swap key'
                          : creds['serpapi_api_key'] == true
                          ? 'Saved on server · fallback for Google Jobs'
                          : 'Optional · automatic fallback if OpenWeb Ninja fails',
                      style: TextStyle(
                        fontSize: 12,
                        color: serpapiCooldown.isNotEmpty
                            ? AppTheme.warnOf(context)
                            : AppTheme.textSecondaryOf(context),
                      ),
                    ),
                    trailing: Text(
                      creds['serpapi_api_key'] == true ||
                              serpapiCooldown.isNotEmpty
                          ? 'Swap'
                          : 'Add',
                      style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                        color: AppTheme.primaryTextOf(context),
                      ),
                    ),
                    onTap: () => _setSecret(
                      'serpapi_api_key',
                      'SerpApi API key',
                      serpapiEnv
                          ? 'Server .env currently overrides this key. Saving here only updates the secret file; update .env on the server to switch the active key.'
                          : 'Paste your SerpApi private API key. Used automatically when OpenWeb Ninja is unset or out of quota.',
                      envOverridden: serpapiEnv,
                    ),
                  ),
                    ],
                  ),
                  ),
                  const Divider(height: 1),
                  _SettingsTile(
                    enabled: connected,
                    leading: Icon(
                      Icons.notifications_active_rounded,
                      color: AppTheme.primaryOf(context),
                    ),
                    title: const Text(
                      'Phone alerts',
                      style: TextStyle(
                        fontWeight: FontWeight.w700,
                        fontSize: 14,
                      ),
                    ),
                    subtitle: Text(
                      'Pop-ups on this phone when the bot has a question',
                      style: TextStyle(
                        fontSize: 12,
                        color: AppTheme.textSecondaryOf(context),
                      ),
                    ),
                    trailing: Icon(
                      Icons.chevron_right_rounded,
                      color: AppTheme.textMutedOf(context),
                    ),
                    onTap: () => Navigator.of(context).push(
                      MaterialPageRoute<void>(
                        builder: (_) => const PhoneAlertsScreen(),
                      ),
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 18),
            // Safety & Guardrails Card
            Container(
              decoration: BoxDecoration(
                color: AppTheme.surfaceOf(context),
                borderRadius: BorderRadius.circular(16),
                border: Border.all(color: AppTheme.borderOf(context)),
              ),
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Icon(
                        Icons.shield_outlined,
                        size: 18,
                        color: AppTheme.primaryOf(context),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          'Safety & Operational Policy',
                          style: TextStyle(
                            fontSize: 14,
                            fontWeight: FontWeight.w700,
                            color: AppTheme.textOf(context),
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Text(
                    '• Scheduled default · ${status?['dry_run_default'] == true ? 'Preview' : status?['dry_run_default'] != false || status?['real_actions_allowed'] == null ? 'Unknown' : status?['real_actions_allowed'] == true ? 'Live sends on' : 'Live sends blocked'}\n'
                    '• Individual alarms can override the default mode\n'
                    '• Daily limits on applications and emails (set in your profile)\n'
                    '• One email per company per 60 days, opt-outs and bounces respected\n'
                    '• Email send window: ${'${status?['send_window'] ?? 'any time, every day'}'.split(' (').first}\n'
                    '• Up to ${runs['max_parallel'] ?? 4} tasks run at the same time\n'
                    '• Instant pause switch in Autopilot controls on Home',
                    style: TextStyle(
                      fontSize: 12.5,
                      color: AppTheme.textSecondaryOf(context),
                      height: 1.5,
                    ),
                  ),
                ],
              ),
            ),
          ],
          const SizedBox(height: 24),
        ],
        ),
      ),
    ),
    );
  }
}

class _LinkedAccountRow extends StatelessWidget {
  const _LinkedAccountRow({
    super.key,
    required this.shortLabel,
    required this.brandColor,
    required this.title,
    required this.subtitle,
    required this.linked,
    required this.enabled,
    this.extraBadge,
    this.onTap,
    this.onToggle,
  });

  final String shortLabel;
  final Color brandColor;
  final String title;
  final String subtitle;
  final bool linked;
  final bool enabled;
  final String? extraBadge;
  final VoidCallback? onTap;
  final ValueChanged<bool>? onToggle;

  @override
  Widget build(BuildContext context) {
    final shape = BorderRadius.circular(14);
    final mutedTile = const Color(0xFF475569);
    return Material(
      color: AppTheme.softOf(context),
      borderRadius: shape,
      child: InkWell(
        borderRadius: shape,
        onTap: enabled ? onTap : null,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
          child: Row(
            children: [
              Container(
                width: 34,
                height: 34,
                alignment: Alignment.center,
                decoration: BoxDecoration(
                  color: linked ? brandColor : mutedTile,
                  borderRadius: BorderRadius.circular(9),
                ),
                child: Text(
                  shortLabel,
                  style: const TextStyle(
                    fontFamily: AppTheme.fontFamily,
                    color: Colors.white,
                    fontSize: 12,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Wrap(
                      spacing: 6,
                      runSpacing: 3,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        Text(
                          title,
                          style: nrText(
                            context,
                            size: 13.5,
                            weight: FontWeight.w700,
                            height: 1.25,
                          ),
                        ),
                        NrBadge(
                          linked ? 'Linked' : 'Optional',
                          background: linked
                              ? AppTheme.successSoftOf(context)
                              : AppTheme.surfaceOf(context),
                          foreground: linked
                              ? AppTheme.successOf(context)
                              : AppTheme.textMutedOf(context),
                          fontSize: 10.5,
                          padding: const EdgeInsets.symmetric(
                            horizontal: 7,
                            vertical: 2,
                          ),
                        ),
                        if (extraBadge != null)
                          NrBadge(
                            extraBadge!,
                            background: AppTheme.primarySoftOf(context),
                            foreground: AppTheme.primaryTextOf(context),
                            fontSize: 10.5,
                            padding: const EdgeInsets.symmetric(
                              horizontal: 7,
                              vertical: 2,
                            ),
                          ),
                      ],
                    ),
                    const SizedBox(height: 2),
                    Text(
                      subtitle,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: nrText(
                        context,
                        size: 11,
                        color: AppTheme.textMutedOf(context),
                        height: 1.25,
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 10),
              Opacity(
                opacity: enabled && onToggle != null ? 1 : 0.55,
                child: NrSwitch(
                  value: linked,
                  semanticLabel: 'Toggle $title',
                  onChanged: enabled ? onToggle : null,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _SettingsTile extends StatelessWidget {
  const _SettingsTile({
    super.key,
    this.enabled = true,
    this.isThreeLine = false,
    this.leading,
    this.title,
    this.subtitle,
    this.trailing,
    this.onTap,
  });
  final bool enabled;
  final bool isThreeLine;
  final Widget? leading;
  final Widget? title;
  final Widget? subtitle;
  final Widget? trailing;
  final VoidCallback? onTap;
  @override
  Widget build(BuildContext context) => Material(
    type: MaterialType.transparency,
    child: ListTile(
      enabled: enabled,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
      titleTextStyle: Theme.of(context).textTheme.titleSmall?.copyWith(
        fontWeight: FontWeight.w700, color: enabled ? AppTheme.textOf(context) : AppTheme.textMutedOf(context)),
      subtitleTextStyle: Theme.of(context).textTheme.bodySmall?.copyWith(color: AppTheme.textMutedOf(context)),
      isThreeLine: isThreeLine,
      leading: leading,
      title: title,
      subtitle: subtitle,
      trailing: trailing,
      onTap: enabled ? onTap : null,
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
            Navigator.pop(context, (email: trimmedEmail, pass: _pw.text.trim()));
          },
          child: const Text('Test & Save'),
        ),
      ],
    );
  }
}
