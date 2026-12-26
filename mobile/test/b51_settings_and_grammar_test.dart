import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/profile_screen.dart';

class _ScriptedStore implements SettingsStore {
  _ScriptedStore(this.script);

  /// One entry per load() call; the last entry repeats.
  final List<Future<ServerSettings> Function()> script;
  int calls = 0;

  @override
  Future<ServerSettings> load() {
    final i = calls < script.length ? calls : script.length - 1;
    calls++;
    return script[i]();
  }

  @override
  Future<void> save(ServerSettings s) async {}
}

ProviderContainer _container(SettingsStore store) {
  final c = ProviderContainer(
    overrides: [settingsStoreProvider.overrideWithValue(store)],
  );
  addTearDown(c.dispose);
  return c;
}

void main() {
  group('settings load retry', () {
    test('one transient storage exception is retried silently', () async {
      final store = _ScriptedStore([
        () async => throw StateError('keystore warming up'),
        () async => const ServerSettings(),
      ]);
      final c = _container(store);
      final s = await c.read(settingsProvider.future);
      expect(s, isA<ServerSettings>());
      expect(store.calls, 2);
    });

    test('persistent storage failure surfaces after a single retry', () async {
      final store = _ScriptedStore([
        () async => throw StateError('keystore locked'),
      ]);
      final c = _container(store);
      await expectLater(
        c.read(settingsProvider.future),
        throwsA(isA<StateError>()),
      );
      expect(store.calls, 2);
    });

    testWidgets('a slow first read times out then succeeds on retry', (
      tester,
    ) async {
      final hang = Completer<ServerSettings>();
      final store = _ScriptedStore([
        () => hang.future,
        () async => const ServerSettings(),
      ]);
      final c = _container(store);
      final sub = c.listen(settingsProvider, (_, _) {});
      await tester.pump(const Duration(seconds: 11));
      await tester.pump(const Duration(seconds: 1));
      expect(sub.read().hasError, isFalse);
      expect(sub.read().value, isA<ServerSettings>());
      expect(store.calls, 2);
    });

    testWidgets('a store that always hangs surfaces a timeout, not forever', (
      tester,
    ) async {
      final hang = Completer<ServerSettings>();
      final store = _ScriptedStore([() => hang.future]);
      final c = _container(store);
      final sub = c.listen(settingsProvider, (_, _) {});
      await tester.pump(const Duration(seconds: 30));
      expect(sub.read().hasError, isTrue);
      expect(sub.read().error, isA<TimeoutException>());
      expect(store.calls, 2);
    });

    testWidgets('disposing during backoff cancels the retry', (tester) async {
      final store = _ScriptedStore([
        () async => throw StateError('keystore warming up'),
      ]);
      final c = ProviderContainer(
        overrides: [settingsStoreProvider.overrideWithValue(store)],
      );
      c.listen(settingsProvider, (_, _) {});
      await tester.pump(const Duration(milliseconds: 10));
      c.dispose();
      await tester.pump(const Duration(seconds: 30));
      expect(store.calls, 1);
    });
  });

  group('resume experience wording', () {
    test('singular for 1 and 1.0', () {
      expect(resumeExperienceLabel('1', ''), 'Your resume shows about 1 year');
      expect(
        resumeExperienceLabel('1.0', ' (x)'),
        'Your resume shows about 1 year (x)',
      );
    });

    test('plural otherwise', () {
      expect(resumeExperienceLabel('2', ''), 'Your resume shows about 2 years');
      expect(
        resumeExperienceLabel('1.5', ''),
        'Your resume shows about 1.5 years',
      );
      expect(resumeExperienceLabel('0', ''), 'Your resume shows about 0 years');
    });
  });
}
