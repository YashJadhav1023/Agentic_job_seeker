import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../state/providers.dart';
import '../theme.dart';
import 'nextrole.dart';

final conversionProvider = FutureProvider.autoDispose<Map<String, dynamic>>(
  (ref) => requireClient(ref).conversion(),
);

/// How many saved jobs from each site ended in an application. Loads only once
/// opened.
class ConversionPanel extends StatelessWidget {
  const ConversionPanel({super.key});

  @override
  Widget build(BuildContext context) => NrGroup(
    children: [
      NrDisclosure(
        title: 'Application results',
        subtitle: 'How many jobs from each site you applied to',
        icon: 'chart-column',
        childrenPadding: const EdgeInsets.fromLTRB(s16, 0, s16, s8),
        children: [
          Consumer(
            builder: (context, ref, _) => Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                ref
                    .watch(conversionProvider)
                    .when(
                      loading: () => NrSkeletonOf(
                        label: 'Loading results',
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(nrFake(28)),
                            for (var i = 0; i < 3; i++) ...[
                              const SizedBox(height: s8),
                              Text(nrFake(18)),
                            ],
                          ],
                        ),
                      ),
                      data: (data) => ConversionResults(data),
                      error: (_, _) => const Text(
                        'Results are unavailable. Check that your server is up to date.',
                      ),
                    ),
                Align(
                  alignment: Alignment.centerRight,
                  child: TextButton(
                    onPressed: () => ref.invalidate(conversionProvider),
                    child: const Text('Refresh results'),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    ],
  );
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
    final small = nrType(context, NrType.small);
    final strong = nrType(context, NrType.text, strong: true);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const Text('Applied, out of all saved jobs'),
        if (rows.isEmpty) const Text('No saved jobs yet.'),
        for (final row in rows) ...[
          const SizedBox(height: s8),
          Wrap(
            alignment: WrapAlignment.spaceBetween,
            spacing: s16,
            children: [
              Text(_source('${row['source'] ?? ''}'), style: strong),
              Text(
                '${row['applied']} of ${row['jobs']}${row['applied_pct'] == null ? '' : ', ${row['applied_pct']}%'}',
              ),
            ],
          ),
        ],
        const Divider(height: s32),
        Text('Finished on your phone (Naukri and Indeed)', style: strong),
        if (phone['completion_pct'] == null)
          const Text('No phone handoffs yet.')
        else ...[
          Text(
            '${phone['confirmed']} of ${phone['offered']} confirmed, ${phone['completion_pct']}%',
          ),
          Text('${phone['opened']} opened in the app', style: small),
          const SizedBox(height: s8),
          Text(
            'Each posting counts once. Openings and confirmations are recorded from this update onward. You can confirm without opening the link here.',
            style: small,
          ),
        ],
      ],
    );
  }
}
