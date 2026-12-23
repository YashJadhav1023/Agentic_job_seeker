import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../state/providers.dart';

final conversionProvider = FutureProvider.autoDispose<Map<String, dynamic>>(
  (ref) => requireClient(ref).conversion(),
);

class ConversionPanel extends ConsumerStatefulWidget {
  const ConversionPanel({super.key});

  @override
  ConsumerState<ConversionPanel> createState() => _ConversionPanelState();
}

class _ConversionPanelState extends ConsumerState<ConversionPanel> {
  bool _expanded = false;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: ExpansionTile(
        title: const Text('Application results'),
        subtitle: const Text('By job source and phone handoff'),
        onExpansionChanged: (value) => setState(() => _expanded = value),
        childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
        children: [
          if (_expanded)
            ref
                .watch(conversionProvider)
                .when(
                  loading: () => const LinearProgressIndicator(),
                  data: (data) => ConversionResults(data),
                  error: (_, _) => const Text(
                    'Results are unavailable. Check that your server is up to date.',
                  ),
                ),
          if (_expanded)
            Align(
              alignment: Alignment.centerRight,
              child: TextButton.icon(
                onPressed: () => ref.invalidate(conversionProvider),
                icon: const Icon(Icons.refresh_rounded),
                label: const Text('Refresh results'),
              ),
            ),
        ],
      ),
    );
  }
}

String _source(String value) {
  String pretty(String key) => key.isEmpty
      ? 'Other'
      : key[0].toUpperCase() + key.substring(1).replaceAll('_', ' ');
  return switch (value) {
    'linkedin' => 'LinkedIn',
    'jobspy-linkedin' => 'LinkedIn (JobSpy)',
    'naukri' => 'Naukri',
    'jobspy-naukri' => 'Naukri (JobSpy)',
    'career' => 'Career forms',
    'careerops' => 'Career sites',
    'indeed' => 'Indeed',
    'jobspy-indeed' => 'Indeed (JobSpy)',
    'google_jobs' => 'Google Jobs',
    _ when value.startsWith('jobspy-') =>
      '${pretty(value.substring(7))} (JobSpy)',
    _ => pretty(value),
  };
}

class ConversionResults extends StatelessWidget {
  const ConversionResults(this.data, {super.key});
  final Map<String, dynamic> data;

  @override
  Widget build(BuildContext context) {
    final rows = (data['platforms'] as List? ?? const []).whereType<Map>();
    final phone = data['phone'] as Map? ?? const {};
    final small = Theme.of(context).textTheme.bodySmall;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const Text('Applied · all saved jobs'),
        if (rows.isEmpty) const Text('No saved jobs yet.'),
        for (final row in rows) ...[
          const SizedBox(height: 12),
          Text(
            _source('${row['source'] ?? ''}'),
            style: const TextStyle(fontWeight: FontWeight.bold),
          ),
          Text('${row['applied']} of ${row['jobs']}${row['applied_pct'] == null ? '' : ' · ${row['applied_pct']}%'}'),
        ],
        const Divider(height: 28),
        const Text(
          'Phone apply (Naukri & Indeed)',
          style: TextStyle(fontWeight: FontWeight.bold),
        ),
        if (phone['completion_pct'] == null)
          const Text('No phone handoffs yet.')
        else ...[
          Text(
            '${phone['confirmed']} of ${phone['offered']} confirmed · ${phone['completion_pct']}%',
          ),
          Text('${phone['opened']} opened in the app', style: small),
          const SizedBox(height: 6),
          Text(
            'Each posting counts once. Openings and confirmations are recorded from this update onward. You can confirm without opening the link here.',
            style: small,
          ),
        ],
      ],
    );
  }
}
