import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../api/client.dart';
import '../theme.dart';
import '../widgets/common.dart';
import 'tool_run_screen.dart' show requireClientFrom;

/// Document Vault: stores safe non-resume attachments once, always asks before
/// attaching HR/compensation documents, and refuses KYC/banking uploads.
class DocumentsScreen extends ConsumerStatefulWidget {
  const DocumentsScreen({super.key});

  @override
  ConsumerState<DocumentsScreen> createState() => _DocumentsScreenState();
}

class _DocumentsScreenState extends ConsumerState<DocumentsScreen> {
  bool _loading = true;
  String? _error;
  String? _busyType;
  List<Map<String, dynamic>> _docs = const [];

  @override
  void initState() {
    super.initState();
    _refresh();
  }

  Future<void> _refresh() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final res = await requireClientFrom(ref).listDocuments();
      final raw = (res['documents'] as List?) ?? const [];
      if (!mounted) return;
      setState(() {
        _docs = raw
            .whereType<Map>()
            .map((e) => Map<String, dynamic>.from(e))
            .toList(growable: false);
        _loading = false;
      });
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e.message;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = '$e';
        _loading = false;
      });
    }
  }

  Future<void> _upload(Map<String, dynamic> doc) async {
    final docType = '${doc['doc_type'] ?? ''}';
    final exts = ((doc['allowed_exts'] as List?) ?? const [])
        .map((e) => '$e'.replaceFirst(RegExp(r'^\.'), '').toLowerCase())
        .where((e) => e.isNotEmpty)
        .toList(growable: false);
    if (docType.isEmpty || exts.isEmpty) return;
    final picked = await FilePicker.pickFiles(
      type: FileType.custom,
      allowedExtensions: exts,
    );
    final file = picked.singleOrNull;
    if (file == null || !mounted) return;
    setState(() => _busyType = docType);
    try {
      final bytes = await file.readAsBytes();
      await requireClientFrom(ref).uploadDocument(docType, bytes, file.name);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Saved ${doc['label'] ?? docType}.')),
      );
      await _refresh();
    } on ApiException catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text(e.message)));
    } finally {
      if (mounted) setState(() => _busyType = null);
    }
  }

  Future<void> _delete(Map<String, dynamic> doc) async {
    final docType = '${doc['doc_type'] ?? ''}';
    if (docType.isEmpty) return;
    setState(() => _busyType = docType);
    try {
      await requireClientFrom(ref).deleteDocument(docType);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Removed ${doc['label'] ?? docType}.')),
      );
      await _refresh();
    } on ApiException catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text(e.message)));
    } finally {
      if (mounted) setState(() => _busyType = null);
    }
  }

  String _formatBytes(int n) {
    if (n <= 0) return '';
    if (n < 1024) return '$n B';
    if (n < 1024 * 1024) return '${(n / 1024).toStringAsFixed(0)} KB';
    return '${(n / (1024 * 1024)).toStringAsFixed(1)} MB';
  }

  Widget _section(
    String title,
    String subtitle,
    List<Map<String, dynamic>> items, {
    required Color badgeColor,
    required String badgeLabel,
    bool readOnly = false,
  }) {
    if (items.isEmpty) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SizedBox(height: 16),
        Row(children: [
          Expanded(child: Text(title, style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w800))),
          const SizedBox(width: 8),
          DecoratedBox(
            decoration: BoxDecoration(color: badgeColor.withValues(alpha: .10),borderRadius: BorderRadius.circular(10)),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
              child: Text('${items.length}', style: TextStyle(color: badgeColor, fontWeight: FontWeight.w800)),
            ),
          ),
        ]),
        const SizedBox(height: 4),
        Text(
          subtitle,
          style: TextStyle(
            fontSize: 13,
            color: Theme.of(context).colorScheme.onSurfaceVariant,
          ),
        ),
        const SizedBox(height: 8),
        for (final doc in items)
          Card(
            margin: const EdgeInsets.only(bottom: 10),
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          '${doc['label'] ?? doc['doc_type']}',
                          style: const TextStyle(
                            fontSize: 15,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                      Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 8,
                          vertical: 3,
                        ),
                        decoration: BoxDecoration(
                          color: badgeColor.withValues(alpha: 0.12),
                          borderRadius: BorderRadius.circular(12),
                        ),
                        child: Text(
                          badgeLabel,
                          style: TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w600,
                            color: badgeColor,
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 4),
                  Text(
                    '${doc['description'] ?? ''}',
                    style: TextStyle(
                      fontSize: 12.5,
                      color: Theme.of(context).colorScheme.onSurfaceVariant,
                    ),
                  ),
                  if (!readOnly) ...[
                    const SizedBox(height: 10),
                    if (doc['exists'] == true)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 8),
                        child: Text(
                          'Saved: ${doc['filename'] ?? ''} (${_formatBytes((doc['size_bytes'] as num?)?.toInt() ?? 0)})',
                          style: const TextStyle(
                            fontSize: 12.5,
                            fontWeight: FontWeight.w500,
                            color: AppTheme.primary,
                          ),
                        ),
                      ),
                    Row(
                      children: [
                        FilledButton.icon(
                          key: ValueKey('doc-upload:${doc['doc_type']}'),
                          onPressed: _busyType == doc['doc_type']
                              ? null
                              : () => _upload(doc),
                          icon: const Icon(Icons.upload_file_rounded, size: 18),
                          label: Text(
                            _busyType == doc['doc_type']
                                ? 'Working...'
                                : (doc['exists'] == true ? 'Replace' : 'Upload'),
                          ),
                        ),
                        if (doc['exists'] == true) ...[
                          const SizedBox(width: 8),
                          OutlinedButton.icon(
                            key: ValueKey('doc-delete:${doc['doc_type']}'),
                            onPressed: _busyType == doc['doc_type']
                                ? null
                                : () => _delete(doc),
                            icon: const Icon(Icons.delete_outline, size: 18),
                            label: const Text('Remove'),
                          ),
                        ],
                      ],
                    ),
                  ],
                ],
              ),
            ),
          ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final autoDocs = _docs
        .where((d) => d['tier'] == 'auto')
        .toList(growable: false);
    final askDocs = _docs
        .where((d) => d['tier'] == 'ask')
        .toList(growable: false);
    final blockedDocs = _docs
        .where((d) => d['tier'] == 'blocked')
        .toList(growable: false);

    return Scaffold(
      appBar: AppBar(
        title: const Text('Document Vault'),
        actions: [
          IconButton(
            onPressed: _loading ? null : _refresh,
            icon: const Icon(Icons.refresh_rounded),
            tooltip: 'Refresh',
          ),
        ],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
          ? ErrorPanel(error: _error!, onRetry: _refresh)
          : RefreshIndicator(
              onRefresh: _refresh,
              child: ListView(
                padding: const EdgeInsets.fromLTRB(16, 4, 16, 32),
                children: [
                  _section(
                    'Auto-attach when asked',
                    'Safe application documents uploaded once and attached automatically when a job form requests them.',
                    autoDocs,
                    badgeColor: Colors.green.shade700,
                    badgeLabel: 'Auto-attach',
                  ),
                  _section(
                    'Ask me before attaching',
                    'HR and compensation records. The bot always asks your approval in the app before attaching any file here.',
                    askDocs,
                    badgeColor: Colors.orange.shade800,
                    badgeLabel: 'Asks first',
                  ),
                  _section(
                    'Manual only (never stored here)',
                    'Sensitive KYC and banking records are blocked from the vault and never auto-uploaded.',
                    blockedDocs,
                    badgeColor: Colors.red.shade700,
                    badgeLabel: 'Manual only',
                    readOnly: true,
                  ),
                ],
              ),
            ),
    );
  }
}
