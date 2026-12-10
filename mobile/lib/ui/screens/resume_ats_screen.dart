import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../widgets/common.dart';

class ResumeAtsScreen extends ConsumerStatefulWidget {
  const ResumeAtsScreen({super.key});

  @override
  ConsumerState<ResumeAtsScreen> createState() => _ResumeAtsScreenState();
}

class _ResumeAtsScreenState extends ConsumerState<ResumeAtsScreen> {
  final _keywords = TextEditingController();
  bool _useSaved = true;
  bool _busy = false;
  PlatformFile? _file;
  List<int>? _fileBytes;
  String? _error;
  Map<String, dynamic>? _report;

  @override
  void dispose() {
    _keywords.dispose();
    super.dispose();
  }

  Future<void> _choosePdf() async {
    try {
      final result = await FilePicker.pickFiles(
        type: FileType.custom,
        allowedExtensions: ['pdf'],
      );
      final file = result.singleOrNull;
      if (file == null || !mounted) return;
      final bytes = await file.readAsBytes();
      if (!mounted) return;
      if (bytes.length > 5 * 1024 * 1024) {
        throw ApiException('Choose a PDF no larger than 5 MB.');
      }
      setState(() {
        _file = file;
        _fileBytes = bytes;
        _useSaved = false;
        _report = null;
        _error = null;
      });
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Future<void> _check() async {
    if (_busy) return;
    if (_keywords.text.trim().isEmpty) {
      setState(() => _error = 'Enter at least one job keyword.');
      return;
    }
    if (!_useSaved && _fileBytes == null) {
      setState(() => _error = 'Choose a resume PDF first.');
      return;
    }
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
        filename: _useSaved ? null : _file!.name,
      );
      if (mounted) setState(() => _report = report);
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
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
    final report = _report;
    final coverage = report?['keyword_coverage_pct'];
    return Scaffold(
      appBar: AppBar(title: const Text('Resume ATS checker')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text(
            'Check your resume against a job',
            style: Theme.of(context).textTheme.headlineSmall,
          ),
          const SizedBox(height: 8),
          const Text(
            'Choose a resume and enter the skills or keywords from the job posting.',
          ),
          const SizedBox(height: 20),
          Text('Resume source', style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 8),
          Card(
            child: ListTile(
              enabled: !_busy,
              leading: const Icon(Icons.description_outlined),
              title: const Text('Use saved resume'),
              subtitle: const Text(
                'Check the PDF already uploaded to your account',
              ),
              trailing: Icon(
                _useSaved
                    ? Icons.radio_button_checked
                    : Icons.radio_button_unchecked,
              ),
              onTap: () => setState(() {
                _useSaved = true;
                _report = null;
                _error = null;
              }),
            ),
          ),
          Card(
            child: ListTile(
              enabled: !_busy,
              leading: const Icon(Icons.upload_file_outlined),
              title: const Text('Upload a PDF'),
              subtitle: Text(
                _file?.name ?? 'Choose a PDF for this check only (max 5 MB)',
              ),
              trailing: Icon(
                !_useSaved
                    ? Icons.radio_button_checked
                    : Icons.radio_button_unchecked,
              ),
              onTap: _choosePdf,
            ),
          ),
          const SizedBox(height: 20),
          TextField(
            controller: _keywords,
            enabled: !_busy,
            maxLines: 4,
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
            onPressed: _busy ? null : _check,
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
                    const SizedBox(height: 12),
                    Text(
                      '${report['note'] ?? ''}',
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                  ],
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }
}
