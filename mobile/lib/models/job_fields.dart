import 'read.dart';

/// The id of a job, in a row of the job list or of the review list.
int? jobIdOf(Map<String, dynamic> job) =>
    readInt(job['job_id']) ?? readInt(job['id']);

enum WaitKind {
  yourSignIn('your_sign_in', needsOwner: true),
  yourCheck('your_check', needsOwner: true),
  yourCode('your_code', needsOwner: true),
  yourAnswer('your_answer', needsOwner: true),
  yourChoice('your_choice', needsOwner: true),
  queue('queue'),
  otherJob('other_job'),
  starting('starting'),
  pause('pause'),

  /// A newer server knows more kinds. The text still says what it is.
  other('');

  const WaitKind(this.id, {this.needsOwner = false});
  final String id;

  /// Nothing goes on before the owner does something.
  final bool needsOwner;

  static WaitKind of(Object? raw) => values.firstWhere(
    (kind) => kind.id == readText(raw) && kind.id.isNotEmpty,
    orElse: () => other,
  );
}

/// What a job waits for (`waiting_for`). Show [text] as it is.
class WaitingFor {
  const WaitingFor({
    required this.kind,
    required this.text,
    this.jobId,
    this.position,
    this.attentionId,
  });
  final WaitKind kind;
  final String text;

  /// The job that is being done first, with [WaitKind.otherJob].
  final int? jobId;
  final int? position;

  /// The open request, with a sign-in, a check, a code or an answer.
  final int? attentionId;

  /// Null when the job waits for nothing, or with an older server.
  static WaitingFor? of(Map<String, dynamic> job) {
    final raw = readMap(job['waiting_for']);
    final text = readText(raw?['text']);
    if (raw == null || text.isEmpty) return null;
    return WaitingFor(
      kind: WaitKind.of(raw['kind']),
      text: text,
      jobId: readInt(raw['job_id']),
      position: readInt(raw['position']),
      attentionId: readInt(raw['attention_id']),
    );
  }
}

/// Whether a stopped job can be tried again, from `retry`, `stopped` and
/// `retry_blocked_reason`.
class RetryState {
  const RetryState({
    required this.offer,
    this.automatic = false,
    this.text = '',
    this.after,
    this.known = true,
  });

  /// Show a Retry button. It is never shown with false.
  final bool offer;

  /// The server tries again by itself.
  final bool automatic;

  /// Why there is no button, or what happens next. Can be empty.
  final String text;

  /// Until then a retry is refused. The button comes back after it.
  final DateTime? after;

  /// False: an older server says nothing about it, so the rules the app had
  /// before decide. [offer] is then true.
  final bool known;

  static RetryState of(Map<String, dynamic> job, {DateTime? now}) {
    final blocked = readText(job['retry_blocked_reason']);
    final after = DateTime.tryParse(readText(job['retry_after']))?.toLocal();
    if (blocked.isNotEmpty) {
      final over =
          after != null && !after.isAfter((now ?? DateTime.now()).toLocal());
      return RetryState(offer: over, text: over ? '' : blocked, after: after);
    }
    final retry = readMap(job['retry']);
    if (retry != null) {
      return RetryState(
        offer: retry['possible'] == true,
        automatic: retry['automatic'] == true,
        text: readText(retry['text']),
      );
    }
    final stopped = StopNote.of(job);
    if (stopped != null) {
      return RetryState(
        offer: stopped.options.contains(StopOption.retry),
        text: stopped.retryBlocked,
      );
    }
    return const RetryState(offer: true, known: false);
  }
}

enum OwnerAnswer { applied, notSent }

/// The owner's last answer about a job that can still be taken back (`undo`).
class AnswerToUndo {
  const AnswerToUndo({
    required this.answer,
    required this.label,
    required this.at,
  });
  final OwnerAnswer answer;

  /// The words of the button, from the server.
  final String label;
  final DateTime? at;

  /// Null: there is nothing to take back, so there is no button.
  static AnswerToUndo? of(Map<String, dynamic> job) {
    final raw = readMap(job['undo']);
    if (raw == null) return null;
    final answer = switch (readText(raw['action'])) {
      'applied' => OwnerAnswer.applied,
      'not_sent' => OwnerAnswer.notSent,
      _ => null,
    };
    if (answer == null) return null;
    final label = readText(raw['label']);
    return AnswerToUndo(
      answer: answer,
      label: label.isNotEmpty
          ? label
          : answer == OwnerAnswer.applied
          ? 'Undo "applied"'
          : 'Undo "not sent"',
      at: DateTime.tryParse(readText(raw['at']))?.toLocal(),
    );
  }
}

/// What the owner can do with a job that stopped after his answers. The server
/// gives them in the order to show.
enum StopOption {
  retry('retry', 'Retry', 'retry'),
  openOnPhone('open_on_phone', 'Open on this phone', null),
  skip('skip', 'Skip this job', 'skip'),
  sent('sent', 'It was sent', 'mark_applied'),
  notSent('not_sent', 'It was not sent', 'not_applied');

  const StopOption(this.id, this.label, this.reviewAction);
  final String id;
  final String label;

  /// The action for `ApiClient.reviewAction`. Null: opens [pageOnPhone].
  final String? reviewAction;
}

/// A job that stopped although the owner answered (`stopped`).
class StopNote {
  const StopNote({
    required this.answered,
    required this.answersKept,
    required this.siteWords,
    required this.what,
    required this.surelyNotSent,
    required this.options,
    required this.retryBlocked,
  });

  /// How many answers he gave in this try.
  final int answered;

  /// False when one of them was an ID number: that is never stored.
  final bool answersKept;

  /// The exact words of the site. Empty when it said nothing.
  final String siteWords;
  final String what;

  /// False: it may have been sent. Never call that "not sent".
  final bool surelyNotSent;
  final List<StopOption> options;

  /// Why there is no Retry. Empty when there is one.
  final String retryBlocked;

  static StopNote? of(Map<String, dynamic> job) {
    final raw = readMap(job['stopped']);
    if (raw == null) return null;
    final what = readText(raw['what']);
    return StopNote(
      answered: readInt(raw['answered']) ?? 0,
      answersKept: raw['answers_kept'] == true,
      siteWords: readText(raw['site_words']),
      what: what.isEmpty ? 'The application stopped.' : what,
      surelyNotSent: readText(raw['sent']) == 'no',
      options: [
        for (final id in readTexts(raw['options']))
          ...StopOption.values.where((option) => option.id == id),
      ],
      retryBlocked: readText(raw['retry_blocked']),
    );
  }
}

/// The address for "Open on this phone", best first. Empty when there is none.
String pageOnPhone(Map<String, dynamic> job) => [
  for (final key in const ['handoff_url', 'apply_url', 'url'])
    readText(job[key]),
].firstWhere((url) => url.startsWith(RegExp('https?://')), orElse: () => '');

class OtherJob {
  const OtherJob({
    required this.jobId,
    required this.title,
    required this.company,
  });
  final int? jobId;
  final String title;
  final String company;

  String get name => company.isEmpty ? title : '$title at $company';
}

/// A mail that is probably the receipt of a job (`maybe_receipt`).
class OfferedReceipt {
  const OfferedReceipt({
    required this.from,
    required this.subject,
    required this.at,
    this.also = const [],
  });
  final String from;
  final String subject;
  final DateTime? at;

  /// The other jobs this mail could belong to. Show them before he says Yes.
  final List<OtherJob> also;

  /// "It could also be for A at B or C at D. Say yes only if you are sure."
  String get alsoText {
    if (also.isEmpty) return '';
    final names = [for (final job in also) job.name];
    final list = names.length == 1
        ? names.single
        : '${names.sublist(0, names.length - 1).join(', ')} or ${names.last}';
    return 'It could also be for $list. Say yes only if you are sure.';
  }

  static OfferedReceipt? of(Map<String, dynamic> item) {
    final raw = readMap(item['maybe_receipt']);
    if (readText(item['need']) != 'check_sent' || raw == null || raw.isEmpty) {
      return null;
    }
    return OfferedReceipt(
      from: readText(raw['from']),
      subject: readText(raw['subject']),
      at: DateTime.tryParse(readText(raw['at']))?.toLocal(),
      also: [
        for (final job in readRows(raw['also']))
          if (readText(job['title']).isNotEmpty)
            OtherJob(
              jobId: readInt(job['job_id']),
              title: readText(job['title']),
              company: readText(job['company']),
            ),
      ],
    );
  }
}

/// What became of `ApiClient.reviewAction`.
class ReviewResult {
  const ReviewResult({
    this.done = const [],
    this.refused = const {},
    this.runId,
  });
  final List<int> done;

  /// The reason for each job it was not done for, as the server wrote it.
  final Map<int, String> refused;
  final String? runId;

  bool get allDone => refused.isEmpty && done.isNotEmpty;

  /// The reasons, each once.
  String get why => refused.values.toSet().join(' ');

  static ReviewResult of(Object? raw) {
    final data = readMap(raw) ?? const {};
    final done = data['done'];
    final run = readText(data['run_id']);
    return ReviewResult(
      done: [
        if (done is List)
          for (final id in done) ?readInt(id),
      ],
      refused: {
        for (final row in readRows(data['skipped']))
          readInt(row['job_id']) ?? 0: switch (readText(row['reason'])) {
            '' => 'The server gave no reason.',
            final reason => reason,
          },
      },
      runId: run.isEmpty ? null : run,
    );
  }
}
