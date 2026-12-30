// ignore_for_file: depend_on_referenced_packages
import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/copilot_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:webview_flutter_platform_interface/webview_flutter_platform_interface.dart';

const _posting = 'https://careers.example.com/jobs/42';

class _Platform extends WebViewPlatform {
  late _Controller controller;
  late _Navigation navigation;

  @override
  PlatformWebViewController createPlatformWebViewController(
    PlatformWebViewControllerCreationParams params,
  ) => controller = _Controller(params);

  @override
  PlatformNavigationDelegate createPlatformNavigationDelegate(
    PlatformNavigationDelegateCreationParams params,
  ) => navigation = _Navigation(params);

  @override
  PlatformWebViewWidget createPlatformWebViewWidget(
    PlatformWebViewWidgetCreationParams params,
  ) => _View(params);
}

class _View extends PlatformWebViewWidget {
  _View(super.params) : super.implementation();
  @override
  Widget build(BuildContext context) => const SizedBox.expand();
}

class _Navigation extends PlatformNavigationDelegate {
  _Navigation(super.params) : super.implementation();
  PageEventCallback? started, finished;
  NavigationRequestCallback? request;
  UrlChangeCallback? moved;

  @override
  Future<void> setOnPageStarted(PageEventCallback f) async => started = f;
  @override
  Future<void> setOnPageFinished(PageEventCallback f) async => finished = f;
  @override
  Future<void> setOnNavigationRequest(NavigationRequestCallback f) async =>
      request = f;
  @override
  Future<void> setOnUrlChange(UrlChangeCallback f) async => moved = f;
}

class _Controller extends PlatformWebViewController {
  _Controller(super.params) : super.implementation();
  String url = '';
  final scripts = <String>[];

  @override
  Future<void> setJavaScriptMode(JavaScriptMode mode) async {}
  @override
  Future<void> setPlatformNavigationDelegate(
    PlatformNavigationDelegate handler,
  ) async {}
  @override
  Future<void> loadRequest(LoadRequestParams params) async =>
      url = '${params.uri}';
  @override
  Future<String?> currentUrl() async => url;
  @override
  Future<Object> runJavaScriptReturningResult(String script) async {
    scripts.add(script);
    return jsonEncode(
      jsonEncode({
        'state': 'form',
        'upload': false,
        if (script == 'FILL') ...{
          'filled': 9,
          'missing': 0,
          'questions': <Map>[],
          'resume': {'status': 'already_attached'},
        },
      }),
    );
  }
}

void main() {
  testWidgets('the screen fills only after a tap and shows the result', (
    tester,
  ) async {
    final platform = WebViewPlatform.instance = _Platform();
    // The loading bar never comes to rest, so no pumpAndSettle here.
    Future<void> settle() async {
      for (var i = 0; i < 10; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
    }

    final client = ApiClient(
      baseUrl: 'https://server.example',
      token: 't',
      httpClient: MockClient(
        (_) async => http.Response(
          jsonEncode({
            'url': _posting,
            'title': 'DevOps Engineer',
            'company': 'Example',
            'probe_js': 'PROBE',
            'js': 'FILL',
            'allowed_origins': ['https://careers.example.com'],
          }),
          200,
        ),
      ),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [clientProvider.overrideWithValue(client)],
        child: MaterialApp(
          theme: AppTheme.lightTheme,
          home: const CopilotScreen(jobId: 7, url: _posting),
        ),
      ),
    );
    await settle();
    final web = platform.controller;
    expect(web.url, _posting);
    platform.navigation.started!(_posting);
    platform.navigation.finished!(_posting);
    await settle();
    expect(web.scripts, ['PROBE']);
    expect(find.text('I submitted'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('copilot-autofill-btn')));
    await settle();
    expect(web.scripts, ['PROBE', 'PROBE', 'FILL']);
    // Nothing needs the owner, so the list waits for a tap.
    expect(find.text('Filled 9 fields'), findsNothing);
    await tester.tap(find.text('Everything we can fill is filled.'));
    await settle();
    expect(find.text('Filled 9 fields'), findsOneWidget);
    expect(find.text('Resume attached'), findsOneWidget);

    for (final (url, allowed) in [
      ('https://careers.example.com/next', true),
      ('http://careers.example.com/next', false),
      ('intent://open', false),
    ]) {
      expect(
        await platform.navigation.request!(
          NavigationRequest(url: url, isMainFrame: true),
        ),
        allowed ? NavigationDecision.navigate : NavigationDecision.prevent,
      );
    }
    await tester.pumpWidget(const SizedBox());
  });
}
