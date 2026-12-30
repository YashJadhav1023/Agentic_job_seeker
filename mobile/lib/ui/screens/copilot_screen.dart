import 'dart:async';
import 'dart:math' as math;

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';
import 'package:webview_flutter/webview_flutter.dart';
import 'package:webview_flutter_android/webview_flutter_android.dart';

import '../../api/client.dart';
import '../../copilot/copilot_session.dart';
import '../../copilot/resume_file.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/copilot_panel.dart';
import '../widgets/nextrole.dart';
import '../widgets/nr_glass.dart';
import '../widgets/review_widgets.dart' show reviewProvider;
import 'tool_run_screen.dart' show requireClientFrom;

/// In-app Android WebView Autofill Copilot.
///
/// Uses an employer WebView. The owner handles login and submission.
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
  bool _submitting = false;
  bool _picked = false;
  String _currentUrl = '';
  String? _loadError;
  late final CopilotSession _session = CopilotSession(
    jobId: widget.jobId,
    client: () => requireClientFrom(ref),
    browser: _WebViewBrowser(() => _controller!),
    resumeFile: CopilotResumeFile(() => requireClientFrom(ref).resumeFile()),
  );
  late final AppLifecycleListener _lifecycle;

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
    CopilotResumeFile.sweep();
    unawaited(_clearPicked());
    _session.addListener(_refresh);
    _lifecycle = AppLifecycleListener(
      onStateChange: (state) =>
          _session.active = state == AppLifecycleState.resumed,
    );
    _init();
  }

  @override
  void dispose() {
    _lifecycle.dispose();
    _session.removeListener(_refresh);
    _session.dispose();
    if (_picked) unawaited(_clearPicked());
    super.dispose();
  }

  /// The file picker copies the chosen file into the app's cache and leaves it there.
  static Future<void> _clearPicked() async {
    try {
      await FilePicker.clearTemporaryFiles();
    } catch (_) {
      // Nothing to clear on this platform. The next Copilot screen tries again.
    }
  }

  void _refresh() {
    if (mounted) setState(() {});
  }

  void _failed(String message) {
    if (!mounted) return;
    setState(() => _loadError = message);
  }

  Future<void> _init() async {
    try {
      final data = await requireClientFrom(ref).copilotPayload(widget.jobId);
      if (!mounted) return;
      _payload = data;
      final target = (data['url'] as String? ?? '').trim();
      if (!_isSafeHttpUrl(target)) {
        _failed('This job does not have a valid web link.');
        return;
      }
      _currentUrl = target;
      _session.start(data);
      final ctrl = WebViewController()
        ..setJavaScriptMode(JavaScriptMode.unrestricted)
        ..setNavigationDelegate(
          NavigationDelegate(
            onPageStarted: (url) {
              if (!mounted) return;
              _currentUrl = url;
              _session.pageStarted(url);
            },
            onPageFinished: (url) async {
              if (!mounted) return;
              _currentUrl = url;
              await _session.pageFinished(url);
            },
            onUrlChange: (change) {
              final url = change.url;
              if (!mounted || url == null) return;
              _currentUrl = url;
              _session.urlChanged(url);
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
          (params) => _chooseFile(ctrl, params),
        );
      }
      if (!mounted) return;
      setState(() => _controller = ctrl);
      await ctrl.loadRequest(Uri.parse(target));
    } on ApiException catch (e) {
      _failed(
        e.status == null
            ? 'The server did not answer. Check your connection and try again.'
            : e.message,
      );
    } catch (_) {
      _failed('The page could not be opened. Try again.');
    }
  }

  // The site opened its file chooser after the owner's tap. The saved resume
  // comes first; the phone's own files stay one tap away.
  Future<List<String>> _chooseFile(
    WebViewController ctrl,
    FileSelectorParams params,
  ) async {
    if (!mounted ||
        params.isCaptureEnabled ||
        params.mode == FileSelectorMode.save) {
      return [];
    }
    final visit = _session.visit;
    bool same() => mounted && visit == _session.visit;
    try {
      final url = await ctrl.currentUrl() ?? '';
      if (!await _session.mayChooseFile() || !same()) return [];
      if (acceptsPdf(params.acceptTypes) && !_session.resumeMissing) {
        if (!mounted) return [];
        final choice = await chooseCopilotFile(
          context,
          resumeName: _session.resumeName,
        );
        if (choice == null || !same()) return [];
        if (choice == CopilotFileChoice.saved) {
          final uri = await _savedResume();
          if (uri == null || !same() || await ctrl.currentUrl() != url) {
            return [];
          }
          _session.savedResumeChosen();
          return [uri];
        }
      }
      final picked = await FilePicker.pickFiles(
        type: FileType.custom,
        allowedExtensions: ['pdf', 'doc', 'docx'],
      );
      _picked = true;
      final path = picked.singleOrNull?.path;
      if (path == null ||
          path.isEmpty ||
          !same() ||
          await ctrl.currentUrl() != url) {
        return [];
      }
      return [Uri.file(path).toString()];
    } catch (_) {
      _session.say('The file could not be added. Try again.');
      return [];
    }
  }

  Future<String?> _savedResume() async {
    try {
      return await _session.resumeFile.tempUri();
    } on ApiException catch (e) {
      _session.say(
        e.status == 404
            ? 'No resume is saved yet. Upload it in the app first, or choose another file.'
            : 'Your saved resume could not be downloaded. Check your connection and try again.',
      );
      return null;
    }
  }

  Future<void> _markSubmitted() async {
    if (_submitting || _session.page?.canRecord != true) return;
    // A single-page site may have changed steps without a WebView navigation.
    await _session.check();
    if (!mounted ||
        _session.busy ||
        _session.loading ||
        _session.page?.canRecord != true) {
      return;
    }
    final visit = _session.visit;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        scrollable: true,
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
    if (!mounted || visit != _session.visit || confirmed != true) return;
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

  void _retry() {
    if (_loadError == null) return;
    setState(() => _loadError = null);
    _init();
  }

  @override
  Widget build(BuildContext context) {
    final page = _session.page;
    final idle = _controller != null && !_session.loading && !_submitting;
    final title = widget.title.isNotEmpty
        ? widget.title
        : '${_payload?['title'] ?? 'Apply on company site'}';
    final company = widget.company.isNotEmpty
        ? widget.company
        : '${_payload?['company'] ?? ''}';
    // The page belongs to someone else: solid bars and no light over it.
    return NrGlassScope(
      glass: false,
      child: Scaffold(
        appBar: AppBar(
          toolbarHeight: math.max(
            s64,
            MediaQuery.textScalerOf(context).scale(40) + s16,
          ),
          backgroundColor: NrColors.of(context).card,
          title: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                title,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: nrType(context, NrType.text, strong: true),
              ),
              if (company.isNotEmpty)
                Text(
                  company,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: nrType(context, NrType.small),
                ),
            ],
          ),
          actions: [
            NrIconButton(
              icon: 'external-link',
              tooltip: 'Open in Chrome',
              onPressed: _isSafeHttpUrl(_currentUrl) ? _openExternal : null,
            ),
            const SizedBox(width: s4),
          ],
        ),
        body: LayoutBuilder(
          builder: (context, box) => Column(
            children: [
              if (_session.loading && _loadError == null)
                const LinearProgressIndicator(minHeight: s4),
              // Half of the room at most, so the page is always there.
              CopilotPanel(session: _session, maxHeight: box.maxHeight * .5),
              Expanded(
                child: _loadError != null
                    ? SingleChildScrollView(
                        padding: const EdgeInsets.symmetric(horizontal: s16),
                        child: NrEmpty(
                          kind: NrIllustrationKind.disconnected,
                          title: 'This page did not open',
                          message: _loadError!,
                          actionLabel: 'Try again',
                          onAction: _retry,
                          secondary: _isSafeHttpUrl(_currentUrl)
                              ? NrButton(
                                  label: 'Open in Chrome',
                                  kind: NrButtonKind.plain,
                                  expand: false,
                                  onPressed: _openExternal,
                                )
                              : null,
                        ),
                      )
                    : _controller == null
                    ? const NrSkeletonList(rows: 5, leading: false)
                    : WebViewWidget(controller: _controller!),
              ),
            ],
          ),
        ),
        // With no page there is nothing to check: Try again is the action.
        bottomNavigationBar: _loadError != null
            ? null
            : ColoredBox(
                // No page behind its round corners.
                color: NrColors.of(context).card,
                child: NrActionBar(
                  child: LayoutBuilder(
                    builder: (context, constraints) {
                      final check = NrButton(
                        key: const ValueKey('copilot-autofill-btn'),
                        label: _session.action,
                        icon: page?.canOpen == true
                            ? 'arrow-right'
                            : _session.canAttachHere
                            ? 'file-text'
                            : page?.canFill == true
                            ? 'sparkles'
                            : 'refresh-cw',
                        busy: _session.busy,
                        onPressed: idle && !_session.busy ? _session.act : null,
                      );
                      if (page?.canRecord != true) return check;
                      final record = NrButton(
                        key: const ValueKey('copilot-submitted-btn'),
                        label: 'I submitted',
                        kind: NrButtonKind.plain,
                        busy: _submitting,
                        onPressed: idle && !_session.busy
                            ? _markSubmitted
                            : null,
                      );
                      final narrow =
                          constraints.maxWidth <
                          312 * MediaQuery.textScalerOf(context).scale(1);
                      return narrow
                          ? Column(
                              mainAxisSize: MainAxisSize.min,
                              children: [check, record],
                            )
                          : Row(
                              children: [
                                Expanded(flex: 3, child: check),
                                const SizedBox(width: s8),
                                Expanded(flex: 2, child: record),
                              ],
                            );
                    },
                  ),
                ),
              ),
      ),
    );
  }
}

/// True when a site's chooser takes a PDF, or does not say what it takes.
bool acceptsPdf(List<String> acceptTypes) {
  final types = [
    for (final group in acceptTypes)
      for (final type in group.toLowerCase().split(','))
        if (type.trim().isNotEmpty) type.trim(),
  ];
  return types.isEmpty ||
      types.any(
        const {
          '.pdf',
          'pdf',
          'application/pdf',
          'application/*',
          '*/*',
          '*',
        }.contains,
      );
}

class _WebViewBrowser implements CopilotBrowser {
  _WebViewBrowser(this._controller);
  final WebViewController Function() _controller;

  @override
  Future<String> currentUrl() async => await _controller().currentUrl() ?? '';

  @override
  Future<Object> run(String script) =>
      _controller().runJavaScriptReturningResult(script);

  @override
  Future<void> open(Uri url) => _controller().loadRequest(url);
}
