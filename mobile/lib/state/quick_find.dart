import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../models/job_fields.dart';
import '../models/read.dart';
import '../models/tool_spec.dart';
import 'known.dart';
import 'providers.dart';

enum FindKind { screen, action, setting, job, tool }

/// Pages that have no address of their own.
enum FindPage { siteLogins, phoneAlerts }

/// One thing quick find can lead to. It only leads there: it never sends.
@immutable
class FindEntry {
  const FindEntry(
    this.kind,
    this.title,
    this.hint, {
    this.route = '',
    this.page,
    this.extra,
    this.words = '',
    this.goesOut = false,
    this.tools = const {},
  });
  final FindKind kind;
  final String title;

  /// One short line below the title.
  final String hint;

  /// Where it leads. Empty with [page].
  final String route;
  final FindPage? page;

  /// For the router, as the pages expect it today.
  final Map<String, dynamic>? extra;

  /// What people may type for it.
  final String words;

  /// What it opens can send something to other people. It opens with its normal
  /// review. Say so in the row.
  final bool goesOut;

  /// Tools of the server this page stands for.
  final Set<String> tools;

  /// The tabs are changed to, everything else is opened above.
  bool get isTab =>
      const {'/', '/search', '/jobs', '/runs', '/menu'}.contains(route);

  String get id => '${kind.name}:${page?.name ?? route}:$title';
}

const _practice = {'dry_run': true};

/// Screens, actions and settings. Jobs and tools come from the server.
const findPlaces = <FindEntry>[
  // Screens
  FindEntry(
    FindKind.screen,
    'Home',
    'What needs you and what runs now',
    route: '/',
    words: 'start overview dashboard main today', //
  ),
  FindEntry(
    FindKind.screen,
    'Search',
    'Find new jobs',
    route: '/search',
    words:
        'find new jobs boards linkedin naukri indeed glassdoor look discover',
    tools: {'global_search', 'multi_board_search'}, //
  ),
  FindEntry(
    FindKind.screen,
    'Jobs',
    'Saved jobs and applications',
    route: '/jobs',
    words: 'list saved to apply applications pipeline vacancies', //
  ),
  FindEntry(
    FindKind.screen,
    'Jobs that need you',
    'Applications waiting for you',
    route: '/jobs?stage=review',
    words: 'review pending need me waiting stuck not confirmed failed retry unsure', //
  ),
  FindEntry(
    FindKind.screen,
    'Applied jobs',
    'Applications that were sent',
    route: '/jobs?stage=applied',
    words: 'sent done submitted history applications', //
  ),
  FindEntry(
    FindKind.screen,
    'Activity',
    'What runs now and what ran',
    route: '/runs',
    words: 'runs history log progress task running result stop finished', //
  ),
  FindEntry(
    FindKind.screen,
    'Start times',
    'When the app works by itself',
    route: '/runs?view=schedule',
    words: 'alarm alarms schedule timer clock time daily repeat automatic when',
    tools: {'alarm_list', 'alarm_set'}, //
  ),
  FindEntry(
    FindKind.screen,
    'More',
    'Everything else',
    route: '/menu',
    words: 'menu all features options', //
  ),
  FindEntry(
    FindKind.screen,
    'Questions',
    'Questions of forms that wait for you',
    route: '/questions',
    words: 'answer answers form pending ask asked screening', //
  ),
  FindEntry(
    FindKind.screen,
    'Please check',
    'Messages that may not have arrived',
    route: '/decisions',
    words: 'decide unsure sent or not email message uncertain confirm',
    tools: {'waiting_decisions'}, //
  ),
  FindEntry(
    FindKind.screen,
    'Recruiter inbox',
    'Replies and drafted answers',
    route: '/inbox',
    words: 'mail email replies reply recruiter hr messages gmail response', //
  ),
  FindEntry(
    FindKind.screen,
    'Contacts',
    'Recruiters you can write to',
    route: '/contacts',
    words: 'people hr recruiter email address book list directory',
    tools: {'list_hr_contacts'}, //
  ),
  FindEntry(
    FindKind.screen,
    'WhatsApp',
    'Link your number and see its state',
    route: '/whatsapp',
    words: 'whats app phone chat qr code link message',
    tools: {'whatsapp_status', 'whatsapp_link'}, //
  ),
  FindEntry(
    FindKind.screen,
    'Naukri alerts',
    'New jobs from alert emails',
    route: '/naukri-alerts',
    words: 'job alert mail paste links import automatic', //
  ),
  FindEntry(
    FindKind.screen,
    'Profile',
    'Your facts, salary and work permission',
    route: '/settings/profile',
    words: 'me my details candidate name phone city experience skills notice period ctc pay master prompt visa sponsorship', //
  ),
  FindEntry(
    FindKind.screen,
    'Saved form answers',
    'What the app answers for you',
    route: '/settings/profile?section=answers',
    words: 'memory vault learned questions screening saved reuse standing', //
  ),
  FindEntry(
    FindKind.screen,
    'Resume',
    'Upload it and see its score',
    route: '/settings/resume',
    words: 'cv pdf upload replace ats score file', //
  ),
  FindEntry(
    FindKind.screen,
    'Documents',
    'Files that can be attached',
    route: '/documents',
    words: 'cover letter certificate degree photo payslip portfolio upload attachment vault', //
  ),
  FindEntry(
    FindKind.screen,
    'Settings',
    'Server, accounts and look',
    route: '/settings',
    words: 'options preferences setup configuration', //
  ),
  FindEntry(
    FindKind.screen,
    'Site logins',
    'Sign-ins at employers and job sites',
    page: FindPage.siteLogins,
    words: 'login password account sign in employer workday saved', //
  ),
  FindEntry(
    FindKind.screen,
    'Phone alerts',
    'Pop-ups on this phone',
    page: FindPage.phoneAlerts,
    words: 'notification notifications push ring sound ntfy telegram', //
  ),
  FindEntry(
    FindKind.screen,
    'Report',
    'Applications and emails over time',
    route: '/report',
    words: 'numbers statistics stats week month chart results count',
    tools: {'tracker_report'}, //
  ),
  FindEntry(
    FindKind.screen,
    'Server status',
    'Is everything connected',
    route: '/status',
    words: 'health working connection online version problem broken check',
    tools: {'hub_status'}, //
  ),
  FindEntry(
    FindKind.screen,
    'All tools',
    'Every tool as a form',
    route: '/tools',
    words: 'advanced developer expert raw', //
  ),

  // Actions
  FindEntry(
    FindKind.action,
    'Start applying',
    'Search, match and apply in one go',
    route: '/tools/autopilot_run',
    extra: _practice,
    words: 'apply run autopilot automatic begin go now',
    goesOut: true,
    tools: {'autopilot_run'}, //
  ),
  FindEntry(
    FindKind.action,
    'Find HR emails',
    'Email addresses of recruiters',
    route: '/search?mode=hr',
    words: 'recruiter contact address search outreach find',
    tools: {'find_hr_emails'}, //
  ),
  FindEntry(
    FindKind.action,
    'Find hiring posts',
    'People on LinkedIn who are hiring',
    route: '/search?mode=posts',
    words: 'linkedin post feed hiring scan',
    tools: {'scan_hiring_posts'}, //
  ),
  FindEntry(
    FindKind.action,
    'Search company pages',
    'Jobs on the pages of employers',
    route: '/search?mode=career',
    words: 'career careers website company site employer scan',
    tools: {'career_scan'}, //
  ),
  FindEntry(
    FindKind.action,
    'Link an account',
    'Sign in at LinkedIn, Naukri or Indeed',
    route: '/tools/login_platform',
    words: 'login log in sign in connect linkedin naukri indeed google',
    tools: {'login_platform'}, //
  ),
  FindEntry(
    FindKind.action,
    'Write to a company',
    'Send one email',
    route: '/tools/send_email',
    extra: _practice,
    words: 'mail message recruiter compose new',
    goesOut: true,
    tools: {'send_email'}, //
  ),
  FindEntry(
    FindKind.action,
    'Update resume on Naukri',
    'Send your saved resume there',
    route: '/tools/sync_resume',
    extra: _practice,
    words: 'cv sync upload naukri profile refresh',
    goesOut: true,
    tools: {'sync_resume'}, //
  ),

  // Settings
  FindEntry(
    FindKind.setting,
    'Automatic mode',
    'Turn it on or off on Home',
    route: '/',
    words: 'pause stop resume kill switch autopilot off on',
    tools: {'autopilot_stop'}, //
  ),
  FindEntry(
    FindKind.setting,
    'Sending for real',
    'Practice or real applications',
    route: '/settings/profile?section=sending',
    words: 'live dry run practice mode safety enable send', //
  ),
  FindEntry(
    FindKind.setting,
    'Daily limit',
    'How many applications a day',
    route: '/settings/profile?section=limits',
    words: 'max maximum number cap per day limits', //
  ),
  FindEntry(
    FindKind.setting,
    'Light or dark',
    'Colours of the app',
    route: '/settings?focus=appearance',
    words: 'theme dark mode night appearance colour color look palette', //
  ),
  FindEntry(
    FindKind.setting,
    'Server address',
    'Where your server is',
    route: '/settings?focus=server',
    words: 'url web address connect disconnect host', //
  ),
  FindEntry(
    FindKind.setting,
    'Access code',
    'The code for your server',
    route: '/settings?focus=token',
    words: 'token password key api connect', //
  ),
  FindEntry(
    FindKind.setting,
    'Gmail',
    'Link it or change the app password',
    route: '/settings',
    words: 'email mail google app password link', //
  ),
  FindEntry(
    FindKind.setting,
    'Telegram',
    'Alerts by Telegram',
    route: '/settings',
    words: 'bot message notification', //
  ),
  FindEntry(
    FindKind.setting,
    'AI and search keys',
    'Keys of other services',
    route: '/settings',
    words: 'openai groq kiro model provider api key firecrawl jina serpapi ollama', //
  ),
  FindEntry(
    FindKind.setting,
    'Safety rules',
    'Limits that always hold',
    route: '/settings',
    words: 'protection email hours blocked', //
  ),
  FindEntry(
    FindKind.setting,
    'Check for updates',
    'A newer version of the app',
    route: '/settings',
    words: 'update version new install apk upgrade', //
  ),
];

/// Plain names and other words for the tools of the server. A tool that is not
/// here still opens, under the name [ToolSpec.title] makes of it.
const _toolWords = <String, (String, String)>{
  'review_application': (
    'Say what became of an application',
    'confirm sent not sent outcome check',
  ),
  'apply_jobs': ('Apply on job boards', 'apply linkedin naukri indeed board'),
  'apply_to_jobs': ('Apply to chosen jobs', 'apply selected job'),
  'career_apply': (
    'Company career applications',
    'apply company form employer',
  ),
  'search_jobs': ('Search LinkedIn jobs', 'find linkedin public'),
  'job_detail': ('Read a LinkedIn posting', 'description details text'),
  'tailor_application': (
    'Prepare an application for one job',
    'tailor fit cover letter',
  ),
  'prepare_linkedin': (
    'Prepare the LinkedIn helper',
    'linkedin glassdoor foundit bot',
  ),
  'career_page_scan': (
    'Read career pages you paste',
    'link website board greenhouse lever',
  ),
  'career_page_results': ('Jobs found on career pages', 'results career scan'),
  'hiring_post_queries': (
    'Ideas to search for hiring posts',
    'query queries linkedin web',
  ),
  'add_hr_contact': ('Add a contact', 'new recruiter person save email'),
  'send_hr_emails': ('Send HR emails', 'mail recruiters bulk outreach'),
  'run_status': ('Progress of one task', 'run log state'),
  'list_jobs': ('List saved jobs', 'jobs pipeline'),
  'job_match': ('Compare a job with your resume', 'match skills gap score fit'),
  'find_contact': ('Find a contact for a job', 'recruiter email address'),
  'verify_email': ('Check an email address', 'valid real exists mailbox'),
  'compose_email': ('Write an application email', 'draft letter mail'),
  'generate_linkedin_pitch': (
    'Write a LinkedIn introduction',
    'pitch connect note message',
  ),
  'cancel_run': ('Stop a task', 'cancel end abort'),
  'suppress_contact': (
    'Never write to an address again',
    'block opt out unsubscribe suppress',
  ),
  'guard_job_posting': (
    'Check a posting for tricks',
    'scam fraud fake safe injection',
  ),
  'verify_resume_pdf': ('Check your resume', 'cv ats keywords readable test'),
  'find_company_emails': (
    'Find emails at a company',
    'address contact recruiter',
  ),
  'mailscout_find_emails': ('Find emails with MailScout', 'address company'),
  'verdict_email_tool': ('Find emails with Verdict', 'address verify company'),
  'lead_finder_search': (
    'Find people at companies',
    'lead manager decision maker',
  ),
  'resume_info': ('Which resume is used', 'cv file name size'),
  'resume_to_profile': (
    'Fill the profile from your resume',
    'cv read import facts',
  ),
  'unlink_platform': (
    'Remove a saved sign-in',
    'logout log out disconnect unlink',
  ),
  'scheduler_status': (
    'When the next automatic run is',
    'schedule timer next interval',
  ),
  'search_results': ('Jobs of a finished search', 'results found'),
  'alarm_delete': ('Delete a start time', 'alarm remove'),
  'alarm_run_now': ('Run a start time now', 'alarm at once'),
  'whatsapp_unlink': ('Unlink WhatsApp', 'logout remove number'),
  'whatsapp_settings': (
    'WhatsApp message and limit',
    'template daily pause text',
  ),
  'whatsapp_import_numbers': (
    'Add phone numbers for WhatsApp',
    'import paste contacts list',
  ),
  'whatsapp_contacts': ('WhatsApp list', 'numbers people sent replied'),
  'whatsapp_send': ('Send WhatsApp messages', 'message bulk outreach'),
  'queue_status': ('Waiting tasks', 'queue line running next'),
  'attention_list': ('Open requests for you', 'sign in check code needs me'),
  'attention_history': ('Past requests for you', 'history sign in check code'),
  'form_questions': ('Form questions without an answer', 'ask pending'),
  'form_answer': ('Save an answer to a form question', 'reply'),
  'decide_message': ('Say if a message was sent', 'unsure email confirm'),
  'retry_outage_jobs': (
    'Retry jobs stopped by an outage',
    'again mail down failed',
  ),
  'attention_resolve': ('Close an open request', 'done skip sign in'),
};

/// The plain name of a tool, for quick find and the list of all tools.
String plainToolName(ToolSpec tool) => _toolWords[tool.name]?.$1 ?? tool.title;

/// Tools whose own form can send something to other people.
bool toolGoesOut(ToolSpec tool) =>
    !tool.readOnly &&
    (const {
          'apply_jobs',
          'apply_to_jobs',
          'career_apply',
          'autopilot_run',
          'send_hr_emails',
          'send_email',
          'whatsapp_send',
          'sync_resume',
          'alarm_run_now',
          'retry_outage_jobs',
        }.contains(tool.name) ||
        tool.destructive && tool.properties.containsKey('dry_run'));

String _plain(String text) {
  const from = 'àáâãäåçèéêëìíîïñòóôõöùúûüýÿœæß';
  const to = [
    'a', 'a', 'a', 'a', 'a', 'a', 'c', 'e', 'e', 'e', 'e', 'i', 'i', //
    'i', 'i', 'n', 'o', 'o', 'o', 'o', 'o', 'u', 'u', 'u', 'u', 'y',
    'y', 'oe', 'ae', 'ss',
  ];
  final out = StringBuffer();
  for (final sign in text.toLowerCase().split('')) {
    final at = from.indexOf(sign);
    out.write(at < 0 ? sign : to[at]);
  }
  return '$out';
}

// Letters of every language, and the signs of C++, C# and .NET.
final _notWord = RegExp(r'[^\p{L}\p{N}+#]+', unicode: true);
List<String> _split(String text) => [
  for (final word in _plain(text).split(_notWord))
    if (word.isNotEmpty) word,
];

/// Words that say nothing about what is looked for.
const _filler = {
  'the', 'a', 'an', 'my', 'me', 'to', 'of', 'in', 'on', 'for', 'and', //
  'i', 'is', 'it', 'please', 'how', 'do', 'open', 'show', 'go', 'want', 'where',
};

/// How many letters are wrong between [a] and [b], up to [most]. Two letters
/// that changed places count as one.
int _distance(String a, String b, int most) {
  if ((a.length - b.length).abs() > most) return most + 1;
  var older = List.filled(b.length + 1, 0);
  var old = List.generate(b.length + 1, (i) => i);
  for (var i = 1; i <= a.length; i++) {
    final row = List.filled(b.length + 1, i);
    var best = i;
    for (var j = 1; j <= b.length; j++) {
      final same = a[i - 1] == b[j - 1];
      var n = old[j - 1] + (same ? 0 : 1);
      if (old[j] + 1 < n) n = old[j] + 1;
      if (row[j - 1] + 1 < n) n = row[j - 1] + 1;
      if (i > 1 && j > 1 && a[i - 1] == b[j - 2] && a[i - 2] == b[j - 1]) {
        if (older[j - 2] + 1 < n) n = older[j - 2] + 1;
      }
      row[j] = n;
      if (n < best) best = n;
    }
    if (best > most) return most + 1;
    older = old;
    old = row;
  }
  return old[b.length];
}

/// How well the typed word [q] fits [word], 0 to 100.
int _wordFit(String q, String word) {
  if (q == word) return 100;
  if (word.startsWith(q)) return 88;
  if (q.length >= 4 && q == '${word}s') return 86;
  if (q.length >= 3 && word.contains(q)) return 55;
  final most = q.length >= 8
      ? 2
      : q.length >= 4
      ? 1
      : 0;
  if (most == 0) return 0;
  final whole = _distance(q, word, most);
  if (whole <= most) return 62 - whole * 8;
  // He is still typing the word.
  if (word.length > q.length) {
    final start = _distance(q, word.substring(0, q.length), most);
    if (start <= most) return 48 - start * 8;
  }
  return 0;
}

class _Indexed {
  _Indexed(this.entry)
    : title = _split(entry.title),
      words = _split('${entry.words} ${entry.tools.join(' ')}'),
      hint = _split(entry.hint),
      whole = _plain(entry.title);
  final FindEntry entry;
  final List<String> title;
  final List<String> words;
  final List<String> hint;
  final String whole;

  double fit(List<String> query, String typed) {
    var sum = 0.0;
    var inTitle = 0;
    for (final q in query) {
      var best = 0.0;
      void look(List<String> where, double weight) {
        for (final word in where) {
          final fit = _wordFit(q, word) * weight;
          if (fit > best) best = fit;
        }
      }

      look(title, 1);
      if (best > 0) inTitle++;
      look(words, .72);
      look(hint, .5);
      if (best == 0) return 0; // Every word counts.
      sum += best;
    }
    var fit = sum / query.length;
    if (whole == typed) {
      fit += 30;
    } else if (whole.startsWith(typed)) {
      fit += 12;
    }
    // A short title that is matched whole says more than a long one.
    if (inTitle > 0) fit += 6 * inTitle / title.length;
    return fit +
        switch (entry.kind) {
          FindKind.screen => 6,
          FindKind.action => 5,
          FindKind.setting => 4,
          FindKind.job => 2,
          FindKind.tool => 0,
        };
  }
}

/// Searches in everything the app can lead to.
class QuickFind {
  QuickFind({
    List<ToolSpec> tools = const [],
    Iterable<Map<String, dynamic>> jobs = const [],
  }) : _index = [
         for (final place in findPlaces) _Indexed(place),
         for (final job in _jobEntries(jobs)) _Indexed(job),
         for (final tool in tools)
           if (!_ownPage.contains(tool.name)) _Indexed(_toolEntry(tool)),
       ];

  final List<_Indexed> _index;

  static final _ownPage = {for (final place in findPlaces) ...place.tools};

  Iterable<FindEntry> get all => _index.map((i) => i.entry);

  static FindEntry _toolEntry(ToolSpec tool) => FindEntry(
    FindKind.tool,
    plainToolName(tool),
    'Tool',
    route: '/tools/${Uri.encodeComponent(tool.name)}',
    extra: tool.properties.containsKey('dry_run') ? _practice : null,
    words: '${tool.name} ${tool.title} ${_toolWords[tool.name]?.$2 ?? ''}',
    goesOut: toolGoesOut(tool),
  );

  static Iterable<FindEntry> _jobEntries(
    Iterable<Map<String, dynamic>> jobs,
  ) sync* {
    final seen = <int>{};
    for (final job in jobs) {
      final id = jobIdOf(job);
      final title = readText(job['title']);
      if (id == null || title.isEmpty || !seen.add(id)) continue;
      final company = readText(job['company']);
      final place = readText(job['location']);
      yield FindEntry(
        FindKind.job,
        title,
        [company, place].where((t) => t.isNotEmpty).join(', '),
        // The one address that opens a job, whatever its group.
        route: '/jobs?stage=review&job_id=$id',
        words: company,
      );
    }
  }

  /// Nothing typed yet: the places people go to most.
  static const _first = [
    'Jobs', 'Questions', 'Start applying', 'Recruiter inbox', //
    'Profile', 'Resume', 'Settings',
  ];

  /// The best first. Empty: nothing fits. [jobs]: how many jobs at most, so
  /// that they do not push away everything else.
  List<FindEntry> search(String text, {int most = 20, int jobs = 8}) {
    final typed = _split(text).join(' ');
    final words = _split(text);
    final asked = [
      for (final word in words)
        if (!_filler.contains(word)) word,
    ];
    final query = asked.isEmpty ? words : asked;
    if (query.isEmpty) {
      return [
        for (final title in _first)
          findPlaces.firstWhere((place) => place.title == title),
      ];
    }
    final found = <(double, int, FindEntry)>[];
    for (final (i, item) in _index.indexed) {
      final fit = item.fit(query, typed);
      if (fit > 0) found.add((fit, i, item.entry));
    }
    found.sort((a, b) {
      final better = b.$1.compareTo(a.$1);
      return better != 0 ? better : a.$2.compareTo(b.$2);
    });
    final out = <FindEntry>[];
    var jobsLeft = jobs;
    for (final (_, _, entry) in found) {
      if (entry.kind == FindKind.job && jobsLeft-- <= 0) continue;
      out.add(entry);
      if (out.length == most) break;
    }
    return out;
  }
}

/// Up to 100 open jobs for quick find. Asked only while it is open.
final _findableJobsProvider =
    FutureProvider.autoDispose<List<Map<String, dynamic>>>((ref) async {
      final r = await requireClient(ref).call('list_jobs', {
        'limit': 100,
        'active_only': true,
        'sort': 'newest',
      });
      return r.isError || r.result is! Map
          ? const []
          : readRows((r.result as Map)['jobs']);
    }, retry: (_, _) => null);

/// Quick find over what the app knows now. It works at once and without the
/// server; tools and jobs join when they are there.
final quickFindProvider = Provider.autoDispose<QuickFind>((ref) {
  final connected = ref.watch(clientProvider) != null;
  return QuickFind(
    tools:
        ref.watch(knownToolsProvider.select((known) => known.value)) ??
        const [],
    jobs: [
      if (connected) ...[
        ...?ref.watch(_findableJobsProvider).value,
        ...readRows(
          ref.watch(
            knownJobsProvider(firstJobsFilter)
                .select((known) => known.value?['jobs']),
          ),
        ),
        ...readRows(
          ref.watch(
            knownReviewProvider.select((known) => known.value?['items']),
          ),
        ),
      ],
    ],
  );
});
