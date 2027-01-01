import 'package:agentic_job_seeker/native/fake_native_bridge.dart';
import 'package:agentic_job_seeker/native/native_bridge.dart';
import 'package:agentic_job_seeker/native/run_notice.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart'
    show runProgress;
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _Store implements SettingsStore {
  @override
  Future<ServerSettings> load() async =>
      const ServerSettings(baseUrl: 'https://server.test', token: 'x');
  @override
  Future<void> save(ServerSettings s) async {}
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  Map<String, dynamic> run({
    String id = 'apply-linkedin-20270101-090000-ab12',
    List<String> states = const ['applied', 'failed', 'running', 'queued'],
    bool practice = false,
  }) => {
    'run_id': id,
    'kind': 'apply-linkedin',
    'running': true,
    'dry_run': practice,
    'application_outcomes': [
      for (final state in states) {'state': state},
    ],
  };

  late FakeNativeBridge phone;
  late DateTime time;
  late RunNotice notice;
  setUp(() {
    phone = FakeNativeBridge();
    time = DateTime(2027, 1, 1, 9, 5);
    notice = RunNotice(phone, clock: () => time);
  });

  RunFacts facts(Map<String, dynamic> run, {String now = ''}) =>
      RunFacts.fromRun(run, title: 'Applying on LinkedIn', now: now);

  test('it says what the app says, and never what came of it', () async {
    final task = run();
    final state = await notice.heard(
      facts(task, now: 'Now: Tester at Example Ltd'),
    );
    expect(state, NoticeState.shown);
    final shown = phone.notice!;
    expect(shown.title, 'Applying on LinkedIn');
    expect(shown.live, '2 of 4 finished. Now: Tester at Example Ltd');
    expect(shown.seen, 'Last seen 9:05 AM: 2 of 4 finished');
    expect(shown.done! / shown.total!, runProgress(task));
    for (final words in [shown.live, shown.seen]) {
      expect(words.toLowerCase(), isNot(contains('applied')));
      expect(words.toLowerCase(), isNot(contains('sent')));
    }
  });

  test('without a count there is no number and no bar', () async {
    await notice.heard(facts(run(states: const [])));
    expect(phone.notice!.total, isNull);
    expect(phone.notice!.done, isNull);
    expect(phone.notice!.live, 'Running');
    expect(phone.notice!.seen, 'Last seen 9:05 AM');
  });

  test('practice says that nothing is sent', () async {
    await notice.heard(facts(run(practice: true)));
    expect(phone.notice!.live, startsWith('Practice, nothing is sent. '));
    expect(phone.notice!.seen, startsWith('Practice, nothing is sent. '));
  });

  test('a task that ended takes it away, without a last word', () async {
    await notice.heard(facts(run()));
    expect(await notice.heard(null), NoticeState.ended);
    expect(phone.notice, isNull);
    expect(phone.notices, hasLength(2));
    // Nothing more to ask of Android while nothing runs.
    await notice.heard(null);
    expect(phone.notices, hasLength(2));
  });

  test('the first answer removes what an earlier start left', () async {
    await notice.heard(null);
    expect(phone.notices, [null]);
  });

  test('a failed answer keeps it as old news, with the time left', () async {
    await notice.heard(facts(run()));
    time = time.add(const Duration(minutes: 4));
    await notice.notHeard();
    expect(phone.notice!.isLive, isFalse);
    expect(phone.notice!.seen, 'Last seen 9:05 AM: 2 of 4 finished');
    expect(phone.notice!.heardAt, DateTime(2027, 1, 1, 9, 5));
    expect(phone.notice!.stay, const Duration(minutes: 6));
    // More failures do not keep it longer.
    time = time.add(const Duration(minutes: 1));
    await notice.notHeard();
    expect(phone.notices, hasLength(2));
    // The server is back.
    await notice.heard(facts(run()));
    expect(phone.notice!.isLive, isTrue);
    expect(phone.notice!.stay, RunNotice.keepFor);
  });

  test('old news that comes too late is not shown', () async {
    await notice.heard(facts(run()));
    time = time.add(const Duration(minutes: 11));
    expect(await notice.notHeard(), NoticeState.ended);
    expect(phone.notice, isNull);
  });

  test('a failure before anything ran shows nothing', () async {
    expect(await notice.notHeard(), NoticeState.ended);
    expect(phone.notices, isEmpty);
  });

  test('equal facts are only sent again to keep it alive', () async {
    for (var i = 0; i < 13; i++) {
      await notice.heard(facts(run()));
      time = time.add(const Duration(seconds: 5));
    }
    expect(phone.notices, hasLength(2));
    await notice.heard(facts(run(states: const ['applied', 'running'])));
    expect(phone.notices, hasLength(3));
  });

  test('swiped away stays away for this task, not for the next', () async {
    await notice.heard(facts(run()));
    phone.swipe();
    time = time.add(const Duration(minutes: 2));
    expect(await notice.heard(facts(run())), NoticeState.swiped);
    expect(await notice.heard(facts(run())), NoticeState.swiped);
    expect(phone.notice, isNull);
    expect(
      await notice.heard(facts(run(id: 'apply-naukri-20270101-100000-cd34'))),
      NoticeState.shown,
    );
  });

  test('a phone that does not allow it is no error', () async {
    phone.allowed = false;
    expect(await notice.heard(facts(run())), NoticeState.off);
    expect(phone.notice, isNull);
  });

  test('disconnecting removes it', () async {
    final container = ProviderContainer(
      overrides: [
        nativeBridgeProvider.overrideWithValue(phone),
        settingsStoreProvider.overrideWithValue(_Store()),
      ],
    );
    addTearDown(container.dispose);
    container.listen(runNoticeProvider, (_, _) {});
    await container.read(settingsProvider.future);
    expect(container.read(clientProvider), isNotNull);
    await container.read(runNoticeProvider).heard(facts(run()));
    expect(phone.notice, isNotNull);
    expect(phone.forgotten, 0);
    await container
        .read(settingsProvider.notifier)
        .save(const ServerSettings());
    await container.pump();
    expect(phone.notice, isNull);
    expect(phone.forgotten, 1);
  });

  group('the channel', () {
    const channel = MethodChannel('nextrole/native');
    final messenger =
        TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    final calls = <MethodCall>[];
    Object? answer;
    setUp(() {
      calls.clear();
      answer = null;
      messenger.setMockMethodCallHandler(channel, (call) async {
        calls.add(call);
        if (answer is Exception) throw answer! as Exception;
        return answer;
      });
    });
    tearDown(() => messenger.setMockMethodCallHandler(channel, null));

    test('sends the names NativeBridge.kt reads', () async {
      answer = 'shown';
      final bridge = ChannelNativeBridge();
      final state = await RunNotice(
        bridge,
        clock: () => time,
      ).heard(facts(run()));
      expect(state, NoticeState.shown);
      expect(calls.single.method, 'showRun');
      expect(calls.single.arguments, {
        'run': 'apply-linkedin-20270101-090000-ab12',
        'title': 'Applying on LinkedIn',
        'live': '2 of 4 finished',
        'seen': 'Last seen 9:05 AM: 2 of 4 finished',
        'isLive': true,
        'done': 2,
        'total': 4,
        'canStop': true,
        'heardAt': time.millisecondsSinceEpoch,
        'stayMs': 600000,
      });
    });

    test('a tap is taken with its question', () async {
      answer = {'run': 'autopilot-1', 'stop': true};
      final tap = (await ChannelNativeBridge().takeTap())!;
      expect(tap.location, '/runs/autopilot-1');
      expect(tap.askStop, isTrue);
      answer = null;
      expect(await ChannelNativeBridge().takeTap(), isNull);
    });

    test('a phone that refuses, or no phone, breaks nothing', () async {
      final bridge = ChannelNativeBridge();
      answer = PlatformException(code: 'facts');
      expect(await notice.heard(facts(run())), NoticeState.shown);
      expect(
        await RunNotice(bridge).heard(facts(run())),
        NoticeState.unavailable,
      );
      expect(await bridge.privateFolder(), isNull);
      messenger.setMockMethodCallHandler(channel, null);
      await bridge.hideRun();
      expect(await bridge.takeTap(), isNull);
    });
  });
}
