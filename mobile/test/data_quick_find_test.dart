// Quick find: plain words, typing errors, and a way to every tool.
import 'dart:async';

import 'package:agentic_job_seeker/models/tool_spec.dart';
import 'package:agentic_job_seeker/state/quick_find.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'data_world.dart';

/// Every tool of the server on 2027-01-01.
const _names = [
  'hub_status', 'review_application', 'login_platform', 'apply_jobs', //
  'search_jobs', 'job_detail', 'tailor_application', 'prepare_linkedin',
  'scan_hiring_posts', 'career_scan', 'career_page_scan',
  'career_page_results', 'career_apply', 'hiring_post_queries',
  'add_hr_contact', 'find_hr_emails', 'list_hr_contacts', 'send_hr_emails',
  'send_email', 'run_status', 'tracker_report', 'autopilot_run', 'list_jobs',
  'job_match', 'find_contact', 'verify_email', 'compose_email',
  'generate_linkedin_pitch', 'cancel_run', 'autopilot_stop',
  'suppress_contact', 'guard_job_posting', 'verify_resume_pdf',
  'find_company_emails', 'mailscout_find_emails', 'verdict_email_tool',
  'lead_finder_search', 'multi_board_search', 'resume_info',
  'resume_to_profile', 'sync_resume', 'unlink_platform', 'scheduler_status',
  'global_search', 'search_results', 'apply_to_jobs', 'alarm_list',
  'alarm_set', 'alarm_delete', 'alarm_run_now', 'whatsapp_status',
  'whatsapp_link', 'whatsapp_unlink', 'whatsapp_settings',
  'whatsapp_import_numbers', 'whatsapp_contacts', 'whatsapp_send',
  'queue_status', 'attention_list', 'attention_history', 'form_questions',
  'form_answer', 'waiting_decisions', 'decide_message', 'retry_outage_jobs',
  'attention_resolve',
];

ToolSpec _tool(String name, [Map<String, dynamic> more = const {}]) =>
    ToolSpec.fromJson({
      'name': name,
      'description': 'x',
      'inputSchema': {'type': 'object', 'properties': <String, dynamic>{}},
      ...more,
    });

void main() {
  final find = QuickFind(
    tools: [for (final name in _names) _tool(name)],
    jobs: [
      row(1, 'Cloud Engineer'),
      row(2, 'Platform Engineer', company: 'Initech'),
      row(2, 'Platform Engineer', company: 'Initech'),
      row(3, 'Café Manager', company: 'Überfood'),
      {'id': 4},
      {'title': 'No number'},
    ],
  );
  String first(String text) => find.search(text).firstOrNull?.title ?? '';
  List<String> titles(String text) => [
    for (final entry in find.search(text)) entry.title,
  ];

  test('plain words lead to the right place first', () {
    const expected = {
      'jobs': 'Jobs',
      'job': 'Jobs',
      'questions': 'Questions',
      'inbox': 'Recruiter inbox',
      'recruiter mail': 'Recruiter inbox',
      'cv': 'Resume',
      'my resume': 'Resume',
      'alarm': 'Start times',
      'schedule': 'Start times',
      'dark mode': 'Light or dark',
      'theme': 'Light or dark',
      'notifications': 'Phone alerts',
      'password': 'Site logins',
      'whatsapp': 'WhatsApp',
      'whats app': 'WhatsApp',
      'dry run': 'Sending for real',
      'daily limit': 'Daily limit',
      'token': 'Access code',
      'server address': 'Server address',
      'gmail': 'Gmail',
      'start applying': 'Start applying',
      'stop autopilot': 'Automatic mode',
      'naukri alerts': 'Naukri alerts',
      'contacts': 'Contacts',
      'documents': 'Documents',
      'report': 'Report',
      'statistics': 'Report',
      'update app': 'Check for updates',
      'settings': 'Settings',
      'how do i open the settings': 'Settings',
      'salary': 'Profile',
      'link naukri': 'Link an account',
      'ats score': 'Resume',
      'not sent': 'Please check',
    };
    final wrong = {
      for (final MapEntry(:key, :value) in expected.entries)
        if (first(key) != value) key: '$value, not ${titles(key).take(4)}',
    };
    expect(wrong, isEmpty);
  });

  test('typing errors still find it', () {
    const expected = {
      'resme': 'Resume',
      'setings': 'Settings',
      'qestions': 'Questions',
      'whatsap': 'WhatsApp',
      'documnets': 'Documents',
      'contcats': 'Contacts',
      'notifcations': 'Phone alerts',
      'shedule': 'Start times',
      'naukir alerts': 'Naukri alerts',
    };
    final wrong = {
      for (final MapEntry(:key, :value) in expected.entries)
        if (first(key) != value) key: '$value, not ${titles(key).take(4)}',
    };
    expect(wrong, isEmpty);
  });

  test('the right word wins over one that is nearly right', () {
    // "code" is one letter from "mode".
    final found = titles('code');
    expect(found.first, 'Access code');
    expect(titles('xqzvw'), isEmpty);
    expect(titles('resume xqzvw'), isEmpty, reason: 'every word counts');
    // Three letters are too few to guess.
    expect(titles('hrr'), isEmpty);
  });

  test('every tool of the server leads somewhere, by name and in words', () {
    final lost = [
      for (final name in _names)
        if (!find
            .search(name, most: 5)
            .any((e) => e.tools.contains(name) || e.route == '/tools/$name'))
          name,
    ];
    expect(lost, isEmpty);
    for (final entry in find.all) {
      if (entry.kind != FindKind.tool) continue;
      expect(entry.title, isNot(contains('_')));
      expect(first(entry.title), entry.title);
    }
  });

  test('a tool of a newer server is there too', () {
    final next = QuickFind(tools: [_tool('measure_moon')]);
    final found = next.search('measure moon').first;
    expect(found.route, '/tools/measure_moon');
    expect(found.kind, FindKind.tool);
  });

  test('tools with a page of their own are not listed twice', () {
    final all = [
      for (final entry in find.all)
        if (entry.kind == FindKind.tool) entry.route,
    ];
    expect(all.toSet(), hasLength(all.length));
    expect(all, isNot(contains('/tools/whatsapp_status')));
    expect(all, isNot(contains('/tools/autopilot_run')));
    final ids = [for (final entry in find.all) entry.id];
    expect(ids.toSet(), hasLength(ids.length));
  });

  test('what can go out to people is marked, and starts as practice', () {
    final goesOut = {
      for (final entry in find.all)
        if (entry.goesOut) entry.title,
    };
    expect(
      goesOut,
      containsAll([
        'Start applying',
        'Write to a company',
        'Send HR emails',
        'Send WhatsApp messages',
        'Apply to chosen jobs',
      ]),
    );
    expect(goesOut, isNot(contains('Jobs')));
    final sends = _tool('apply_to_jobs', {
      'inputSchema': {
        'type': 'object',
        'properties': {
          'dry_run': {'type': 'boolean'},
        },
      },
    });
    final entry = QuickFind(tools: [sends]).search('apply chosen jobs').first;
    expect(entry.extra, {'dry_run': true});
    for (final place in findPlaces) {
      if (place.goesOut) expect(place.extra, {'dry_run': true});
    }
  });

  test('jobs by title and company, once each, with accents or without', () {
    final found = find.search('initech');
    expect(found.single.route, '/jobs?stage=review&job_id=2');
    expect(found.single.hint, 'Initech, Oslo');
    expect(first('cafe manager'), 'Café Manager');
    expect(first('uberfood'), 'Café Manager');
    expect(find.all.where((e) => e.kind == FindKind.job), hasLength(3));
  });

  test('many jobs do not push away everything else', () {
    final many = QuickFind(
      jobs: [for (var i = 1; i <= 100; i++) row(i, 'Resume Writer $i')],
    );
    final found = many.search('resume');
    expect(found.first.title, 'Resume');
    expect(found.where((e) => e.kind == FindKind.job), hasLength(8));
    expect(found.length, lessThanOrEqualTo(20));
    expect(many.search('e').length, lessThanOrEqualTo(20));
  });

  test('nothing typed: the usual places, no error for odd text', () {
    expect(find.search('').first.title, 'Jobs');
    expect(find.search('   ...'), isNotEmpty);
    expect(find.search('😀'), isNotEmpty);
    expect(find.search('the'), isNotEmpty);
    expect(find.search('x' * 5000), isEmpty);
    expect(find.search('C++'), isEmpty);
  });

  test('it is quick enough for every letter', () {
    final big = QuickFind(
      tools: [for (final name in _names) _tool(name)],
      jobs: [
        for (var i = 1; i <= 200; i++)
          row(i, 'Senior Platform Engineer $i', company: 'Initech $i'),
      ],
    );
    final watch = Stopwatch()..start();
    for (var i = 0; i < 20; i++) {
      big.search('senor platfrom enginer');
    }
    expect(watch.elapsedMilliseconds / 20, lessThan(60));
  });

  group('from the app', () {
    late DataWorld world;
    tearDown(() => world.dispose());

    test(
      'works at once, then tools and jobs join; no error without them',
      () async {
        world = DataWorld();
        final jobs = Completer<http.Response>();
        world.server.answers['GET /api/v1/tools'] = (_) => jsonReply({
          'tools': [
            {'name': 'job_match', 'inputSchema': <String, dynamic>{}},
          ],
        });
        world.server.answers['POST /api/v1/tools/list_jobs'] = (_) =>
            jobs.future;
        await world.connect();
        final seen = world.watch(quickFindProvider);
        expect(seen.first.search('settings').first.title, 'Settings');
        await settle();
        expect(
          seen.last.search('compare job').first.title,
          'Compare a job with your resume',
        );
        expect(seen.last.search('globex'), isEmpty);
        jobs.complete(
          toolReply({
            'jobs': [row(1, 'Cloud Engineer')],
            'total': 1,
          }),
        );
        await settle();
        expect(seen.last.search('globex').single.title, 'Cloud Engineer');
      },
    );

    test('without a server the places are there', () async {
      world = DataWorld();
      final seen = world.watch(quickFindProvider);
      await settle();
      expect(seen.last.search('resume').first.title, 'Resume');
    });
  });
}
