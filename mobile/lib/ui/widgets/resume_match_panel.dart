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
        const SizedBox(height: s16),
        Text(title, style: nrType(context, NrType.small, strong: true)),
        const SizedBox(height: s4),
        Wrap(
          spacing: s16,
          runSpacing: s4,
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
    final small = nrType(context, NrType.small);
    final note = '${report?['note'] ?? ''}';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        NrListRow(
          icon: 'list-checks',
          title: _busy
              ? 'Comparing…'
              : report == null
              ? 'Compare with my resume'
              : 'Compare again',
          subtitle: 'See which skills it asks for are in it. Nothing is sent.',
          trailing: _busy
              ? const SizedBox.square(
                  dimension: s24,
                  child: CircularProgressIndicator(strokeWidth: 2),
                )
              : null,
          onTap: _busy ? null : _analyze,
        ),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(s16, 0, s16, s16),
            child: InfoNotice(message: _error!, attention: true),
          ),
        if (report != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(s16, 0, s16, s16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (report['resume_readable'] != true)
                  const InfoNotice(
                    message: 'Upload a readable resume to see skill evidence.',
                    attention: true,
                  )
                else if (coverage is num) ...[
                  Text(
                    '${coverage.round()}% of recognized skills found',
                    style: nrType(context, NrType.text, strong: true),
                  ),
                  const SizedBox(height: s8),
                  NrProgressBar(
                    value: (coverage / 100).clamp(0.0, 1.0).toDouble(),
                  ),
                ] else
                  Text(
                    'Not enough job-description skill data to calculate coverage.',
                    style: nrType(context, NrType.text),
                  ),
                _skills('Found in your resume', report['matched_skills']),
                _skills(
                  'Not found in your resume text',
                  report['skills_not_found_in_resume'],
                ),
                if (experience?['minimum_years'] != null) ...[
                  const SizedBox(height: s16),
                  Text(
                    'Stated experience: ${experience!['minimum_years']} years. Profile: ${experience['profile_years'] ?? 'not specified'}.',
                    style: small,
                  ),
                ],
                for (final item
                    in (report['evidence'] as List? ?? const [])
                        .whereType<Map>()) ...[
                  const SizedBox(height: s8),
                  Text('“${item['text']}”', style: small),
                ],
                if (note.isNotEmpty) ...[
                  const SizedBox(height: s8),
                  Text(note, style: small),
                ],
              ],
            ),
          ),
      ],
    );
  }
}
