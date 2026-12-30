import 'dart:convert';

import 'package:agentic_job_seeker/ui/screens/copilot_page.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  const base = 'https://employer.avature.net/careers/JobDetail/Engineer/234';
  const login = 'https://employer.avature.net/careers/Login?jobId=234';

  test('a job listing offers a verified next step but cannot be recorded', () {
    final page = CopilotPage.decode(
      jsonEncode(jsonEncode({'state': 'listing', 'next': login})),
    );
    expect(page.action, 'Open application');
    expect(page.canFill, isFalse);
    expect(page.canRecord, isFalse);
    expect(page.guidance, contains('job description'));
    expect(
      copilotOrigins({'url': base}),
      contains(copilotOrigin(page.next!)),
    );
    expect(const CopilotPage('listing').guidance, contains('Tap Apply'));
  });

  test('cross-site, HTTP, credentialed and port changes stop autofill', () {
    for (final url in [
      'https://another.avature.net/apply',
      'https://employer.avature.net:9000/',
      'http://employer.avature.net/',
      'https://other@employer.avature.net/',
      'file:///form',
    ]) {
      expect(
        copilotOrigins({'url': base}).contains(copilotOrigin(url)),
        isFalse,
      );
    }
  });

  test('non-form states never suggest a successful fill or submission', () {
    for (final state in [
      'login',
      'listing',
      'empty',
      'foreign',
      'denied',
      'verification',
      'upload',
      'rate_limited',
      'embedded',
      'other_job',
      'unavailable',
    ]) {
      final page = CopilotPage(state, filled: 0);
      expect(page.canFill || page.canRecord, isFalse);
      expect(page.guidance, isNot(contains('Filled 0')));
      expect(page.action, 'Check page');
    }
    expect(const CopilotPage('login').guidance, contains('Sign in'));
    expect(const CopilotPage('receipt').canRecord, isTrue);
  });

  test('empty, partial and successful fills give distinct guidance', () {
    expect(const CopilotPage('form').action, 'Autofill page');
    expect(
      const CopilotPage('form', filled: 0).guidance,
      contains('No new fields'),
    );
    final page = CopilotPage.decode(
      '{"state":"form","upload":true,"filled":1,"missing":2}',
    );
    expect(page.guidance, contains('Filled 1 field.'));
    expect(page.guidance, contains('2 required fields'));
    expect(page.guidance, contains('uploads'));
    expect(page.canRecord, isTrue);
  });
}
