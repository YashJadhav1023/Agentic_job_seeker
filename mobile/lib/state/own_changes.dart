import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show ProviderOrFamily;

import '../api/client.dart';
import '../models/answers.dart';
import '../models/job_fields.dart';
import '../ui/screens/recruiter_inbox_screen.dart' show recruiterInboxProvider;
import '../ui/widgets/review_widgets.dart' show reviewProvider;
import 'providers.dart';
import 'seen_answers.dart';

/// How a change may be shown before the server has answered.
enum ShownEarly {
  /// A switch of his own settings. It can be switched back.
  atOnce,

  /// Something goes away. It is held back for some seconds with Undo, and only
  /// then sent. It stays inside the app, so nobody waits for it.
  withUndo,

  /// Only the word "Saving", never the result.
  asSaving,
}

/// The app tried to show something early that it may not.
class NotShownEarly extends Error {
  NotShownEarly(this.what);
  final String what;
  @override
  String toString() =>
      'Wait for the server before showing this: $what. Only what stays inside '
      'the app and can be taken back may be shown early.';
}

/// Decides from the request itself, not from a name somebody gave it. What is
/// not in this list is refused: applying, sending, signing in, "it was sent",
/// automatic mode, practice mode, limits, start times, logins, documents.
ShownEarly shownEarly(String method, String path, Object? body) {
  final data = body is Map ? body : const {};
  bool only(Set<String> keys) => setEquals({...data.keys}, keys);
  final id = RegExp(r'^\d+$');

  if (method == 'POST' &&
      path == '/api/v1/review/actions' &&
      only({'action', 'job_ids'}) &&
      data['action'] == 'skip') {
    return ShownEarly.withUndo;
  }
  if (method == 'POST' &&
      path == '/api/v1/tools/attention_resolve' &&
      only({'id', 'status'}) &&
      data['status'] == 'skipped') {
    return ShownEarly.withUndo;
  }
  if (method == 'POST' &&
      path.startsWith('/api/v1/email_replies/') &&
      path.endsWith('/ignore') &&
      id.hasMatch(path.split('/')[4]) &&
      data.isEmpty) {
    return ShownEarly.withUndo;
  }
  if (method == 'DELETE' &&
      path.startsWith('/api/v1/form-questions/') &&
      id.hasMatch(path.split('/').last)) {
    return ShownEarly.withUndo;
  }
  if (method == 'PUT' &&
      path == '/api/v1/naukri-alerts' &&
      only({'enabled'}) &&
      data['enabled'] is bool) {
    return ShownEarly.atOnce;
  }
  if (method == 'PATCH' &&
      path == '/api/v1/profile' &&
      only({'answer_rules'})) {
    final rules = data['answer_rules'];
    final known = {for (final rule in StandingAnswer.values) rule.id};
    if (rules is Map &&
        rules.isNotEmpty &&
        rules.entries.every(
          (e) => known.contains(e.key) && (e.value == null || e.value is bool),
        )) {
      return ShownEarly.atOnce;
    }
  }
  if (method == 'POST' &&
      (path == '/api/v1/form-questions/answer' ||
          path == '/api/v1/form-questions/custom')) {
    return ShownEarly.asSaving;
  }
  throw NotShownEarly('$method $path');
}

/// One change of his own things.
@immutable
class OwnChange {
  /// For a request that has no name below. [shownEarly] decides about it.
  const OwnChange(
    this.method,
    this.path, {
    required this.about,
    required this.value,
    required this.send,
    this.body,
    this.before,
    this.refresh = const [],
  });

  /// Skip a job that waits for him. The server cannot bring a skipped job back,
  /// so the time to undo is before it is sent. Not for a job that is being
  /// applied to right now: use `reviewAction('skip', ...)` and wait.
  OwnChange.skipJob(int jobId)
    : this(
        'POST',
        '/api/v1/review/actions',
        body: {
          'action': 'skip',
          'job_ids': [jobId],
        },
        about: 'job:$jobId',
        value: 'skip',
        send: (client) async {
          final result = ReviewResult.of(
            await client.reviewAction('skip', [jobId]),
          );
          if (!result.done.contains(jobId)) {
            throw ApiException(
              result.why.isEmpty ? 'The job was not skipped.' : result.why,
            );
          }
          return '';
        },
        refresh: [reviewProvider, jobsProvider, jobProvider(jobId)],
      );

  /// The app gives up on this request. Only for one that waits for him.
  OwnChange.skipRequest(int attentionId)
    : this(
        'POST',
        '/api/v1/tools/attention_resolve',
        body: {'id': attentionId, 'status': 'skipped'},
        about: 'request:$attentionId',
        value: 'skip',
        send: (client) async {
          final result = await client.call('attention_resolve', {
            'id': attentionId,
            'status': 'skipped',
          });
          if (result.isError) {
            throw ApiException(
              result.error ?? 'This request could not be skipped.',
            );
          }
          return '';
        },
        refresh: [attentionProvider, runsProvider],
      );

  OwnChange.dismissReply(int replyId)
    : this(
        'POST',
        '/api/v1/email_replies/$replyId/ignore',
        about: 'reply:$replyId',
        value: 'ignored',
        send: (client) async {
          await client.ignoreReply(replyId);
          return '';
        },
        refresh: [recruiterInboxProvider],
      );

  /// Removes a question or a saved answer.
  OwnChange.removeQuestion(int questionId)
    : this(
        'DELETE',
        '/api/v1/form-questions/$questionId',
        about: 'question:$questionId',
        value: 'removed',
        send: (client) async {
          if (!await client.deleteFormQuestion(questionId)) {
            throw ApiException('The server did not remove it.');
          }
          return '';
        },
        refresh: [pendingQuestionsProvider, memoryVaultProvider],
      );

  OwnChange.naukriAlerts(bool on)
    : this(
        'PUT',
        '/api/v1/naukri-alerts',
        body: {'enabled': on},
        about: 'setting:naukri_alerts',
        value: on,
        before: !on,
        send: (client) async {
          await client.setNaukriAlerts(on);
          return '';
        },
        refresh: [statusProvider],
      );

  OwnChange.standingAnswer(
    StandingAnswer rule,
    StandingValue to, {
    required StandingValue from,
  }) : this(
         'PATCH',
         '/api/v1/profile',
         body: {
           'answer_rules': {rule.id: to.stored},
         },
         about: 'setting:answer_rules.${rule.id}',
         value: to,
         before: from,
         send: (client) async {
           await client.saveStandingAnswer(rule, to);
           return '';
         },
         refresh: [profileProvider, guidedQuestionsProvider],
       );

  /// Says "Saving" until the server has it. One that is too long is not sent.
  OwnChange.answerQuestion(
    int questionId,
    String answer, {
    String? country,
    AnswerLimit limit = const AnswerLimit(),
  }) : this(
         'POST',
         '/api/v1/form-questions/answer',
         body: {'id': questionId, 'answer': answer, 'country': ?country},
         about: 'question:$questionId',
         value: 'answered',
         send: (client) async {
           if (limit.problem(answer) case final problem?) {
             throw ApiException(problem, status: 422);
           }
           final result = await client.answerQuestion(
             questionId,
             answer,
             country: country,
           );
           if (!result.saved) {
             throw ApiException('The server did not save the answer.');
           }
           return result.declined ? answerStillOpen : '';
         },
         refresh: [
           pendingQuestionsProvider,
           memoryVaultProvider,
           reviewProvider,
         ],
       );

  final String method;
  final String path;
  final Object? body;

  /// What it changes, such as `job:12`. Two changes of the same thing are sent
  /// one after the other.
  final String about;

  /// How it is after this change.
  final Object? value;

  /// How it was, for a switch.
  final Object? before;

  /// Ends with something to tell him, or ''.
  final Future<String> Function(ApiClient client) send;

  /// What is asked again when the server has answered.
  final List<ProviderOrFamily> refresh;

  ShownEarly get early => shownEarly(method, path, body);
}

enum ChangeStep {
  /// Shown, not sent yet: he can still take it back.
  held,
  sending,

  /// The server has it. Shown until a list that was asked for later arrives.
  done,

  /// The server said no. The old state is back; show [ChangeState.message].
  refused,

  /// No answer. The old state is back and the lists are asked again.
  notConfirmed,
}

@immutable
class ChangeState {
  const ChangeState(
    this.change,
    this.step, {
    this.message = '',
    this.confirmedAfter = 0,
    this.turn = 0,
  });
  final OwnChange change;
  final ChangeStep step;

  /// The sentence of the server when it [failed]. With [ChangeStep.done]
  /// something more to tell him, or ''.
  final String message;

  /// Answers up to this number do not know about the change yet.
  final int confirmedAfter;
  final int turn;

  bool get open => step == ChangeStep.held || step == ChangeStep.sending;
  bool get failed =>
      step == ChangeStep.refused || step == ChangeStep.notConfirmed;

  /// Whether an answer with the number [order] has to be shown changed.
  bool coversAnswer(int order) =>
      open || step == ChangeStep.done && order <= confirmedAfter;
}

/// His changes that the lists do not show yet, by [OwnChange.about].
@immutable
class OwnChangeStates {
  const OwnChangeStates([this.all = const {}]);
  final Map<String, ChangeState> all;

  ChangeState? operator [](String about) => all[about];

  bool _gone(String about, int order) {
    final state = all[about];
    return state != null &&
        state.change.early == ShownEarly.withUndo &&
        state.coversAnswer(order);
  }

  /// What a switch shows: [server] is what the server said, in an answer with
  /// the number [order].
  T shown<T>(String about, T server, {int order = 0}) {
    final state = all[about];
    final value = state?.change.value;
    return state != null &&
            state.change.early == ShownEarly.atOnce &&
            state.coversAnswer(order) &&
            value is T
        ? value
        : server;
  }

  /// "Saving", for a button or a row. With the number of the list it stands in
  /// it stays until a list arrives that knows about the change.
  bool saving(String about, {int? order}) {
    final state = all[about];
    return state != null &&
        (state.step == ChangeStep.sending ||
            order != null &&
                state.step == ChangeStep.done &&
                state.coversAnswer(order));
  }

  List<Map<String, dynamic>> without(
    List<Map<String, dynamic>> rows,
    String what,
    int order,
  ) => all.isEmpty
      ? rows
      : [
          for (final row in rows)
            if (!_gone('$what:${row['id']}', order)) row,
        ];

  Map<String, dynamic> inJobList(Map<String, dynamic> data, int order) {
    final jobs = data['jobs'];
    if (all.isEmpty || jobs is! List) return data;
    final left = [
      for (final job in jobs)
        if (job is! Map || !_gone('job:${job['id']}', order)) job,
    ];
    final gone = jobs.length - left.length;
    final total = data['total'];
    return gone == 0
        ? data
        : {
            ...data,
            'jobs': left,
            if (total is int) 'total': total < gone ? 0 : total - gone,
          };
  }

  Map<String, dynamic> inReview(Map<String, dynamic> data, int order) {
    final items = data['items'];
    if (all.isEmpty || items is! List) return data;
    final counts = {...?(data['counts'] as Map?)?.cast<String, dynamic>()};
    final left = <Object?>[];
    for (final item in items) {
      if (item is Map && _gone('job:${item['job_id']}', order)) {
        final n = counts['${item['need']}'];
        if (n is int && n > 0) counts['${item['need']}'] = n - 1;
      } else {
        left.add(item);
      }
    }
    return left.length == items.length
        ? data
        : {...data, 'items': left, 'counts': counts};
  }

  Map<String, dynamic> inJob(Map<String, dynamic> job, int order) =>
      _gone('job:${job['id']}', order)
      ? ({
            ...job,
            'status': 'skip',
            'application_state': 'skip',
            'display': {
              'state': 'skipped',
              'label': 'Skipped',
              'action': 'view',
              'url': '',
            },
          }
          ..remove('undo')
          ..remove('retry')
          ..remove('stopped')
          ..remove('waiting_for'))
      : job;
}

/// The bar with Undo. There is one at a time; a new one ends the one before.
@immutable
class UndoOffer {
  const UndoOffer._({
    required this.id,
    required this.text,
    required this.button,
    required this.held,
    this.undoing = false,
    this.problem = '',
  });
  final int id;

  /// What happened, such as "Job skipped".
  final String text;
  final String button;

  /// It is not sent yet. With false the server has it and Undo asks the server
  /// to take it back.
  final bool held;
  final bool undoing;

  /// Why it could not be taken back.
  final String problem;
}

class UndoBar extends Notifier<UndoOffer?> {
  static const usualTime = Duration(seconds: 6);
  Timer? _timer;
  int _last = 0;
  Future<String> Function()? _undo;
  VoidCallback? _end;

  @override
  UndoOffer? build() {
    ref.watch(clientProvider);
    ref.onDispose(_forget);
    return null;
  }

  void _forget() {
    _timer?.cancel();
    _timer = null;
    _undo = null;
    _end = null;
  }

  /// [undo] returns why it could not be taken back, or ''. [end] runs when the
  /// time is over. [stays]: no time limit, for TalkBack and switch control.
  void _offer(
    String text, {
    required Future<String> Function() undo,
    required bool held,
    VoidCallback? end,
    String button = 'Undo',
    bool stays = false,
    Duration time = usualTime,
  }) {
    close();
    _undo = undo;
    _end = end;
    state = UndoOffer._(id: ++_last, text: text, button: button, held: held);
    if (!stays) _timer = Timer(time, close);
  }

  /// The time is over, the bar was swiped away or the app goes to the
  /// background. A held change is sent now.
  void close() {
    final end = _end;
    _forget();
    if (state != null) state = null;
    end?.call();
  }

  /// Takes it back. A second tap does nothing. Returns why it could not be taken
  /// back, or ''; the bar shows that too, unless another one came meanwhile.
  Future<String> undo() async {
    final offer = state, undo = _undo;
    if (offer == null || undo == null || offer.undoing) return '';
    _forget();
    final id = offer.id;
    UndoOffer step({bool undoing = false, String problem = ''}) => UndoOffer._(
      id: id,
      text: offer.text,
      button: offer.button,
      held: offer.held,
      undoing: undoing,
      problem: problem,
    );
    if (!offer.held) state = step(undoing: true);
    final problem = await undo();
    if (!ref.mounted || state?.id != id) return problem;
    if (problem.isEmpty) {
      state = null;
    } else {
      state = step(problem: problem);
      _timer = Timer(usualTime, close);
    }
    return problem;
  }
}

final undoBarProvider = NotifierProvider<UndoBar, UndoOffer?>(UndoBar.new);

final ownChangesProvider = NotifierProvider<OwnChanges, OwnChangeStates>(
  OwnChanges.new,
);

/// Shows his own changes at once and takes them back when the server refuses.
class OwnChanges extends Notifier<OwnChangeStates> with WidgetsBindingObserver {
  final _line = <String, Future<void>>{};

  /// What the server has for a thing that is being changed.
  final _confirmed = <String, Object?>{};
  int _turn = 0;
  int _server = 0;

  @override
  OwnChangeStates build() {
    // Another server knows nothing of these.
    ref.watch(clientProvider);
    _server++;
    _line.clear();
    _confirmed.clear();
    final binding = _binding();
    binding?.addObserver(this);
    ref.onDispose(() => binding?.removeObserver(this));
    return const OwnChangeStates();
  }

  static WidgetsBinding? _binding() {
    try {
      return WidgetsBinding.instance;
    } catch (_) {
      return null; // A test without an app.
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Android may end the app from here on: a skip he saw must not get lost.
    if (state == AppLifecycleState.hidden ||
        state == AppLifecycleState.paused ||
        state == AppLifecycleState.detached) {
      if (ref.mounted && ref.read(undoBarProvider)?.held == true) {
        ref.read(undoBarProvider.notifier).close();
      }
    }
  }

  void _put(String about, ChangeState? next) {
    final all = {...state.all}..remove(about);
    if (next != null) all[about] = next;
    while (all.length > 100) {
      final done = all.entries.where((e) => !e.value.open).firstOrNull;
      if (done == null) break;
      all.remove(done.key);
    }
    state = OwnChangeStates(Map.unmodifiable(all));
  }

  /// The message of a refused change was shown.
  void seen(String about) {
    if (state[about]?.failed == true) _put(about, null);
  }

  ApiClient _client() =>
      ref.read(clientProvider) ??
      (throw ApiException('Server not configured - open Settings'));

  /// Shows a switch in its new place, or "Saving", and sends it. Ends with the
  /// state it got: done, refused or not confirmed. With a newer tap on the same
  /// switch only the last one counts.
  ///
  /// [undoText]: also offers Undo, for a switch.
  Future<ChangeState> apply(OwnChange change, {String? undoText}) async {
    final early = change.early;
    if (early == ShownEarly.withUndo) {
      throw NotShownEarly('${change.about} without the time to undo it');
    }
    final client = _client();
    final about = change.about;
    final server = _server, turn = ++_turn;
    if (state[about]?.open != true) _confirmed[about] = change.before;
    _put(about, ChangeState(change, ChangeStep.sending, turn: turn));
    final before = _line[about] ?? Future.value();
    final end = Completer<void>();
    _line[about] = end.future;
    try {
      await before;
      if (!ref.mounted || server != _server) {
        return ChangeState(change, ChangeStep.notConfirmed, turn: turn);
      }
      final now = state[about];
      if (now == null || now.turn != turn) {
        // He tapped again meanwhile.
        return now ?? ChangeState(change, ChangeStep.done, turn: turn);
      }
      final result =
          early == ShownEarly.atOnce && _confirmed[about] == change.value
          ? _done(change, turn) // Back where it was: nothing to send.
          : await _send(client, change, turn, server);
      if (undoText != null &&
          result.step == ChangeStep.done &&
          early == ShownEarly.atOnce &&
          change.before != null &&
          server == _server &&
          state[about]?.turn == turn) {
        _offerSwitchBack(change, undoText);
      }
      return result;
    } finally {
      end.complete();
      if (identical(_line[about], end.future)) _line.remove(about);
    }
  }

  void _offerSwitchBack(OwnChange change, String text) => ref
      .read(undoBarProvider.notifier)
      ._offer(
        text,
        held: false,
        undo: () async {
          final back = switch ((change.value, change.before)) {
            (_, final bool on) when change.about == 'setting:naukri_alerts' =>
              OwnChange.naukriAlerts(on),
            (final StandingValue from, final StandingValue to) =>
              OwnChange.standingAnswer(
                StandingAnswer.values.firstWhere(
                  (rule) => change.about.endsWith('.${rule.id}'),
                ),
                to,
                from: from,
              ),
            _ => null,
          };
          if (back == null) return 'This cannot be taken back here.';
          final result = await apply(back);
          if (!result.failed) return '';
          if (ref.mounted) seen(change.about);
          return result.message;
        },
      );

  ChangeState _done(OwnChange change, int turn, [String message = '']) {
    final state = ChangeState(
      change,
      ChangeStep.done,
      message: message,
      turn: turn,
      confirmedAfter: ref.read(seenAnswersProvider).order,
    );
    _confirmed[change.about] = change.value;
    if (this.state[change.about]?.turn == turn) _put(change.about, state);
    return state;
  }

  Future<ChangeState> _send(
    ApiClient client,
    OwnChange change,
    int turn,
    int server,
  ) async {
    ChangeState result;
    var ended = false;
    try {
      final message = await change.send(client);
      if (!ref.mounted || server != _server) {
        return ChangeState(change, ChangeStep.done, turn: turn);
      }
      ended = true;
      result = _done(change, turn, message);
    } on ApiException catch (e) {
      result = ChangeState(
        change,
        e.maybeDone ? ChangeStep.notConfirmed : ChangeStep.refused,
        message: e.message,
        turn: turn,
      );
    } catch (_) {
      result = ChangeState(
        change,
        ChangeStep.notConfirmed,
        message: 'The server sent an answer the app does not understand. Check if it was done.',
        turn: turn,
      );
    }
    if (!ref.mounted || server != _server) return result;
    if (!ended) {
      // Unknown: no later tap may count as "back where it was".
      if (result.step == ChangeStep.notConfirmed) {
        _confirmed[change.about] = null;
      }
      if (state[change.about]?.turn == turn) _put(change.about, result);
    }
    // An answer that is on its way now was asked for before the change. Asking
    // again drops it.
    for (final list in change.refresh) {
      ref.invalidate(list);
    }
    return result;
  }

  /// Lets something go away at once, with time to take it back. Nothing is sent
  /// before the bar is closed, and the bar says so with [UndoOffer.held]. Only
  /// for what stays inside the app: everything else is refused.
  void hold(
    OwnChange change, {
    required String text,
    bool stays = false,
    Duration time = UndoBar.usualTime,
  }) {
    if (change.early != ShownEarly.withUndo) {
      throw NotShownEarly('${change.about} held back');
    }
    final client = _client();
    final about = change.about;
    if (state[about]?.open == true) return; // A second tap.
    final server = _server, turn = ++_turn;
    _put(about, ChangeState(change, ChangeStep.held, turn: turn));
    ref
        .read(undoBarProvider.notifier)
        ._offer(
          text,
          held: true,
          stays: stays,
          time: time,
          undo: () async {
            if (ref.mounted && state[about]?.turn == turn) _put(about, null);
            return '';
          },
          end: () {
            if (!ref.mounted ||
                server != _server ||
                state[about]?.turn != turn) {
              return;
            }
            _put(about, ChangeState(change, ChangeStep.sending, turn: turn));
            unawaited(_send(client, change, turn, server));
          },
        );
  }

  /// "It was sent" or "It was not sent" about an application the app is not
  /// sure of. It is sent at once and shown only when the server has it. Then
  /// the bar offers to take it back on the server.
  ///
  /// [taskId] is the try he looked at; the server wants it for "not sent".
  Future<ReviewResult> answerSent(
    int jobId, {
    required bool sent,
    int? taskId,
    bool stays = false,
  }) async {
    final client = _client();
    final server = _server;
    try {
      final result = ReviewResult.of(
        await client.reviewAction(sent ? 'mark_applied' : 'not_applied', [
          jobId,
        ], taskIds: taskId == null ? null : {'$jobId': taskId}),
      );
      if (ref.mounted && server == _server && result.done.contains(jobId)) {
        ref
            .read(undoBarProvider.notifier)
            ._offer(
              sent ? 'You marked it as applied' : 'You marked it as not sent',
              held: false,
              stays: stays,
              undo: () => undoAnswer(jobId),
            );
      }
      return result;
    } finally {
      if (ref.mounted && server == _server) _askAgainAbout(jobId);
    }
  }

  /// Takes back his last "applied" or "not sent" about a job, from the bar or
  /// from the button of `AnswerToUndo`. Returns why not, or ''.
  Future<String> undoAnswer(int jobId) async {
    final server = _server;
    try {
      final result = await _client().undoAnswers([jobId]);
      if (result.done.contains(jobId)) return '';
      return result.why.isEmpty
          ? 'The server did not take it back.'
          : result.why;
    } on ApiException catch (e) {
      return e.message;
    } finally {
      if (ref.mounted && server == _server) _askAgainAbout(jobId);
    }
  }

  void _askAgainAbout(int jobId) {
    ref
      ..invalidate(reviewProvider)
      ..invalidate(jobsProvider)
      ..invalidate(jobProvider(jobId))
      ..invalidate(statusProvider)
      ..invalidate(todayActivityProvider);
  }
}
