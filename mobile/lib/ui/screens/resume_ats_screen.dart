import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/nextrole.dart';

class ResumeAtsScreen extends StatelessWidget {
  const ResumeAtsScreen({super.key});

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Resume ATS score')),
    body: ContentFrame(
      maxWidth: 720,
      child: ListView(
        padding: nrPagePadding(context),
        children: const [ResumeAtsPanel()],
      ),
    ),
  );
}

/// Whole-resume ATS score, fixes, and suggested roles. Available inline in
/// Settings and as a standalone screen. Uploaded PDFs are temporary and never
/// replace the server resume.
class ResumeAtsPanel extends ConsumerStatefulWidget {
  const ResumeAtsPanel({
    super.key,
    this.enabled = true,
    this.savedResumeAvailable,
    this.savedResumeVersion,
    this.showDetails = true,
    this.pickPdf,
  });

  final bool enabled;
  final bool? savedResumeAvailable;
  final Object? savedResumeVersion;
  final bool showDetails;
  final Future<({String name, List<int> bytes})?> Function()? pickPdf;

  @override
  ConsumerState<ResumeAtsPanel> createState() => _ResumeAtsPanelState();
}

class _ResumeAtsPanelState extends ConsumerState<ResumeAtsPanel> {
  final _keywords = TextEditingController();
  bool _useSaved = true;
  bool _busy = false;
  bool _choosing = false;
  int _generation = 0;
  String? _fileName;
  List<int>? _fileBytes;
  String? _error;
  Map<String, dynamic>? _report;

  bool get _disabled => !widget.enabled || _busy || _choosing;

  void _clearResult() {
    _generation++;
    _report = null;
    _error = null;
    _busy = false;
    _choosing = false;
  }

  @override
  void didUpdateWidget(covariant ResumeAtsPanel oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.enabled != widget.enabled ||
        oldWidget.savedResumeVersion != widget.savedResumeVersion ||
        oldWidget.savedResumeAvailable != widget.savedResumeAvailable) {
      _clearResult();
    }
  }

  @override
  void dispose() {
    _keywords.dispose();
    super.dispose();
  }

  Future<({String name, List<int> bytes})?> _pickPdf() async {
    final result = await FilePicker.pickFiles(
      type: FileType.custom,
      allowedExtensions: ['pdf'],
    );
    final file = result.singleOrNull;
    if (file == null) return null;
    final length = file.lengthSync();
    if (length != null && length > 5 * 1024 * 1024) {
      throw ApiException('Choose a PDF no larger than 5 MB.');
    }
    return (name: file.name, bytes: await file.readAsBytes());
  }

  Future<void> _choosePdf() async {
    if (_disabled) return;
    final generation = ++_generation;
    setState(() => _choosing = true);
    try {
      final file = await (widget.pickPdf ?? _pickPdf)();
      if (file == null || !mounted || generation != _generation) return;
      final bytes = file.bytes;
      if (bytes.isEmpty || bytes.length > 5 * 1024 * 1024) {
        throw ApiException('Choose a PDF no larger than 5 MB.');
      }
      setState(() {
        _fileName = file.name;
        _fileBytes = bytes;
        _useSaved = false;
        _report = null;
        _error = null;
      });
    } catch (error) {
      if (mounted && generation == _generation) {
        setState(() {
          _report = null;
          _error = '$error';
        });
      }
    } finally {
      if (mounted && generation == _generation) {
        setState(() => _choosing = false);
      }
    }
  }

  Future<void> _check() async {
    if (_disabled) return;
    if (!_useSaved && _fileBytes == null) {
      setState(() => _error = 'Choose a resume PDF first.');
      return;
    }
    if (_useSaved && widget.savedResumeAvailable == false) {
      setState(() => _error = 'No saved resume. Upload a PDF for this check.');
      return;
    }
    final generation = ++_generation;
    setState(() {
      _busy = true;
      _report = null;
      _error = null;
    });
    try {
      final client = ref.read(clientProvider);
      if (client == null) {
        throw ApiException('Connect your server in Settings.');
      }
      final report = await client.checkResumeAts(
        _keywords.text.trim(),
        bytes: _useSaved ? null : _fileBytes,
        filename: _useSaved ? null : _fileName,
      );
      if (mounted && generation == _generation) {
        setState(() => _report = report);
      }
    } catch (error) {
      if (mounted && generation == _generation) {
        setState(() => _error = '$error');
      }
    } finally {
      if (mounted && generation == _generation) {
        setState(() => _busy = false);
      }
    }
  }

  Widget _keywordGroup(String title, dynamic values, String icon) {
    final words = values is List ? values : const [];
    if (words.isEmpty) return const SizedBox.shrink();
    return NrSection(
      title: title,
      child: Wrap(
        spacing: 6,
        runSpacing: 6,
        children: [for (final word in words) NrStatusPill('$word', icon: icon)],
      ),
    );
  }

  Widget _fixesSection(dynamic rawFixes) {
    final fixes = rawFixes is List
        ? rawFixes.where((f) => '$f'.trim().isNotEmpty).toList()
        : const [];
    if (fixes.isEmpty) return const SizedBox.shrink();
    return NrSection(
      title: 'Top fixes',
      child: NrGroup(
        dividerIndent: 48,
        children: [
          for (final (i, fix) in fixes.indexed)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  ConstrainedBox(
                    constraints: const BoxConstraints(minWidth: 20),
                    child: Text(
                      '${i + 1}',
                      style: nrText(
                        context,
                        size: 15,
                        weight: FontWeight.w800,
                        color: AppTheme.primaryTextOf(context),
                      ),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Text('$fix', style: nrText(context, size: 15)),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }

  Widget _rolesSection(dynamic rawRoles, dynamic source) {
    final roles = rawRoles is List
        ? rawRoles.whereType<Map>().toList()
        : const <Map>[];
    if (roles.isEmpty) return const SizedBox.shrink();
    final refined = source == 'ollama' || source == 'ollama+rules';
    return NrSection(
      title: 'Suggested roles',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          NrGroup(
            children: [
              for (final role in roles)
                NrListRow(
                  title: '${role['title'] ?? ''}',
                  subtitle: '${role['why'] ?? ''}'.trim(),
                  subtitleMaxLines: 5,
                ),
            ],
          ),
          if (refined) ...[
            const SizedBox(height: 8),
            _quiet('Refined using your local model'),
          ],
        ],
      ),
    );
  }

  Widget _breakdownSection(dynamic rawBreakdown) {
    final items = rawBreakdown is List
        ? rawBreakdown.whereType<Map>().toList()
        : const <Map>[];
    if (items.isEmpty) return const SizedBox.shrink();
    return NrSection(
      title: 'Score breakdown',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final item in items) ...[
            if (item != items.first) const SizedBox(height: 18),
            _part(item),
          ],
        ],
      ),
    );
  }

  Widget _part(Map item) {
    final points = item['points'] is num ? item['points'] as num : 0;
    final maxPts = item['max'] is num ? item['max'] as num : 1;
    final reason = '${item['reason'] ?? ''}'.trim();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Expanded(
              child: Text(
                '${item['part'] ?? ''}',
                style: nrText(context, size: 15, weight: FontWeight.w600),
              ),
            ),
            const SizedBox(width: 12),
            Text(
              '${points.round()} / ${maxPts.round()}',
              style: nrText(context, size: 14, weight: FontWeight.w600),
            ),
          ],
        ),
        const SizedBox(height: 6),
        ExcludeSemantics(
          child: LinearProgressIndicator(
            value: maxPts > 0
                ? (points / maxPts).clamp(0.0, 1.0).toDouble()
                : 0,
            minHeight: 8,
          ),
        ),
        if (reason.isNotEmpty) ...[const SizedBox(height: 6), _quiet(reason)],
      ],
    );
  }

  Widget _quiet(String text) => Text(
    text,
    style: nrText(context, size: 13, color: AppTheme.textMutedOf(context)),
  );

  Widget _source({
    required bool selected,
    required String title,
    required String subtitle,
    required VoidCallback onTap,
  }) => Semantics(
    inMutuallyExclusiveGroup: true,
    checked: selected,
    child: NrListRow(
      leading: _RadioDot(selected: selected),
      title: title,
      subtitle: subtitle,
      trailing: const SizedBox.shrink(),
      onTap: _disabled ? null : onTap,
    ),
  );

  List<Widget> _reportSections(Map<String, dynamic> report) {
    final readable = report['readable'] == true;
    final score = report['score'];
    final coverage = report['keyword_coverage_pct'];
    final words = report['words'];
    final pages = report['pages'];
    final chars = report['chars'];
    final size = [
      if (pages != null) '$pages ${pages == 1 ? 'page' : 'pages'}',
      if (words != null) '$words words',
      if (chars != null) '$chars characters',
    ].join(', ');
    return [
      if (!readable) ...[
        const SizedBox(height: 24),
        const InfoNotice(
          message: 'No text could be read from this PDF. It may be a scan. Save it again as a text PDF and try once more.',
          attention: true,
        ),
      ],
      if (score is num) ...[
        const SizedBox(height: 24),
        NrHeroCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              FittedBox(
                fit: BoxFit.scaleDown,
                alignment: Alignment.centerLeft,
                child: Text.rich(
                  TextSpan(
                    text: '${score.round()}',
                    children: [
                      TextSpan(
                        text: ' / 100',
                        style: nrText(
                          context,
                          size: 18,
                          weight: FontWeight.w600,
                          color: Colors.white,
                        ),
                      ),
                    ],
                  ),
                  style: nrText(
                    context,
                    size: 48,
                    weight: FontWeight.w800,
                    height: 1.05,
                    color: Colors.white,
                  ),
                ),
              ),
              const SizedBox(height: 14),
              ExcludeSemantics(
                child: LinearProgressIndicator(
                  value: (score / 100).clamp(0.0, 1.0).toDouble(),
                  minHeight: 8,
                  color: Colors.white,
                  backgroundColor: AppTheme.primaryPressed,
                ),
              ),
              if (readable && coverage is num) ...[
                const SizedBox(height: 14),
                Text(
                  '${coverage.round()}% keyword match',
                  style: nrText(
                    context,
                    size: 16,
                    weight: FontWeight.w700,
                    color: Colors.white,
                  ),
                ),
              ],
              if (size.isNotEmpty) ...[
                const SizedBox(height: 6),
                Text(
                  size,
                  style: nrText(context, size: 13, color: Colors.white),
                ),
              ],
            ],
          ),
        ),
      ] else if (size.isNotEmpty) ...[
        const SizedBox(height: 12),
        _quiet(size),
      ],
      _fixesSection(report['fixes']),
      _rolesSection(report['roles'], report['roles_source']),
      _breakdownSection(report['breakdown']),
      if (widget.showDetails) ...[
        _keywordGroup('Found in resume', report['matched_keywords'], 'check'),
        _keywordGroup('Missing keywords', report['missing_keywords'], 'plus'),
      ],
      if (report['note'] != null) ...[
        const SizedBox(height: 20),
        _quiet('${report['note']}'),
      ],
    ];
  }

  @override
  Widget build(BuildContext context) {
    ref.listen(clientProvider, (previous, next) {
      if (previous != next) {
        setState(() {
          _clearResult();
          _fileName = null;
          _fileBytes = null;
          _useSaved = true;
        });
      }
    });
    final report = _report;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          widget.showDetails ? 'Check your whole resume' : 'Resume ATS score',
          style: nrText(
            context,
            size: widget.showDetails ? 24 : 20,
            weight: FontWeight.w800,
          ),
        ),
        const SizedBox(height: 6),
        Text(
          'See how well software can read your resume, what to fix first, and roles that fit it.',
          style: nrText(
            context,
            size: 15,
            color: AppTheme.textSecondaryOf(context),
          ),
        ),
        const SizedBox(height: 20),
        NrGroup(
          dividerIndent: 54,
          children: [
            _source(
              selected: _useSaved,
              title: 'Use saved resume',
              subtitle: widget.savedResumeAvailable == false
                  ? 'No resume saved on the server'
                  : 'The PDF already on your server',
              onTap: () => setState(() {
                _useSaved = true;
                _report = null;
                _error = null;
              }),
            ),
            _source(
              selected: !_useSaved,
              title: 'Upload a PDF',
              subtitle: _fileName ?? 'For this check only, up to 5 MB',
              onTap: _choosePdf,
            ),
          ],
        ),
        const SizedBox(height: 16),
        TextField(
          controller: _keywords,
          enabled: !_disabled,
          minLines: 1,
          maxLines: widget.showDetails ? 3 : 2,
          decoration: const InputDecoration(
            labelText: 'Add job keywords (optional)',
            hintText: 'Python, AWS, Docker, Terraform',
            helperMaxLines: 2,
            helperText:
                'Copy a few from a job posting to see how well you match it.',
            alignLabelWithHint: true,
          ),
          onChanged: (_) {
            if (_report != null || _error != null) {
              setState(() {
                _report = null;
                _error = null;
              });
            }
          },
        ),
        const SizedBox(height: 16),
        NrButton(
          label: _busy ? 'Checking resume' : 'Check resume',
          busy: _busy,
          onPressed: _disabled ? null : _check,
        ),
        const SizedBox(height: 10),
        _quiet("This is not an employer's ATS score or hiring decision."),
        if (_error != null) ...[
          const SizedBox(height: 16),
          InfoNotice(message: _error!, attention: true),
        ],
        if (_busy) ...[
          const SizedBox(height: 24),
          const NrSkeleton(height: 132, radius: AppTheme.radiusField),
          const NrSkeletonList(
            rows: 3,
            leading: false,
            padding: EdgeInsets.symmetric(vertical: 16),
          ),
        ],
        if (report != null) ..._reportSections(report),
      ],
    );
  }
}

class _RadioDot extends StatelessWidget {
  const _RadioDot({required this.selected});
  final bool selected;

  @override
  Widget build(BuildContext context) => AnimatedContainer(
    duration: nrMotion(context, 160),
    width: 24,
    height: 24,
    decoration: BoxDecoration(
      shape: BoxShape.circle,
      color: AppTheme.surfaceOf(context),
      border: Border.all(
        color: selected
            ? AppTheme.primaryOf(context)
            : AppTheme.fieldBorderOf(context),
        width: selected ? 7 : 1.6,
      ),
    ),
  );
}
