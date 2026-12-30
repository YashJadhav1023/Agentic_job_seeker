import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/job_widgets.dart' show openJobPosting;
import '../widgets/lucide_icon.dart';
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
  Widget build(BuildContext context) {
    final typed = _text.text.trim().isNotEmpty;
    return Scaffold(
      appBar: AppBar(title: const Text('Naukri alerts')),
      body: ContentFrame(
        maxWidth: 640,
        child: ListView(
          padding: nrPagePadding(context, top: 4),
          keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
          children: [
            NrGroup(
              children: [
                NrListRow(
                  icon: 'mail',
                  title: 'Automatic alerts',
                  subtitle: 'Pick up jobs from the Naukri emails in your Gmail.',
                  onTap: () => showNrSheet<void>(
                    context,
                    builder: (_) => const _AlertSettings(),
                  ),
                ),
              ],
            ),
            NrSection(
              title: 'Or paste job links',
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  TextField(
                    controller: _text,
                    autocorrect: false,
                    enableSuggestions: false,
                    enableIMEPersonalizedLearning: false,
                    minLines: 3,
                    maxLines: 5,
                    maxLength: 32000,
                    style: nrText(context, size: 15),
                    decoration:
                        nrInputDecoration(
                          context,
                          hintText: 'Paste the text of a Naukri alert email',
                          suffixIcon: _text.text.isEmpty
                              ? null
                              : IconButton(
                                  tooltip: 'Clear links',
                                  icon: LucideIcon(
                                    'x',
                                    size: 19,
                                    color: AppTheme.textMutedOf(context),
                                  ),
                                  onPressed: () => setState(() {
                                    _text.clear();
                                    _links = {};
                                  }),
                                ),
                        ).copyWith(counterText: '', hintMaxLines: 3),
                    onChanged: (text) =>
                        setState(() => _links = naukriAlertLinks(text)),
                  ),
                  const SizedBox(height: 8),
                  Text(
                    'Pasted text stays on this phone. You decide where to apply.',
                    style: nrText(
                      context,
                      size: 13,
                      color: AppTheme.textMutedOf(context),
                    ),
                  ),
                ],
              ),
            ),
            if (!typed) ...[
              const SizedBox(height: 32),
              const Center(
                child: NrIllustration(NrIllustrationKind.jobs, width: 180),
              ),
              const SizedBox(height: 16),
              Text(
                'Jobs from the links you paste show up here.',
                textAlign: TextAlign.center,
                style: nrText(
                  context,
                  size: 15,
                  color: AppTheme.textSecondaryOf(context),
                ),
              ),
            ],
            if (_links.isEmpty && typed) ...[
              const SizedBox(height: 16),
              const InfoNotice(
                message: 'No direct listing found. If your email uses a tracking link, open the job in your browser and copy the listing address. It begins with https://www.naukri.com/job-listings-',
              ),
            ],
            if (_links.isNotEmpty)
              NrSection(
                title:
                    '${_links.length} ${_links.length == 1 ? 'job' : 'jobs'} found',
                child: Column(
                  children: [
                    for (final (i, link) in _links.entries.indexed) ...[
                      if (i > 0) const Divider(),
                      _LinkRow(id: link.key, url: link.value),
                    ],
                  ],
                ),
              ),
          ],
        ),
      ),
    );
  }
}

class _LinkRow extends StatelessWidget {
  const _LinkRow({required this.id, required this.url});
  final String id;
  final String url;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 12),
    child: Row(
      children: [
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                url
                    .split('/job-listings-')
                    .last
                    .replaceFirst(RegExp(r'-\d+$'), '')
                    .replaceAll('-', ' '),
                style: nrText(
                  context,
                  size: 15,
                  weight: FontWeight.w600,
                  height: 1.35,
                ),
              ),
              Text(
                'www.naukri.com · $id',
                style: nrText(
                  context,
                  size: 13,
                  color: AppTheme.textMutedOf(context),
                ),
              ),
            ],
          ),
        ),
        const SizedBox(width: 12),
        NrButton(
          label: 'Open job',
          height: 48,
          kind: NrButtonKind.tonal,
          expand: false,
          onPressed: () => openJobPosting(context, url),
        ),
      ],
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
    final ready = enabled && configured && !changed;
    Widget words(String text) => Text(
      text,
      style: nrText(
        context,
        size: 15,
        color: AppTheme.textSecondaryOf(context),
      ),
    );
    return NrSheet(
      title: 'Automatic alerts',
      footer: NrButton(
        label: 'Done',
        kind: NrButtonKind.tonal,
        onPressed: () => Navigator.pop(context),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          words(
            'Turn on job alerts on Naukri first. Autopilot then reads up to 20 recent Naukri emails in your linked Gmail.',
          ),
          const SizedBox(height: 16),
          if (_failed) ...[
            const InfoNotice(
              attention: true,
              message: 'Could not confirm the setting. Check your server connection.',
            ),
            const SizedBox(height: 12),
            NrButton(
              label: 'Try again',
              kind: NrButtonKind.tonal,
              onPressed: () => _update(),
            ),
          ] else if (_settings == null)
            const NrSkeleton(height: 64, radius: AppTheme.radiusObject)
          else ...[
            NrGroup(
              children: [
                NrSwitchRow(
                  title: 'Use Gmail for Naukri jobs',
                  value: enabled,
                  onChanged: !_busy && (configured || enabled)
                      ? (value) => _update(enable: value)
                      : null,
                ),
              ],
            ),
            if (!configured) ...[
              const SizedBox(height: 12),
              const InfoNotice(
                attention: true,
                message: 'Connect Gmail in Settings to turn this on.',
              ),
            ],
            if (changed) ...[
              const SizedBox(height: 12),
              const InfoNotice(
                attention: true,
                message: 'Your Gmail account changed. Turn this off and on again to allow the new account.',
              ),
            ],
            if (ready) ...[
              if (last is Map) ...[
                const SizedBox(height: 12),
                InfoNotice(message: _feedback(last)),
              ],
              const SizedBox(height: 12),
              NrButton(
                label: 'Import now',
                icon: 'refresh-cw',
                busy: _busy,
                onPressed: () => _update(sync: true),
              ),
            ],
          ],
          const SizedBox(height: 16),
          NrDisclosure(
            title: 'How this works',
            childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
            children: [
              words(
                'While this is on, Gmail replaces web search on Naukri, even while web search is paused. Only matching direct links go to Review. Your emails keep their read or unread state, and nothing is submitted.\n\nTurn it off to go back to web search after any cooldown.',
              ),
            ],
          ),
        ],
      ),
    );
  }
}
