import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import 'common.dart';
import 'nextrole.dart';

/// On-demand local analysis: opening a job does not automatically make a request.
class ResumeMatchPanel extends ConsumerStatefulWidget {
  const ResumeMatchPanel({super.key, required this.jobId});
  final int jobId;

  @override
  ConsumerState<ResumeMatchPanel> createState() => _ResumeMatchPanelState();
}

class _ResumeMatchPanelState extends ConsumerState<ResumeMatchPanel> {
  bool _busy = false;
  String? _error;
  Map<String, dynamic>? _report;

  Future<void> _analyze() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final client = ref.read(clientProvider);
      if (client == null) {
        throw ApiException('Connect your server in Settings first.');
      }
      final result = await client.call('job_match', {'job_id': widget.jobId});
      if (result.isError || result.error != null || result.result is! Map) {
        throw ApiException(result.error ?? 'Resume analysis is unavailable.');
      }
      if (mounted) {
        setState(
          () => _report = (result.result as Map).cast<String, dynamic>(),
        );
      }
    } catch (error) {
      if (mounted) {
        setState(() => _error = '$error');
      }
    } finally {
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  Widget _skills(String title, Object? values) {
    final skills = values is List ? values : const [];
    if (skills.isEmpty) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SizedBox(height: 12),
        Text(title, style: Theme.of(context).textTheme.titleSmall),
        const SizedBox(height: 6),
        Wrap(
          spacing: 6,
          runSpacing: 6,
          children: [for (final skill in skills) NrStatusPill('$skill')],
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final report = _report;
    final coverage = report?['skill_coverage_pct'];
    final experience = report?['experience'] as Map?;
    return Padding(
      padding: const EdgeInsets.only(top: 24),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const NrSectionTitle('Your resume and this job', size: 16),
          const SizedBox(height: 4),
          Text(
            'See which of the skills it asks for are in your resume. Nothing is sent.',
            style: nrText(
              context,
              size: 14,
              color: AppTheme.textSecondaryOf(context),
            ),
          ),
          const SizedBox(height: 12),
          NrButton(
            kind: NrButtonKind.tonal,
            icon: 'list-checks',
            height: 48,
            busy: _busy,
            onPressed: _analyze,
            label: _busy
                ? 'Comparing…'
                : report == null
                ? 'Compare with my resume'
                : 'Compare again',
          ),
          if (_error != null) ...[
            const SizedBox(height: 12),
            InfoNotice(message: _error!, attention: true),
          ],
          if (report != null) ...[
            const SizedBox(height: 12),
            if (report['resume_readable'] != true)
              const InfoNotice(
                message: 'Upload a readable resume to see skill evidence.',
                attention: true,
              )
            else if (coverage is num) ...[
              Text(
                '${coverage.round()}% of recognized skills found',
                style: Theme.of(context).textTheme.titleMedium,
              ),
              const SizedBox(height: 8),
              LinearProgressIndicator(
                value: (coverage / 100).clamp(0.0, 1.0).toDouble(),
              ),
            ] else
              const Text(
                'Not enough job-description skill data to calculate coverage.',
              ),
            _skills('Found in your resume', report['matched_skills']),
            _skills(
              'Not found in your resume text',
              report['skills_not_found_in_resume'],
            ),
            if (experience?['minimum_years'] != null) ...[
              const SizedBox(height: 12),
              Text(
                'Stated experience: ${experience!['minimum_years']} years · Profile: ${experience['profile_years'] ?? 'not specified'}',
              ),
            ],
            for (final item
                in (report['evidence'] as List? ?? const [])
                    .whereType<Map>()) ...[
              const SizedBox(height: 8),
              Text(
                '“${item['text']}”',
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ],
            const SizedBox(height: 10),
            Text(
              '${report['note'] ?? ''}',
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ],
        ],
      ),
    );
  }
}
