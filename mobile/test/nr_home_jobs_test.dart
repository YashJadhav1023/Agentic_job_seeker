import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/app.dart';
import 'package:agentic_job_seeker/ui/screens/home_screen.dart';
import 'package:agentic_job_seeker/ui/widgets/job_widgets.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole_nav.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testClient;

const _filled = {NrButtonKind.primary, NrButtonKind.needsYou};

Map<String, dynamic> _job(int id, {String? need, String status = 'scored'}) => {
  'id': id,
  'title': 'Senior Platform Reliability Engineer $id',
  'company': 'Kestrel Systems',
  'location': 'Bengaluru',
  'score': 94,
  'status': status,
  'source': 'linkedin',
  'matched': const ['Kubernetes'],
  'need': ?need,
  if (need != null) 'reason': 'The page did not load.',
  if (need == 'answer') ...{
    'task_id': id,
    'questions': [
      {
        'id': 100 + id,
        'question': 'Can you work weekend shifts?',
        'options': ['Yes', 'No'],
        'scope': '',
      },
    ],
  },
};

final _live = {
  'run_id': 'r1',
  'name': 'apply-linkedin',
  'kind': 'apply-linkedin',
  'state': 'running',
  'started': DateTime.now().toIso8601String(),
  'dry_run': false,
};

/// Sample server. Each test changes only what it is about.
class _World {
  List<Map<String, dynamic>> review = const [];
  List<Map<String, dynamic>> questions = const [];
  List<Map<String, dynamic>> runs = const [];
  List<Map<String, dynamic>> jobs = [for (var i = 1; i < 4; i++) _job(i)];

  /// Jobs of the Applied group when they are not the same as [jobs].
  List<Map<String, dynamic>>? applied;
  Set<String> broken = const {};
  bool stopped = false;

  /// The list of jobs never comes.
  bool wait = false;
  bool resume = true;
  bool real = true;

  Future<http.Response> answer(http.Request request) async {
    final path = request.url.path.replaceFirst('/api/v1', '');
    final name = path.split('/').last;
    if (wait && name == 'list_jobs') return Completer<http.Response>().future;
    if (broken.contains(name)) {
      return http.Response('{"detail":"The server had a problem"}', 400);
    }
    final Object body = switch (path) {
      '/review' => {'items': review, 'counts': const {}},
      '/form-questions' => {'questions': questions},
      '/runs' => {'runs': runs},
      '/queue' => {
        'running': [
          for (final r in runs)
            if (r['state'] == 'running')
              {'run_id': r['run_id'], 'kind': r['kind']},
        ],
        'queued': const [],
      },
      _ when path.startsWith('/tools/') => {
        'tool': name,
        'is_error': false,
        'result': switch (name) {
          'attention_list' => {'requests': const []},
          'list_jobs' => () {
            final asked = '${jsonDecode(request.body)['statuses']}';
            final list = asked == '$jobsAppliedStatuses'
                ? applied ?? jobs
                : jobs;
            return {
              'jobs': list,
              'total': list.length,
              'offset': 0,
              'has_more': false,
            };
          }(),
          _ => _status,
        },
      },
      _ => const {},
    };
    return http.Response(
      jsonEncode(body),
      200,
      headers: {'content-type': 'application/json; charset=utf-8'},
    );
  }

  Map<String, dynamic> get _status => {
    'candidate': 'Asha Rao',
    'resume': {'exists': resume, 'original_filename': 'resume.pdf'},
    'login_sessions_saved': {'linkedin': true},
    'dry_run_default': !real,
    'real_actions_allowed': real,
    'today': {
      'applications': 9,
      'emails_sent': 14,
      'caps': {'applications': 40, 'emails': 50},
    },
    'autopilot': {'stopped': stopped, 'cooldowns': const {}},
    'scheduler': {
      'thread_running': true,
      'alarms': [
        {
          'enabled': true,
          'next_at': DateTime.now()
              .toUtc()
              .add(const Duration(days: 1))
              .toIso8601String(),
        },
      ],
    },
  };
}

Future<void> _open(
  WidgetTester tester,
  _World world, {
  String at = '/',
  Size size = const Size(390, 844),
  double text = 1,
}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  tester.view.padding = const FakeViewPadding(top: 32, bottom: 24);
  tester.view.viewPadding = const FakeViewPadding(top: 32, bottom: 24);
  tester.platformDispatcher.textScaleFactorTestValue = text;
  addTearDown(tester.view.reset);
  addTearDown(tester.platformDispatcher.clearAllTestValues);
  final router = buildRouter(initialLocation: at);
  addTearDown(router.dispose);
  await tester.pumpWidget(
    ProviderScope(
      retry: (_, _) => null,
      overrides: [
        clientProvider.overrideWithValue(testClient(handler: world.answer)),
      ],
      child: JobSeekerApp(router: router),
    ),
  );
  for (var i = 0; i < 12; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

/// Lets timers of the page end with it.
Future<void> _close(WidgetTester tester) async {
  await tester.pumpWidget(const SizedBox());
  await tester.pump(const Duration(seconds: 1));
}

int _filledButtons(WidgetTester tester) => tester
    .widgetList<NrButton>(find.byType(NrButton, skipOffstage: false))
    .where((b) => _filled.contains(b.kind))
    .length;

/// Every text size on the screen, before the owner's own text setting.
List<double> _sizes(WidgetTester tester) {
  final sizes = <double>[];
  for (final text in tester.widgetList<RichText>(find.byType(RichText))) {
    text.text.visitChildren((span) {
      if (span is TextSpan && (span.text ?? '').trim().isNotEmpty) {
        final size = span.style?.fontSize ?? text.text.style?.fontSize;
        if (size != null) sizes.add(size);
      }
      return true;
    });
  }
  return sizes;
}

void main() {
  // Real letter widths: the test font is far wider than the app's.
  setUpAll(() async {
    final loader = FontLoader('PlusJakartaSans');
    for (final weight in ['Regular', 'Medium', 'SemiBold', 'Bold']) {
      final bytes = File('assets/fonts/PlusJakartaSans-$weight.ttf')
          .readAsBytesSync();
      loader.addFont(Future.value(ByteData.sublistView(bytes)));
    }
    await loader.load();
  });

  group('the line under "jobs need you"', () {
    test('adds up to the title, with an error and a need it does not know', () {
      final needs = [
        'answer',
        'answer',
        'sign_in',
        'check_sent',
        'error',
        'brand_new_need',
      ];
      expect(
        reviewSplit({
          'items': [
            for (final need in needs) {'need': need},
          ],
        }),
        '2 to answer, 1 to sign in, 1 not confirmed, 2 others',
      );
    });

    test('adds up when the server sends only counts', () {
      expect(
        reviewSplit({
          'counts': {'answer': 1, 'check_sent': 2, 'error': 1, 'odd': 3},
        }),
        '1 to answer, 2 not confirmed, 4 others',
      );
    });

    test('says one other, not others', () {
      expect(
        reviewSplit({
          'items': [
            {'need': 'check_sent'},
            {'need': 'error'},
          ],
        }),
        '1 not confirmed, 1 other',
      );
    });
  });

  group('Home', () {
    final states = <String, (_World, int)>{
      'waiting and running': (
        _World()
          ..review = [_job(1, need: 'answer')]
          ..runs = [_live],
        1,
      ),
      'waiting, nothing runs': (_World()..review = [_job(1, need: 'error')], 1),
      'nothing waits, nothing runs': (_World(), 1),
      'running, nothing waits': (_World()..runs = [_live], 0),
      'off, nothing waits': (_World()..stopped = true, 1),
      'off, something waits': (
        _World()
          ..stopped = true
          ..review = [_job(1, need: 'error')],
        1,
      ),
      'first time': (_World()..resume = false, 1),
      'the resume broke later': (
        _World()
          ..resume = false
          ..runs = [
            {..._live, 'state': 'ok'},
          ],
        1,
      ),
    };
    for (final MapEntry(key: name, value: (world, filled)) in states.entries) {
      testWidgets('has one filled button at most: $name', (tester) async {
        await _open(tester, world, size: const Size(390, 2000));
        expect(_filledButtons(tester), filled);
        expect(tester.takeException(), isNull);
        await _close(tester);
      });
    }

    testWidgets('the sending mode is on screen without scrolling', (
      tester,
    ) async {
      await _open(
        tester,
        _World()
          ..review = [_job(1, need: 'answer'), _job(2, need: 'error')]
          ..questions = [
            {'id': 5, 'question': 'Notice period?', 'answer': ''},
          ]
          ..runs = [_live],
      );
      final row = tester.getRect(find.byKey(const ValueKey('home-send-mode')));
      expect(find.text('Sending for real'), findsOneWidget);
      // The navigation bar takes 88 of the 844.
      expect(row.bottom, lessThanOrEqualTo(844 - 88));
      await _close(tester);
    });

    testWidgets('while automatic mode is off there is one control for it', (
      tester,
    ) async {
      await _open(
        tester,
        _World()..stopped = true,
        size: const Size(390, 2000),
      );
      expect(find.text('Turn on automatic mode'), findsOneWidget);
      expect(
        find.byKey(const ValueKey('home-autopilot-toggle')),
        findsOneWidget,
      );
      expect(find.byType(NrSwitch), findsNothing);
      expect(find.text('Paused until you turn it on'), findsOneWidget);
      expect(find.text('On hold while it is off'), findsOneWidget);
      await _close(tester);
    });

    testWidgets('a list that did not load is not "nothing waiting"', (
      tester,
    ) async {
      for (final (broken, words) in [
        ('review', 'Jobs that need you could not be loaded.'),
        ('form-questions', 'Your open questions could not be loaded.'),
        ('attention_list', 'Requests from job sites could not be checked.'),
      ]) {
        await _open(
          tester,
          _World()..broken = {broken},
          size: const Size(390, 2000),
        );
        expect(find.textContaining(words), findsOneWidget, reason: broken);
        expect(find.text('Nothing needs you'), findsNothing, reason: broken);
        await _close(tester);
      }
    });
  });

  group('Jobs', () {
    for (final scale in [1.0, 1.3, 2.0]) {
      testWidgets('selecting does not move or resize a row at ${scale}x', (
        tester,
      ) async {
        await _open(tester, _World(), at: '/jobs', text: scale);
        final before = [
          for (final e in find.byType(JobCard).evaluate())
            tester.getRect(find.byWidget(e.widget)),
        ];
        expect(before, hasLength(3));
        await tester.longPress(find.byType(JobCard).first);
        await tester.pumpAndSettle();
        expect(find.text('1 selected'), findsOneWidget);
        expect(find.byType(NrCheck), findsNWidgets(3));
        final after = [
          for (final e in find.byType(JobCard).evaluate())
            tester.getRect(find.byWidget(e.widget)),
        ];
        expect(after, before);
        await _close(tester);
      });
    }

    final tabs = find.byKey(const ValueKey('jobs-pipeline-pills'));
    final search = find.byKey(const ValueKey('jobs-search'));

    testWidgets('no zeros and no search when there is no job at all', (
      tester,
    ) async {
      await _open(tester, _World()..jobs = [], at: '/jobs');
      expect(find.text('No jobs to apply to right now'), findsOneWidget);
      expect(find.text('Find jobs'), findsOneWidget);
      expect(tabs, findsNothing);
      expect(search, findsNothing);
      await _close(tester);
    });

    testWidgets('the tabs stay while another group has jobs', (tester) async {
      final world = _World()
        ..jobs = []
        ..applied = [_job(1, status: 'applied')];
      await _open(tester, world, at: '/jobs');
      expect(find.text('No jobs to apply to right now'), findsOneWidget);
      expect(tabs, findsOneWidget);
      expect(search, findsOneWidget);
      await _close(tester);
    });

    for (final broken in ['list_jobs', 'review']) {
      testWidgets('the tabs stay when $broken did not load', (tester) async {
        final world = _World()
          ..jobs = []
          ..broken = {broken};
        await _open(tester, world, at: '/jobs');
        expect(tabs, findsOneWidget);
        await _close(tester);
      });
    }

    for (final scale in [1.0, 1.3, 2.0]) {
      testWidgets('grey bars stand where the jobs come at ${scale}x', (
        tester,
      ) async {
        await _open(tester, _World(), at: '/jobs', text: scale);
        final card = tester.getRect(find.byType(NrGroup).last);
        await _close(tester);

        await _open(tester, _World()..wait = true, at: '/jobs', text: scale);
        final bars = find.byType(JobListSkeleton);
        expect(bars, findsOneWidget);
        expect(tester.getRect(bars).topLeft, card.topLeft);
        if (scale == 1) {
          final row = find
              .descendant(of: bars, matching: find.byType(Row))
              .first;
          // A job whose title takes one line is 88 high, 16 above and below.
          expect(tester.getSize(row).height + 32, 88);
        }
        expect(tester.takeException(), isNull);
        await _close(tester);
        await tester.pump(const Duration(minutes: 5));
      });
    }

    testWidgets('a new theme keeps the search, the ticks and the place', (
      tester,
    ) async {
      final world = _World()..jobs = [for (var i = 1; i < 25; i++) _job(i)];
      await _open(tester, world, at: '/jobs');
      await tester.tap(search);
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField), 'senior');
      await tester.pumpAndSettle();
      await tester.longPress(find.byType(JobCard).first);
      await tester.pumpAndSettle();
      await tester.drag(find.byType(ListView).first, const Offset(0, -300));
      await tester.pumpAndSettle();
      final place = tester
          .state<ScrollableState>(find.byType(Scrollable).first)
          .position;
      final at = place.pixels;
      expect(at, greaterThan(0));
      final app = ProviderScope.containerOf(
        tester.element(find.byType(JobCard).first),
      );
      for (final (palette, mode) in [
        (NrPalette.plum, ThemeMode.dark),
        (NrPalette.blue, ThemeMode.dark),
        (NrPalette.plum, ThemeMode.light),
      ]) {
        app.read(paletteProvider.notifier).setPalette(palette);
        app.read(themeModeProvider.notifier).setMode(mode);
        await tester.pumpAndSettle();
        expect(find.text('1 selected'), findsOneWidget);
        expect(place.pixels, at);
      }
      await tester.drag(find.byType(ListView).first, const Offset(0, 2000));
      await tester.pumpAndSettle();
      expect(find.widgetWithText(TextField, 'senior'), findsOneWidget);
      await _close(tester);
    });

    testWidgets('Back leaves select mode and keeps the page', (tester) async {
      await _open(tester, _World(), at: '/jobs');
      await tester.tap(find.text('Select several'));
      await tester.pumpAndSettle();
      expect(find.text('0 selected'), findsOneWidget);
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();
      expect(find.text('0 selected'), findsNothing);
      expect(find.byType(JobCard), findsNWidgets(3));
      await _close(tester);
    });

    testWidgets('practice, applied and not confirmed never look the same', (
      tester,
    ) async {
      final colours = <String, Color>{};
      late BuildContext context;
      await tester.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (c) {
              context = c;
              return const SizedBox();
            },
          ),
        ),
      );
      for (final status in ['applied', 'previewed', 'form_unconfirmed']) {
        final (label, ink, _) = jobStageBadge(context, {'status': status});
        colours[label] = ink;
      }
      expect(colours.keys, ['Applied', 'Practice, not sent', 'Check if sent']);
      expect(colours.values.toSet(), hasLength(3));
      expect(colours['Applied'], NrColors.of(context).confirmed);
    });

    testWidgets('the save button fills once every question has an answer', (
      tester,
    ) async {
      await _open(
        tester,
        _World()..review = [_job(1, need: 'answer')],
        at: '/jobs?stage=review',
      );
      await tester.tap(find.byType(JobCard));
      await tester.pumpAndSettle();
      NrButton save() => tester.widget(
        find.ancestor(
          of: find.text('Save and apply'),
          matching: find.byType(NrButton),
        ),
      );
      expect(save().kind, NrButtonKind.primaryOutlined);
      expect(save().onPressed, isNotNull);
      expect(find.textContaining('1 question still open.'), findsOneWidget);
      // Nothing is chosen for the owner.
      expect(
        tester
            .widget<NrChoiceGrid<String>>(find.byType(NrChoiceGrid<String>))
            .selected
            .where((s) => s.isNotEmpty),
        isEmpty,
      );
      // Orange says "needs you": only while a question is open.
      Color? line() {
        final text = tester.widget<Text>(
          find.textContaining('We never guess your answers.'),
        );
        return ((text.textSpan! as TextSpan).children!.first as TextSpan)
            .style!
            .color;
      }

      final c = NrColors.of(tester.element(find.text('Yes')));
      expect(line(), c.needsYouText);
      final yes = tester.getRect(find.text('Yes'));
      await tester.tap(find.text('Yes'));
      await tester.pumpAndSettle();
      expect(line(), c.text2);
      expect(save().kind, NrButtonKind.primary);
      expect(find.textContaining('still open').hitTestable(), findsNothing);
      expect(find.semantics.byLabel(RegExp('still open')), findsNothing);
      // The choices stay under the finger although the line gets shorter.
      expect(tester.getRect(find.text('Yes')).center.dy, yes.center.dy);
      await _close(tester);
    });

    testWidgets('a message on a page is not hidden by the bar below', (
      tester,
    ) async {
      await _open(tester, _World(), at: '/jobs');
      ScaffoldMessenger.of(tester.element(find.byType(NrPage).last))
          .showSnackBar(const SnackBar(content: Text('Applying 1 job')));
      await tester.pumpAndSettle(const Duration(milliseconds: 100));
      expect(
        tester.getRect(find.byType(SnackBar)).bottom,
        lessThanOrEqualTo(tester.getRect(find.byType(NextRoleNavBar)).top + 1),
      );
      await _close(tester);
    });
  });

  group('text sizes', () {
    _World busy() => _World()
      ..review = [
        _job(1, need: 'answer'),
        _job(2, need: 'check_sent'),
        _job(3, need: 'error'),
      ]
      ..questions = [
        {'id': 5, 'question': 'Notice period?', 'answer': ''},
      ]
      ..runs = [_live];

    for (final route in ['/', '/jobs', '/jobs?stage=review', '/review']) {
      testWidgets('$route uses the four sizes and one large title', (
        tester,
      ) async {
        await _open(tester, busy(), at: route, size: const Size(390, 2000));
        final sizes = _sizes(tester);
        expect(sizes.toSet().difference({28, 20, 16, 13}), isEmpty);
        expect(sizes.where((s) => s == 28).length, lessThanOrEqualTo(1));
        await _close(tester);
      });

      for (final scale in [1.3, 2.0]) {
        testWidgets('$route fits a small phone at ${scale}x', (tester) async {
          await _open(
            tester,
            busy(),
            at: route,
            size: const Size(320, 712),
            text: scale,
          );
          expect(tester.takeException(), isNull);
          await tester.drag(
            find.byType(Scrollable).first,
            const Offset(0, -900),
          );
          await tester.pump(const Duration(seconds: 1));
          expect(tester.takeException(), isNull);
          await _close(tester);
        });
      }
    }

    for (final scale in [1.3, 2.0]) {
      testWidgets('the job sheets fit a small phone at ${scale}x', (
        tester,
      ) async {
        for (final (index, at) in [(0, '/jobs'), (0, '/jobs?stage=review')]) {
          await _open(
            tester,
            busy(),
            at: at,
            size: const Size(320, 712),
            text: scale,
          );
          final card = find.byType(JobCard).at(index);
          await tester.ensureVisible(card);
          await tester.pumpAndSettle();
          await tester.tap(card);
          await tester.pumpAndSettle();
          expect(find.byType(NrSheet), findsOneWidget);
          expect(tester.takeException(), isNull);
          await _close(tester);
        }
      });
    }
  });
}
