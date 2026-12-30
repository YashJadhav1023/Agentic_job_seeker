import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';
import 'package:webview_flutter/webview_flutter.dart';
import 'package:webview_flutter_android/webview_flutter_android.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/review_widgets.dart' show reviewProvider;
import 'copilot_page.dart';
import 'tool_run_screen.dart' show requireClientFrom;

/// In-app Android WebView Autofill Copilot.
///
/// Uses an employer WebView. The user handles login, uploads and submission.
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
  String _posting = '';
  int _navigation = 0;
  CopilotPage? _page;
  String? _loadError;

  static bool _isSafeHttpUrl(String raw) {
    final uri = Uri.tryParse(raw.trim());
    return uri != null &&
        uri.scheme == 'https' &&
        uri.userInfo.isEmpty &&
        uri.host.isNotEmpty;
  }

  @override
  void initState() {
    super.initState();
    _currentUrl = widget.url;
    _init();
  }

  Future<void> _init() async {
    try {
      final data = await requireClientFrom(ref).copilotPayload(widget.jobId);
      if (!mounted) return;
      _payload = data;
      final target = (data['url'] as String? ?? '').trim();
      if (!_isSafeHttpUrl(target)) {
        setState(() {
          _loadError = 'This job does not have a valid web link.';
          _loadingPage = false;
        });
        return;
      }
      _currentUrl = target;
      _posting = target;
      final ctrl = WebViewController()
        ..setJavaScriptMode(JavaScriptMode.unrestricted)
        ..setNavigationDelegate(
          NavigationDelegate(
            onPageStarted: (url) {
              if (!mounted) return;
              setState(() {
                _navigation++;
                _page = null;
                _loadingPage = true;
                _currentUrl = url;
              });
            },
            onPageFinished: (url) async {
              if (!mounted) return;
              setState(() {
                _loadingPage = false;
                _currentUrl = url;
              });
              await _checkPage();
            },
            onNavigationRequest: (req) {
              if (_isSafeHttpUrl(req.url)) return NavigationDecision.navigate;
              return NavigationDecision.prevent;
            },
          ),
        );
      final platform = ctrl.platform;
      if (platform is AndroidWebViewController) {
        await platform.setOnShowFileSelector(
          (params) => _chooseDocument(ctrl, params),
        );
      }
      if (!mounted) return;
      setState(() => _controller = ctrl);
      await ctrl.loadRequest(Uri.parse(target));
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

  // A user tap opens Android's picker. Never attach vault files automatically.
  Future<List<String>> _chooseDocument(
    WebViewController ctrl,
    FileSelectorParams params,
  ) async {
    if (!mounted ||
        _loadingPage ||
        params.isCaptureEnabled ||
        params.mode == FileSelectorMode.save) {
      return [];
    }
    final turn = _navigation;
    try {
      final url = await ctrl.currentUrl() ?? '';
      if (!mounted || turn != _navigation || !sameCopilotSite(_posting, url)) {
        return [];
      }
      final probe = _payload?['probe_js'] as String? ?? '';
      if (probe.isEmpty) return [];
      final page = CopilotPage.decode(
        await ctrl.runJavaScriptReturningResult(probe),
      );
      if (!mounted ||
          turn != _navigation ||
          !(page.canFill || page.state == 'upload')) {
        return [];
      }
      final picked = await FilePicker.pickFiles(
        type: FileType.custom,
        allowedExtensions: ['pdf', 'doc', 'docx'],
      );
      final path = picked.singleOrNull?.path;
      if (path == null ||
          path.isEmpty ||
          !mounted ||
          turn != _navigation ||
          await ctrl.currentUrl() != url) {
        return [];
      }
      return [Uri.file(path).toString()];
    } catch (_) {
      return [];
    }
  }

  Future<void> _checkPage({bool userTap = false}) async {
    final ctrl = _controller;
    if (ctrl == null || _loadingPage) return;
    final expected = _page;
    final turn = ++_navigation;
    bool current() => mounted && _navigation == turn;
    setState(() => _filling = true);
    try {
      final url = await ctrl.currentUrl() ?? '';
      if (!current()) return;
      if (!sameCopilotSite(_posting, url)) {
        setState(() => _page = const CopilotPage('foreign'));
        return;
      }
      final probe = _payload?['probe_js'] as String? ?? '';
      final js = _payload?['js'] as String? ?? '';
      if (probe.isEmpty || js.isEmpty) {
        setState(() => _page = const CopilotPage('unavailable'));
        return;
      }
      var page = CopilotPage.decode(
        await ctrl.runJavaScriptReturningResult(probe),
      );
      if (!current()) return;
      if (userTap && expected != null) {
        final live = await ctrl.currentUrl();
        if (!current()) return;
        if (live != url) {
          setState(() => _page = null);
          return;
        }
        if (expected.canOpen &&
            page.canOpen &&
            expected.next == page.next &&
            sameCopilotSite(_posting, page.next!)) {
          await ctrl.loadRequest(Uri.parse(page.next!));
          return;
        }
        if (expected.canFill && page.canFill) {
          page = CopilotPage.decode(
            await ctrl.runJavaScriptReturningResult(js),
          );
        }
      }
      if (current()) setState(() => _page = page);
    } catch (_) {
      if (current()) setState(() => _page = const CopilotPage('empty'));
    } finally {
      if (current()) setState(() => _filling = false);
    }
  }

  Future<void> _markSubmitted() async {
    if (_submitting || _page?.canRecord != true) return;
    // A single-page site may have changed steps without a WebView navigation.
    await _checkPage();
    if (!mounted || _filling || _loadingPage || _page?.canRecord != true) {
      return;
    }
    final turn = _navigation;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Already submitted on the company site?'),
        content: const Text(
          'This only records your submission for receipt checking. It does not send an application.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Go back'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Yes, record it'),
          ),
        ],
      ),
    );
    if (!mounted || turn != _navigation || confirmed != true) return;
    setState(() => _submitting = true);
    try {
      final result = await requireClientFrom(ref).copilotMarkSubmitted(
        jobId: widget.jobId,
        taskId: (_payload?['task_id'] as num?)?.toInt() ?? widget.taskId,
      );
      if (!mounted) return;
      ref.invalidate(reviewProvider);
      ref.invalidate(funnelProvider);
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            result['already_applied'] == true
                ? 'Already recorded as applied.'
                : 'Recorded. Waiting for a matching confirmation email.',
          ),
        ),
      );
      Navigator.of(context).pop(true);
    } on ApiException catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(e.message)));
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
          if (_page != null)
            Container(
              width: double.infinity,
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 9),
              color: AppTheme.primarySoftOf(context),
              child: Semantics(
                liveRegion: true,
                child: Row(children: [
                  Icon(Icons.info_outline_rounded, size: 18, color: AppTheme.primaryTextOf(context)),
                  const SizedBox(width: 9),
                  Expanded(child: Text(
                    _page!.guidance,
                    style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w600, color: AppTheme.textOf(context)),
                  )),
                ]),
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
            border: Border(top: BorderSide(color: AppTheme.borderOf(context))),
          ),
          child: Row(
            children: [
              Expanded(
                child: FilledButton.icon(
                  key: const ValueKey('copilot-autofill-btn'),
                  onPressed:
                      _controller == null ||
                          _loadingPage ||
                          _filling ||
                          _submitting ||
                          _loadError != null
                      ? null
                      : () => _checkPage(userTap: true),
                  icon: _filling
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : Icon(
                          _page?.canOpen == true
                              ? Icons.arrow_forward_rounded
                              : _page?.canFill == true
                              ? Icons.auto_fix_high_rounded
                              : Icons.refresh_rounded,
                          size: 18,
                        ),
                  label: Text(_page?.action ?? 'Check page'),
                ),
              ),
              if (_page?.canRecord == true) ...[
                const SizedBox(width: 10),
                OutlinedButton.icon(
                  key: const ValueKey('copilot-submitted-btn'),
                  onPressed: _submitting || _filling || _loadingPage
                      ? null
                      : _markSubmitted,
                  icon: const Icon(
                    Icons.check_circle_outline_rounded,
                    size: 18,
                  ),
                  label: const Text('I submitted'),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}
