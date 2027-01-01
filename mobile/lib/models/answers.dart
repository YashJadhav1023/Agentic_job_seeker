import 'read.dart';

/// Where an answer on a form came from.
enum AnswerSource {
  profile('profile', 'Your profile'),
  savedAnswer('saved_answer', 'Your saved answers'),
  rule('rule', 'Your standing answers'),
  masterPrompt('master_prompt', 'Your master profile'),
  ai('ai', 'Written by the AI'),
  owner('owner', 'Typed by you');

  const AnswerSource(this.id, this.label);
  final String id;
  final String label;

  /// Null for an answer without a source, and with an older server.
  static AnswerSource? of(Object? raw) =>
      values.where((source) => source.id == readText(raw)).firstOrNull;
}

/// Where the answers of the last days came from (GET /api/v1/answer-sources).
class AnswerSources {
  const AnswerSources({
    required this.days,
    required this.total,
    required this.jobs,
    required this.shares,
    required this.askedMost,
  });
  final int days;
  final int total;
  final int jobs;
  final List<({AnswerSource source, int count, double percent})> shares;

  /// What he still had to type himself, most often first.
  final List<({String topic, int count})> askedMost;

  static AnswerSources of(Object? raw) {
    final data = readMap(raw) ?? const {};
    return AnswerSources(
      days: readInt(data['days']) ?? 30,
      total: readInt(data['total']) ?? 0,
      jobs: readInt(data['jobs']) ?? 0,
      shares: [
        for (final row in readRows(data['sources']))
          if (AnswerSource.of(row['source']) case final source?)
            (
              source: source,
              count: readInt(row['count']) ?? 0,
              percent: double.tryParse(readText(row['percent'])) ?? 0,
            ),
      ],
      askedMost: [
        for (final row in readRows(data['asked_most']))
          if (readText(row['topic']).isNotEmpty)
            (
              topic: _topicWords(readText(row['topic'])),
              count: readInt(row['count']) ?? 0,
            ),
      ],
    );
  }
}

/// The server names a topic by a code, such as `notice_period`.
String _topicWords(String code) {
  final words = code.replaceAll(RegExp(r'[_.]+'), ' ').trim();
  return words.isEmpty ? code : words[0].toUpperCase() + words.substring(1);
}

/// How long an answer may be. The server refuses a longer one and saves
/// nothing, so the app says the same before it sends.
class AnswerLimit {
  const AnswerLimit([this.max = usual]);
  static const usual = 1000;
  final int max;

  static AnswerLimit of(Map<String, dynamic> question) {
    final max = readInt(question['max_chars']);
    return AnswerLimit(max != null && max > 0 ? max : usual);
  }

  /// Counted as the server does: whole signs, without the spaces around it.
  int length(String answer) => answer.trim().runes.length;
  int left(String answer) => max - length(answer);

  /// The sentence of the server, or null when the answer fits.
  String? problem(String answer) {
    final n = length(answer);
    return n <= max
        ? null
        : 'Your answer has $n characters; at most $max can be used. '
              'Nothing was saved. Shorten it and send it again.';
  }
}

/// An answer that holds for every form (`answer_rules` in the profile).
enum StandingAnswer {
  relatives(
    'relatives_at_company',
    'Relatives at the employer',
    'Do relatives of yours work at the companies you apply to?',
  ),
  workedThereBefore(
    'worked_at_company_before',
    'Worked for the employer before',
    'Have you worked before for companies you apply to, other than those in your work history?',
  ),
  officeDays(
    'office_days_in_my_cities',
    'Office days in your cities',
    'Will you come to the office on the days a company in your own cities asks for?',
  ),
  interviewDays(
    'interview_on_working_days',
    'Interviews on working days',
    'Can you take interviews on working days?',
  ),
  otherPaidWork(
    'other_paid_work',
    'Other paid work',
    'Do you have other paid work, a business or a seat on a board?',
  ),
  fixedTerm(
    'fixed_term_contract',
    'Contracts for a limited time',
    'Do you accept contracts for a limited time?',
  ),
  nightShift(
    'night_or_overseas_shift',
    'Night or overseas shifts',
    'Do you accept night shifts or the working hours of another country?',
  ),
  otherOffers(
    'other_job_offers',
    'Other job offers',
    'Do you have other job offers now?',
  ),
  restrictiveAgreement(
    'restrictive_agreement',
    'Agreements that limit you',
    'Does an agreement with an employer limit where you may work next?',
  ),

  /// Not one of the guided questions, so Profile needs a switch for it.
  salaryWithoutCurrency(
    'salary_without_currency',
    'Salary when no currency is named',
    'May a form outside India that names no currency get your salary as an amount in INR per year?',
  );

  const StandingAnswer(this.id, this.title, this.question);
  final String id;
  final String title;
  final String question;
}

enum StandingValue {
  yes(true, 'Yes'),
  no(false, 'No'),
  ask(null, 'Ask me each time'),

  /// He has not decided. The app asks, as with [ask].
  open(null, 'Not answered yet');

  const StandingValue(this.stored, this.label);

  /// What goes to the server.
  final bool? stored;
  final String label;
}

/// The standing answers in an answer of `ApiClient.profile()`.
class StandingAnswers {
  const StandingAnswers(this._rules, {required this.supported});
  final Map<String, dynamic> _rules;

  /// False with a server that does not know them. Then show no switches.
  final bool supported;

  static StandingAnswers of(Map<String, dynamic> answer) {
    final profile = readMap(answer['profile']) ?? const {};
    final rules = readMap(profile['answer_rules']);
    return StandingAnswers(
      rules ?? const {},
      // Both came with the same server.
      supported: rules != null || answer.containsKey('title_filter'),
    );
  }

  StandingValue operator [](StandingAnswer rule) {
    if (!_rules.containsKey(rule.id)) return StandingValue.open;
    return switch (_rules[rule.id]) {
      true => StandingValue.yes,
      false => StandingValue.no,
      _ => StandingValue.ask,
    };
  }
}

/// The filter on job titles that is really used (`title_filter`).
class TitleFilter {
  const TitleFilter({
    required this.include,
    required this.exclude,
    required this.own,
    required this.leftOut,
  });
  final String include;
  final String exclude;

  /// He wrote it himself. Otherwise the server made it from his job titles.
  final bool own;

  /// Job titles he chose that his own filter refuses. Tell him.
  final List<String> leftOut;

  /// From the answer of reading or saving the profile. Null: older server.
  static TitleFilter? of(Map<String, dynamic> answer) {
    final raw = readMap(answer['title_filter']);
    if (raw == null) return null;
    return TitleFilter(
      include: readText(raw['include']),
      exclude: readText(raw['exclude']),
      own: readText(raw['source']) == 'own',
      leftOut: readTexts(raw['left_out']),
    );
  }
}

enum GuidedType {
  text('text'),
  email('email'),
  phone('phone'),
  url('url'),
  number('number'),
  money('money'),
  list('list'),
  choice('choice'),
  yesNo('yes_no'),
  yesNoAsk('yes_no_ask'),

  /// A newer server. The app cannot ask it: leave it out.
  unknown('');

  const GuidedType(this.id);
  final String id;

  static GuidedType of(Object? raw) => values.firstWhere(
    (type) => type.id == readText(raw) && type.id.isNotEmpty,
    orElse: () => unknown,
  );
}

enum PayPeriod { year, month, week, day, hour }

enum PayBasis { unsaid, gross, net }

/// The answer to a question of the type [GuidedType.money].
class GuidedMoney {
  const GuidedMoney({
    required this.amount,
    required this.currency,
    this.period = PayPeriod.year,
    this.basis = PayBasis.unsaid,
  });
  final String amount;

  /// Three letters, such as INR.
  final String currency;
  final PayPeriod period;
  final PayBasis basis;

  Map<String, dynamic> toJson() => {
    'amount': amount.trim(),
    'currency': currency.trim().toUpperCase(),
    'period': period.name,
    'basis': basis == PayBasis.unsaid ? '' : basis.name,
  };
}

/// One short question about the owner that his profile does not answer yet.
class GuidedQuestion {
  const GuidedQuestion({
    required this.key,
    required this.group,
    required this.type,
    required this.question,
    this.options = const [],
    this.unit = '',
    this.min,
    this.max,
    this.whole = false,
    this.required = false,
  });
  final String key;
  final String group;
  final GuidedType type;
  final String question;
  final List<({String value, String label})> options;
  final String unit;
  final num? min;
  final num? max;

  /// Only whole numbers.
  final bool whole;
  final bool required;

  /// What goes to the server for [answer]: a String, a num, a list of texts,
  /// a [GuidedMoney] or a bool. Throws a [FormatException] with a sentence when
  /// it has the wrong form. The server checks the rest and says why.
  Object encode(Object answer) {
    Never wrong(String sentence) => throw FormatException(sentence);
    switch (type) {
      case GuidedType.money:
        if (answer is GuidedMoney) return answer.toJson();
        wrong('Enter an amount and choose a currency.');
      case GuidedType.number:
        final n = answer is num
            ? answer
            : num.tryParse('$answer'.trim().replaceAll(',', ''));
        if (n == null || !n.isFinite) wrong('Enter a number.');
        if (whole && n != n.roundToDouble()) wrong('Enter a whole number.');
        if (min != null && n < min! || max != null && n > max!) {
          wrong(
            max == null
                ? 'Enter a number from $min.'
                : 'Enter a number from ${min ?? 0} to $max.',
          );
        }
        return n == n.roundToDouble() ? n.toInt() : n;
      case GuidedType.list:
        final items = answer is List ? readTexts(answer) : [readText(answer)];
        if (items.isEmpty || items.first.isEmpty) wrong('Enter an answer.');
        return items;
      case GuidedType.yesNo:
      case GuidedType.yesNoAsk:
      case GuidedType.choice:
        final value = answer is bool
            ? (answer ? 'yes' : 'no')
            : readText(answer);
        final allowed = [
          for (final option in options) option.value,
          if (options.isEmpty && type != GuidedType.choice) ...[
            'yes',
            'no',
            if (type == GuidedType.yesNoAsk) 'ask',
          ],
        ];
        if (!allowed.contains(value)) wrong('Choose one of the answers.');
        return value;
      case GuidedType.text:
      case GuidedType.email:
      case GuidedType.phone:
      case GuidedType.url:
      case GuidedType.unknown:
        final text = readText(answer);
        if (text.isEmpty) wrong('Enter an answer.');
        return text;
    }
  }
}

/// GET /api/v1/profile/guided-questions.
class GuidedQuestions {
  const GuidedQuestions({required this.questions, required this.done});
  final List<GuidedQuestion> questions;

  /// Everything a form really needs is there.
  final bool done;

  static GuidedQuestions of(Object? raw) {
    final data = readMap(raw) ?? const {};
    return GuidedQuestions(
      done: data['done'] == true,
      questions: [
        for (final row in readRows(data['questions']))
          if (readText(row['key']).isNotEmpty &&
              readText(row['question']).isNotEmpty &&
              GuidedType.of(row['type']) != GuidedType.unknown)
            GuidedQuestion(
              key: readText(row['key']),
              group: readText(row['group']),
              type: GuidedType.of(row['type']),
              question: readText(row['question']),
              options: [
                for (final option in readRows(row['options']))
                  (
                    value: readText(option['value']),
                    label: readText(option['label']),
                  ),
              ],
              unit: readText(row['unit']),
              min: row['min'] is num ? row['min'] as num : null,
              max: row['max'] is num ? row['max'] as num : null,
              whole: row['whole'] == true,
              required: row['required'] == true,
            ),
      ],
    );
  }
}

/// What saving the answers would change. Nothing is saved yet. It keeps the
/// answers it was made from, because only these can be saved with it.
class GuidedPreview {
  const GuidedPreview({
    required this.answers,
    required this.changes,
    required this.masterPrompt,
    required this.review,
  });
  final Map<String, Object> answers;
  final List<({String key, String question, String answer, String line})>
  changes;

  /// The whole new text of his master profile.
  final String masterPrompt;

  /// The server's mark for exactly this preview.
  final String review;

  static GuidedPreview of(Object? raw, Map<String, Object> answers) {
    final data = readMap(raw) ?? const {};
    return GuidedPreview(
      answers: Map.unmodifiable(answers),
      changes: [
        for (final row in readRows(data['changes']))
          (
            key: readText(row['key']),
            question: readText(row['question']),
            answer: readText(row['answer']),
            line: readText(row['line']),
          ),
      ],
      masterPrompt: '${data['master_prompt'] ?? ''}',
      review: readText(data['review']),
    );
  }
}
