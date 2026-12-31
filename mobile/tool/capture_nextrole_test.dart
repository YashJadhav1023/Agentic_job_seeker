// Renders every NextRole screen to PNG with synthetic data. No live server,
// account or emulator is used: the real app, router and providers run against
// the in-memory HTTP server at the bottom half of this file.
//
//   flutter test tool/capture_nextrole_test.dart --dart-define=CAPTURE_UI=true
//
// Optional --dart-define values:
//   CAPTURE_DIR=<folder>      output folder (default build/review/nextrole)
//   CAPTURE_ONLY=home,jobs*   names to render; a trailing * matches a prefix
//   CAPTURE_THEMES=A-light,C-dark   A is Morning Blue, C is Plum and Cream
//                             (default A-light,A-dark,C-light,C-dark); light and
//                             dark alone mean A
//   CAPTURE_BARS=solid        glass (default), solid (switched off) or contrast
//                             (the phone asks for high contrast)
//   CAPTURE_SCROLL=200        scroll the page this far first, to see what the
//                             glass bars do over content
//   CAPTURE_WIDTH=320         logical width (default 390)
//   CAPTURE_HEIGHT=2400       logical height (default 844); tall = whole page
//   CAPTURE_TEXT_SCALE=1.5    system font scale (default 1)
//   CAPTURE_SCALE=2           output pixels per logical pixel (default 1)
//
// Two limits: characters missing from Plus Jakarta Sans (such as a check mark)
// show as a box here because Android's fallback fonts are not available, and
// the *-error pictures are taken after the automatic retries have ended.
//
// Each picture is its own test, named "<name> <theme>". A screen that throws,
// overflows or cannot be opened fails under that name, the others still run,
// and a picture of what was on screen is saved when there is one. The result
// of every picture is also written to <CAPTURE_DIR>/_report.txt.
//
// Screens are reached through routes, ValueKeys and fixture text only, so the
// harness does not depend on the look or wording of the app.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/screens/phone_alerts_screen.dart';
import 'package:agentic_job_seeker/ui/screens/site_logins_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
// Only the test fake below needs the platform interface of webview_flutter.
// ignore: depend_on_referenced_packages
import 'package:webview_flutter_platform_interface/webview_flutter_platform_interface.dart';

const _capture = bool.fromEnvironment('CAPTURE_UI');
const _outDir = String.fromEnvironment(
  'CAPTURE_DIR',
  defaultValue: 'build/review/nextrole',
);
const _only = String.fromEnvironment('CAPTURE_ONLY');
const _themes = String.fromEnvironment(
  'CAPTURE_THEMES',
  defaultValue: 'A-light,A-dark,C-light,C-dark',
);
const _bars = String.fromEnvironment('CAPTURE_BARS', defaultValue: 'glass');
const _scrollText = String.fromEnvironment('CAPTURE_SCROLL', defaultValue: '0');
// Text defines, because Dart has no double.fromEnvironment.
const _widthText = String.fromEnvironment('CAPTURE_WIDTH', defaultValue: '390');
const _heightText = String.fromEnvironment(
  'CAPTURE_HEIGHT',
  defaultValue: '844',
);
const _textScaleText = String.fromEnvironment(
  'CAPTURE_TEXT_SCALE',
  defaultValue: '1',
);
const _scaleText = String.fromEnvironment('CAPTURE_SCALE', defaultValue: '1');

// ---------------------------------------------------------------------------
// What to render
// ---------------------------------------------------------------------------

enum _Net { live, empty, loading, error, disconnected }

/// The synthetic account a picture is taken from.
class _World {
  const _World({
    this.net = _Net.live,
    this.attention = false,
    this.quiet = false,
    this.paused = false,
    this.newUser = false,
    this.searchDone = true,
    this.whatsappLinked = true,
    this.updateOffered = false,
    this.indeedLinked = true,
    this.noRuns = false,
    this.runningCalm = false,
    this.practice = false,
    this.noQueue = false,
    this.decide = false,
    this.servicesDown = false,
    this.noLimit = false,
    this.waits = false,
    this.oldServer = false,
    this.offlineAnswer = false,
  });

  final bool noRuns;
  final bool runningCalm;
  final bool practice;
  final bool noQueue;

  /// Messages of unknown delivery, old jobs of an outage, a likely receipt.
  final bool decide;

  /// Gmail, the AI and the disk of the server.
  final bool servicesDown;

  /// The owner turned the limit on applications off.
  final bool noLimit;

  /// LinkedIn has a break, so a saved answer is not used at once.
  final bool waits;

  /// A server without the parts that came with the no-limit switch.
  final bool oldServer;

  /// The answer to a mail question does not reach the server.
  final bool offlineAnswer;

  final _Net net;

  /// The bot is blocked right now: sign-in, code, question and captcha.
  final bool attention;

  /// Nothing running and nothing waiting for the owner.
  final bool quiet;
  final bool paused;

  /// Connected, but resume and accounts are not set up yet.
  final bool newUser;
  final bool searchDone;
  final bool whatsappLinked;
  final bool updateOffered;
  final bool indeedLinked;
}

class _Shot {
  const _Shot(
    this.name,
    this.route, {
    this.world = const _World(),
    this.extra,
    this.page,
    this.steps,
    this.images = false,
  });

  final String name;
  final String route;
  final _World world;

  /// go_router extra for a pushed route.
  final Object? extra;

  /// A screen with no route of its own, pushed on top of [route].
  final Widget Function()? page;
  final Future<void> Function(WidgetTester tester)? steps;

  /// The screen decodes bitmaps, which needs real time.
  final bool images;

  /// The tab a full-screen route is pushed from, so that it shows Back as it
  /// does on the phone. Null for the tabs and pages that live inside them.
  String? get openedFrom {
    final path = Uri.parse(route).path;
    if (_tabPaths.contains(path)) return null;
    return path.startsWith('/runs/') ? '/runs' : '/menu';
  }
}

const _tabPaths = {
  '/',
  '/search',
  '/jobs',
  '/runs',
  '/menu',
  '/settings/resume',
  '/documents',
};

const _copilotExtra = {
  'job_id': 204,
  'task_id': 2004,
  'url': 'https://careers.fernhill.example/jobs/204',
  'title': 'DevOps Engineer',
  'company': 'Fernhill Software',
};
final _shots = <_Shot>[
  // The shared parts by themselves, to compare with the design.
  _Shot('parts', '/', page: _Parts.new),
  _Shot(
    'parts-sheet',
    '/',
    page: _Parts.new,
    steps: (t) => _tapText(t, 'Open a sheet'),
  ),
  // Home
  const _Shot('home-normal', '/', world: _World(noQueue: true)),
  const _Shot(
    'home-first',
    '/',
    world: _World(newUser: true, quiet: true, noRuns: true),
  ),
  const _Shot(
    'home-running',
    '/',
    world: _World(runningCalm: true, quiet: true),
  ),
  const _Shot(
    'home-practice',
    '/',
    world: _World(practice: true, noQueue: true),
  ),
  const _Shot('home-off-quiet', '/', world: _World(paused: true, quiet: true)),
  const _Shot('home', '/'),
  const _Shot('home-quiet', '/', world: _World(quiet: true)),
  const _Shot(
    'home-attention',
    '/',
    world: _World(attention: true),
    images: true,
  ),
  const _Shot('home-paused', '/', world: _World(paused: true)),
  const _Shot('home-setup', '/', world: _World(newUser: true, quiet: true)),
  _Shot(
    'home-update',
    '/',
    world: const _World(updateOffered: true),
    steps: _checkForUpdate,
  ),
  _Shot('home-alerts', '/', steps: (t) => _tap(t, _key('home-bell'))),
  _Shot(
    'today-applications',
    '/',
    steps: (t) => _tap(t, _key('cap:applications')),
  ),
  _Shot('today-emails', '/', steps: (t) => _tap(t, _key('cap:emails'))),

  // Search
  const _Shot('search', '/search'),
  const _Shot('search-career', '/search?mode=career'),
  const _Shot('search-posts', '/search?mode=posts'),
  const _Shot('search-hr', '/search?mode=hr'),
  _Shot(
    'search-progress',
    '/search',
    world: const _World(searchDone: false),
    steps: _startSearch,
  ),
  _Shot('search-results', '/search', steps: _startSearch),

  // Jobs
  const _Shot('jobs', '/jobs'),
  const _Shot('jobs-review', '/jobs?stage=review'),
  const _Shot('jobs-applied', '/jobs?stage=applied'),
  const _Shot('jobs-skipped', '/jobs?stage=skipped'),
  _Shot('jobs-selected', '/jobs', steps: _selectJobs),
  _Shot('job-detail', '/jobs', steps: (t) => _tapText(t, 'Platform Engineer')),
  _Shot(
    'job-detail-applied',
    '/jobs?stage=applied',
    steps: (t) => _tapText(t, 'Senior DevOps Engineer'),
  ),
  _Shot('job-apply', '/jobs', steps: _openApplySheet),
  const _Shot('job-answer', '/jobs?stage=review&job_id=201'),
  const _Shot('job-unconfirmed', '/jobs?stage=review&job_id=203'),
  const _Shot('job-company-site', '/jobs?stage=review&job_id=204'),
  const _Shot('job-error', '/jobs?stage=review&job_id=207'),

  // What only the owner can decide, and what is paused
  const _Shot('decide-home', '/', world: _World(decide: true, noQueue: true)),
  const _Shot(
    'decide-home-calm',
    '/',
    world: _World(decide: true, quiet: true),
  ),
  _Shot(
    'decide-home-bell',
    '/',
    world: const _World(decide: true, servicesDown: true),
    steps: (t) => _tap(t, _key('home-bell')),
  ),
  const _Shot('decide-page', '/decisions', world: _World(decide: true)),
  _Shot(
    'decide-not-sent',
    '/decisions',
    world: const _World(decide: true),
    steps: (t) => _tap(t, _key('not-sent-email-31')),
  ),
  _Shot(
    'decide-retry-all',
    '/decisions',
    world: const _World(decide: true),
    steps: (t) => _tap(t, _key('outage-retry-all')),
  ),
  _Shot(
    'decide-retry-maybe',
    '/decisions',
    world: const _World(decide: true),
    steps: (t) => _tap(t, _key('outage-retry-409')),
  ),
  const _Shot(
    'receipt-jobs',
    '/jobs?stage=review',
    world: _World(decide: true),
  ),
  const _Shot(
    'receipt-job',
    '/jobs?stage=review&job_id=203',
    world: _World(decide: true),
  ),
  _Shot(
    'receipt-mail',
    '/jobs?stage=review',
    world: const _World(decide: true),
    steps: (t) => _tap(t, _key('receipt-look')),
  ),
  _Shot(
    'receipt-no',
    '/jobs?stage=review',
    world: const _World(decide: true),
    steps: _sayNo,
  ),
  _Shot(
    'receipt-not-saved',
    '/jobs?stage=review&job_id=203',
    world: const _World(decide: true, offlineAnswer: true),
    steps: _sayNo,
  ),
  const _Shot(
    'service-home',
    '/',
    world: _World(servicesDown: true, quiet: true),
  ),
  const _Shot('limit-profile', '/settings/profile?section=limits'),
  const _Shot(
    'limit-profile-none',
    '/settings/profile?section=limits',
    world: _World(noLimit: true),
  ),
  const _Shot(
    'limit-profile-old',
    '/settings/profile?section=limits',
    world: _World(oldServer: true),
  ),
  const _Shot(
    'limit-home-none',
    '/',
    world: _World(noLimit: true, quiet: true),
  ),
  const _Shot(
    'limit-schedule-none',
    '/runs?view=schedule',
    world: _World(noLimit: true),
  ),
  const _Shot('limit-report-none', '/status', world: _World(noLimit: true)),
  _Shot(
    'answer-saved',
    '/jobs?stage=review&job_id=202',
    world: const _World(waits: true),
    steps: (t) async {
      final field = _key('review-question-answer-3');
      await _reveal(t, field);
      await t.enterText(field, '4');
      await _settle(t);
      await _tap(t, _buttons<NrSheet>(RegExp('^Save')));
    },
  ),
  _Shot(
    'review-selected',
    '/jobs?stage=review',
    steps: (t) => _tap(t, _key('review-select-all:answer')),
  ),

  // Activity
  const _Shot('runs', '/runs'),
  const _Shot('run-detail', '/runs/fx-naukri-today'),
  const _Shot('run-detail-live', '/runs/fx-live'),
  const _Shot('run-detail-emails', '/runs/fx-email-today'),
  const _Shot('run-detail-search', '/runs/fx-search-yesterday'),
  const _Shot('run-detail-failed', '/runs/fx-indeed-failed'),
  const _Shot('failed', '/runs/fx-linkedin-failed'),
  const _Shot('failed-unknown', '/runs/fx-unknown-failed'),
  _Shot('runs-menu', '/runs', steps: (t) => _tap(t, _key('runs-filter-pills'))),
  _Shot('runs-stop', '/runs', steps: (t) => _tap(t, _key('runs-stop:fx-live'))),
  _Shot(
    'alarm-sheet',
    '/runs?view=schedule',
    steps: (t) => _tap(
      t,
      find.byWidgetPredicate(
        (w) =>
            w.key is ValueKey<String> &&
            (w.key! as ValueKey<String>).value.startsWith('alarm-menu:'),
      ),
    ),
  ),
  const _Shot('start-off', '/tools/autopilot_run', world: _World(paused: true)),
  _Shot(
    'start-real',
    '/tools/autopilot_run',
    steps: (t) => _tap(t, _key('start-mode:real')),
  ),
  _Shot(
    'search-boards',
    '/search',
    steps: (t) => _tap(t, _key('search-boards')),
  ),
  _Shot('search-where', '/search', steps: (t) => _tap(t, _key('search-where'))),
  _Shot(
    'search-hr-menu',
    '/search?mode=hr',
    steps: (t) => _tap(t, _key('search-hr:more')),
  ),
  _Shot(
    'search-select',
    '/search',
    steps: (t) async {
      await _startSearch(t);
      await _tap(t, find.text('Select several'));
      await _tap(t, find.text('Select all'));
    },
  ),
  _Shot('wa-unlink', '/whatsapp', steps: (t) => _tap(t, _key('wa-unlink'))),
  const _Shot('runs-schedule', '/runs?view=schedule'),
  _Shot(
    'schedule-editor',
    '/runs?view=schedule',
    steps: (t) => _tap(t, _key('schedule:new-alarm')),
  ),

  // More
  const _Shot('menu', '/menu'),
  const _Shot('resume', '/settings/resume'),
  const _Shot('resume-ats', '/tools/verify_resume_pdf'),
  const _Shot('documents', '/documents'),
  const _Shot('settings', '/settings'),
  const _Shot('settings-server', '/settings?focus=server'),
  _Shot('phone-alerts', '/menu', page: () => const PhoneAlertsScreen()),
  const _Shot('profile', '/settings/profile'),
  const _Shot('profile-sending', '/settings/profile?section=sending'),
  const _Shot('settings-appearance', '/settings?focus=appearance'),
  _Shot(
    'settings-sheet',
    '/settings',
    steps: (t) => _tap(t, find.byKey(const ValueKey('settings-server'))),
  ),
  _Shot(
    'copilot-list',
    '/copilot',
    extra: _copilotExtra,
    steps: (t) => _tapText(t, 'answer needed'),
  ),
  _Shot(
    'copilot-answer',
    '/copilot',
    extra: _copilotExtra,
    steps: (t) => _tap(t, _buttons(RegExp('^Answer'))),
  ),
  _Shot(
    'remote-view-menu',
    '/attention/41/view',
    world: const _World(attention: true),
    images: true,
    steps: (t) => _tap(t, find.byKey(const ValueKey('remote-view-menu'))),
  ),
  _Shot(
    'remote-view-keys',
    '/attention/41/view',
    world: const _World(attention: true),
    images: true,
    steps: (t) => _tap(t, find.byKey(const ValueKey('remote-view-keys'))),
  ),
  const _Shot('profile-answers', '/settings/profile?section=answers'),
  _Shot(
    'profile-master',
    '/settings/profile',
    steps: (t) => _tapText(t, 'Master profile'),
  ),
  _Shot(
    'profile-contact',
    '/settings/profile',
    steps: (t) => _tapText(t, 'Contact and location'),
  ),
  _Shot(
    'profile-role',
    '/settings/profile',
    steps: (t) => _tapText(t, 'Role and experience'),
  ),
  _Shot(
    'profile-pay',
    '/settings/profile',
    steps: (t) => _tapText(t, 'Pay and notice period'),
  ),
  _Shot(
    'profile-education',
    '/settings/profile',
    steps: (t) => _tapText(t, 'Education and eligibility'),
  ),
  _Shot(
    'profile-links',
    '/settings/profile',
    steps: (t) => _tapText(t, 'Links and cover note'),
  ),
  _Shot(
    'profile-screening',
    '/settings/profile',
    steps: (t) => _tapText(t, 'Screening answers'),
  ),
  const _Shot(
    'profile-incomplete',
    '/settings/profile',
    world: _World(newUser: true),
  ),
  _Shot(
    'profile-answer-sheet',
    '/settings/profile?section=answers',
    steps: (t) => _tap(t, find.text('Answer')),
  ),
  _Shot('site-logins', '/menu', page: () => const SiteLoginsScreen()),
  _Shot(
    'site-login-sheet',
    '/menu',
    page: () => const SiteLoginsScreen(),
    steps: (t) => _tapText(t, 'Quillstack'),
  ),
  _Shot(
    'menu-search',
    '/menu',
    steps: (t) async {
      await _tap(t, find.byKey(const ValueKey('menu-search')));
      await t.enterText(find.byType(TextField).first, 'email');
      await _settle(t);
    },
  ),
  _Shot('menu-advanced', '/menu', steps: (t) => _tapText(t, 'Advanced')),
  _Shot(
    'resume-report',
    '/tools/verify_resume_pdf',
    steps: (t) => _tap(t, _buttons(RegExp('^Check my resume score'))),
  ),
  const _Shot('naukri-alerts', '/naukri-alerts'),

  // Pushed screens
  const _Shot('questions', '/questions'),
  const _Shot('questions-empty', '/questions', world: _World(quiet: true)),
  const _Shot('contacts', '/contacts'),
  const _Shot('inbox', '/inbox'),
  _Shot(
    'inbox-reply',
    '/inbox',
    steps: (t) => _tapText(t, 'Interview slots for Platform Engineer'),
  ),
  const _Shot('whatsapp', '/whatsapp'),
  const _Shot(
    'whatsapp-unlinked',
    '/whatsapp',
    world: _World(whatsappLinked: false),
  ),
  const _Shot('report', '/report'),
  const _Shot('status', '/status'),
  const _Shot('tools', '/tools'),
  const _Shot('autopilot', '/tools/autopilot_run'),
  const _Shot('tool-apply', '/tools/apply_jobs'),
  _Shot(
    'tool-apply-confirm',
    '/tools/apply_jobs',
    steps: (t) async {
      await _tap(t, find.byKey(const ValueKey('field:dry_run')));
      await _tap(t, _buttons(RegExp('^Start')));
    },
  ),
  const _Shot('tool-find-emails', '/tools/find_hr_emails'),
  const _Shot('tool-send-emails', '/tools/send_hr_emails'),
  const _Shot('tool-verify-email', '/tools/verify_email'),
  const _Shot(
    'link-account',
    '/tools/login_platform',
    world: _World(indeedLinked: false),
  ),
  const _Shot(
    'remote-view',
    '/attention/41/view',
    world: _World(attention: true),
    images: true,
  ),
  const _Shot(
    'copilot',
    '/copilot',
    extra: {
      'job_id': 204,
      'task_id': 2004,
      'url': 'https://careers.fernhill.example/jobs/204',
      'title': 'DevOps Engineer',
      'company': 'Fernhill Software',
    },
  ),

  // The five tabs without data
  for (final (name, route) in const [
    ('home', '/'),
    ('search', '/search'),
    ('jobs', '/jobs'),
    ('runs', '/runs'),
    ('menu', '/menu'),
  ])
    for (final net in const [
      _Net.disconnected,
      _Net.empty,
      _Net.loading,
      _Net.error,
    ])
      _Shot('$name-${net.name}', route, world: _World(net: net)),
];

// ---------------------------------------------------------------------------
// Moving around
// ---------------------------------------------------------------------------

Finder _key(String key) => find.byKey(ValueKey(key));

/// Bounded, because skeletons and progress bars never stop animating.
Future<void> _settle(WidgetTester tester, {int frames = 25}) async {
  for (var i = 0; i < frames; i++) {
    await tester.pump(const Duration(milliseconds: 80));
    if (i > 3 && !tester.binding.hasScheduledFrame) return;
  }
}

/// Scrolls until [finder] is built and clear of the floating bottom bar.
Future<void> _reveal(WidgetTester tester, Finder finder) async {
  for (var i = 0; i < 20 && finder.hitTestable().evaluate().isEmpty; i++) {
    if (finder.evaluate().isNotEmpty) {
      await Scrollable.ensureVisible(finder.evaluate().first, alignment: 0.4);
      await _settle(tester, frames: 4);
      if (finder.hitTestable().evaluate().isNotEmpty) return;
    }
    final lists = find
        .byWidgetPredicate(
          (w) =>
              w is Scrollable &&
              axisDirectionToAxis(w.axisDirection) == Axis.vertical,
        )
        .hitTestable();
    if (lists.evaluate().isEmpty) break;
    await tester.drag(lists.first, const Offset(0, -300), warnIfMissed: false);
    await _settle(tester, frames: 4);
  }
  if (finder.hitTestable().evaluate().isEmpty) {
    throw TestFailure('Not on screen: ${finder.describeMatch(Plurality.one)}');
  }
}

/// The question takes no tap in its first half second.
Future<void> _sayNo(WidgetTester tester) async {
  await tester.pump(const Duration(milliseconds: 600));
  await _tap(tester, _key('receipt-no').last);
}

Future<void> _tap(WidgetTester tester, Finder finder) async {
  await _reveal(tester, finder);
  await tester.tap(finder.hitTestable().first);
  await _settle(tester);
}

/// [text] must be fixture data (a job title, a subject), never app wording.
Future<void> _tapText(WidgetTester tester, String text) =>
    _tap(tester, find.textContaining(text, findRichText: true));

/// Buttons whose text matches [wording], optionally only inside a [T].
/// Walks up from each text once: nested descendant/ancestor finders take
/// minutes on a full page.
Finder _buttons<T extends Widget>(RegExp wording) =>
    find.byElementPredicate((element) {
      final widget = element.widget;
      if (widget is! ButtonStyleButton && widget is! InkWell) return false;
      if (T != Widget && element.findAncestorWidgetOfExactType<T>() == null) {
        return false;
      }
      var found = false;
      void visit(Element child) {
        if (found) return;
        final text = child.widget;
        if (text is RichText && wording.hasMatch(text.text.toPlainText())) {
          found = true;
          return;
        }
        child.visitChildren(visit);
      }

      element.visitChildren(visit);
      return found;
    });

/// Presses the main button of the search form: the last button on the page
/// that says it finds or searches for jobs.
Future<void> _startSearch(WidgetTester tester) async {
  final button = _buttons(
    RegExp(r'^(find|search|start)\b.*(job|search|match)', caseSensitive: false),
  );
  await _reveal(tester, button);
  await tester.tap(button.hitTestable().last);
  await _settle(tester, frames: 40);
  if (_key('search-form').hitTestable().evaluate().isNotEmpty &&
      _key('search-progress').evaluate().isEmpty) {
    throw TestFailure('The search did not start.');
  }
}

/// Home looks for an update by itself only after a frame reached the GPU, which
/// never happens in a test. Ask in Settings and come back to Home instead.
Future<void> _checkForUpdate(WidgetTester tester) async {
  final navigator = tester.state<NavigatorState>(find.byType(Navigator).first);
  unawaited(GoRouter.of(navigator.context).push('/settings'));
  await _settle(tester);
  await _tap(tester, find.text('Check for updates'));
  navigator.popUntil((route) => route.isFirst);
  await _settle(tester);
}

/// Selects jobs with checkboxes, or by long press when there are none.
Future<void> _selectJobs(WidgetTester tester) async {
  final boxes = find.byType(Checkbox).hitTestable();
  if (boxes.evaluate().isNotEmpty) {
    await tester.tap(boxes.first);
    await _settle(tester);
    if (boxes.evaluate().length > 1) await tester.tap(boxes.at(1));
  } else {
    final row = find.textContaining('Platform Engineer').hitTestable();
    await tester.longPress(row.first);
    await _settle(tester);
    final next = find.textContaining('Site Reliability').hitTestable();
    if (next.evaluate().isNotEmpty) await tester.tap(next.first);
  }
  await _settle(tester);
}

/// Opens the check-before-applying sheet from a job's detail sheet, or from
/// the job list when the detail has no apply button.
Future<void> _openApplySheet(WidgetTester tester) async {
  final wording = RegExp(r'^(review|apply)\b', caseSensitive: false);
  await _tapText(tester, 'Platform Engineer');
  try {
    await _tap(tester, _buttons<BottomSheet>(wording));
  } on TestFailure {
    // No apply button in the detail; use the list below.
  }
  if (_key('apply-now-button').evaluate().isEmpty) {
    if (find.byType(BottomSheet).evaluate().isNotEmpty) {
      // Close the detail sheet, which is on the root navigator.
      tester.state<NavigatorState>(find.byType(Navigator).first).pop();
      await _settle(tester);
    }
    await _selectJobs(tester);
    await _tap(tester, _buttons(wording));
  }
  if (_key('apply-now-button').evaluate().isEmpty) {
    throw TestFailure('The apply sheet (apply-now-button) did not open.');
  }
}

// ---------------------------------------------------------------------------
// Rendering
// ---------------------------------------------------------------------------

late Uint8List _signInPage;
late Uint8List _captcha;

final _report = <String>[];

List<_Shot> _selectedShots() {
  final wanted = [
    for (final n in _only.split(','))
      if (n.trim().isNotEmpty) n.trim(),
  ];
  if (wanted.isEmpty) return _shots;
  bool matches(String pattern, String name) => pattern.endsWith('*')
      ? name.startsWith(pattern.substring(0, pattern.length - 1))
      : name == pattern;
  return [
    for (final s in _shots)
      if (wanted.any((w) => matches(w, s.name))) s,
  ];
}

Iterable<String> _unknownNames() => _only
    .split(',')
    .map((n) => n.trim())
    .where((n) => n.isNotEmpty && !n.endsWith('*'))
    .where((n) => !_shots.any((s) => s.name == n));

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  if (!_capture) {
    test('captures are off', () {}, skip: 'Pass --dart-define=CAPTURE_UI=true');
    return;
  }
  setUpAll(() async {
    await _loadFonts();
    _signInPage = await _paintPng(const Size(1280, 780), _paintSignInPage);
    _captcha = await _paintPng(const Size(240, 80), _paintCaptcha);
  });
  test('CAPTURE_ONLY names exist', () {
    expect(
      _unknownNames(),
      isEmpty,
      reason: 'Known names: ${_shots.map((s) => s.name).join(', ')}',
    );
  });

  for (final shot in _selectedShots()) {
    for (final name in _themes.split(',').map((t) => t.trim())) {
      final theme = name.contains('-') ? name : 'A-$name';
      if (!RegExp(r'^[AC]-(light|dark)$').hasMatch(theme)) {
        test(
          'theme $name',
          () => fail('Themes: A-light, A-dark, C-light, C-dark'),
        );
        continue;
      }
      testWidgets(
        '${shot.name} $theme',
        (tester) => _render(tester, shot, theme),
      );
    }
  }
}

Future<void> _render(WidgetTester tester, _Shot shot, String theme) async {
  final width = double.parse(_widthText);
  final height = double.parse(_heightText);
  final scale = double.parse(_scaleText);
  tester.view.devicePixelRatio = scale;
  tester.view.physicalSize = Size(width, height) * scale;
  // A phone with a status bar and gesture navigation.
  final bars = FakeViewPadding(top: 32 * scale, bottom: 24 * scale);
  tester.view.padding = bars;
  tester.view.viewPadding = bars;
  tester.platformDispatcher.textScaleFactorTestValue = double.parse(
    _textScaleText,
  );
  tester.platformDispatcher.accessibilityFeaturesTestValue =
      FakeAccessibilityFeatures(highContrast: _bars == 'contrast');
  addTearDown(tester.view.reset);
  addTearDown(tester.platformDispatcher.clearAllTestValues);

  const updates = MethodChannel('nextrole/updates');
  tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
    updates,
    (call) async => {
      'installed': 91,
      'code': shot.world.updateOffered ? 92 : 91,
      'name': '1.0.92',
      'bytes': 24117248,
      'notes': 'Faster job list and clearer results.',
    },
  );
  addTearDown(
    () => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      updates,
      null,
    ),
  );
  WebViewPlatform.instance = _FakeWebViews();

  // Collect framework errors so one overflow does not lose the picture.
  final problems = <String>{};
  final previousOnError = FlutterError.onError;
  FlutterError.onError = (details) => problems.add(
    '${details.exceptionAsString().split('\n').first}'
    '${details.context == null ? '' : ' (${details.context!.toDescription()})'}',
  );
  // Render real blurred shadows (tests replace them with outlines).
  debugDisableShadows = false;

  final server = _FakeServer(shot.world);
  final container = ProviderContainer(
    overrides: [
      httpClientProvider.overrideWithValue(server.client),
      settingsStoreProvider.overrideWithValue(
        _MemorySettings(
          connected: shot.world.net != _Net.disconnected,
          theme: theme,
        ),
      ),
    ],
  );
  final boundary = GlobalKey();
  GoRouter? router;
  try {
    await container.read(settingsProvider.future);
    router = buildRouter(initialLocation: shot.openedFrom ?? shot.route);
    await tester.pumpWidget(
      RepaintBoundary(
        key: boundary,
        child: UncontrolledProviderScope(
          container: container,
          child: JobSeekerApp(router: router),
        ),
      ),
    );
    await _settle(tester);
    if (shot.openedFrom != null) {
      unawaited(router.push(shot.route, extra: shot.extra));
      await _settle(tester);
    }
    if (shot.page != null) {
      unawaited(
        router.routerDelegate.navigatorKey.currentState!.push(
          MaterialPageRoute<void>(builder: (_) => shot.page!()),
        ),
      );
      await _settle(tester);
    }
    if (shot.world.net == _Net.error) {
      // Providers retry quietly for about a minute before they give up.
      for (var i = 0; i < 90; i++) {
        await tester.pump(const Duration(seconds: 1));
      }
      await _settle(tester);
    }
    try {
      await shot.steps?.call(tester);
    } catch (error) {
      problems.add('Could not open: ${'$error'.trim().split('\n').first}');
    }
    if (shot.images) {
      for (var i = 0; i < 5; i++) {
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 40)),
        );
        await tester.pump(const Duration(milliseconds: 80));
      }
    }
    await _scrollBy(tester, double.parse(_scrollText));
    await _save(tester, boundary, '${shot.name}-$theme.png', scale);
  } catch (error) {
    problems.add('Could not render: ${'$error'.trim().split('\n').first}');
  } finally {
    final thrown = tester.takeException();
    if (thrown != null) problems.add('$thrown'.split('\n').first);
    FlutterError.onError = (_) {};
    await tester.pumpWidget(const SizedBox());
    container.dispose();
    server.release();
    await tester.pump(const Duration(seconds: 1));
    router?.dispose();
    debugDisableShadows = true;
    FlutterError.onError = previousOnError;
  }
  final name = '${shot.name}-$theme';
  final line = problems.isEmpty
      ? 'OK    $name'
      : 'FAIL  $name: ${problems.join(' | ')}';
  _report.add(line);
  File('$_outDir/_report.txt')
    ..parent.createSync(recursive: true)
    ..writeAsStringSync('${_report.join('\n')}\n');
  if (problems.isNotEmpty) fail(line);
}

/// Scrolls the topmost page, not a sheet over it, down by [distance].
Future<void> _scrollBy(WidgetTester tester, double distance) async {
  if (distance <= 0) return;
  for (final scrollable in tester.stateList<ScrollableState>(
    find.byType(Scrollable).hitTestable(),
  )) {
    final position = scrollable.position;
    if (position.axis != Axis.vertical || position.maxScrollExtent <= 0) {
      continue;
    }
    position.jumpTo(
      distance.clamp(position.minScrollExtent, position.maxScrollExtent),
    );
    break;
  }
  await _settle(tester);
}

Future<void> _save(
  WidgetTester tester,
  GlobalKey boundary,
  String name,
  double scale,
) => tester.runAsync(() async {
  final image =
      await (boundary.currentContext!.findRenderObject()!
              as RenderRepaintBoundary)
          .toImage(pixelRatio: scale);
  final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
  image.dispose();
  final file = File('$_outDir/$name');
  await file.parent.create(recursive: true);
  await file.writeAsBytes(bytes!.buffer.asUint8List());
});

Future<void> _loadFonts() async {
  Future<void> load(String family, Iterable<String> paths) async {
    final loader = FontLoader(family);
    var found = false;
    for (final path in paths) {
      final file = File(path);
      if (!file.existsSync()) continue;
      found = true;
      loader.addFont(
        Future.value(ByteData.sublistView(file.readAsBytesSync())),
      );
    }
    if (found) await loader.load();
  }

  await load('PlusJakartaSans', [
    for (final w in ['Regular', 'Medium', 'SemiBold', 'Bold', 'ExtraBold'])
      'assets/fonts/PlusJakartaSans-$w.ttf',
  ]);
  final root = Platform.environment['FLUTTER_ROOT'] ?? r'C:\src\flutter';
  final fonts = '$root/bin/cache/artifacts/material_fonts';
  await load('MaterialIcons', ['$fonts/MaterialIcons-Regular.otf']);
  await load('Roboto', [
    for (final w in ['Regular', 'Medium', 'Bold']) '$fonts/Roboto-$w.ttf',
  ]);
  // Android's own monospace font is not bundled; any fixed-width font will do.
  await load('monospace', [
    r'C:\Windows\Fonts\consola.ttf',
    '/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf',
  ]);
}

class _MemorySettings implements SettingsStore {
  _MemorySettings({required bool connected, required String theme})
    : _value = ServerSettings(
        baseUrl: connected ? 'https://jobs.example.com' : '',
        token: connected ? 'x' * 40 : '',
        fcmPermissionPrompted: true,
        themeMode: theme.endsWith('dark') ? ThemeMode.dark : ThemeMode.light,
        palette: theme.startsWith('C') ? NrPalette.plum : NrPalette.blue,
        // Never auto: the time a test needs to draw says nothing about a phone.
        seeThroughBars: _bars == 'solid'
            ? SeeThroughBars.off
            : SeeThroughBars.on,
      );
  ServerSettings _value;

  @override
  Future<ServerSettings> load() async => _value;
  @override
  Future<void> save(ServerSettings s) async => _value = s;
}

/// Every shared part of `nr_kit.dart` once, with invented words.
class _Parts extends StatelessWidget {
  const _Parts();

  void _openSheet(BuildContext context) => showNrSheet<void>(
    context,
    builder: (context) => NrSheet(
      title: 'DevOps Engineer',
      subtitle: 'Bluepeak Health, Remote, India',
      footerNote: Text(
        '1 question still open.',
        style: nrType(
          context,
          NrType.small,
          strong: true,
          color: NrColors.of(context).needsYouText,
        ),
      ),
      footer: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          NrButton(
            label: 'Save and apply',
            onPressed: () {},
            kind: NrButtonKind.primaryOutlined,
          ),
          if (!nrVeryLargeText(context))
            NrButton(
              label: 'Skip this job',
              onPressed: () {},
              kind: NrButtonKind.plain,
            ),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            'What is your notice period?',
            style: nrType(context, NrType.title),
          ),
          const SizedBox(height: s16),
          NrChoiceGrid<int>(
            choices: const [
              NrChoice(0, 'Immediate'),
              NrChoice(15, '15 days'),
              NrChoice(30, '30 days'),
              NrChoice(60, '60 days'),
            ],
            selected: const {30},
            onSelected: (_) {},
          ),
          const SizedBox(height: s24),
          Text(
            'Are you comfortable with weekend on-call shifts?',
            style: nrType(context, NrType.title),
          ),
          const SizedBox(height: s16),
          NrChoiceGrid<bool>(
            choices: const [NrChoice(true, 'Yes'), NrChoice(false, 'No')],
            selected: const {},
            onSelected: (_) {},
          ),
        ],
      ),
    ),
  );

  @override
  Widget build(BuildContext context) => Scaffold(
    extendBody: true,
    bottomNavigationBar: NrActionBar(
      child: NrButton(label: 'Review selected', onPressed: () {}),
    ),
    body: NrPage(
      light: NrLight.home,
      onRefresh: () async {},
      header: NrHeader(
        overline: 'NextRole',
        title: 'Hi Asha',
        mark: true,
        scrolledSubtitle: '12 to apply',
        actions: [
          NrIconButton(
            icon: 'bell',
            tooltip: 'Alerts',
            badge: true,
            onPressed: () {},
          ),
        ],
      ),
      children: [
        NrNeedsYou(
          title: '7 jobs need you',
          message: '2 to answer, 1 to sign in, 1 not confirmed, 3 others',
          actionLabel: 'Show the jobs',
          onAction: () {},
          secondaryLabel: 'Answer 3 questions',
          onSecondary: () {},
        ),
        const SizedBox(height: nrBlockGap),
        NrTabs<int>(
          numbers: true,
          selected: 0,
          onSelected: (_) {},
          items: const [
            NrChipItem(0, 'To apply', count: 12),
            NrChipItem(1, 'Need you', count: 7, needsYou: true),
            NrChipItem(2, 'Applied', count: 7),
            NrChipItem(3, 'Skipped', count: 3),
          ],
        ),
        const SizedBox(height: nrBlockGap),
        NrTabs<int>(
          selected: 0,
          onSelected: (_) {},
          items: const [NrChipItem(0, 'History'), NrChipItem(1, 'Start times')],
        ),
        const SizedBox(height: nrBlockGap),
        NrSearchField(
          controller: TextEditingController(),
          hint: 'All roles in my profile',
        ),
        const SizedBox(height: nrBlockGap),
        NrPair(
          NrButton(
            label: 'Open a sheet',
            onPressed: () => _openSheet(context),
            kind: NrButtonKind.tonal,
          ),
          NrButton(
            label: 'Stop',
            onPressed: () {},
            kind: NrButtonKind.outlined,
          ),
        ),
        NrSection(
          title: 'Today',
          trailing: NrLink('All tasks', icon: 'chevron-down', onPressed: () {}),
          child: NrGroup(
            children: [
              NrListRow(
                icon: 'mail',
                tint: NrTint.people,
                title: 'Recruiter emails',
                subtitle: '14 emails sent',
                meta: '4:45 PM',
                onTap: () {},
              ),
              NrListRow(
                icon: 'circle-alert',
                tint: NrTint.failed,
                title: 'Indeed applications',
                subtitle: 'Failed. Indeed asked for a new sign-in.',
                subtitleColor: NrColors.of(context).failed,
                meta: '8:06 AM',
                onTap: () {},
              ),
              const NrListRow(
                leading: NrMonogram('Kestrel Systems'),
                title: 'Kestrel Systems',
                lines: [
                  NrStatusPill('Applied', icon: 'check', tone: NrTone.success),
                  NrStatusPill('Practice, not sent', icon: 'shield'),
                  NrStatusPill('Check if sent', tone: NrTone.needsYou),
                ],
              ),
              NrSwitchRow(
                icon: 'clock',
                tint: NrTint.times,
                title: 'Automatic mode',
                subtitle: 'On. Next: tomorrow, 9:30 AM',
                value: true,
                onChanged: (_) {},
              ),
              NrListRow(
                leading: const NrRing(value: .25, icon: 'send'),
                title: '9 of 40',
                subtitle: 'Applied today',
                trailing: NrSwitch(value: false, onChanged: (_) {}),
              ),
            ],
          ),
        ),
        const SizedBox(height: nrBlockGap),
        NrPartError('Your emails could not be loaded.', onRetry: () {}),
        NrCard(
          child: NrBarChart(
            showAll: true,
            bars: const [
              NrBar('Thu', 4),
              NrBar('Fri', 7),
              NrBar('Sat', 0),
              NrBar('Sun', 3),
              NrBar('Today', 9, highlight: true),
            ],
          ),
        ),
        const NrEmpty(
          title: 'No jobs yet',
          message: 'Jobs you find show up here.',
          actionLabel: 'Find jobs',
          onAction: nrHaptic,
        ),
      ],
    ),
  );
}

Future<Uint8List> _paintPng(
  Size size,
  void Function(Canvas canvas, Size size) paint,
) async {
  final recorder = ui.PictureRecorder();
  paint(Canvas(recorder), size);
  final image = await recorder.endRecording().toImage(
    size.width.round(),
    size.height.round(),
  );
  final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
  image.dispose();
  return bytes!.buffer.asUint8List();
}

void _paintWords(Canvas canvas, String text, Offset at, double size, Color c) {
  (TextPainter(
    text: TextSpan(
      text: text,
      style: TextStyle(
        fontFamily: 'Roboto',
        fontSize: size,
        color: c,
        fontWeight: FontWeight.w500,
      ),
    ),
    textDirection: TextDirection.ltr,
  )..layout()).paint(canvas, at);
}

/// A made-up employer sign-in page, as streamed by the remote browser.
void _paintSignInPage(Canvas canvas, Size size) {
  final paint = Paint()..color = const Color(0xFFF3F4F6);
  canvas.drawRect(Offset.zero & size, paint);
  canvas.drawRect(
    Rect.fromLTWH(0, 0, size.width, 72),
    paint..color = const Color(0xFF22303F),
  );
  _paintWords(
    canvas,
    'Fernhill Careers',
    const Offset(40, 20),
    28,
    Colors.white,
  );
  final card = Rect.fromCenter(
    center: Offset(size.width / 2, 420),
    width: 520,
    height: 520,
  );
  canvas.drawRect(card, paint..color = Colors.white);
  const ink = Color(0xFF22303F);
  _paintWords(canvas, 'Sign in', card.topLeft + const Offset(40, 36), 36, ink);
  for (final (i, label) in ['Email', 'Password'].indexed) {
    final top = card.top + 120 + i * 120;
    _paintWords(canvas, label, Offset(card.left + 40, top), 20, ink);
    canvas.drawRect(
      Rect.fromLTWH(card.left + 40, top + 32, 440, 52),
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2
        ..color = const Color(0xFF9CA3AF),
    );
  }
  final button = Rect.fromLTWH(card.left + 40, card.top + 380, 440, 60);
  canvas.drawRect(button, paint..color = const Color(0xFF2F6F5E));
  _paintWords(
    canvas,
    'Continue',
    button.topLeft + const Offset(170, 15),
    24,
    Colors.white,
  );
}

void _paintCaptcha(Canvas canvas, Size size) {
  canvas.drawRect(Offset.zero & size, Paint()..color = const Color(0xFFE5E7EB));
  for (var i = 0; i < 8; i++) {
    canvas.drawLine(
      Offset(i * 34, 0),
      Offset(size.width - i * 28, size.height),
      Paint()..color = const Color(0xFF9CA3AF),
    );
  }
  _paintWords(
    canvas,
    'k7 mP4',
    const Offset(52, 16),
    42,
    const Color(0xFF374151),
  );
}

// ---------------------------------------------------------------------------
// A web page stand-in for the in-app browser
// ---------------------------------------------------------------------------

class _FakeWebViews extends WebViewPlatform {
  @override
  PlatformWebViewController createPlatformWebViewController(
    PlatformWebViewControllerCreationParams params,
  ) => _FakeWebController(params);
  @override
  PlatformNavigationDelegate createPlatformNavigationDelegate(
    PlatformNavigationDelegateCreationParams params,
  ) => _FakeNavigation(params);
  @override
  PlatformWebViewWidget createPlatformWebViewWidget(
    PlatformWebViewWidgetCreationParams params,
  ) => _FakeWebWidget(params);
}

class _FakeNavigation extends PlatformNavigationDelegate {
  _FakeNavigation(super.params) : super.implementation();
  PageEventCallback? finished;

  @override
  Future<void> setOnPageFinished(PageEventCallback onPageFinished) async =>
      finished = onPageFinished;
  @override
  Future<void> setOnPageStarted(PageEventCallback onPageStarted) async {}
  @override
  Future<void> setOnUrlChange(UrlChangeCallback onUrlChange) async {}
  @override
  Future<void> setOnNavigationRequest(
    NavigationRequestCallback onNavigationRequest,
  ) async {}
}

class _FakeWebController extends PlatformWebViewController {
  _FakeWebController(super.params) : super.implementation();
  _FakeNavigation? _navigation;

  @override
  Future<void> setJavaScriptMode(JavaScriptMode javaScriptMode) async {}
  @override
  Future<void> setPlatformNavigationDelegate(
    PlatformNavigationDelegate handler,
  ) async => _navigation = handler as _FakeNavigation;
  @override
  Future<void> loadRequest(LoadRequestParams params) async =>
      _navigation?.finished?.call('${params.uri}');
  @override
  Future<String?> currentUrl() async =>
      'https://careers.fernhill.example/jobs/204';
  @override
  Future<void> runJavaScript(String javaScript) async {}
  @override
  Future<Object> runJavaScriptReturningResult(String javaScript) async =>
      jsonEncode({
        'state': 'form',
        'filled': 6,
        'missing': 1,
        'drafted': 1,
        'upload': true,
        'resume': {'status': 'attached'},
        'questions': [
          {
            'id': 'qnotice1',
            'label': 'What is your notice period?',
            'kind': 'select',
            'options': ['Immediate', '30 days', '60 days'],
            'required': true,
          },
        ],
        'manual': [
          {
            'id': 'qconsent',
            'label': 'I agree to the privacy notice',
            'reason': 'consent',
          },
        ],
      });
}

class _FakeWebWidget extends PlatformWebViewWidget {
  _FakeWebWidget(super.params) : super.implementation();

  @override
  Widget build(BuildContext context) =>
      CustomPaint(size: Size.infinite, painter: _WebFormPainter());
}

class _WebFormPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    canvas.drawRect(Offset.zero & size, Paint()..color = Colors.white);
    const ink = Color(0xFF22303F);
    canvas.drawRect(Rect.fromLTWH(0, 0, size.width, 52), Paint()..color = ink);
    _paintWords(
      canvas,
      'Fernhill Careers',
      const Offset(16, 15),
      18,
      Colors.white,
    );
    _paintWords(canvas, 'DevOps Engineer', const Offset(16, 72), 22, ink);
    for (final (i, (label, value)) in const [
      ('Full name', 'Asha Rao'),
      ('Email', 'asha.rao@example.com'),
      ('Years of experience', '6'),
      ('Notice period', ''),
      ('Resume', ''),
    ].indexed) {
      final top = 120.0 + i * 78;
      _paintWords(canvas, label, Offset(16, top), 14, ink);
      canvas.drawRect(
        Rect.fromLTWH(16, top + 22, size.width - 32, 40),
        Paint()
          ..style = PaintingStyle.stroke
          ..color = const Color(0xFF9CA3AF),
      );
      _paintWords(canvas, value, Offset(26, top + 33), 15, ink);
    }
  }

  @override
  bool shouldRepaint(_WebFormPainter oldDelegate) => false;
}

// ---------------------------------------------------------------------------
// The synthetic server. Every person, company and address here is invented.
// ---------------------------------------------------------------------------

final _now = DateTime.now();
final _midnight = DateTime(_now.year, _now.month, _now.day);

/// Local server time without a zone, as the backend writes it.
String _local(DateTime t) => t.toIso8601String().split('.').first;

/// A moment today: 0 is midnight, 1 is now. Stays today at any hour.
String _today(double part) => _local(
  _midnight.add(
    Duration(seconds: (_now.difference(_midnight).inSeconds * part).round()),
  ),
);

/// [days] ago at the given clock time.
String _past(int days, int hour, int minute) =>
    _local(DateTime(_now.year, _now.month, _now.day - days, hour, minute));

String _next(int days, String clock) =>
    '${_local(DateTime(_now.year, _now.month, _now.day + days)).split('T').first}T$clock';

Map<String, dynamic> _display(String state, String label, String action) => {
  'state': state,
  'label': label,
  'action': action,
};

const _displays = <String, (String, String)>{
  'ready': ('Ready to apply', 'apply'),
  'previewed': ('Preview only', 'apply'),
  'running': ('Applying…', 'view_progress'),
  'retryable': ('Will retry later', 'retry'),
  'applied': ('Applied', 'view'),
  'already_applied': ('Applied earlier', 'view'),
  'emailed': ('Emailed HR', 'view'),
  'closed': ('Job closed', 'archive'),
  'skipped': ('Skipped', 'view'),
};

Map<String, dynamic> _job(
  int id,
  String title,
  String company,
  String location,
  num score,
  String source,
  String status,
  double daysAgo, {
  String? display,
  List<String> matched = const ['Kubernetes', 'Terraform', 'AWS'],
  String years = '4 to 8 years',
  Map<String, dynamic> more = const {},
}) {
  final shown = display ?? (_displays.containsKey(status) ? status : 'ready');
  final (label, action) = _displays[shown]!;
  final at = _now.subtract(Duration(minutes: (daysAgo * 1440).round()));
  return {
    'id': id,
    'title': title,
    'company': company,
    'location': location,
    'score': score,
    'source': source,
    'status': status,
    'matched': matched,
    'experience': {'text': years},
    'found_at': at.toUtc().toIso8601String(),
    'url': 'https://jobs.example.com/view/$id',
    'application_method': source == 'career' ? 'career' : source,
    'display': _display(shown, label, action),
    ...more,
  };
}

final _toApply = [
  _job(
    101,
    'Platform Engineer',
    'Kestrel Systems',
    'Bengaluru',
    94,
    'linkedin',
    'scored',
    .1,
    matched: ['Kubernetes', 'Terraform', 'AWS', 'Argo CD', 'Prometheus'],
  ),
  _job(
    102,
    'Site Reliability Engineer',
    'Orbit Payments',
    'Pune',
    91,
    'naukri',
    'scored',
    .2,
    matched: ['Kubernetes', 'Grafana', 'Python'],
  ),
  _job(
    103,
    'DevOps Engineer',
    'Bluepeak Health',
    'Remote, India',
    88,
    'linkedin',
    'running',
    .3,
    display: 'running',
    more: {'active_run_id': 'fx-live', 'application_state': 'running'},
  ),
  _job(
    104,
    'Cloud Infrastructure Engineer',
    'Tidewater Logistics',
    'Hyderabad',
    86,
    'indeed',
    'scored',
    .6,
  ),
  _job(
    105,
    'Senior Kubernetes Engineer',
    'Quillstack',
    'Remote, India',
    84,
    'career',
    'previewed',
    1.1,
    years: '5 to 9 years',
  ),
  _job(
    106,
    'DevSecOps Engineer',
    'Meridian Bank',
    'Mumbai',
    81,
    'naukri',
    'scored',
    1.4,
    matched: ['Docker', 'Jenkins', 'Vault'],
  ),
  _job(
    107,
    'Build and Release Engineer',
    'Halcyon Games',
    'Bengaluru',
    78,
    'linkedin',
    'new',
    2,
  ),
  _job(
    108,
    'Infrastructure Automation Engineer, Developer Experience',
    'Saffron Mobility Technologies',
    'Gurugram, Haryana',
    76,
    'glassdoor',
    'scored',
    2.2,
  ),
  _job(
    109,
    'Systems Engineer',
    'Brightwater Energy',
    'Chennai',
    71,
    'indeed',
    'retryable',
    3,
    more: {
      'application_outcome': {
        'status': 'retryable',
        'reason':
            'The job site was slow to answer. It will be tried again later.',
      },
    },
  ),
  _job(
    110,
    'AWS Cloud Engineer',
    'Lumen Retail',
    'Pune',
    68,
    'naukri',
    'scored',
    3.5,
  ),
  _job(
    111,
    'Linux Administrator',
    'Copperline',
    'Noida',
    57,
    'naukri',
    'scored',
    4,
    matched: ['Linux'],
    years: '2 to 4 years',
  ),
  _job(
    112,
    'Technical Support Engineer',
    'Pinegrove Software',
    'Pune',
    44,
    'indeed',
    'new',
    5,
    matched: ['Linux'],
    years: '1 to 3 years',
  ),
];

final _applied = [
  _job(
    151,
    'Senior DevOps Engineer',
    'Northwind Labs',
    'Bengaluru',
    92,
    'linkedin',
    'applied',
    .4,
    more: {
      'application_dry_run': false,
      'application_state': 'applied',
      'application_outcome': {
        'status': 'applied',
        'state': 'applied',
        'submission_attempted': true,
        'submission_confirmed': true,
        'evidence': 'LinkedIn showed "Application sent".',
      },
    },
  ),
  _job(
    152,
    'Platform Reliability Engineer',
    'Juniper Works',
    'Pune',
    89,
    'naukri',
    'applied',
    .5,
  ),
  _job(
    153,
    'Cloud Engineer',
    'Cobalt Robotics',
    'Remote, India',
    85,
    'career',
    'applied',
    1,
  ),
  _job(
    154,
    'DevOps Lead',
    'Tern Analytics',
    'Hyderabad',
    83,
    'linkedin',
    'emailed',
    1.2,
  ),
  _job(
    155,
    'Kubernetes Engineer',
    'Marlowe Insurance',
    'Mumbai',
    80,
    'indeed',
    'applied',
    2,
  ),
  _job(
    156,
    'SRE II',
    'Papaya Commerce',
    'Bengaluru',
    79,
    'linkedin',
    'already_applied',
    3,
  ),
  _job(
    157,
    'Infrastructure Engineer',
    'Slate Telecom',
    'Pune',
    77,
    'naukri',
    'applied',
    4,
  ),
];

final _skipped = [
  _job(
    171,
    'Java Developer',
    'Ravenport',
    'Chennai',
    31,
    'naukri',
    'skip',
    1,
    display: 'skipped',
    matched: const [],
  ),
  _job(
    172,
    'DevOps Engineer',
    'Example Staffing',
    'Pune',
    64,
    'indeed',
    'skip',
    2,
    display: 'skipped',
  ),
  _job(
    173,
    'Cloud Architect',
    'Ostrich Media',
    'Remote, India',
    72,
    'linkedin',
    'closed',
    6,
  ),
];

Map<String, dynamic> _review(
  int id,
  String title,
  String company,
  String location,
  num score,
  String need,
  String reason,
  (String, String, String) display, {
  List<Map<String, dynamic>> questions = const [],
  Map<String, dynamic> more = const {},
}) => {
  'id': id,
  'job_id': id,
  'task_id': id + 1800,
  'title': title,
  'company': company,
  'location': location,
  'score': score,
  'fit_band': score >= 70 ? 'strong' : 'maybe',
  'source': 'linkedin',
  'need': need,
  'reason': reason,
  'url': 'https://jobs.example.com/view/$id',
  'questions': questions,
  'display': {
    ..._display(display.$1, display.$2, display.$3),
    if (display.$3 == 'open_site')
      'url': 'https://careers.fernhill.example/jobs/$id',
  },
  ...more,
};

const _answers = ('requires_input', 'Needs your answers', 'answer');

final _reviewItems = [
  _review(
    201,
    'Cloud DevOps Engineer',
    'Northwind Labs',
    'Pune',
    93,
    'answer',
    'The form asks something that is not in your saved answers.',
    _answers,
    questions: [
      {
        'id': 1,
        'question': 'What is your notice period?',
        'scope': '',
        'options': ['Immediate', '15 days', '30 days', '60 days'],
      },
      {
        'id': 2,
        'question': 'Are you comfortable with weekend on-call shifts?',
        'scope': '',
        'options': ['Yes', 'No'],
      },
    ],
  ),
  _review(
    202,
    'Platform Engineer II',
    'Orbit Payments',
    'Bengaluru',
    87,
    'answer',
    'The form asks something that is not in your saved answers.',
    _answers,
    questions: [
      {
        'id': 3,
        'question': 'How many years have you worked with Terraform?',
        'scope': 'orbit payments',
        'company': 'Orbit Payments',
      },
    ],
  ),
  _review(
    203,
    'Site Reliability Engineer',
    'Meridian Bank',
    'Mumbai',
    84,
    'check_sent',
    'The form was sent, but no confirmation page appeared.',
    ('check_sent', 'Check if sent', 'confirm_sent'),
  ),
  _review(
    204,
    'DevOps Engineer',
    'Fernhill Software',
    'Remote, India',
    82,
    'company_site',
    'This employer needs you to create an account on their site.',
    ('company_site', 'Apply on company site', 'open_site'),
  ),
  _review(
    205,
    'Cloud Engineer',
    'Lumen Retail',
    'Pune',
    76,
    'human_check',
    'The site asks for a human check before it accepts the form.',
    ('human_check', 'Human check on site', 'solve_on_site'),
  ),
  _review(
    206,
    'Release Engineer',
    'Halcyon Games',
    'Bengaluru',
    73,
    'sign_in',
    'Your Indeed sign-in has expired.',
    ('sign_in', 'Sign in needed', 'sign_in'),
  ),
  _review(
    207,
    'Systems Engineer',
    'Copperline',
    'Noida',
    48,
    'error',
    'The application page did not load.',
    ('failed', 'Failed', 'view_reason'),
  ),
];

const _pendingQuestions = [
  {
    'id': 1,
    'question': 'What is your notice period?',
    'answer': '',
    'scope': '',
    'seen': 6,
    'options': ['Immediate', '15 days', '30 days', '60 days'],
    'source_job_title': 'Cloud DevOps Engineer',
    'source_job_url': 'https://jobs.example.com/view/201',
  },
  {
    'id': 2,
    'question': 'Are you comfortable with weekend on-call shifts?',
    'answer': '',
    'scope': '',
    'seen': 3,
    'options': ['Yes', 'No'],
  },
  {
    'id': 3,
    'question': 'How many years have you worked with Terraform?',
    'answer': '',
    'scope': 'orbit payments',
    'company': 'Orbit Payments',
    'location': 'Bengaluru',
    'seen': 1,
    'source_job_title': 'Platform Engineer II',
    'source_job_url': 'https://jobs.example.com/view/202',
  },
  {
    'id': 4,
    'question': 'Which cloud platforms have you used in production?',
    'answer': '',
    'scope': '',
    'seen': 2,
    'qtype': 'checkbox_group',
    'multi': true,
    'options': ['AWS', 'Azure', 'Google Cloud', 'On-premises'],
  },
];

const _savedAnswers = [
  {
    'id': 11,
    'question': 'Expected annual salary?',
    'answer': '24,00,000',
    'seen': 31,
    'scope': '',
  },
  {
    'id': 12,
    'question': 'Preferred work location?',
    'answer': 'Pune, Bengaluru, Remote',
    'seen': 24,
    'scope': '',
  },
  {
    'id': 13,
    'question': 'Total years of experience?',
    'answer': '6',
    'seen': 42,
    'scope': '',
  },
  {
    'id': 14,
    'question': 'Are you authorised to work in India?',
    'answer': 'Yes',
    'seen': 18,
    'scope': '',
  },
  {
    'id': 15,
    'question': 'Why do you want to join us?',
    'answer': 'I like building reliable platforms that other teams depend on.',
    'seen': 4,
    'scope': 'kestrel systems',
    'company': 'Kestrel Systems',
  },
];

Map<String, dynamic> _outcome(
  Map<String, dynamic> job,
  String state, {
  String? display,
  String reason = '',
  String evidence = '',
}) => {
  'job_id': job['id'],
  'task_id': (job['id'] as int) + 1800,
  'title': job['title'],
  'company': job['company'],
  'location': job['location'],
  'score': job['score'],
  'platform': job['source'],
  'url': job['url'],
  'state': state,
  'status': state,
  if (reason.isNotEmpty) 'reason': reason,
  if (evidence.isNotEmpty) 'evidence': evidence,
  'display': switch (display ?? state) {
    'queued' => _display('running', 'Applying…', 'view_progress'),
    'requires_input' => _display(
      'requires_input',
      'Needs your answers',
      'answer',
    ),
    final s => _display(s, _displays[s]!.$1, _displays[s]!.$2),
  },
};

Map<String, dynamic> _run(
  String id,
  String kind,
  String started, {
  String? finished,
  String state = 'ok',
  String origin = 'alarm',
  bool dryRun = false,
  Map<String, dynamic> summary = const {},
  Map<String, dynamic> more = const {},
}) => {
  'run_id': id,
  'kind': kind,
  'state': state,
  'running': state == 'running',
  'queued': state == 'queued',
  'exit_code': switch (state) {
    'ok' => 0,
    'failed' => 1,
    _ => null,
  },
  'dry_run': dryRun,
  'origin': origin,
  'started': started,
  'finished': ?finished,
  'outcome_summary': summary,
  ...more,
};

final _liveOutcomes = [
  for (final j in _applied.take(3))
    _outcome(j, 'applied', evidence: 'The site confirmed the application.'),
  _outcome(
    _reviewItems[0],
    'requires_input',
    reason: 'The form asks something that is not in your saved answers.',
  ),
  _outcome(_toApply[2], 'running'),
  for (final j in [
    _toApply[0],
    _toApply[1],
    _toApply[3],
    _toApply[5],
    _toApply[6],
  ])
    _outcome(j, 'queued'),
];

List<Map<String, dynamic>> _runs(bool quiet) => [
  if (!quiet) ...[
    _run(
      'fx-live',
      'apply-linkedin',
      _today(.97),
      state: 'running',
      origin: 'manual',
      summary: {'applications_submitted': 3},
      more: {
        'application_outcomes': _liveOutcomes,
        'log_tail': [
          'Opened LinkedIn with your saved sign-in',
          'Applied: Senior DevOps Engineer at Northwind Labs',
          'Applying to DevOps Engineer at Bluepeak Health (5 of 10)',
        ],
      },
    ),
    _run(
      'fx-queued',
      'autopilot-email',
      _today(.98),
      state: 'queued',
      origin: 'manual',
    ),
  ],
  _run(
    'fx-email-today',
    'send-hr-emails',
    _today(.7),
    finished: _today(.72),
    summary: {
      'emails_sent': 14,
      'details': {
        'sent_emails': [
          for (final c in _contacts.take(6))
            {
              'to_email': c['email'],
              'company': c['company'],
              'title': 'Platform Engineer',
              'subject': 'Platform engineer with 6 years on Kubernetes and AWS',
            },
        ],
      },
    },
  ),
  _run(
    'fx-naukri-today',
    'apply-naukri',
    _today(.4),
    finished: _today(.46),
    summary: {
      'found': 38,
      'applications_submitted': 6,
      'applications_needing_review': 2,
    },
    more: {
      'application_outcomes': [
        _outcome(
          _applied[1],
          'applied',
          evidence: 'Naukri showed "Successfully applied".',
        ),
        _outcome(
          _applied[4],
          'applied',
          evidence: 'Naukri showed "Successfully applied".',
        ),
        _outcome(
          _reviewItems[1],
          'requires_input',
          reason:
              'The form asks how many years you have worked with Terraform.',
        ),
        _outcome(
          _toApply[8],
          'retryable',
          reason: 'The job site was slow to answer.',
        ),
        _outcome(
          _skipped[2],
          'closed',
          reason: 'This job is no longer accepting applications.',
        ),
      ],
    },
  ),
  _run(
    'fx-search-yesterday',
    'search-global',
    _past(1, 18, 5),
    finished: _past(1, 18, 11),
    origin: 'manual',
    summary: {
      'found': 46,
      'discovered_jobs': [
        for (final j in _toApply.take(7)) j,
        {..._skipped[0], 'reason': 'Below your minimum match.'},
      ],
    },
  ),
  _run(
    'fx-linkedin-yesterday',
    'apply-linkedin',
    _past(1, 9, 30),
    finished: _past(1, 10, 4),
    summary: {'applications_submitted': 11, 'applications_needing_review': 1},
  ),
  _run(
    'fx-linkedin-failed',
    'apply-linkedin',
    _past(1, 9, 12),
    finished: _past(1, 9, 24),
    state: 'failed',
    summary: {'applications_submitted': 3, 'applications_cancelled': 6},
    more: {
      'application_outcomes': [
        for (var i = 0; i < 3; i++)
          _outcome(
            _applied[i],
            'applied',
            evidence: 'LinkedIn showed "Application sent".',
          ),
        {
          ..._outcome(
            _toApply[0],
            'retryable',
            reason: 'LinkedIn did not confirm it.',
          ),
          'state': 'form_unconfirmed',
          'status': 'form_unconfirmed',
          'display': _display('check_sent', 'Check if sent', 'confirm_sent'),
        },
        for (var i = 1; i < 7; i++)
          {
            ..._outcome(_toApply[i], 'skipped'),
            'state': 'cancelled',
            'status': 'cancelled',
          },
      ],
      'log_tail': [
        'Applying on LinkedIn',
        'LinkedIn login required: the session expired',
      ],
    },
  ),
  _run(
    'fx-unknown-failed',
    'search-global',
    _past(1, 8, 40),
    finished: _past(1, 8, 41),
    state: 'failed',
    more: {
      'log_tail': ['exit code 1'],
    },
  ),
  _run(
    'fx-indeed-failed',
    'login-indeed',
    _past(1, 8, 12),
    finished: _past(1, 8, 14),
    state: 'failed',
    origin: 'manual',
    more: {
      'log_tail': [
        'Opened the Indeed sign-in page',
        'The sign-in window was closed before it finished',
      ],
    },
  ),
  _run(
    'fx-email-2',
    'send-hr-emails',
    _past(2, 11, 30),
    finished: _past(2, 11, 52),
    summary: {'emails_sent': 18, 'email_failures': 1},
  ),
  _run(
    'fx-naukri-2',
    'apply-naukri',
    _past(2, 9, 30),
    finished: _past(2, 9, 58),
    summary: {'applications_submitted': 7},
  ),
  _run(
    'fx-practice-3',
    'autopilot',
    _past(3, 15, 20),
    finished: _past(3, 15, 41),
    dryRun: true,
    origin: 'manual',
    summary: {'previewed': 9, 'drafts': 5},
  ),
  _run(
    'fx-linkedin-3',
    'apply-linkedin',
    _past(3, 9, 30),
    finished: _past(3, 9, 55),
    summary: {'applications_submitted': 4},
  ),
  _run(
    'fx-stopped-4',
    'apply-indeed',
    _past(4, 16, 2),
    finished: _past(4, 16, 9),
    state: 'cancelled',
    origin: 'manual',
    summary: {'applications_submitted': 1},
  ),
  _run(
    'fx-email-4',
    'send-hr-emails',
    _past(4, 11, 30),
    finished: _past(4, 11, 47),
    summary: {'emails_sent': 9},
  ),
  _run(
    'fx-posts-5',
    'post-scan',
    _past(5, 17, 40),
    finished: _past(5, 17, 48),
    summary: {'found': 12},
  ),
  _run(
    'fx-naukri-5',
    'apply-naukri',
    _past(5, 9, 30),
    finished: _past(5, 10, 1),
    summary: {'applications_submitted': 8},
  ),
  _run(
    'fx-auto-6',
    'autopilot',
    _past(6, 9, 30),
    finished: _past(6, 10, 22),
    summary: {'applications_submitted': 5, 'emails_sent': 6},
  ),
];

const _contacts = [
  {
    'email': 'talent@kestrel.example',
    'company': 'Kestrel Systems',
    'role': 'Talent Partner',
    'city': 'Bengaluru',
    'confidence': 'high',
    'status': 'new',
  },
  {
    'email': 'meera.iyer@orbitpay.example',
    'company': 'Orbit Payments',
    'role': 'Senior Recruiter',
    'city': 'Pune',
    'confidence': 'high',
    'status': 'emailed',
  },
  {
    'email': 'careers@bluepeak.example',
    'company': 'Bluepeak Health',
    'role': 'HR Manager',
    'city': 'Remote',
    'confidence': 'high',
    'status': 'emailed',
  },
  {
    'email': 'hiring@tidewater.example',
    'company': 'Tidewater Logistics',
    'role': 'Hiring Manager',
    'city': 'Hyderabad',
    'confidence': 'medium',
    'status': 'new',
  },
  {
    'email': 'jobs@quillstack.example',
    'company': 'Quillstack',
    'role': 'People Operations',
    'city': 'Remote',
    'confidence': 'high',
    'status': 'new',
  },
  {
    'email': 'arun.nair@meridianbank.example',
    'company': 'Meridian Bank',
    'role': 'Technical Recruiter',
    'city': 'Mumbai',
    'confidence': 'medium',
    'status': 'emailed',
  },
  {
    'email': 'people@halcyon.example',
    'company': 'Halcyon Games',
    'role': 'Talent Lead',
    'city': 'Bengaluru',
    'confidence': 'low',
    'status': 'new',
  },
  {
    'email': 'recruitment@saffronmobility.example',
    'company': 'Saffron Mobility Technologies',
    'role': 'Recruiter',
    'city': 'Gurugram',
    'confidence': 'high',
    'status': 'new',
  },
];

const _weekdays = ['mon', 'tue', 'wed', 'thu', 'fri'];

Map<String, dynamic> _alarmList() => {
  'alarms': [
    {
      'id': 'al-1',
      'label': 'Morning applications',
      'time': '09:30',
      'days': ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'],
      'tasks': ['linkedin_apply', 'naukri_apply'],
      'enabled': true,
      'dry_run': false,
      'next': _next(1, '09:30'),
      'last': {
        'at': _today(.4),
        'runs': [
          {'run_id': 'fx-naukri-today'},
        ],
      },
    },
    {
      'id': 'al-2',
      'label': 'Recruiter emails',
      'time': '11:30',
      'days': _weekdays,
      'tasks': ['find_emails', 'send_emails'],
      'enabled': true,
      'dry_run': false,
      'next': _next(1, '11:30'),
    },
    {
      'id': 'al-3',
      'label': 'Evening job search',
      'time': '18:00',
      'days': ['mon', 'wed', 'fri'],
      'tasks': ['global_search'],
      'enabled': false,
      'dry_run': true,
    },
  ],
  'tasks': {
    'linkedin_apply': 'LinkedIn apply',
    'naukri_apply': 'Naukri apply',
    'indeed_apply': 'Indeed apply',
    'career_apply': 'Company career applications',
    'global_search': 'Search all job boards',
    'scan_posts': 'Scan hiring posts',
    'find_emails': 'Find HR emails',
    'send_emails': 'Send HR emails',
    'bulk_email': 'Email saved contacts',
  },
  'server_time': _local(_now).substring(0, 16),
};

Map<String, dynamic> _profile() => {
  'applicant': {
    'name': 'Asha Rao',
    'email': 'asha.rao@example.com',
    'phone': '+91 90000 00000',
    'headline': 'DevOps engineer building reliable cloud platforms',
    'experience_years': 6,
    'resume_path': '/data/resume.pdf',
    'location': {
      'city': 'Pune',
      'state': 'Maharashtra',
      'country': 'India',
      'postal_code': '411001',
    },
    'willing_to_relocate': 'Yes',
    'work_authorization': 'Yes',
    'requires_sponsorship': 'No',
    'education': {
      'degree': 'B.E.',
      'branch': 'Computer Engineering',
      'university': 'Example Institute of Technology',
      'graduation_year': 2020,
      'gpa': '8.4',
    },
    'linkedin': 'https://www.linkedin.com/in/example',
    'github': 'https://github.com/example',
    'cover_note':
        'I build and run cloud platforms that product teams can trust.',
    'master_prompt': 'Six years in DevOps. Strong in Kubernetes, Terraform and AWS. Prefers product companies.',
  },
  'compensation': {
    'current_ctc_inr': 1600000,
    'expected_ctc_inr': 2400000,
    'min_ctc_inr': 2000000,
    'notice_period_days': 30,
    'serving_notice': 'No',
  },
  'experience': {
    'current_title': 'DevOps Engineer',
    'current_company': 'Example Cloud Services',
  },
  'search': {
    'keywords': [
      'DevOps Engineer',
      'Site Reliability Engineer',
      'Platform Engineer',
    ],
    'skills': ['Kubernetes', 'Terraform', 'AWS', 'Docker', 'Python'],
    'locations': ['Pune', 'Bengaluru', 'Remote'],
    'min_job_years': 4,
    'max_job_years': 9,
  },
  'screening': {
    'work_mode': 'Hybrid',
    'is_18_or_older': true,
    'skill_years': {'Kubernetes': 5, 'Terraform': 4, 'AWS': 6},
  },
  'safety': {'confirmed_by_user': true, 'dry_run_default': false},
  'autopilot': {
    'company_blocklist': ['example-employer', 'example-staffing'],
  },
};

Map<String, dynamic> _tool(
  String name,
  String description,
  Map<String, dynamic> properties, {
  List<String> required = const [],
  bool acts = false,
}) => {
  'name': name,
  'description': description,
  'inputSchema': {
    'type': 'object',
    'properties': properties,
    'required': required,
  },
  'annotations': {'readOnlyHint': !acts, 'destructiveHint': acts},
};

Map<String, dynamic> _text(String description) => {
  'type': 'string',
  'description': description,
};
const _practice = {
  'type': 'boolean',
  'default': true,
  'description': 'Practise without sending anything.',
};
Map<String, dynamic> _count(int value, int max) => {
  'type': 'integer',
  'default': value,
  'minimum': 1,
  'maximum': max,
  'description': 'The most to handle in one run.',
};
const _boards = ['linkedin', 'naukri', 'indeed'];

final _tools = [
  _tool('hub_status', 'Server readiness and today\'s totals.', {}),
  _tool('tracker_report', 'Application and email totals.', {}),
  _tool('global_search', 'Search every job board.', {
    'query': _text('Role or skill'),
  }),
  _tool('list_jobs', 'Saved jobs.', {'limit': _count(30, 200)}),
  _tool('apply_jobs', 'Search and apply on job boards.', {
    'platform': {
      'type': 'string',
      'enum': _boards,
      'default': 'linkedin',
      'description': 'Job board',
    },
    'limit': _count(25, 100),
    'dry_run': _practice,
  }, acts: true),
  _tool('autopilot_run', 'Search, match, apply and email.', {
    'platforms': {
      'type': 'array',
      'items': {'type': 'string', 'enum': _boards},
      'default': _boards,
      'description': 'Job boards',
    },
    'discover': {
      'type': 'boolean',
      'default': true,
      'description': 'Find new jobs',
    },
    'apply': {'type': 'boolean', 'default': true, 'description': 'Apply'},
    'email': {
      'type': 'boolean',
      'default': true,
      'description': 'Email recruiters',
    },
    'max_applications': _count(25, 100),
    'max_emails': _count(20, 100),
    'dry_run': _practice,
  }, acts: true),
  _tool('find_hr_emails', 'Find recruiter emails.', {
    'country': _text('Country'),
    'state': _text('State'),
    'city': _text('City'),
    'industry': _text('Industry'),
    'limit': _count(20, 100),
  }),
  _tool('send_hr_emails', 'Email matched recruiters.', {
    'limit': _count(10, 50),
    'dry_run': _practice,
  }, acts: true),
  _tool(
    'find_company_emails',
    'Find contacts at one company.',
    {'company': _text('Company name'), 'domain': _text('Company website')},
    required: ['company'],
  ),
  _tool(
    'verify_email',
    'Check an address.',
    {'email': _text('Email address')},
    required: ['email'],
  ),
  _tool(
    'compose_email',
    'Draft an application email.',
    {
      'job_id': {'type': 'integer', 'description': 'Saved job number'},
    },
    required: ['job_id'],
  ),
  _tool(
    'send_email',
    'Send one email.',
    {
      'to': _text('Recipient'),
      'subject': _text('Subject'),
      'body': _text('Message'),
      'dry_run': _practice,
    },
    required: ['to', 'subject', 'body'],
    acts: true,
  ),
  _tool('scan_hiring_posts', 'Find hiring posts.', {
    'keywords': _text('Roles'),
  }),
  _tool('career_scan', 'Search company career pages.', {
    'company': _text('Company name'),
  }),
  _tool('career_apply', 'Apply on company career pages.', {
    'limit': _count(10, 50),
    'dry_run': _practice,
  }, acts: true),
  _tool('sync_resume', 'Update the Naukri resume.', {
    'dry_run': _practice,
  }, acts: true),
  _tool('login_platform', 'Link a job board.', {
    'platform': {'type': 'string', 'enum': _boards},
  }),
];

/// Answers the app's requests from the fixtures above.
class _FakeServer {
  _FakeServer(this.world);
  final _World world;
  final _held = <Completer<http.Response>>[];

  /// Questions that were answered in this picture.
  final _answered = <Object?>{};

  /// Jobs whose mail question was answered in this picture.
  final _decided = <Object?>{};

  late final client = MockClient((request) {
    switch (world.net) {
      case _Net.loading:
        final held = Completer<http.Response>();
        _held.add(held);
        return held.future;
      case _Net.error || _Net.disconnected:
        throw http.ClientException('Connection refused', request.url);
      case _Net.live || _Net.empty:
        if (request.url.path.endsWith('/review/actions')) {
          if (world.offlineAnswer) {
            throw http.ClientException('Connection refused', request.url);
          }
          final ids = (jsonDecode(request.body) as Map)['job_ids'] as List;
          _decided.addAll(ids);
          return Future.value(_json({'done': ids, 'skipped': const []}));
        }
        return Future.value(_answer(request));
    }
  });

  /// Ends requests a loading picture left open.
  void release() {
    for (final held in _held) {
      held.complete(http.Response('{"detail":"closed"}', 503));
    }
  }

  bool get _empty => world.net == _Net.empty;
  bool get _calm => world.quiet || _empty;

  http.Response _json(Object? body) => http.Response.bytes(
    utf8.encode(jsonEncode(body)),
    200,
    headers: {'content-type': 'application/json; charset=utf-8'},
  );

  http.Response _answer(http.Request request) {
    final path = request.url.path.replaceFirst('/api/v1', '');
    final parts = path.split('/').where((p) => p.isNotEmpty).toList();
    if (parts.first == 'tools' && parts.length == 2) {
      final args = request.body.isEmpty
          ? const <String, dynamic>{}
          : (jsonDecode(request.body) as Map).cast<String, dynamic>();
      return _json({
        'tool': parts[1],
        'is_error': false,
        'result': _callTool(parts[1], args),
      });
    }
    if (parts.first == 'runs' && parts.length == 2) {
      return _json(_runDetail(Uri.decodeComponent(parts[1])));
    }
    if (parts.first == 'attention') {
      if (path.endsWith('/image')) {
        return http.Response.bytes(_captcha, 200);
      }
      if (path.endsWith('/frame')) {
        return http.Response.bytes(
          _signInPage,
          200,
          headers: {
            'x-page-width': '1280',
            'x-page-height': '780',
            'x-page-url': 'https%3A%2F%2Fcareers.fernhill.example%2Fsign-in',
            'x-page-title': 'Sign%20in',
            'etag': 'fixture',
          },
        );
      }
      return _json({'ok': true});
    }
    return _json(switch (path) {
      '/health' => {'ok': true, 'version': '1.0.91', 'commit': 'f1x7ure00000'},
      '/tools' => {'tools': _tools},
      '/runs' => {
        'runs': _empty || world.noRuns
            ? const []
            : [
                for (final r in _runs(world.quiet && !world.runningCalm))
                  if (r['run_id'] != 'fx-queued' ||
                      !(world.noQueue || world.runningCalm))
                    if (r['run_id'] == 'fx-live' && world.practice)
                      {...r, 'dry_run': true}
                    else
                      r,
              ],
      },
      '/queue' => _queue(),
      '/review' => _reviewData(),
      '/profile' => {
        'profile': world.newUser
            ? {
                'applicant': {
                  'name': 'Asha Rao',
                  'email': 'asha.rao@example.com',
                  'resume_path': '/data/resume.pdf',
                },
                'safety': {'confirmed_by_user': false},
              }
            : {
                ..._profile(),
                'limits': {
                  'max_applies_per_day_total': world.noLimit ? null : 40,
                },
                'autopilot': {
                  ..._profile()['autopilot'] as Map<String, dynamic>,
                  'career_apply_max_per_day': world.noLimit ? null : 25,
                },
              },
        'yaml': 'applicant:\n  name: Asha Rao\n',
        if (!world.oldServer) 'version': 'f1x7ure',
        'autopilot': _profile()['autopilot'],
      },
      '/form-questions' => {'questions': _questions(request.url)},
      '/form-questions/answer' => () {
        _answered.add((jsonDecode(request.body) as Map)['id']);
        return {'saved': true};
      }(),
      '/today' => _todayActivity(),
      '/accounts' => {'platforms': _sessions},
      '/resume' => {
        'exists': !world.newUser,
        'experience': {'estimated_years': 6},
      },
      '/documents' => {'documents': _documents(_empty)},
      '/form-layouts' => {
        'layouts': [
          if (!_empty)
            for (final (i, ats) in ['greenhouse', 'lever', 'workday'].indexed)
              {
                'id': i + 1,
                'ats': ats,
                'host': '$ats.example',
                'step_kind': 'form',
                'success_count': 9 - i * 3,
                'fail_count': i,
                'last_status': 'verified',
              },
        ],
      },
      '/site-accounts' => {
        'accounts': [
          if (!_empty) ...[
            {'host': 'careers.quillstack.example', 'status': 'confirmed'},
            {'host': 'jobs.meridianbank.example', 'status': 'pending'},
          ],
        ],
      },
      '/conversion' => {
        'platforms': [
          {
            'source': 'linkedin',
            'jobs': 212,
            'applied': 68,
            'applied_pct': 32.1,
          },
          {'source': 'naukri', 'jobs': 164, 'applied': 57, 'applied_pct': 34.8},
          {'source': 'indeed', 'jobs': 71, 'applied': 12, 'applied_pct': 16.9},
        ],
        'phone': {
          'offered': 9,
          'opened': 6,
          'confirmed': 4,
          'completion_pct': 44.4,
        },
      },
      '/analytics/funnel' => _funnel,
      '/emails/replies' => {'replies': _empty ? const [] : _replies},
      '/naukri-alerts' => {
        'enabled': true,
        'configured': true,
        'account_changed': false,
        'last_sync': {'status': 'ok', 'saved': 7, 'links': 12},
      },
      '/notifications/status' => {
        'fcm': {'configured': true, 'devices': 1},
        'ntfy': {'configured': false},
        'telegram': {'configured': true},
      },
      '/copilot/payload' => {
        'job_id': 204,
        'task_id': 2004,
        'title': 'DevOps Engineer',
        'company': 'Fernhill Software',
        'url': 'https://careers.fernhill.example/jobs/204',
        'js': '0',
        'probe_js': '0',
      },
      '/master-prompt/additions' => {'additions': const []},
      '/secrets' => const <String, dynamic>{},
      '/resume/ats' => {
        'readable': true,
        'score': 78,
        'pages': 2,
        'words': 612,
        'chars': 4100,
        'keyword_coverage_pct': 64,
        'matched_keywords': ['Kubernetes', 'Terraform', 'AWS'],
        'missing_keywords': ['Ansible', 'GitOps'],
        'breakdown': [
          {
            'part': 'Contact details',
            'points': 7,
            'max': 10,
            'reason': 'Missing a portfolio link.',
          },
          {
            'part': 'Numbers and results',
            'points': 4,
            'max': 10,
            'reason': 'Found numbers in only 1 line.',
          },
        ],
        'fixes': [
          'Add numbers or results to at least 3 bullet points.',
          'Add a portfolio link near the top.',
        ],
        'roles': [
          {
            'title': 'DevOps Engineer',
            'why': 'Matches Docker, Kubernetes and Terraform.',
          },
          {'title': 'Cloud Engineer', 'why': 'Matches AWS and Terraform.'},
        ],
        'roles_source': 'ollama',
        'note': 'Read from the text of your PDF.',
      },
      _ => {'ok': true},
    });
  }

  dynamic _callTool(String name, Map<String, dynamic> args) => switch (name) {
    'hub_status' => _status(),
    'waiting_decisions' => world.decide ? _decisions : const {},
    'decide_message' => {'ok': true, ...args},
    'retry_outage_jobs' => {'done': args['job_ids'], 'skipped': const []},
    'list_jobs' => _listJobs(args),
    'list_hr_contacts' => {'contacts': _empty ? const [] : _contacts},
    'alarm_list' =>
      _empty ? {..._alarmList(), 'alarms': const []} : _alarmList(),
    'attention_list' => {'requests': world.attention ? _attention : const []},
    'tracker_report' => _tracker,
    'whatsapp_status' => {
      'configured': true,
      'linked': world.whatsappLinked,
      'name': world.whatsappLinked ? 'Asha Rao' : '',
      'contacts': {'new': 18, 'sent': 24, 'failed': 1},
      'settings': {
        'template': 'Hi {name}, I am {candidate}. I saw the {role} opening at {company} and would like to apply.',
        'recipients_expect_my_message': true,
      },
      'sent_today': 4,
      'daily_cap': 20,
    },
    'global_search' => {'run_id': 'fx-search-now', 'note': 'Search started'},
    'search_results' => {
      'search_status': 'ok',
      'finished': _local(_now),
      'jobs': _toApply.take(9).toList(),
      'provider_outcomes': [
        for (final site in _boards) {'site': site, 'status': 'ok', 'found': 3},
      ],
    },
    _ => {'ok': true},
  };

  Map<String, bool> get _sessions => {
    'linkedin': !world.newUser,
    'naukri': !world.newUser,
    'indeed': !world.newUser && world.indeedLinked,
  };

  Map<String, dynamic> _status() => {
    'candidate': 'Asha Rao',
    'resume': {
      'exists': !world.newUser,
      if (!world.newUser) ...{
        'original_filename': 'Asha_Rao_DevOps.pdf',
        'bytes': 184320,
        'uploaded_at': _past(12, 10, 15),
        'sha256': 'fixture',
        'skills': [
          'Kubernetes',
          'Docker',
          'Terraform',
          'AWS',
          'Python',
          'Prometheus',
        ],
      },
    },
    'keywords': [
      'DevOps Engineer',
      'Site Reliability Engineer',
      'Platform Engineer',
    ],
    'locations': ['Pune', 'Bengaluru', 'Remote'],
    'missing_profile_fields': world.newUser
        ? ['applicant.phone', 'compensation.expected_ctc_inr']
        : const [],
    'dry_run_default': world.newUser,
    'real_actions_allowed': !world.newUser,
    'real_actions_blocked_reason': world.newUser
        ? 'Turn on live applications in your profile first.'
        : '',
    'send_window': '09:00-18:00, every day (autopilot.send_window / send_days in the profile)',
    'today': {
      'applications': _empty || world.newUser ? 0 : (world.quiet ? 6 : 9),
      'emails_sent': _empty || world.newUser ? 0 : 14,
      'caps': {'applications': world.noLimit ? null : 40, 'emails': 50},
    },
    'autopilot': {
      'stopped': world.paused,
      'cooldowns': world.attention
          ? {'linkedin': 'LinkedIn asked for a break. Resumes 18:30 today.'}
          : const <String, dynamic>{},
    },
    'scheduler': {
      'thread_running': true,
      'alarms': _empty || world.newUser ? const [] : _alarmList()['alarms'],
    },
    'runs': {
      'running': _calm && !world.runningCalm ? const [] : ['fx-live'],
      'queued': _calm || world.noQueue ? const [] : ['fx-queued'],
      'max_parallel': 4,
    },
    'login_sessions_saved': _sessions,
    'credentials': {
      'gmail_app_password': !world.newUser,
      'gmail_user': world.newUser ? '' : 'asha.rao@example.com',
      'telegram_bot_token': true,
      'telegram_ready': true,
      'llm_api_key': true,
      'firecrawl_api_key': true,
      'jina_api_key': false,
      'openwebninja_api_key': false,
      'serpapi_api_key': true,
    },
    'key_cooldowns': const <String, dynamic>{},
    'key_env_overrides': const <String, dynamic>{},
    'llm': {
      'ready': true,
      'provider': 'openai',
      'display_provider': 'groq',
      'model': 'example-model',
      'byok_provider': '',
      'byok_saved': false,
      if (world.servicesDown)
        'breaker': {
          'state': 'open',
          'failures': 5,
          'open_until':
              _now.add(const Duration(minutes: 12)).millisecondsSinceEpoch /
              1000,
          'last_kind': 'timeout',
        },
    },
    if (!world.servicesDown && !world.oldServer) 'services_down': const {},
    if (world.servicesDown) ...{
      'disk_free_mb': 412,
      'services_down': {
        'mail': {
          'since': _today(.9),
          'reason': 'Gmail could not be reached (TimeoutError).',
          'failures': 2,
        },
        'disk': {
          'since': _today(.8),
          'reason': '412 MB are free.',
          'failures': 3,
        },
      },
    },
    'chromium_installed': true,
    'commit': 'f1x7ure00000',
  };

  Map<String, dynamic> _queue() => {
    'running': _calm && !world.runningCalm
        ? const []
        : [
            {'run_id': 'fx-live', 'kind': 'apply-linkedin'},
          ],
    'queued': _calm || world.noQueue
        ? const []
        : [
            {
              'run_id': 'fx-queued',
              'kind': 'autopilot-email',
              'position': 1,
              'dry_run': false,
            },
          ],
    'max_parallel': 4,
  };

  Map<String, dynamic> _reviewData() {
    final items = _calm
        ? const <Map<String, dynamic>>[]
        : [
            for (final item in _reviewItems)
              {
                ...item,
                if (world.waits && item['id'] == 202) ...{
                  'reason': 'Not sent: 1 answer missing.',
                  'retry_blocked_reason':
                      'LinkedIn asked for a break. You can retry later today.',
                },
                if (world.decide &&
                    item['id'] == 203 &&
                    !_decided.contains(203)) ...{
                  'reason':
                      'Is this for this job? careers@meridian.example wrote.',
                  'maybe_receipt': {
                    'key': 'f1x7ure0',
                    'subject': 'Thank you for applying to Meridian Bank',
                    'from': 'careers@meridian.example',
                    'at': DateTime.parse(_past(1, 16, 20))
                        .toUtc()
                        .toIso8601String(),
                  },
                },
              },
          ];
    final counts = <String, int>{};
    for (final item in items) {
      counts.update('${item['need']}', (n) => n + 1, ifAbsent: () => 1);
    }
    return {'counts': counts, 'items': items};
  }

  List<Map<String, Object?>> _questions(Uri url) {
    final pending = [
      if (!_calm)
        for (final q in _pendingQuestions)
          if (!_answered.contains(q['id'])) q,
    ];
    if (url.queryParameters['all'] != 'true') return pending;
    return [...pending, if (!_empty) ..._savedAnswers];
  }

  Map<String, dynamic> _listJobs(Map<String, dynamic> args) {
    final all = [..._toApply, ..._applied, ..._skipped, ..._reviewItems];
    Iterable<Map<String, dynamic>> rows;
    if (_empty) {
      rows = const [];
    } else if (args['job_ids'] is List) {
      rows = all.where((j) => (args['job_ids'] as List).contains(j['id']));
    } else if (args['needs_review'] == true) {
      rows = _reviewItems;
    } else if (args['statuses'] is List || args['status'] != null) {
      final wanted = args['statuses'] as List? ?? [args['status']];
      rows = all.where((j) => wanted.contains(j['status']));
    } else {
      rows = args['active_only'] == true ? [..._toApply, ..._applied] : all;
    }
    final jobs = rows.toList();
    if (args['sort'] == 'score') {
      jobs.sort((a, b) => (b['score'] as num).compareTo(a['score'] as num));
    }
    return {'jobs': jobs, 'total': jobs.length, 'offset': 0, 'has_more': false};
  }

  Map<String, dynamic> _runDetail(String id) {
    if (id == 'fx-search-now') {
      return _run(
        id,
        'search-global',
        _today(.99),
        state: world.searchDone ? 'ok' : 'running',
        origin: 'manual',
        more: {
          'log_tail': [
            'LinkedIn: 14 jobs found',
            'Naukri: 11 jobs found',
            'Indeed: searching',
          ],
        },
      );
    }
    return _runs(false).firstWhere((r) => r['run_id'] == id);
  }

  Map<String, dynamic> _todayActivity() {
    if (_empty || world.newUser) {
      return {'applications': const [], 'emails_sent': const []};
    }
    // The same nine applications and fourteen emails the counters report.
    final jobs = [
      ..._applied,
      _job(
        158,
        'Observability Engineer',
        'Wrenfield Labs',
        'Pune',
        82,
        'linkedin',
        'applied',
        .5,
      ),
      _job(
        159,
        'DevOps Consultant',
        'Alder and Finch',
        'Mumbai',
        74,
        'naukri',
        'applied',
        .5,
      ),
    ];
    return {
      'applications': [
        for (final (i, j) in jobs.take(world.quiet ? 6 : 9).indexed)
          {
            'title': j['title'],
            'company': j['company'],
            'platform': j['source'],
            'at': _today(.96 - i * .06),
            'url': j['url'],
          },
      ],
      'emails_sent': [
        for (var i = 0; i < 14; i++)
          {
            'to_email': _contacts[i % _contacts.length]['email'],
            'domain': _contacts[i % _contacts.length]['email']!.split('@').last,
            'subject': 'Platform engineer with 6 years on Kubernetes and AWS',
            'sent_at': _today(.72 - i * .002),
          },
      ],
    };
  }
}

/// The answer of `waiting_decisions`.
final _decisions = {
  'messages': [
    {
      'kind': 'email',
      'id': 31,
      'to': 'meera@bluepeak.example',
      'at': _past(1, 17, 42),
      'subject': 'Platform engineer with 6 years on Kubernetes and AWS',
      'check': 'Look in Gmail\'s Sent folder.',
    },
    {
      'kind': 'whatsapp',
      'id': 12,
      'to': '+91 00000 00012',
      'at': _past(1, 11, 5),
      'subject': null,
      'check': 'Look in the WhatsApp chat.',
    },
  ],
  'outage_jobs': [
    for (final (id, title, company, maybe) in const [
      (409, 'Senior DevOps Engineer', 'Lumen Retail', true),
      (408, 'Cloud Engineer', 'Halcyon Games', false),
      (407, 'Site Reliability Engineer', 'Copperline', false),
      (406, 'Platform Engineer', 'Fernhill Software', false),
    ])
      {
        'job_id': id,
        'title': title,
        'company': company,
        'to': 'jobs@example.com',
        'at': _past(9, 14, 20),
        'maybe_sent': maybe,
      },
  ],
};

final _attention = [
  {
    'id': 41,
    'kind': 'login',
    'site': 'Fernhill Careers',
    'job': 'DevOps Engineer at Fernhill Software',
    'location': 'Remote, India',
    'reason': 'Sign in to continue this application.',
    'open_url': 'https://jobs.example.com/attention/41',
    'url': 'https://careers.fernhill.example/jobs/204',
    'minutes_left': 12,
    'needs_value': false,
  },
  {
    'id': 42,
    'kind': 'question',
    'site': 'Northwind Labs',
    'job': 'Cloud DevOps Engineer at Northwind Labs',
    'reason': 'What is your notice period?',
    'expect': jsonEncode({
      'choices': ['Immediate', '15 days', '30 days', '60 days'],
    }),
    'minutes_left': 18,
    'needs_value': true,
  },
  {
    'id': 43,
    'kind': 'question',
    'qtype': 'captcha',
    'site': 'Lumen Retail',
    'job': 'Cloud Engineer at Lumen Retail',
    'reason': 'Type the characters in the picture.',
    'has_image': true,
    'minutes_left': 4,
    'needs_value': true,
  },
];

List<Map<String, dynamic>> _documents(bool empty) => [
  for (final (type, tier, label, about, file) in const [
    (
      'cover_letter',
      'auto',
      'Cover letter',
      'Attached when a form asks for one.',
      'Cover_letter.pdf',
    ),
    (
      'certifications',
      'auto',
      'Certifications',
      'Cloud, Kubernetes and Terraform certificates.',
      'Certificates.pdf',
    ),
    (
      'degree',
      'auto',
      'Degree and marksheets',
      'Degree certificate or transcripts.',
      '',
    ),
    (
      'photo',
      'auto',
      'Passport-size photo',
      'Used by some Indian job portals.',
      '',
    ),
    (
      'payslips',
      'ask',
      "Last 3 months' payslips",
      'Asked for at offer stage. You approve each use.',
      'Payslips.pdf',
    ),
    (
      'offer_letter',
      'ask',
      'Offer or appraisal letter',
      'You approve each use.',
      '',
    ),
    (
      'aadhaar',
      'blocked',
      'Aadhaar',
      'Never stored. Share it yourself with the employer.',
      '',
    ),
    (
      'pan',
      'blocked',
      'PAN card',
      'Never stored. Share it yourself with the employer.',
      '',
    ),
  ])
    {
      'doc_type': type,
      'tier': tier,
      'label': label,
      'description': about,
      'allowed_exts': ['.pdf'],
      'exists': !empty && file.isNotEmpty,
      if (!empty && file.isNotEmpty) ...{
        'filename': file,
        'size_bytes': 248832,
      },
    },
];

final _replies = [
  {
    'id': 61,
    'subject': 'Interview slots for Platform Engineer',
    'from_name': 'Meera Iyer',
    'from_email': 'meera.iyer@orbitpay.example',
    'status': 'pending_review',
    'classification': 'interview',
    'body': 'Hi Asha,\n\nThanks for applying. Could you share two times this week for a 45 minute call with the platform team?\n\nRegards,\nMeera',
    'draft_reply': 'Hi Meera,\n\nThank you for getting back to me. I am free on Thursday after 3 PM and Friday before noon.\n\nRegards,\nAsha',
  },
  {
    'id': 62,
    'subject': 'Your application to Bluepeak Health',
    'from_name': 'Bluepeak Careers',
    'from_email': 'careers@bluepeak.example',
    'status': 'pending_review',
    'classification': 'question',
    'body': 'Hello Asha, what is your expected salary and notice period?',
    'draft_reply': 'Hello, my expected salary is 24 lakh per year and my notice period is 30 days.',
  },
  {
    'id': 63,
    'subject': 'Thank you for your interest',
    'from_name': 'Arun Nair',
    'from_email': 'arun.nair@meridianbank.example',
    'status': 'sent',
    'classification': 'rejection',
    'body': 'We have decided to move ahead with other candidates.',
    'draft_reply': 'Thank you for letting me know. Please keep me in mind for future roles.',
  },
];

final _tracker = {
  'totals': {
    'emails_sent': 214,
    'applications': 137,
    'jobs_found': 447,
    'hr_contacts': 163,
    'emails_failed': 6,
  },
  'emails_sent_today': 14,
  'applications_today': 9,
  'last_7_days': [
    for (final (i, (emails, applications)) in const [
      (6, 5),
      (0, 8),
      (9, 1),
      (0, 4),
      (18, 7),
      (0, 11),
      (14, 9),
    ].indexed)
      {
        'day': _past(6 - i, 0, 0).split('T').first,
        'emails': emails,
        'applications': applications,
      },
  ],
  'jobs_by_status': {
    'scored': 182,
    'applied': 137,
    'emailed': 31,
    'skip': 84,
    'error': 13,
  },
  'applications_by_platform': {'linkedin': 68, 'naukri': 57, 'indeed': 12},
  'top_waiting_jobs': [
    for (final j in _toApply.take(5))
      {'title': j['title'], 'company': j['company'], 'score': j['score']},
  ],
  'recent_emails': [
    for (final (i, c) in _contacts.take(4).indexed)
      {
        'to_email': c['email'],
        'subject': 'Platform engineer with 6 years on Kubernetes and AWS',
        'result': i == 3 ? 'failed: mailbox full' : 'sent',
      },
  ],
  'automation_7d': {
    'jobs': 48,
    'hands_free': 37,
    'blocked': 3,
    'review': 4,
    'unconfirmed': 2,
    'assisted': 1,
    'unknown': 0,
    'other': 1,
    'other_by_state': {'closed': 1},
    'model_answered': 29,
    'model_unused': 19,
  },
};

const _funnel = {
  'stages': [
    {'label': 'Jobs found', 'count': 447},
    {'label': 'Good match', 'count': 268},
    {'label': 'Started', 'count': 171},
    {'label': 'Sent', 'count': 149},
    {'label': 'Confirmed', 'count': 137},
    {'label': 'Replies', 'count': 11},
  ],
  'by_portal': [
    {
      'portal': 'linkedin',
      'label': 'LinkedIn',
      'attempted': 79,
      'applied': 68,
      'unconfirmed': 5,
      'blocked': 2,
      'apply_pct': 86,
    },
    {
      'portal': 'naukri',
      'label': 'Naukri',
      'attempted': 66,
      'applied': 57,
      'unconfirmed': 4,
      'blocked': 1,
      'apply_pct': 86,
    },
    {
      'portal': 'workday',
      'label': 'Workday',
      'attempted': 14,
      'applied': 2,
      'unconfirmed': 1,
      'blocked': 9,
      'apply_pct': 14,
      'copilot_recommended': true,
    },
  ],
  'by_fit': [
    {
      'band': 'strong',
      'label': 'Strong (70+)',
      'jobs': 268,
      'attempted': 139,
      'applied': 118,
    },
    {
      'band': 'maybe',
      'label': 'Maybe (50-69)',
      'jobs': 121,
      'attempted': 30,
      'applied': 18,
    },
    {
      'band': 'low',
      'label': 'Low (<50)',
      'jobs': 58,
      'attempted': 2,
      'applied': 1,
    },
  ],
};
