import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../state/providers.dart';
import '../widgets/common.dart';
import '../widgets/job_widgets.dart' show openJobPosting;
import '../widgets/nextrole.dart';
import '../widgets/review_widgets.dart' show reviewProvider;

// Accept only a whole, direct listing. Never follow a tracking redirect, pass
// query parameters to the browser, or send pasted mail to the server.
final _listing = RegExp(
  r'^https://(?:www\.)?naukri\.com(?::443)?/job-listings-([a-zA-Z0-9_.-]+)-(\d+)/?(?:[?#].*)?$',
);

Map<String, String> naukriAlertLinks(String text) {
  final links = <String, String>{};
  for (final token in text.split(RegExp(r'\s+'))) {
    final match = _listing.firstMatch(
      token
          .replaceFirst(RegExp(r'^[<(\[]'), '')
          .replaceFirst(RegExp(r'[>)\].,]+$'), ''),
    );
    if (match == null) continue;
    final id = match[2]!;
    links.putIfAbsent(
      id,
      () => 'https://www.naukri.com/job-listings-${match[1]}-$id',
    );
  }
  return links;
}

class NaukriAlertsScreen extends StatefulWidget {
  const NaukriAlertsScreen({super.key});

  @override
  State<NaukriAlertsScreen> createState() => _NaukriAlertsScreenState();
}

class _NaukriAlertsScreenState extends State<NaukriAlertsScreen> {
  final _text = TextEditingController();
  Map<String, String> _links = {};

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Naukri alerts')),
    body: SafeArea(
      child: ContentFrame(
        maxWidth: 640,
        child: ListView(
          padding: nrScreenPadding,
          keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
          children: [
            FilledButton.tonalIcon(
              icon: const Icon(Icons.mark_email_read_outlined),
              label: const Text('Automatic alerts'),
              onPressed: () => showModalBottomSheet<void>(
                context: context,
                useRootNavigator: true,
                isScrollControlled: true,
                useSafeArea: true,
                builder: (_) => const _AlertSettings(),
              ),
            ),
            const SizedBox(height: nrBlockGap),
            const NrContextPanel(
              icon: Icons.content_paste_rounded,
              children: [
                Text('Or paste direct links from a Naukri alert below. Pasted text stays on this device. You decide where to apply.'),
              ],
            ),
            const SizedBox(height: nrBlockGap),
            TextField(
              controller: _text,
              autocorrect: false,
              enableSuggestions: false,
              enableIMEPersonalizedLearning: false,
              minLines: 3,
              maxLines: 5,
              maxLength: 32000,
              decoration: InputDecoration(
                labelText: 'Naukri job links',
                alignLabelWithHint: true,
                counterText: '',
                suffixIcon: _text.text.isEmpty
                    ? null
                    : IconButton(
                        tooltip: 'Clear links',
                        icon: const Icon(Icons.clear),
                        onPressed: () => setState(() {
                          _text.clear();
                          _links = {};
                        }),
                      ),
              ),
              onChanged: (text) =>
                  setState(() => _links = naukriAlertLinks(text)),
            ),
            const SizedBox(height: nrBlockGap),
            if (_links.isEmpty)
              InfoNotice(
                message: _text.text.trim().isEmpty
                    ? 'Use links beginning with https://www.naukri.com/job-listings-'
                    : 'No direct listing found. If your email uses a tracking link, open the job in your browser and copy the listing address.',
              ),
            for (final link in _links.entries)
              Padding(
                padding: const EdgeInsets.only(bottom: nrBlockGap),
                child: NrCard(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        link.value
                            .split('/job-listings-')
                            .last
                            .replaceFirst(RegExp(r'-\d+$'), '')
                            .replaceAll('-', ' '),
                        style: nrText(
                          context,
                          size: 16,
                          weight: FontWeight.w600,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text('www.naukri.com · ${link.key}'),
                      const SizedBox(height: 12),
                      FilledButton.icon(
                        onPressed: () => openJobPosting(context, link.value),
                        icon: const Icon(Icons.open_in_new, size: 18),
                        label: const Text('Open job'),
                      ),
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

class _AlertSettings extends ConsumerStatefulWidget {
  const _AlertSettings();

  @override
  ConsumerState<_AlertSettings> createState() => _AlertSettingsState();
}

class _AlertSettingsState extends ConsumerState<_AlertSettings> {
  Map<String, dynamic>? _settings;
  bool _busy = false;
  bool _failed = false;

  @override
  void initState() {
    super.initState();
    _update();
  }

  Future<void> _update({bool? enable, bool sync = false}) async {
    final client = ref.read(clientProvider);
    setState(() {
      _busy = true;
      _failed = false;
    });
    try {
      if (client == null) throw StateError('Disconnected');
      if (sync) {
        final result = await client.syncNaukriAlerts();
        if (!mounted) return;
        _settings = {...?_settings, 'last_sync': result};
        ref.invalidate(reviewProvider);
        ref.invalidate(jobsProvider);
      } else {
        _settings = enable == null
            ? await client.naukriAlertStatus()
            : await client.setNaukriAlerts(enable);
        if (mounted && enable != null) ref.invalidate(statusProvider);
      }
    } catch (_) {
      _failed = true;
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  String _feedback(Map last) {
    final count = last['saved'] ?? 0;
    return switch (last['status']) {
      'paused' => 'Import paused. Check Autopilot and the discovery limit.',
      'setup_required' =>
        'Check your Gmail connection and enable alerts again.',
      'unavailable' =>
        'Gmail could not be reached. Check your connection and try again.',
      'partial' => 'Import stopped early. Added $count to Review.',
      'ok' when last['links'] == 0 => 'No direct links found. For tracking links, open the job yourself and paste its final address.',
      'ok' when count == 0 =>
        'No new matches. Known jobs and jobs outside your filters are skipped.',
      'ok' => 'Added $count to Review. Open each listing on your phone.',
      _ => 'Automatic import is off.',
    };
  }

  @override
  Widget build(BuildContext context) {
    final enabled = _settings?['enabled'] == true;
    final configured = _settings?['configured'] == true;
    final changed = _settings?['account_changed'] == true;
    final last = _settings?['last_sync'];
    return SafeArea(
      child: SingleChildScrollView(
        padding: nrScreenPadding,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              'Automatic alerts',
              style: nrText(context, size: 19, weight: FontWeight.w700),
            ),
            const SizedBox(height: 12),
            const Text(
              'Set up job alerts on Naukri first. During discovery, Autopilot can read up to 20 recent Naukri messages in your linked Gmail inbox, even while web search is paused.',
            ),
            const SizedBox(height: 8),
            const Text(
              'Gmail replaces web search. Only matching direct links go to Review. Read status stays unchanged and nothing is submitted. Turn this off to resume web search after any cooldown.',
            ),
            if (_busy) const LinearProgressIndicator(),
            if (_failed) ...[
              const Text(
                'Could not confirm the setting. Check your server connection.',
              ),
              OutlinedButton(
                onPressed: () => _update(),
                child: const Text('Reload'),
              ),
            ] else if (_settings != null) ...[
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('Use Gmail for Naukri discovery'),
                value: enabled,
                onChanged: !_busy && (configured || enabled)
                    ? (value) => _update(enable: value)
                    : null,
              ),
              if (!configured)
                const Text('Connect Gmail in Settings & Linked Accounts.'),
              if (changed)
                const Text(
                  'Gmail account changed. Turn this off and on to allow access to the new account.',
                ),
              if (enabled && configured && !changed) ...[
                if (last is Map) Text(_feedback(last)),
                const SizedBox(height: 12),
                FilledButton.icon(
                  onPressed: _busy ? null : () => _update(sync: true),
                  icon: const Icon(Icons.sync),
                  label: const Text('Import now'),
                ),
              ],
            ],
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Done'),
            ),
          ],
        ),
      ),
    );
  }
}
