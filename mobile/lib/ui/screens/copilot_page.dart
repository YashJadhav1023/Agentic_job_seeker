import 'dart:convert';

/// A read-only page check must precede any request to inject profile data.
bool sameCopilotSite(String posting, String current) {
  final a = Uri.tryParse(posting);
  final b = Uri.tryParse(current);
  return a != null &&
      b != null &&
      a.scheme == 'https' &&
      b.scheme == 'https' &&
      a.userInfo.isEmpty &&
      b.userInfo.isEmpty &&
      a.host.isNotEmpty &&
      a.host == b.host &&
      a.port == b.port;
}

class CopilotPage {
  const CopilotPage(
    this.state, {
    this.next,
    this.upload = false,
    this.filled,
    this.missing = 0,
  });

  factory CopilotPage.decode(Object raw) {
    // Android WebView may quote the JSON result once more.
    final value = jsonDecode(raw.toString());
    final map = (value is String ? jsonDecode(value) : value) as Map;
    return CopilotPage(
      map['state'] as String? ?? 'empty',
      next: map['next'] as String?,
      upload: map['upload'] == true,
      filled: (map['filled'] as num?)?.toInt(),
      missing: (map['missing'] as num?)?.toInt() ?? 0,
    );
  }

  final String state;
  final String? next;
  final bool upload;
  final int? filled;
  final int missing;

  bool get canRecord => state == 'form' || state == 'receipt';
  bool get canFill => state == 'form';
  bool get canOpen => state == 'listing' && next != null;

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
