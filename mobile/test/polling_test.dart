import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/home_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/attention_banner.dart';
import 'package:agentic_job_seeker/ui/widgets/polling_helper.dart';
import 'package:agentic_job_seeker/ui/widgets/queue_banner.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  test('AdaptivePoller switches 6s <-> 30s and pauses in background', () {
    var polls = 0;
    final poller = AdaptivePoller(onPoll: () => polls++);
    expect(poller.interval, const Duration(seconds: 30));

    poller.setActive(true);
    expect(poller.interval, const Duration(seconds: 6));

    poller.setActive(false);
    expect(poller.interval, const Duration(seconds: 30));

    poller.handleLifecycle(AppLifecycleState.paused);
    expect(poller.isPaused, isTrue);
    expect(polls, 0);

    poller.handleLifecycle(AppLifecycleState.resumed);
    expect(poller.isPaused, isFalse);
    expect(polls, 1);

    poller.dispose();
  });

  testWidgets('QueueBanner polls at 6s when active, 30s when idle, pauses in background', (tester) async {
    var queueCalls = 0;
    var active = true;

    final client = ApiClient(
      baseUrl: 'https://jobs.example.com',
      token: 'x' * 40,
      httpClient: MockClient((req) async {
        if (req.url.path == '/api/v1/queue') {
          queueCalls++;
          return http.Response(
            jsonEncode({
              'max_parallel': 6,
              'running': active ? [{'run_id': 'r1', 'kind': 'career'}] : [],
              'queued': [],
            }),
            200,
          );
        }
        return http.Response('{}', 200);
      }),
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(client),
        ],
        child: const MaterialApp(
          home: Scaffold(body: QueueBanner()),
        ),
      ),
    );
    await tester.pump();
    expect(queueCalls, 1);

    // Active run: polls at 6s
    await tester.pump(const Duration(seconds: 6));
    await tester.pump();
    expect(queueCalls, 2);

    // Become idle
    active = false;
    await tester.pump(const Duration(seconds: 6));
    await tester.pump();
    expect(queueCalls, 3);

    // Now idle: should NOT poll at 6s, 12s, 18s, 24s
    await tester.pump(const Duration(seconds: 24));
    await tester.pump();
    expect(queueCalls, 3);

    // At 30s idle: polls once
    await tester.pump(const Duration(seconds: 6));
    await tester.pump();
    expect(queueCalls, 4);

    // Pause in background: nothing polls even after 60s
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
    await tester.pump(const Duration(seconds: 60));
    await tester.pump();
    expect(queueCalls, 4);

    // Resume: immediate refresh
    active = true;
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump();
    await tester.pump();
    expect(queueCalls, 5);

    // Back to 6s when active
    await tester.pump(const Duration(seconds: 6));
    await tester.pump();
    expect(queueCalls, 6);

    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('AttentionBanner polls at 6s when pending, 30s when empty, pauses in background', (tester) async {
    var attentionCalls = 0;
    var pending = false;

    final client = ApiClient(
      baseUrl: 'https://jobs.example.com',
      token: 'x' * 40,
      httpClient: MockClient((req) async {
        if (req.url.path == '/api/v1/tools/attention_list') {
          attentionCalls++;
          return http.Response(
            jsonEncode({
              'tool': 'attention_list',
              'is_error': false,
              'result': {
                'requests': pending
                    ? [
                        {
                          'id': 1,
                          'kind': 'otp',
                          'site': 'Example',
                          'job': 'Eng',
                          'needs_value': true,
                          'reason': 'Code',
                          'open_url': '',
                          'minutes_left': 5,
                        }
                      ]
                    : [],
              },
            }),
            200,
          );
        }
        return http.Response('{}', 200);
      }),
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(client),
        ],
        child: const MaterialApp(
          home: Scaffold(body: SingleChildScrollView(child: AttentionBanner())),
        ),
      ),
    );
    await tester.pump();
    expect(attentionCalls, 1);

    // Idle: no poll at 6s
    await tester.pump(const Duration(seconds: 6));
    await tester.pump();
    expect(attentionCalls, 1);

    // Poll at 30s
    pending = true;
    await tester.pump(const Duration(seconds: 24));
    await tester.pump();
    await tester.pump();
    expect(attentionCalls, 2);

    // Now pending: polls at 6s
    await tester.pump(const Duration(seconds: 6));
    await tester.pump();
    await tester.pump();
    expect(attentionCalls, 3);

    // Pause
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
    await tester.pump(const Duration(seconds: 60));
    await tester.pump();
    expect(attentionCalls, 3);

    // Resume: immediate refresh
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump();
    await tester.pump();
    expect(attentionCalls, 4);

    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('HomeScreen polls runs at 6s while active, status only when idle or on resume, pauses in background', (tester) async {
    var statusCalls = 0;
    var runsCalls = 0;
    var hasActive = false;

    final client = ApiClient(
      baseUrl: 'https://jobs.example.com',
      token: 'x' * 40,
      httpClient: MockClient((req) async {
        if (req.url.path == '/api/v1/tools/hub_status') {
          statusCalls++;
          return http.Response(
            jsonEncode({
              'tool': 'hub_status',
              'is_error': false,
              'result': {
                'candidate': 'Test User',
                'target_ctc': {'min': 10, 'expected': 15},
                'locations': ['Bengaluru'],
                'keywords': ['python'],
                'dry_run_default': true,
                'real_actions_allowed': true,
                'real_actions_blocked_reason': '',
                'missing_profile_fields': [],
                'credentials': {},
                'key_cooldowns': {},
                'resume': {'present': false},
                'llm': {'configured': false},
                'scheduler': {'enabled': false},
                'backup': null,
                'send_window': '',
                'runs': {'running': hasActive ? ['r1'] : [], 'max_parallel': 6, 'queued': []},
                'login_sessions_saved': {},
                'chromium_installed': true,
                'chromium_error': '',
                'autopilot': {'stopped': false, 'cooldowns': {}},
                'today': {'applications': 0, 'emails_sent': 0, 'caps': {'applications': 20, 'emails': 10}},
              },
            }),
            200,
          );
        }
        if (req.url.path == '/api/v1/runs') {
          runsCalls++;
          return http.Response(
            jsonEncode({
              'runs': hasActive
                  ? [
                      {'run_id': 'r1', 'kind': 'career', 'running': true, 'state': 'running', 'started': '2026-12-16T10:00:00Z'}
                    ]
                  : [],
            }),
            200,
          );
        }
        if (req.url.path == '/api/v1/queue') {
          return http.Response(jsonEncode({'max_parallel': 6, 'running': [], 'queued': []}), 200);
        }
        if (req.url.path == '/api/v1/tools/attention_list') {
          return http.Response(jsonEncode({'tool': 'attention_list', 'is_error': false, 'result': {'requests': []}}), 200);
        }
        return http.Response('{}', 200);
      }),
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          clientProvider.overrideWithValue(client),
        ],
        child: const MaterialApp(home: HomeScreen()),
      ),
    );
    await tester.pump();
    await tester.pump();
    expect(statusCalls, 1);
    expect(runsCalls, 1);

    // Idle: no poll at 6s
    await tester.pump(const Duration(seconds: 6));
    await tester.pump();
    expect(statusCalls, 1);
    expect(runsCalls, 1);

    // Idle tick at 30s: status and runs each refresh once
    hasActive = true;
    await tester.pump(const Duration(seconds: 24));
    await tester.pump();
    await tester.pump();
    expect(statusCalls, 2);
    expect(runsCalls, 2);

    // Now active: runs poll at 6s, status does not
    await tester.pump(const Duration(seconds: 6));
    await tester.pump();
    await tester.pump(const Duration(seconds: 6));
    await tester.pump();
    expect(runsCalls, 4);
    expect(statusCalls, 2);

    // Pause
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
    await tester.pump(const Duration(seconds: 60));
    await tester.pump();
    expect(runsCalls, 4);
    expect(statusCalls, 2);

    // Resume: immediate refresh of both
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump();
    expect(runsCalls, 5);
    expect(statusCalls, 3);

    // The run ends: the runs list is the live source, so the poller goes idle and the status is refreshed once,
    // even though the old status snapshot still listed the run as running.
    hasActive = false;
    await tester.pump(const Duration(seconds: 6));
    await tester.pump();
    await tester.pump();
    expect(runsCalls, 6);
    expect(statusCalls, 4);

    // Idle again: nothing polls at 6 s.
    await tester.pump(const Duration(seconds: 6));
    await tester.pump();
    expect(runsCalls, 6);
    expect(statusCalls, 4);

    // ... and the idle tick (30 s after it went idle) refreshes both.
    await tester.pump(const Duration(seconds: 24));
    await tester.pump();
    await tester.pump();
    expect(runsCalls, 7);
    expect(statusCalls, 5);

    await tester.pumpWidget(const SizedBox());
  });
}
