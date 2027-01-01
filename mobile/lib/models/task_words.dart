import 'read.dart';

/// What a running application does, in words.
String taskStageLabel(String stage) => switch (stage) {
  'browser_start' => 'Starting the browser',
  'session_check' => 'Checking the sign-in',
  'navigation' => 'Opening the job',
  'form_scan' => 'Reading the form',
  'apply_click' => 'Pressing Apply',
  'sign_in' => 'Signing in or creating the account',
  'filling' => 'Filling the form',
  'drawer' => 'Filling the steps of the form',
  'confirmation' => 'Checking that it was sent',
  _ => 'Working on the application',
};

/// The server promises it only for this stage: nothing was sent up to here.
bool nothingSentYet(String stage) => stage == 'filling';

/// Apply and Retry were refused before anything started.
const heldReasonCodes = {'owner_hold', 'platform_pause'};

/// Words for a `reason_code` that came without a `reason`. The server writes
/// the reason itself, so this is only the last resort.
const _codeWords = <String, String>{
  'site_refused': 'The site did not accept the application.',
  'job_site': 'The job site had a problem.',
  'apply_unclear': 'It is not clear if Apply worked on this page.',
  'workday_apply_missing': 'This page has no Apply button the app can use.',
  'step_stuck': 'The form did not go on to the next step.',
  'job_timeout': 'It took too long.',
  'signup_in_progress': 'The account at this employer is still being made.',
  'owner_hold':
      'You took back your answer about this job, so the app waits for you.',
  'platform_pause': 'This site is paused for a while.',
  'limit_check_busy': 'The daily limit could not be checked just now.',
  'posting_mismatch': 'The page shows another job.',
  'ambiguous_posting':
      'The page shows more than one job that could be this one.',
  'unverified_redirect': 'The link led to a page that could not be checked.',
  'unsupported_control': 'The form has a field the app cannot use.',
  'account_required': 'This employer needs an account.',
};

/// A field the form still needed.
class MissingField {
  const MissingField({
    required this.label,
    this.kind = '',
    this.group = '',
    this.options = const [],
  });
  final String label;
  final String kind;
  final String group;

  /// The entries the list on the page showed.
  final List<String> options;
}

/// The result of one application, with the fields newer servers add.
class TaskOutcome {
  const TaskOutcome(this.raw);
  final Map<String, dynamic> raw;

  static TaskOutcome of(Object? raw) => TaskOutcome(readMap(raw) ?? const {});

  String get reasonCode => readText(raw['reason_code']);

  /// Always the words of the server when there are any.
  String get reason => switch (readText(raw['reason'])) {
    '' => _codeWords[reasonCode] ?? '',
    final said => said,
  };

  /// The exact words of the site.
  String get siteMessage => readText(raw['site_message']);

  String get accountIssue => readText(raw['account_issue']);

  /// The other site to sign in at, with `other_site_unfinished`.
  String get signInSite => readText(raw['sign_in_site']);

  /// The resume goes in later, on a page of the form that was not reached.
  bool get resumeComesLater => readText(raw['resume_action']) == 'upload_later';

  String get screenshot => readText(raw['screenshot']);

  List<MissingField> get missing {
    final list = raw['missing_fields'];
    return [
      if (list is List)
        for (final field in list)
          if (readMap(field) case final row?)
            if (readText(row['label']).isNotEmpty ||
                readText(row['group']).isNotEmpty)
              MissingField(
                label: readText(row['label']).isNotEmpty
                    ? readText(row['label'])
                    : readText(row['group']),
                kind: readText(row['kind']),
                group: readText(row['group']),
                options: readTexts(row['options']),
              ),
    ];
  }

  /// Only the server can say so. Everything else is "Not confirmed".
  bool get provenSent => raw['submission_confirmed'] == true;
  bool get surelyNotSent => raw['submission_attempted'] == false && !provenSent;
}
