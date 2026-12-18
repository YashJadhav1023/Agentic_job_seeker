import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../widgets/common.dart';

class ResumeAtsScreen extends StatelessWidget {
  const ResumeAtsScreen({super.key});

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Resume ATS checker')),
    body: ContentFrame(
      maxWidth: 960,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: const [ResumeAtsPanel()],
      ),
    ),
  );
}

/// The same keyword checker is available inline in Settings and as a tool.
/// Uploaded PDFs are temporary; they never replace the server resume.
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
    if (_keywords.text.trim().isEmpty) {
      setState(() => _error = 'Enter at least one job keyword.');
      return;
    }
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

  Widget _keywordGroup(String title, dynamic values, IconData icon) {
    final words = values is List ? values : const [];
    if (words.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(top: 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(title, style: Theme.of(context).textTheme.titleSmall),
          const SizedBox(height: 8),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [
              for (final word in words)
                Chip(avatar: Icon(icon, size: 16), label: Text('$word')),
            ],
          ),
        ],
      ),
    );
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
    final coverage = report?['keyword_coverage_pct'];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          widget.showDetails
              ? 'Check your resume against a job'
              : 'Resume ATS keyword match',
          style: widget.showDetails
              ? Theme.of(context).textTheme.headlineSmall
              : Theme.of(context).textTheme.titleMedium,
        ),
        const SizedBox(height: 8),
        const Text(
          'Choose a resume and enter the skills or keywords from the job posting.',
        ),
        const Text('Keyword coverage, not an employer ATS ranking.'),
        const SizedBox(height: 20),
        Text('Resume source', style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 8),
        Card(
          child: Semantics(
            inMutuallyExclusiveGroup: true,
            selected: _useSaved,
            child: ListTile(
              enabled: !_disabled,
              leading: const Icon(Icons.description_outlined),
              title: const Text('Use saved resume'),
              subtitle: Text(
                widget.savedResumeAvailable == false
                    ? 'No resume saved on the server'
                    : 'Check the PDF already uploaded to your account',
              ),
              trailing: Icon(
                _useSaved
                    ? Icons.radio_button_checked
                    : Icons.radio_button_unchecked,
              ),
              onTap: _disabled
                  ? null
                  : () => setState(() {
                      _useSaved = true;
                      _report = null;
                      _error = null;
                    }),
            ),
          ),
        ),
        Card(
          child: Semantics(
            inMutuallyExclusiveGroup: true,
            selected: !_useSaved,
            child: ListTile(
              enabled: !_disabled,
              leading: const Icon(Icons.upload_file_outlined),
              title: const Text('Upload a PDF'),
              subtitle: Text(
                _fileName ?? 'Choose a PDF for this check only (max 5 MB)',
              ),
              trailing: Icon(
                !_useSaved
                    ? Icons.radio_button_checked
                    : Icons.radio_button_unchecked,
              ),
              onTap: _disabled ? null : _choosePdf,
            ),
          ),
        ),
        const SizedBox(height: 20),
        TextField(
          controller: _keywords,
          enabled: !_disabled,
          maxLines: widget.showDetails ? 4 : 2,
          decoration: const InputDecoration(
            labelText: 'Job keywords',
            hintText: 'Python, AWS, Docker, Terraform',
            helperText: 'Separate skills with commas or new lines.',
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
        const SizedBox(height: 20),
        FilledButton.icon(
          onPressed: _disabled ? null : _check,
          icon: const Icon(Icons.fact_check_outlined),
          label: Text(_busy ? 'Checking resume…' : 'Check resume'),
        ),
        if (_busy) const LinearProgressIndicator(),
        if (_error != null) ...[
          const SizedBox(height: 12),
          InfoNotice(message: _error!, attention: true),
        ],
        if (report != null) ...[
          const SizedBox(height: 20),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Resume report',
                    style: Theme.of(context).textTheme.titleLarge,
                  ),
                  const SizedBox(height: 8),
                  if (report['readable'] != true)
                    const InfoNotice(
                      message: 'No extractable text found. Use a text-based PDF instead of a scanned image.',
                      attention: true,
                    )
                  else if (coverage is num) ...[
                    Text(
                      '${coverage.round()}% keyword match',
                      style: Theme.of(context).textTheme.headlineMedium,
                    ),
                    const SizedBox(height: 10),
                    LinearProgressIndicator(
                      value: (coverage / 100).clamp(0.0, 1.0).toDouble(),
                    ),
                  ],
                  if (widget.showDetails) ...[
                    const SizedBox(height: 10),
                    Text(
                      '${report['pages']} page(s) · ${report['chars']} extractable characters',
                    ),
                    _keywordGroup(
                      'Found in resume',
                      report['matched_keywords'],
                      Icons.check_circle_outline,
                    ),
                    _keywordGroup(
                      'Missing keywords',
                      report['missing_keywords'],
                      Icons.info_outline,
                    ),
                  ],
                  if (widget.showDetails && report['note'] != null) ...[
                    const SizedBox(height: 12),
                    Text(
                      '${report['note']}',
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                  ],
                ],
              ),
            ),
          ),
        ],
      ],
    );
  }
}
