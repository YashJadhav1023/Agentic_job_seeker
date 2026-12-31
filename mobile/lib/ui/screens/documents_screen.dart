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
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(e.message)));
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
        scrollable: true,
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
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(e.message)));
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

  /// Replace or remove a saved file.
  Future<void> _manage(Map<String, dynamic> doc) async {
    final type = '${doc['doc_type'] ?? ''}';
    final run = await showNrSheet<Future<void> Function(Map<String, dynamic>)>(
      context,
      builder: (sheet) => NrSheet(
        title: '${doc['label'] ?? type}',
        subtitle: '${doc['filename'] ?? ''}',
        card: false,
        child: NrGroup(
          children: [
            NrListRow(
              key: ValueKey('doc-upload:$type'),
              icon: 'upload',
              title: 'Replace',
              subtitle: 'Choose another file for this document.',
              onTap: () => Navigator.pop(sheet, _upload),
            ),
            NrListRow(
              key: ValueKey('doc-delete:$type'),
              icon: 'trash-2',
              title: 'Remove',
              subtitle: 'Deletes the file from your server.',
              danger: true,
              onTap: () => Navigator.pop(sheet, _delete),
            ),
          ],
        ),
      ),
    );
    if (run != null && mounted) await run(doc);
  }

  Widget _row(Map<String, dynamic> doc, {required bool readOnly}) {
    final type = '${doc['doc_type'] ?? ''}';
    final saved = !readOnly && doc['exists'] == true;
    final busy = _busyType == type;
    final size = _formatBytes((doc['size_bytes'] as num?)?.toInt() ?? 0);
    final about = '${doc['description'] ?? ''}';
    return NrListRow(
      key: ValueKey(saved || readOnly ? 'doc:$type' : 'doc-upload:$type'),
      icon: readOnly ? 'lock' : 'file-text',
      tint: saved ? NrTint.profile : NrTint.neutral,
      title: '${doc['label'] ?? type}',
      subtitle: readOnly
          ? about
          : saved
          ? 'Saved${size.isEmpty ? '' : ', $size'}'
          : 'Missing${about.isEmpty ? '' : '. $about'}',
      trailing: busy
          ? const SizedBox.square(
              dimension: s24,
              child: CircularProgressIndicator(strokeWidth: 2),
            )
          : readOnly || saved
          ? null
          : LucideIcon(
              'upload',
              size: s24,
              color: AppTheme.primaryTextOf(context),
            ),
      onTap: readOnly || busy
          ? null
          : () => saved ? _manage(doc) : _upload(doc),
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
                style: nrType(
                  context,
                  NrType.small,
                  color: AppTheme.textSecondaryOf(context),
                ),
              ),
              const SizedBox(height: s8),
              NrGroup(
                dividerIndent: nrVeryLargeText(context) ? s16 : 72,
                children: [
                  // What is missing comes first.
                  for (final exists in const [false, true])
                    for (final doc in items)
                      if ((doc['exists'] == true) == exists)
                        _row(doc, readOnly: readOnly),
                ],
              ),
            ],
          ),
        );

  /// How many of the files the owner can keep here are still missing.
  List<Widget> _summary(List<Map<String, dynamic>> storable) {
    final missing = storable.where((d) => d['exists'] != true).length;
    return [
      Semantics(
        header: true,
        child: Text(
          missing == 0
              ? 'All ${storable.length} documents saved'
              : '$missing of ${storable.length} missing',
          style: nrType(context, NrType.title),
        ),
      ),
      const SizedBox(height: s4),
      Text(
        missing == 0
            ? 'Every document is ready to use.'
            : 'Upload each one once. The agent uses it when a form asks.',
        style: nrType(
          context,
          NrType.small,
          color: AppTheme.textSecondaryOf(context),
        ),
      ),
    ];
  }

  @override
  Widget build(BuildContext context) {
    List<Map<String, dynamic>> tier(String name) =>
        _docs.where((d) => d['tier'] == name).toList(growable: false);
    final auto = tier('auto'), ask = tier('ask'), blocked = tier('blocked');
    final configured = ref.watch(clientProvider) != null;

    return Scaffold(
      body: NrPage(
        header: NrHeader(
          title: 'Documents',
          onBack: () => context.canPop() ? context.pop() : context.go('/menu'),
          actions: [
            // Very large text needs the width; pulling down also refreshes.
            if (configured && !nrVeryLargeText(context))
              NrIconButton(
                icon: 'refresh-cw',
                tooltip: 'Refresh',
                onPressed: _loading ? null : _refresh,
              ),
          ],
        ),
        onRefresh: configured ? _refresh : null,
        children: !configured
            ? const [
                NotConnectedCard(
                  message: 'Your documents are kept on your server.',
                ),
              ]
            : _loading && _docs.isEmpty
            ? const [NrSkeletonList(padding: EdgeInsets.zero)]
            : _error != null
            ? [ErrorPanel(error: _error!, onRetry: _refresh)]
            : [
                if (_docs.isEmpty)
                  NrEmpty(
                    title: 'No document types yet',
                    message: 'Your server did not list any documents. Try again after updating it.',
                    actionLabel: 'Try again',
                    onAction: _refresh,
                  ),
                if (auto.isNotEmpty || ask.isNotEmpty)
                  ..._summary([...auto, ...ask]),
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
    );
  }
}
