import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api/client.dart';
import '../models/job_fields.dart';
import 'last_known_store.dart';
import 'providers.dart';
import 'seen_answers.dart';

/// Gets Jobs, Questions and the next job ready before they are opened. Watch it
/// once, where the tabs are built:
///
///     ref.watch(fetchAheadProvider);
///
/// It never builds anything again. It asks only after the server has just
/// answered well, one thing at a time, at most every two minutes and [_most]
/// times an hour, and not while the app is in the background. After an error it
/// waits longer each time. What it gets only waits in memory and on the phone
/// until a page shows it.
final fetchAheadProvider = Provider<FetchAhead>((ref) {
  final client = ref.watch(clientProvider);
  final ahead = FetchAhead._(
    client,
    ref.watch(seenAnswersProvider),
    ref.watch(clockProvider),
  );
  if (client != null) {
    ref.listen(statusProvider, (_, status) => ahead._status(status));
  }
  ref.onDispose(() => ahead._over = true);
  return ahead;
});

class FetchAhead {
  FetchAhead._(this._client, this._seen, this._clock);
  final ApiClient? _client;
  final SeenAnswers _seen;
  final DateTime Function() _clock;

  static const every = Duration(minutes: 2);
  static const _longest = Duration(minutes: 16);
  static const _most = 60;

  final _asked = <DateTime>[];
  Duration _wait = every;
  DateTime? _notBefore;
  bool _healthy = false;
  bool _busy = false;
  bool _over = false;

  void _status(AsyncValue<Object?> status) {
    if (status.isLoading) return;
    _healthy = !status.hasError && status.hasValue;
    if (_healthy) unawaited(_round());
  }

  bool get _mayAsk {
    final now = _clock();
    _asked.removeWhere((at) => now.difference(at) > const Duration(hours: 1));
    return !_over &&
        !_seen.closed &&
        _healthy &&
        _client != null &&
        _asked.length < _most &&
        _inFront;
  }

  static bool get _inFront {
    try {
      final state = WidgetsBinding.instance.lifecycleState;
      return state == null || state == AppLifecycleState.resumed;
    } catch (_) {
      return true; // A test without an app.
    }
  }

  /// Seen so short ago that asking again brings nothing.
  bool _fresh(String slot) {
    final at = _seen[slot]?.at;
    return at != null && _clock().difference(at).abs() < every;
  }

  Future<void> _round() async {
    final now = _clock();
    if (_busy || !_mayAsk || (_notBefore?.isAfter(now) ?? false)) return;
    _notBefore = now.add(_wait);
    _busy = true;
    try {
      await _get(questionsSlot, KeptAnswer.questions, '', loadOpenQuestions);
      await _get(
        jobsSlot(firstJobsFilter),
        KeptAnswer.jobs,
        jobsVariant(firstJobsFilter),
        (client) => loadJobs(client, firstJobsFilter),
      );
      final list = _seen[jobsSlot(firstJobsFilter)]?.value;
      final jobs = list is Map ? list['jobs'] : null;
      final next = jobs is List && jobs.isNotEmpty ? jobs.first : null;
      if (next is Map<String, dynamic>) {
        if (jobIdOf(next) case final id?) await _job(id);
      }
      _wait = every;
    } catch (_) {
      // The page itself says what is wrong when he opens it.
      _slowDown();
    } finally {
      _busy = false;
    }
  }

  void _slowDown() {
    _healthy = false;
    _wait = _wait * 2 > _longest ? _longest : _wait * 2;
    _notBefore = _clock().add(_wait);
  }

  /// The job after the one he is looking at.
  Future<void> nextJob(int id) async {
    if (_busy || !_mayAsk) return;
    _busy = true;
    try {
      await _job(id);
    } catch (_) {
      _slowDown();
    } finally {
      _busy = false;
    }
  }

  Future<void> _job(int id) => _get(
    'job:$id',
    KeptAnswer.job,
    '$id',
    (client) async => await client.job(id) ?? const <String, dynamic>{},
  );

  Future<void> _get(
    String slot,
    KeptAnswer keep,
    String variant,
    Future<Object> Function(ApiClient client) load,
  ) async {
    if (!_mayAsk || _fresh(slot)) return;
    _asked.add(_clock());
    final asked = _seen.ask();
    final answer = await load(_client!);
    // With another server connected meanwhile [SeenAnswers] drops it.
    _seen.look(slot, answer, keep: keep, variant: variant, asked: asked);
  }
}
