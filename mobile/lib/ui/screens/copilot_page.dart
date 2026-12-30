import 'dart:convert';

/// Reads a script result. Android WebView may quote the JSON once more.
Map<String, dynamic> decodeCopilotJson(Object raw) {
  final value = jsonDecode(raw.toString());
  return ((value is String ? jsonDecode(value) : value) as Map)
      .cast<String, dynamic>();
}

/// `https://host[:port]` of a page the owner may be on, or empty.
String copilotOrigin(String raw) {
  final uri = Uri.tryParse(raw.trim());
  if (uri == null ||
      uri.scheme != 'https' ||
      uri.host.isEmpty ||
      uri.userInfo.isNotEmpty) {
    return '';
  }
  return 'https://${uri.host}${uri.port == 443 ? '' : ':${uri.port}'}';
}

/// Sites where the server says this job may be filled. The posting's own site
/// always counts. An older server sends no list, which leaves only that one.
Set<String> copilotOrigins(Map<String, dynamic> payload) {
  final listed = payload['allowed_origins'];
  return {
    copilotOrigin('${payload['url'] ?? ''}'),
    if (listed is List)
      for (final item in listed) copilotOrigin('$item'),
  }..remove('');
}

/// One field the page still needs an answer for, as the page script lists it.
class CopilotQuestion {
  const CopilotQuestion({
    required this.id,
    required this.label,
    this.kind = 'text',
    this.options = const [],
    this.multi = false,
    this.required = false,
    this.maxChars,
  });

  static CopilotQuestion? decode(Object? raw) {
    if (raw is! Map) return null;
    final id = '${raw['id'] ?? ''}';
    final label = '${raw['label'] ?? ''}'.trim();
    if (!validId(id) || label.isEmpty) return null;
    return CopilotQuestion(
      id: id,
      label: label,
      kind: '${raw['kind'] ?? 'text'}',
      options: [
        for (final o in raw['options'] as List? ?? const [])
          if ('$o'.trim().isNotEmpty) '$o',
      ],
      multi: raw['multi'] == true,
      required: raw['required'] == true,
      maxChars: (raw['max_chars'] as num?)?.toInt(),
    );
  }

  /// The page script makes the ids. Anything else is never put into a script.
  static bool validId(String id) => RegExp(r'^q[0-9a-z]{4,20}$').hasMatch(id);

  final String id;
  final String label;
  final String kind;
  final List<String> options;
  final bool multi;
  final bool required;
  final int? maxChars;

  /// Unchanged for the server, so its reply names the same field.
  Map<String, dynamic> toJson() => {
    'id': id,
    'label': label,
    'kind': kind,
    'options': options,
    'multi': multi,
    'required': required,
    'max_chars': ?maxChars,
  };
}

/// A field that always stays with the owner: consent, or private details.
class CopilotManualField {
  const CopilotManualField(this.label, {this.id = '', this.consent = false});
  final String label;
  final String id;
  final bool consent;
}

/// Where the resume stands on this page.
class CopilotResumeState {
  const CopilotResumeState(
    this.status, {
    this.reason = '',
    this.message = '',
    this.pending = false,
    this.required = false,
  });

  static CopilotResumeState? decode(Object? raw) => raw is! Map
      ? null
      : CopilotResumeState(
          '${raw['status'] ?? ''}',
          reason: '${raw['reason'] ?? ''}',
          message: '${raw['message'] ?? ''}',
          pending: raw['pending'] == true,
          required: raw['required'] == true,
        );

  final String status;
  final String reason;

  /// What the site itself wrote next to the field.
  final String message;
  final bool pending;
  final bool required;

  bool get attached =>
      const {'attached', 'uploaded', 'already_attached'}.contains(status);
  bool get needed => status == 'needed';
  bool get busy => pending || status == 'attaching';
  bool get failed =>
      const {'failed', 'unclear', 'blocked', 'unconfirmed'}.contains(status);

  /// Trying the same thing again can help.
  bool get canRetry =>
      status == 'failed' &&
      !const {'pdf_not_accepted', 'no_saved_resume'}.contains(reason);

  /// Plain words for the checklist. Empty when there is nothing to say.
  String get explanation => switch (reason) {
    'page_error' when message.isNotEmpty => 'The site said: “$message”',
    'page_error' => 'The site did not accept the file.',
    'pdf_not_accepted' =>
      'This site does not take a PDF here. Tap its upload button and choose another file.',
    'several_file_fields' =>
      'The page has more than one place for a file. Tap the one for your resume, then choose your saved resume.',
    'page_cleared_file' =>
      'The site removed the file. Tap its upload button and choose your saved resume.',
    'browser_refused' =>
      'The page blocked automatic upload. Tap its upload button and choose your saved resume.',
    'still_uploading' =>
      'The site is still uploading it. Check the file name on the page before you submit.',
    'no_saved_resume' || 'download_failed' when message.isNotEmpty => message,
    'bad_file' =>
      'The saved resume could not be read. Upload it again in the app.',
    _ when status == 'unclear' =>
      'The page does not say which field is for the resume. Tap its upload button and choose your saved resume.',
    _ when failed => 'The page changed before the resume was attached.',
    _ => '',
  };
}

class CopilotPage {
  const CopilotPage(
    this.state, {
    this.next,
    this.upload = false,
    this.filled,
    this.missing = 0,
    this.missingLabels = const [],
    this.drafted = 0,
    this.questions = const [],
    this.manual = const [],
    this.resume,
    this.pending = false,
    this.detailed = false,
  });

  factory CopilotPage.decode(Object raw) {
    final map = decodeCopilotJson(raw);
    return CopilotPage(
      map['state'] as String? ?? 'empty',
      next: map['next'] as String?,
      upload: map['upload'] == true,
      filled: (map['filled'] as num?)?.toInt(),
      missing: (map['missing'] as num?)?.toInt() ?? 0,
      missingLabels: [
        for (final l in map['missingLabels'] as List? ?? const []) '$l',
      ],
      drafted: (map['drafted'] as num?)?.toInt() ?? 0,
      questions: [
        for (final q in map['questions'] as List? ?? const [])
          ?CopilotQuestion.decode(q),
      ],
      manual: [
        for (final m in map['manual'] as List? ?? const [])
          if (m is Map && '${m['label'] ?? ''}'.trim().isNotEmpty)
            CopilotManualField(
              '${m['label']}'.trim(),
              id: '${m['id'] ?? ''}',
              consent: m['reason'] == 'consent',
            ),
      ],
      resume: CopilotResumeState.decode(map['resume']),
      pending: map['pending'] == true,
      detailed: map['questions'] is List,
    );
  }

  /// Drops the listed fields the owner has filled on the page meanwhile.
  CopilotPage onlyOpen(Set<String> ids) => copyWith(
    questions: [
      for (final q in questions)
        if (ids.contains(q.id)) q,
    ],
    manual: [
      for (final m in manual)
        if (m.id.isEmpty || ids.contains(m.id)) m,
    ],
  );

  CopilotPage copyWith({
    int? filled,
    int? drafted,
    CopilotResumeState? resume,
    List<CopilotQuestion>? questions,
    List<CopilotManualField>? manual,
  }) =>
      CopilotPage(
        state,
        next: next,
        upload: upload,
        filled: filled ?? this.filled,
        missing: missing,
        missingLabels: missingLabels,
        drafted: drafted ?? this.drafted,
        questions: questions ?? this.questions,
        manual: manual ?? this.manual,
        resume: resume ?? this.resume,
        pending: pending,
        detailed: detailed,
      );

  final String state;
  final String? next;
  final bool upload;
  final int? filled;
  final int missing;
  final List<String> missingLabels;

  /// Fields filled with an answer written from the owner's profile.
  final int drafted;
  final List<CopilotQuestion> questions;
  final List<CopilotManualField> manual;
  final CopilotResumeState? resume;

  /// The page script is still working through menus and late fields.
  final bool pending;

  /// The report lists each open field. Older servers send only counts.
  final bool detailed;

  bool get canRecord => state == 'form' || state == 'receipt';
  bool get canFill => state == 'form';
  bool get canOpen =>
      (state == 'listing' || state == 'embedded') && next != null;

  String get action => canOpen
      ? 'Open application'
      : canFill
      ? 'Autofill page'
      : 'Check page';

  String get guidance {
    if (canFill) {
      final parts = <String>[];
      if (filled == null) {
        parts.add(
          'Application form found. Tap Autofill page to use your saved details.',
        );
      } else if (filled! > 0) {
        parts.add(filled == 1 ? 'Filled 1 field.' : 'Filled $filled fields.');
      } else {
        parts.add(
          'No new fields filled. Check existing answers and complete any blanks.',
        );
      }
      if (missing > 0) {
        parts.add(
          missing == 1
              ? '1 required field is highlighted.'
              : '$missing required fields are highlighted.',
        );
      }
      if (upload) parts.add('Check file uploads manually.');
      if ((filled ?? 0) > 0) parts.add('Review before submitting.');
      return parts.join(' ');
    }
    return switch (state) {
      'embedded' when canOpen =>
        'The form comes from the company’s application system. Open it on its own page so it can be filled.',
      'listing' when canOpen => 'This is the job description. Open the application to continue. Sign-in may be required.',
      'listing' =>
        'Tap Apply on the job listing. When the form opens, tap Check page.',
      'login' =>
        'Sign in or register on the company site. Then check the page again.',
      'verification' =>
        'Complete the security check yourself, then tap Check page.',
      'rate_limited' =>
        'The site is limiting requests. Wait before trying again.',
      'denied' =>
        'The site refused access. Check the job link in your browser.',
      'foreign' =>
        'The site changed. Autofill is paused to protect your details.',
      'other_job' =>
        'This appears to be a different job. Return to the original posting.',
      'embedded' => 'The form may be embedded. Complete it manually or open it in your browser.',
      'upload' => 'Choose your file on the company site. For a first-time application, look for With resume or Upload CV.',
      'receipt' => 'Check the confirmation on the company site before recording your submission.',
      'unavailable' => 'Page checks are unavailable. You can still complete the application manually.',
      _ => 'No application form found yet. Wait for the page to load or tap Apply, then check again.',
    };
  }
}
