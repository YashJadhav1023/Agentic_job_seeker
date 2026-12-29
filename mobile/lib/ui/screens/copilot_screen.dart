import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';
import 'package:webview_flutter/webview_flutter.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/review_widgets.dart' show reviewProvider;
import 'tool_run_screen.dart' show requireClientFrom;

/// In-app Android WebView Autofill Copilot.
///
/// Opens the employer posting using the phone's real IP and persistent WebView cookies so
/// sites that block datacenter servers (SmartRecruiters, Naukri, strict Workday) work cleanly.
/// Never auto-clicks Submit and never touches KYC or unapproved HR documents.
class CopilotScreen extends ConsumerStatefulWidget {
  const CopilotScreen({
    super.key,
    required this.jobId,
    required this.url,
    this.taskId,
    this.title = '',
    this.company = '',
  });

  final int jobId;
  final String url;
  final int? taskId;
  final String title;
  final String company;

  @override
  ConsumerState<CopilotScreen> createState() => _CopilotScreenState();
}

class _CopilotScreenState extends ConsumerState<CopilotScreen> {
  WebViewController? _controller;
  Map<String, dynamic>? _payload;
  bool _loadingPage = true;
  bool _filling = false;
  bool _submitting = false;
  String _currentUrl = '';
  String? _statusText;
  String? _loadError;

  static bool _isSafeHttpUrl(String raw) {
    final uri = Uri.tryParse(raw.trim());
    return uri != null &&
        (uri.scheme == 'https' || uri.scheme == 'http') &&
        uri.host.isNotEmpty;
  }

  @override
  void initState() {
    super.initState();
    _currentUrl = widget.url;
    _init();
  }

  Future<void> _init() async {
    final initialUrl = _isSafeHttpUrl(widget.url) ? widget.url.trim() : '';
    try {
      final data = await requireClientFrom(ref).copilotPayload(widget.jobId);
      if (!mounted) return;
      _payload = data;
      final serverUrl = '${data['url'] ?? ''}';
      final target = _isSafeHttpUrl(initialUrl) ? initialUrl : serverUrl;
      if (!_isSafeHttpUrl(target)) {
        setState(() {
          _loadError = 'This job does not have a valid web link.';
          _loadingPage = false;
        });
        return;
      }
      _currentUrl = target;
      final autoDocs = (data['auto_docs'] as List? ?? const [])
          .whereType<Map>()
          .toList(growable: false);
      if (autoDocs.isNotEmpty) {
        _statusText =
            'Vault ready: ${autoDocs.map((d) => '${d['label']}').join(', ')}';
      }
      final ctrl = WebViewController()
        ..setJavaScriptMode(JavaScriptMode.unrestricted)
        ..setNavigationDelegate(
          NavigationDelegate(
            onPageStarted: (url) {
              if (!mounted) return;
              setState(() {
                _loadingPage = true;
                _currentUrl = url;
              });
            },
            onPageFinished: (url) {
              if (!mounted) return;
              setState(() {
                _loadingPage = false;
                _currentUrl = url;
              });
            },
            onNavigationRequest: (req) {
              // Keep navigation strictly on http(s); ignore javascript:/file:/intent:.
              if (_isSafeHttpUrl(req.url)) return NavigationDecision.navigate;
              return NavigationDecision.prevent;
            },
          ),
        )
        ..loadRequest(Uri.parse(target));
      setState(() => _controller = ctrl);
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() {
        _loadError = e.message;
        _loadingPage = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _loadError = '$e';
        _loadingPage = false;
      });
    }
  }

  Future<void> _autofill() async {
    final ctrl = _controller;
    final js = '${_payload?['js'] ?? ''}';
    if (ctrl == null || js.isEmpty || _filling) return;
    setState(() => _filling = true);
    try {
      final raw = await ctrl.runJavaScriptReturningResult(js);
      var text = raw.toString();
      if (text.startsWith('"') && text.endsWith('"')) {
        try {
          text = jsonDecode(text).toString();
        } catch (_) {}
      }
      final parsed = jsonDecode(text);
      final filled = parsed is Map ? (parsed['filled'] as num? ?? 0).toInt() : 0;
      final missing =
          parsed is Map ? (parsed['missing'] as num? ?? 0).toInt() : 0;
      if (!mounted) return;
      final msg = missing > 0
          ? 'Filled $filled fields · $missing required fields highlighted in amber'
          : 'Filled $filled fields · review before tapping Submit';
      setState(() => _statusText = msg);
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(msg)));
    } catch (_) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Could not read fields on this page yet. Wait for it to load and retry.'),
        ),
      );
    } finally {
      if (mounted) setState(() => _filling = false);
    }
  }

  Future<void> _markSubmitted() async {
    if (_submitting) return;
    setState(() => _submitting = true);
    try {
      await requireClientFrom(ref).copilotMarkSubmitted(
        jobId: widget.jobId,
        taskId: widget.taskId ?? (_payload?['task_id'] as num?)?.toInt(),
        url: _currentUrl,
      );
      ref.invalidate(reviewProvider);
      ref.invalidate(funnelProvider);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Saved — Gmail will auto-confirm once the receipt email arrives.'),
        ),
      );
      Navigator.of(context).pop(true);
    } on ApiException catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(e.message)),
      );
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  Future<void> _openExternal() async {
    if (!_isSafeHttpUrl(_currentUrl)) return;
    await launchUrl(
      Uri.parse(_currentUrl),
      mode: LaunchMode.externalApplication,
    );
  }

  @override
  Widget build(BuildContext context) {
    final title = widget.title.isNotEmpty
        ? widget.title
        : '${_payload?['title'] ?? 'Autofill Copilot'}';
    final company = widget.company.isNotEmpty
        ? widget.company
        : '${_payload?['company'] ?? ''}';
    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(title, maxLines: 1, overflow: TextOverflow.ellipsis),
            if (company.isNotEmpty)
              Text(
                company,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: Theme.of(context).textTheme.bodySmall,
              ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Open in Chrome',
            icon: const Icon(Icons.open_in_browser_rounded),
            onPressed: _isSafeHttpUrl(_currentUrl) ? _openExternal : null,
          ),
        ],
      ),
      body: Column(
        children: [
          if (_loadingPage) const LinearProgressIndicator(minHeight: 2),
          if (_statusText != null)
            Container(
              width: double.infinity,
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
              color: AppTheme.primaryOf(context).withValues(alpha: 0.08),
              child: Text(
                _statusText!,
                style: TextStyle(
                  fontSize: 12,
                  color: AppTheme.textOf(context),
                ),
              ),
            ),
          Expanded(
            child: _loadError != null
                ? Center(
                    child: Padding(
                      padding: const EdgeInsets.all(24),
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Text(_loadError!, textAlign: TextAlign.center),
                          const SizedBox(height: 12),
                          if (_isSafeHttpUrl(_currentUrl))
                            OutlinedButton.icon(
                              onPressed: _openExternal,
                              icon: const Icon(Icons.open_in_browser_rounded),
                              label: const Text('Open in Chrome'),
                            ),
                        ],
                      ),
                    ),
                  )
                : _controller == null
                ? const Center(child: CircularProgressIndicator())
                : WebViewWidget(controller: _controller!),
          ),
        ],
      ),
      bottomNavigationBar: SafeArea(
        child: Container(
          padding: const EdgeInsets.fromLTRB(12, 8, 12, 10),
          decoration: BoxDecoration(
            color: Theme.of(context).colorScheme.surface,
            border: Border(
              top: BorderSide(color: AppTheme.borderOf(context)),
            ),
          ),
          child: Row(
            children: [
              Expanded(
                child: FilledButton.icon(
                  key: const ValueKey('copilot-autofill-btn'),
                  onPressed: _controller == null || _filling ? null : _autofill,
                  icon: _filling
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.auto_fix_high_rounded, size: 18),
                  label: const Text('Autofill page'),
                ),
              ),
              const SizedBox(width: 10),
              OutlinedButton.icon(
                key: const ValueKey('copilot-submitted-btn'),
                onPressed: _submitting ? null : _markSubmitted,
                icon: const Icon(Icons.check_circle_outline_rounded, size: 18),
                label: const Text('I submitted'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
