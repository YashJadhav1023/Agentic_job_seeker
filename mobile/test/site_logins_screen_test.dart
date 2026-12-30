import 'dart:convert';
import 'dart:io';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/link_account_screen.dart';
import 'package:agentic_job_seeker/ui/screens/site_logins_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _Store implements SettingsStore {
  @override
  Future<ServerSettings> load() async => const ServerSettings(
    baseUrl: 'https://hub.example',
    token: 'fixture-only',
  );
  @override
  Future<void> save(ServerSettings s) async {}
}

/// Synthetic server.
class _Server {
  _Server(this.accounts, {this.platforms = const {}});
  List<Map<String, dynamic>> accounts;
  Map<String, dynamic> platforms;
  int status = 200;
  int reads = 0;
  int linkedReads = 0;

  Future<http.Response> handle(http.Request r) async {
    switch (r.url.path) {
      case '/api/v1/site-accounts':
        reads++;
        return http.Response(
          status == 200 ? jsonEncode({'accounts': accounts}) : '{}',
          status,
        );
      case '/api/v1/accounts':
        linkedReads++;
        return http.Response(jsonEncode({'platforms': platforms}), 200);
      case '/api/v1/browser/session':
        return http.Response('{"detail":"busy"}', 409);
    }
    return http.Response('{}', 200);
  }
}

final _now = DateTime(2026, 12, 30, 18);

Map<String, dynamic> _row(
  String host,
  String state, {
  String kind = 'employer',
  String? label,
  String source = 'created_by_app',
  Object? signedIn,
  Object? checked,
  String detail = '',
  bool? canSignIn,
}) => {
  'host': host,
  'status': state == 'unfinished' ? 'pending' : 'confirmed',
  'created': '2026-12-20T10:00:00',
  'label': label,
  'kind': kind,
  'source': source,
  'state': state,
  'last_signed_in': signedIn,
  'last_checked': checked,
  'detail': detail,
  'can_sign_in': canSignIn ?? kind == 'board',
};

String _local(int day, int hour, int minute) =>
    DateTime(2026, 12, day, hour, minute).toUtc().toIso8601String();

List<Map<String, dynamic>> _full() => [
  _row(
    'nextracker.wd5.myworkdayjobs.com',
    'signed_in',
    label: 'Nextracker',
    source: 'signed_in_by_you',
    signedIn: _local(29, 21, 5),
  ),
  _row('indeed.com', 'unknown', kind: 'board', label: 'Indeed', source: ''),
  _row(
    'naukri.com',
    'needs_sign_in',
    kind: 'board',
    label: 'Naukri',
    source: 'signed_in_by_you',
    checked: _local(26, 9, 10),
  ),
  _row(
    'linkedin.com',
    'signed_in',
    kind: 'board',
    label: 'LinkedIn',
    source: 'signed_in_by_you',
    checked: DateTime(2026, 12, 30, 15, 23).millisecondsSinceEpoch / 1000,
  ),
  _row('dice.com', 'unfinished', label: 'Dice'),
  _row('lbg.wd3.myworkdayjobs.com', 'saved', label: 'LBG'),
  _row('koch.avature.net', 'needs_sign_in', label: 'Koch'),
  for (var i = 1; i <= 4; i++)
    _row('site$i.example.com', 'saved', label: 'Example $i'),
];

Future<void> _pump(
  WidgetTester t,
  _Server server, {
  Widget? home,
  double scale = 1,
  bool dark = false,
}) async {
  await t.pumpWidget(
    ProviderScope(
      retry: (_, _) => null,
      overrides: [
        settingsStoreProvider.overrideWithValue(_Store()),
        httpClientProvider.overrideWithValue(MockClient(server.handle)),
      ],
      child: MaterialApp(
        theme: dark ? AppTheme.darkTheme : AppTheme.lightTheme,
        builder: (context, child) => MediaQuery(
          data: MediaQuery.of(context).copyWith(
            disableAnimations: true,
            textScaler: TextScaler.linear(scale),
          ),
          child: child!,
        ),
        home: home ?? SiteLoginsScreen(now: () => _now),
      ),
    ),
  );
  await t.pumpAndSettle();
}

void _tall(WidgetTester t, [Size size = const Size(400, 3000)]) {
  t.view.physicalSize = size;
  t.view.devicePixelRatio = 1;
  addTearDown(t.view.reset);
}

Finder _in(String host, Finder f) =>
    find.descendant(of: _rowOf(host), matching: f);

Finder _rowOf(String host) => find.byWidgetPredicate(
  (w) =>
      w.key is ValueKey<String> &&
      (w.key! as ValueKey<String>).value.startsWith('site-login:$host|'),
);

void main() {
  testWidgets('every login shows with a plain state, maker and time', (
    t,
  ) async {
    _tall(t);
    final server = _Server(_full());
    await _pump(t, server);
    for (final row in server.accounts) {
      expect(_in('${row['host']}', find.text('${row['label']}')), findsOne);
    }
    void says(String host, String state, String facts) {
      expect(_in(host, find.text(state)), findsOne, reason: host);
      expect(_in(host, find.text(facts)), findsOne, reason: host);
    }

    says('linkedin.com', 'Signed in', 'You signed in, checked today 3:23 PM');
    says(
      'naukri.com',
      'Sign in again',
      'You signed in, checked Sat, 26 Dec, 9:10 AM',
    );
    says(
      'nextracker.wd5.myworkdayjobs.com',
      'Signed in',
      'You signed in yesterday 9:05 PM',
    );
    says(
      'lbg.wd3.myworkdayjobs.com',
      'Saved, not checked yet',
      'Created by NextRole',
    );
    expect(_in('dice.com', find.text('Not finished')), findsOne);
    expect(_in('indeed.com', find.text('Not checked')), findsOne);
    expect(find.text('2 sites need you'), findsOne);
    expect(find.text('3 job boards, 8 company sites'), findsOne);
    // Boards come first, in a fixed order; all present so no second call.
    double y(String host) => t.getTopLeft(_rowOf(host)).dy;
    expect(y('linkedin.com'), lessThan(y('naukri.com')));
    expect(y('naukri.com'), lessThan(y('indeed.com')));
    expect(y('indeed.com'), lessThan(y('koch.avature.net')));
    expect(y('koch.avature.net'), lessThan(y('lbg.wd3.myworkdayjobs.com')));
    expect(server.linkedReads, 0);
  });

  // The answer of the real API code to synthetic data in the shape of the live
  // server: backend/tests/test_login_feature_end_to_end.py.
  testWidgets('the server answer shows every finished sign-in', (t) async {
    _tall(t);
    final answer = jsonDecode(
      File('test/fixtures/site_accounts_answer.json').readAsStringSync(),
    ) as Map<String, dynamic>;
    final server = _Server([
      for (final row in answer['accounts'] as List) row as Map<String, dynamic>,
    ]);
    await _pump(t, server);
    const states = {
      'linkedin.com': 'Signed in',
      'naukri.com': 'Saved, not checked yet',
      'indeed.com': 'Not signed in',
      'acme.avature.net': 'Signed in',
      'koch.avature.net': 'Saved, not checked yet',
      'lbg.wd3.myworkdayjobs.com': 'Saved, not checked yet',
      'nextracker.wd5.myworkdayjobs.com': 'Saved, not checked yet',
      'nttlimited.wd3.myworkdayjobs.com': 'Saved, not checked yet',
      'dice.com': 'Not finished',
    };
    for (final MapEntry(key: host, value: state) in states.entries) {
      expect(_in(host, find.text(state)), findsOne, reason: host);
    }
    expect(find.text('3 job boards, 6 company sites'), findsOne);
    expect(server.linkedReads, 0);
    expect(_in('koch.avature.net', find.text('You signed in')), findsOne);
    await t.tap(_rowOf('nttlimited.wd3.myworkdayjobs.com'));
    await t.pumpAndSettle();
    expect(
      find.textContaining('You finished a sign-in request here on 30 Dec 2026'),
      findsOne,
    );
  });

  testWidgets('search narrows a long list and can be cleared', (t) async {
    _tall(t);
    await _pump(t, _Server(_full()));
    final field = find.byKey(const ValueKey('site-logins-search'));
    await t.enterText(field, 'avature');
    await t.pumpAndSettle();
    expect(find.text('Koch'), findsOne);
    expect(find.text('LinkedIn'), findsNothing);
    await t.enterText(field, 'zzz');
    await t.pumpAndSettle();
    expect(find.text('No site matches'), findsOne);
    await t.tap(find.text('Clear search'));
    await t.pumpAndSettle();
    expect(find.text('LinkedIn'), findsOne);
  });

  testWidgets('an older server still gives boards and all its accounts', (
    t,
  ) async {
    _tall(t);
    final server = _Server(
      [
        {'host': 'dice.com', 'status': 'pending', 'created': ''},
        {
          'host': 'lbg.wd3.myworkdayjobs.com',
          'status': 'confirmed',
          'created': '2026-12-20T10:00:00+00:00',
        },
      ],
      platforms: {'linkedin': true, 'naukri': false},
    );
    await _pump(t, server);
    // Saved cookies and a confirmed account are not proof of a sign-in.
    expect(find.text('Signed in'), findsNothing);
    expect(_in('linkedin.com', find.text('Saved, not checked yet')), findsOne);
    expect(_in('naukri.com', find.text('Not signed in')), findsOne);
    expect(_in('indeed.com', find.text('Not checked')), findsOne);
    expect(_in('lbg.wd3.myworkdayjobs.com', find.text('Lbg')), findsOne);
    expect(_in('lbg.wd3.myworkdayjobs.com', find.text('Saved, not checked yet')), findsOne);
    expect(_in('dice.com', find.text('Not finished')), findsOne);
    expect(find.byKey(const ValueKey('site-logins-search')), findsNothing);
  });

  testWidgets('companies sharing one host are both listed', (t) async {
    _tall(t);
    await _pump(
      t,
      _Server([
        _row('wd5.myworkdaysite.com', 'saved', label: 'Alpha (Workday)'),
        _row('wd5.myworkdaysite.com', 'needs_sign_in', label: 'Beta (Workday)'),
      ]),
    );
    expect(find.text('Alpha (Workday)'), findsOne);
    expect(find.text('Beta (Workday)'), findsOne);
  });

  testWidgets('a board never signed in to, and one asking for a check', (
    t,
  ) async {
    _tall(t);
    await _pump(
      t,
      _Server([
        {
          ..._row(
            'indeed.com',
            'needs_sign_in',
            kind: 'board',
            label: 'Indeed',
          ),
          'status': 'pending',
          'created': '',
        },
        _row(
          'naukri.com',
          'unknown',
          kind: 'board',
          label: 'Naukri',
          detail: 'Naukri wants to check that it is you.',
        ),
      ]),
    );
    expect(_in('indeed.com', find.text('Not signed in')), findsOne);
    expect(
      _in('naukri.com', find.text('Naukri wants to check that it is you.')),
      findsOne,
    );
    expect(_in('naukri.com', find.text('Sign in')), findsOne);
  });

  test('odd rows never claim a sign-in', () {
    SiteLoginState state(Map<String, dynamic> row) =>
        SiteLogin.fromJson({'host': 'a.example.com', ...row}).state;
    expect(state({'state': 'signed_in'}), SiteLoginState.saved);
    expect(state({'state': 'new_word'}), SiteLoginState.unknown);
    expect(state({}), SiteLoginState.unknown);
    expect(siteLoginName('careers.example.com'), 'Example');
    expect(siteLoginName('koch.avature.net'), 'Koch');
    // A look-alike host is not the board.
    expect(SiteLogin.fromJson({'host': 'notindeed.com'}).isBoard, isFalse);
    expect(SiteLogin.fromJson({'host': 'in.indeed.com'}).board, 'indeed');
  });

  testWidgets('a board opens the link flow and the list reloads after it', (
    t,
  ) async {
    _tall(t);
    final server = _Server(_full());
    await _pump(t, server);
    expect(server.reads, 1);
    await t.tap(_in('naukri.com', find.text('Sign in')));
    await t.pumpAndSettle();
    final link = t.widget<LinkAccountScreen>(find.byType(LinkAccountScreen));
    expect(link.platform, 'naukri');
    server.accounts = [
      _row(
        'naukri.com',
        'signed_in',
        kind: 'board',
        label: 'Naukri',
        checked: _local(30, 17, 58),
      ),
    ];
    await t.pageBack();
    await t.pumpAndSettle();
    expect(server.reads, 2);
    expect(
      _in(
        'naukri.com',
        find.text('Created by NextRole, checked today 5:58 PM'),
      ),
      findsOne,
    );
  });

  testWidgets('a working board can still be signed in to from its details', (
    t,
  ) async {
    _tall(t);
    await _pump(t, _Server(_full()));
    expect(_in('linkedin.com', find.text('Sign in')), findsNothing);
    await t.tap(find.text('LinkedIn'));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const ValueKey('site-login-sign-in')));
    await t.pumpAndSettle();
    expect(
      t.widget<LinkAccountScreen>(find.byType(LinkAccountScreen)).platform,
      'linkedin',
    );
  });

  testWidgets(
    'a company site explains how to sign in, without a false button',
    (t) async {
      _tall(t);
      await _pump(t, _Server(_full()));
      await t.tap(_in('koch.avature.net', find.text('How to sign in')));
      await t.pumpAndSettle();
      expect(find.textContaining('asks you on Home'), findsOne);
      expect(find.textContaining('does not get past'), findsOne);
      expect(find.byKey(const ValueKey('site-login-sign-in')), findsNothing);
    },
  );

  testWidgets('pull and app resume both reload the list', (t) async {
    _tall(t, const Size(400, 800));
    final server = _Server(_full());
    await _pump(t, server);
    await t.fling(
      find.byKey(const ValueKey('site-logins-list')),
      const Offset(0, 400),
      1200,
    );
    await t.pumpAndSettle();
    expect(server.reads, 2);
    for (final s in [
      AppLifecycleState.inactive,
      AppLifecycleState.hidden,
      AppLifecycleState.paused,
      AppLifecycleState.hidden,
      AppLifecycleState.inactive,
      AppLifecycleState.resumed,
    ]) {
      t.binding.handleAppLifecycleStateChanged(s);
    }
    await t.pumpAndSettle();
    expect(server.reads, 3);
  });

  testWidgets('a failed load can be retried; a failed refresh keeps the list', (
    t,
  ) async {
    _tall(t);
    final server = _Server(_full())..status = 500;
    await _pump(t, server);
    expect(find.text('Server error'), findsOne);
    server.status = 200;
    await t.tap(find.text('Try again'));
    await t.pumpAndSettle();
    expect(find.text('LinkedIn'), findsOne);
    server.status = 500;
    t.state<RefreshIndicatorState>(find.byType(RefreshIndicator)).show();
    await t.pumpAndSettle();
    expect(find.textContaining('Could not refresh'), findsOne);
    expect(find.text('LinkedIn'), findsOne);
  });

  testWidgets('no company sites yet is explained', (t) async {
    _tall(t);
    await _pump(t, _Server([]));
    expect(find.textContaining('None yet.'), findsOne);
    expect(find.text('LinkedIn'), findsOne);
  });

  testWidgets('the summary counts and opens the full list', (t) async {
    _tall(t);
    await _pump(
      t,
      _Server(_full()),
      home: const Scaffold(body: SiteLoginsSummary()),
    );
    expect(find.textContaining('2 need you'), findsOne);
    await t.tap(find.text('Site logins'));
    await t.pumpAndSettle();
    expect(find.byType(SiteLoginsScreen), findsOne);
  });

  for (final dark in [false, true]) {
    testWidgets('fits a small phone with double text (dark: $dark)', (t) async {
      _tall(t, const Size(320, 9000));
      await _pump(t, _Server(_full()), scale: 2, dark: dark);
      expect(t.takeException(), isNull);
      await t.tap(find.text('Koch'));
      await t.pumpAndSettle();
      expect(t.takeException(), isNull);
      await _pump(
        t,
        _Server(_full()),
        scale: 2,
        dark: dark,
        home: const Scaffold(body: SiteLoginsSummary()),
      );
      expect(t.takeException(), isNull);
      expect(find.textContaining('2 need you'), findsOne);
    });
  }
}
