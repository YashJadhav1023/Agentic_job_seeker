import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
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
    if (ref.read(clientProvider) == null) return;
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
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: Text('Remove ${doc['label'] ?? docType}?'),
        content: const Text(
          'The file is deleted from your server. You can upload it again later.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: const Text('Keep it'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(dialogContext, true),
            child: const Text('Remove'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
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

  Widget _row(Map<String, dynamic> doc, {required bool readOnly}) {
    final type = '${doc['doc_type'] ?? ''}';
    final saved = !readOnly && doc['exists'] == true;
    final busy = _busyType == type;
    final size = _formatBytes((doc['size_bytes'] as num?)?.toInt() ?? 0);
    final about = '${doc['description'] ?? ''}';
    // With large text the button takes its own line under the text.
    final roomy = MediaQuery.textScalerOf(context).scale(10) <= 12;
    final upload = NrButton(
      key: ValueKey('doc-upload:$type'),
      label: busy
          ? 'Working'
          : saved
          ? 'Replace'
          : 'Upload',
      icon: saved ? null : 'upload',
      kind: NrButtonKind.tonal,
      height: 48,
      expand: false,
      busy: busy,
      onPressed: () => _upload(doc),
    );
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 12, 12, 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              LucideIcon(
                readOnly
                    ? 'lock'
                    : saved
                    ? 'circle-check'
                    : 'file-text',
                size: 21,
                color: saved
                    ? AppTheme.successOf(context)
                    : AppTheme.textMutedOf(context),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '${doc['label'] ?? type}',
                      style: nrText(
                        context,
                        size: 15,
                        weight: FontWeight.w600,
                        height: 1.35,
                      ),
                    ),
                    if (about.isNotEmpty)
                      Text(
                        about,
                        style: nrText(
                          context,
                          size: 13,
                          color: AppTheme.textMutedOf(context),
                        ),
                      ),
                    if (saved)
                      Text(
                        'Saved: ${doc['filename'] ?? ''}'
                        '${size.isEmpty ? '' : ' ($size)'}',
                        style: nrText(
                          context,
                          size: 13,
                          weight: FontWeight.w600,
                          color: AppTheme.textSecondaryOf(context),
                        ),
                      ),
                  ],
                ),
              ),
              if (!readOnly && !saved && roomy) ...[
                const SizedBox(width: 12),
                upload,
              ],
            ],
          ),
          if (!readOnly && (saved || !roomy)) ...[
            const SizedBox(height: 8),
            Padding(
              padding: const EdgeInsets.only(left: 35),
              child: Wrap(
                spacing: 4,
                runSpacing: 4,
                children: [
                  upload,
                  if (saved)
                    TextButton(
                      key: ValueKey('doc-delete:$type'),
                      onPressed: busy ? null : () => _delete(doc),
                      style: TextButton.styleFrom(
                        foregroundColor: AppTheme.errorOf(context),
                      ),
                      child: const Text('Remove'),
                    ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _section(
    String title,
    String subtitle,
    List<Map<String, dynamic>> items, {
    bool readOnly = false,
  }) => items.isEmpty
      ? const SizedBox.shrink()
      : NrSection(
          title: title,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                subtitle,
                style: nrText(
                  context,
                  size: 14,
                  color: AppTheme.textMutedOf(context),
                ),
              ),
              const SizedBox(height: 12),
              NrGroup(
                dividerIndent: 51,
                children: [
                  for (final doc in items) _row(doc, readOnly: readOnly),
                ],
              ),
            ],
          ),
        );

  /// How many of the files the owner can keep here are already saved.
  Widget _summary(List<Map<String, dynamic>> storable) {
    final saved = storable.where((d) => d['exists'] == true).length;
    return NrHeroCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          NrStatFigure(
            value: saved,
            detail: 'of ${storable.length} saved',
            label: saved == storable.length
                ? 'Every document is ready to use.'
                : 'Upload each one once. The agent uses it when a form asks.',
            color: Colors.white,
            labelColor: Colors.white,
          ),
          const SizedBox(height: 16),
          ExcludeSemantics(
            child: LinearProgressIndicator(
              value: saved / storable.length,
              minHeight: 8,
              color: Colors.white,
              backgroundColor: AppTheme.primaryPressed,
            ),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    List<Map<String, dynamic>> tier(String name) =>
        _docs.where((d) => d['tier'] == name).toList(growable: false);
    final auto = tier('auto'), ask = tier('ask'), blocked = tier('blocked');
    final configured = ref.watch(clientProvider) != null;

    return Scaffold(
      appBar: AppBar(
        leading: BackButton(
          onPressed: () =>
              context.canPop() ? context.pop() : context.go('/menu'),
        ),
        title: const Text('Documents'),
        actions: [
          if (configured)
            IconButton(
              onPressed: _loading ? null : _refresh,
              icon: const LucideIcon('refresh-cw', size: 20),
              tooltip: 'Refresh',
            ),
          const SizedBox(width: 8),
        ],
      ),
      body: ContentFrame(
        maxWidth: 720,
        child: !configured
            ? ListView(
                padding: nrPagePadding(context),
                children: const [
                  NotConnectedCard(
                    message: 'Your documents are kept on your server.',
                  ),
                ],
              )
            : _loading && _docs.isEmpty
            ? const NrSkeletonList()
            : _error != null
            ? ErrorPanel(error: _error!, onRetry: _refresh)
            : RefreshIndicator(
                onRefresh: _refresh,
                child: ListView(
                  padding: nrPagePadding(context),
                  children: [
                    if (_docs.isEmpty)
                      NrEmpty(
                        title: 'No document types yet',
                        message: 'Your server did not list any documents. Try again after updating it.',
                        actionLabel: 'Try again',
                        onAction: _refresh,
                      ),
                    if (auto.isNotEmpty || ask.isNotEmpty)
                      _summary([...auto, ...ask]),
                    _section(
                      'Attached when a form asks',
                      'Safe to share. The agent attaches these by itself when a job form asks for one.',
                      auto,
                    ),
                    _section(
                      'Asks you first',
                      'Salary and HR records. The agent always asks you in the app before attaching any of these.',
                      ask,
                    ),
                    _section(
                      'Never stored here',
                      'Identity and bank papers cannot be uploaded and are never sent automatically. Share them yourself.',
                      blocked,
                      readOnly: true,
                    ),
                  ],
                ),
              ),
      ),
    );
  }
}
