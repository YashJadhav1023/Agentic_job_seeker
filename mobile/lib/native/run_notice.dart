import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../state/providers.dart' show clientProvider;
import '../ui/widgets/nr_kit.dart' show nrTime;
import 'native_bridge.dart';

/// The facts of the running task, for the notification and the pill alike.
/// There is no field for a result on purpose: only the task page, with its
/// proof, says what was applied or sent.
@immutable
class RunFacts {
  const RunFacts({
    required this.runId,
    required this.title,
    this.now = '',
    this.done,
    this.total,
    this.practice = false,
    this.canStop = true,
  });

  /// From a run of `/api/v1/runs`. [title] and [now] are the words the app
  /// shows for it, so both places say the same. The count is the one of
  /// `runProgress`: jobs that no longer wait or run.
  factory RunFacts.fromRun(
    Map<String, dynamic> run, {
    required String title,
    String now = '',
    bool canStop = true,
  }) {
    final jobs = [
      for (final job in run['application_outcomes'] as List? ?? const [])
        if (job is Map) job,
    ];
    return RunFacts(
      runId: '${run['run_id'] ?? ''}',
      title: title,
      now: now,
      total: jobs.isEmpty ? null : jobs.length,
      done: jobs.isEmpty
          ? null
          : jobs
                .where((j) => !const {'queued', 'running'}.contains(j['state']))
                .length,
      practice: run['dry_run'] == true,
      canStop: canStop,
    );
  }

  final String runId;

  /// "Applying on LinkedIn".
  final String title;

  /// What it does at this moment: "Now: Tester at Example Ltd".
  final String now;
  final int? done;
  final int? total;
  final bool practice;
  final bool canStop;

  /// "4 of 10 finished", or empty when the server gave no count.
  String get count => done == null || total == null || total! <= 0
      ? ''
      : '$done of $total finished';

  @override
  bool operator ==(Object other) =>
      other is RunFacts &&
      other.runId == runId &&
      other.title == title &&
      other.now == now &&
      other.done == done &&
      other.total == total &&
      other.practice == practice &&
      other.canStop == canStop;
  @override
  int get hashCode =>
      Object.hash(runId, title, now, done, total, practice, canStop);
}

/// Keeps the notification equal to what the server last said. Call [heard]
/// after every answer about the tasks and [notHeard] when one failed.
class RunNotice {
  RunNotice(this._bridge, {DateTime Function()? clock})
    : _clock = clock ?? DateTime.now;

  /// Without news for this long it goes away by itself. The server sends no
  /// progress to a closed app, so it cannot know more.
  static const keepFor = Duration(minutes: 10);

  /// Equal facts are only sent again to start [keepFor] anew.
  static const _renewAfter = Duration(minutes: 1);

  final NativeBridge _bridge;
  final DateTime Function() _clock;

  RunFacts? _facts;
  DateTime? _heardAt;
  DateTime? _sentAt;
  bool _live = false;
  NoticeState _state = NoticeState.ended;

  /// False until the first answer: a notification of an earlier start may
  /// still be there.
  bool _gone = false;

  /// An answer of the server. Null: nothing runs now, so nothing is shown.
  /// There is no last word about the result.
  Future<NoticeState> heard(RunFacts? facts) async {
    final now = _clock();
    if (facts == null || facts.runId.isEmpty) {
      if (!_gone) await _clear();
      return NoticeState.ended;
    }
    final sent = _sentAt;
    final same = _live && facts == _facts && sent != null;
    _facts = facts;
    _heardAt = now;
    _live = true;
    if (same && now.difference(sent).abs() < _renewAfter) {
      return _state;
    }
    return _send(now);
  }

  /// The server did not answer. The notification stays, as old news.
  Future<NoticeState> notHeard() async {
    if (_facts == null) return NoticeState.ended;
    if (!_live) return _state;
    _live = false;
    return _send(_clock());
  }

  /// Disconnected, or another server.
  Future<void> disconnected() => _clear(forget: true);

  Future<void> _clear({bool forget = false}) {
    _facts = _heardAt = _sentAt = null;
    _live = false;
    _gone = true;
    return _bridge.hideRun(forget: forget);
  }

  Future<NoticeState> _send(DateTime now) async {
    final facts = _facts!;
    final heardAt = _heardAt!;
    _sentAt = now;
    _gone = false;
    final time = nrTime(heardAt.toIso8601String());
    final count = facts.count;
    final practice = facts.practice ? 'Practice, nothing is sent. ' : '';
    final live = [
      if (count.isNotEmpty) count,
      if (facts.now.trim().isNotEmpty) facts.now.trim(),
    ].join('. ');
    return _state = await _bridge.showRun(
      NoticeFacts(
        runId: facts.runId,
        title: facts.title,
        live: '$practice${live.isEmpty ? 'Running' : live}',
        seen: '${practice}Last seen $time${count.isEmpty ? '' : ': $count'}',
        isLive: _live,
        done: facts.done,
        total: facts.total,
        canStop: facts.canStop,
        heardAt: heardAt,
        stay: keepFor - now.difference(heardAt),
      ),
    );
  }
}

/// Removes the notification by itself when the app disconnects or changes the
/// server. Read it once when the app starts, so this works from then on.
final runNoticeProvider = Provider<RunNotice>((ref) {
  final notice = RunNotice(ref.watch(nativeBridgeProvider));
  ref.listen(clientProvider, (before, next) {
    if (before != null && !identical(before, next)) {
      unawaited(notice.disconnected());
    }
  });
  return notice;
});
