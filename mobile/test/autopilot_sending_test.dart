import 'dart:async';
import 'dart:convert';

import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/profile_screen.dart';
import 'package:agentic_job_seeker/ui/screens/runs_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;

import 'profile_details_helper.dart';
import 'ui_regression_test.dart' show testApp, testClient;

const _sendsLabel = 'Scheduled autopilot sends real applications';

Map<String, dynamic> _profile({
  required bool confirmed,
  Object? dryRunDefault = true,
}) => {
  'applicant': {'name': 'Fixture candidate'},
  'safety': {
    'confirmed_by_user': confirmed,
    'dry_run_default': ?dryRunDefault,
  },
  'autopilot': {'schedule_every_hours': 2},
  'limits': {'max_applies_per_day_total': 12},
};

Future<List<Map<String, dynamic>>> _pumpProfile(
  WidgetTester tester,
  Map<String, dynamic> profile,
) async {
  tester.view.physicalSize = const Size(800, 1400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  final writes = <Map<String, dynamic>>[];
  await tester.pumpWidget(
    testApp(
      const ProfileEditorScreen(),
      client: testClient(
        handler: (request) async {
          if (request.method == 'PATCH') {
            writes.add(jsonDecode(request.body) as Map<String, dynamic>);
            return http.Response('{"missing_profile_fields":[]}', 200);
          }
          if (request.url.path.contains('form-questions')) {
            return http.Response('{"questions":[]}', 200);
          }
          return http.Response(
            jsonEncode({'profile': profile, 'yaml': ''}),
            200,
          );
        },
      ),
    ),
  );
  await tester.pumpAndSettle();
  return writes;
}

SwitchListTile _sendsSwitch(WidgetTester tester) =>
    tester.widget<SwitchListTile>(find.widgetWithText(SwitchListTile, _sendsLabel));

Widget _runApp(Map<String, dynamic> run, Map<String, dynamic> profile) {
  final router = GoRouter(
    routes: [
      GoRoute(
        path: '/',
        builder: (_, _) => const RunDetailScreen(runId: 'auto-1'),
      ),
      GoRoute(
        path: '/settings/profile',
        builder: (_, _) => const Scaffold(body: Text('profile-page')),
      ),
    ],
  );
  return ProviderScope(
    overrides: [
      clientProvider.overrideWithValue(
        testClient(
          handler: (request) async => http.Response(
            jsonEncode({'profile': profile, 'yaml': ''}),
            200,
          ),
        ),
      ),
      runDetailProvider.overrideWith((ref, id) async => run),
      attentionProvider.overrideWith((ref) async => []),
    ],
    child: MaterialApp.router(
      theme: AppTheme.darkTheme,
      routerConfig: router,
    ),
  );
}

const _previewRun = <String, dynamic>{
  'run_id': 'auto-1',
  'kind': 'autopilot',
  'state': 'ok',
  'dry_run': true,
  'outcome_summary': {'applications_submitted': 0, 'previewed': 4},
  'log_tail': [],
};

void main() {
  testWidgets('sending switch is disabled until live confirmation is on', (
    tester,
  ) async {
    await _pumpProfile(tester, _profile(confirmed: false));
    expect(find.text(_sendsLabel), findsOneWidget);
    expect(_sendsSwitch(tester).value, isFalse);
    expect(_sendsSwitch(tester).onChanged, isNull);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'turning sending on asks in plain words and saves dry_run_default false',
    (tester) async {
      final writes = await _pumpProfile(tester, _profile(confirmed: true));
      expect(_sendsSwitch(tester).value, isFalse);
      await tester.tap(find.text(_sendsLabel));
      await tester.pumpAndSettle();
      expect(
        find.text(
          'Full Autopilot will send real applications every 2 hours, up to your '
          'daily limit of 12. This changes your shared default, so scheduled '
          'emails and scheduled application alarms that use the default also '
          'become real. You can stop it any time with the Stop button on Home.',
        ),
        findsOneWidget,
      );
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      expect(_sendsSwitch(tester).value, isFalse);

      await tester.tap(find.text(_sendsLabel));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Turn on sending'));
      await tester.pumpAndSettle();
      expect(_sendsSwitch(tester).value, isTrue);
      await tester.tap(find.text('Save Profile'));
      await tester.pumpAndSettle();
      expect(writes.single, {
        'safety': {'dry_run_default': false},
      });
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('turning sending off needs no dialog and saves true', (
    tester,
  ) async {
    final writes = await _pumpProfile(
      tester,
      _profile(confirmed: true, dryRunDefault: false),
    );
    expect(_sendsSwitch(tester).value, isTrue);
    await tester.tap(find.text(_sendsLabel));
    await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsNothing);
    expect(_sendsSwitch(tester).value, isFalse);
    await tester.tap(find.text('Save Profile'));
    await tester.pumpAndSettle();
    expect(writes.single, {
      'safety': {'dry_run_default': true},
    });
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('turning live confirmation off also turns sending off', (
    tester,
  ) async {
    final writes = await _pumpProfile(
      tester,
      _profile(confirmed: true, dryRunDefault: false),
    );
    await tester.tap(find.text('Enable live emails and applications'));
    await tester.pumpAndSettle();
    expect(_sendsSwitch(tester).value, isFalse);
    expect(_sendsSwitch(tester).onChanged, isNull);
    await tester.tap(find.text('Save Profile'));
    await tester.pumpAndSettle();
    expect(writes.single, {
      'safety': {'confirmed_by_user': false, 'dry_run_default': true},
    });
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('a finished preview says nothing was sent and links to the switch', (
    tester,
  ) async {
    await tester.pumpWidget(_runApp(_previewRun, _profile(confirmed: true)));
    await tester.pumpAndSettle();
    expect(
      find.text('Preview only. Nothing was sent to employers.'),
      findsOneWidget,
    );
    await tester.tap(find.widgetWithText(TextButton, 'Turn on sending'));
    await tester.pumpAndSettle();
    expect(find.text('profile-page'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('a preview with sending already on shows the line but no button', (
    tester,
  ) async {
    await tester.pumpWidget(
      _runApp(_previewRun, _profile(confirmed: true, dryRunDefault: false)),
    );
    await tester.pumpAndSettle();
    expect(
      find.text('Preview only. Nothing was sent to employers.'),
      findsOneWidget,
    );
    expect(find.widgetWithText(TextButton, 'Turn on sending'), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('a live run shows nothing extra', (tester) async {
    await tester.pumpWidget(
      _runApp({..._previewRun, 'dry_run': false}, _profile(confirmed: true)),
    );
    await tester.pumpAndSettle();
    expect(
      find.text('Preview only. Nothing was sent to employers.'),
      findsNothing,
    );
    expect(find.text('Turn on sending'), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'ambiguous safety save failure reloads profile so switching back to preview sends reversal',
    (tester) async {
      tester.view.physicalSize = const Size(800, 1400);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      var serverDryRunDefault = true;
      var failNextPatch = true;
      var failNextProfileGet = false;
      var profileGets = 0;
      final patches = <Map<String, dynamic>>[];

      await tester.pumpWidget(
        testApp(
          const ProfileEditorScreen(),
          client: testClient(
            handler: (request) async {
              if (request.url.path.contains('form-questions')) {
                return http.Response('{"questions":[]}', 200);
              }
              if (request.method == 'PATCH') {
                final body = jsonDecode(request.body) as Map<String, dynamic>;
                patches.add(body);
                final safety = body['safety'] as Map<String, dynamic>?;
                if (safety != null && safety.containsKey('dry_run_default')) {
                  serverDryRunDefault = safety['dry_run_default'] == true;
                }
                if (failNextPatch) {
                  failNextPatch = false;
                  throw TimeoutException('Response lost after commit');
                }
                return http.Response('{"missing_profile_fields":[]}', 200);
              }
              profileGets++;
              if (failNextProfileGet) {
                failNextProfileGet = false;
                throw http.ClientException('Temporary read failure');
              }
              return http.Response(
                jsonEncode({
                  'profile': _profile(
                    confirmed: true,
                    dryRunDefault: serverDryRunDefault,
                  ),
                  'yaml': '',
                }),
                200,
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(profileGets, 1);

      // Enable live sending, save -> server commits false, then throws timeout.
      await tester.tap(find.text(_sendsLabel));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Turn on sending'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Save Profile'));
      await tester.pumpAndSettle();
      expect(serverDryRunDefault, isFalse);
      expect(find.textContaining('Save failed'), findsOneWidget);

      // Switch back to preview. Next save fails profile reload -> must NOT say
      // "No profile changes to save."
      await tester.tap(find.text(_sendsLabel));
      await tester.pumpAndSettle();
      expect(_sendsSwitch(tester).value, isFalse);
      failNextProfileGet = true;
      await tester.tap(find.text('Save Profile'));
      await tester.pumpAndSettle();
      expect(find.text('No profile changes to save.'), findsNothing);
      expect(find.textContaining('Save failed'), findsOneWidget);
      expect(serverDryRunDefault, isFalse);

      // Try saving again: reload succeeds, sees server has false, sends true,
      // then _load() refreshes the saved profile!
      await tester.tap(find.text('Save Profile'));
      await tester.pumpAndSettle();
      expect(profileGets, 4);
      expect(patches, [
        {
          'safety': {'dry_run_default': false},
        },
        {
          'safety': {'dry_run_default': true},
        },
      ]);
      expect(serverDryRunDefault, isTrue);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'N2: retrying failed name-only save after server switches to preview sends no safety field',
    (tester) async {
      tester.view.physicalSize = const Size(800, 1400);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      var serverDryRunDefault = false;
      var serverPhone = '';
      var failNextPatch = true;
      final patches = <Map<String, dynamic>>[];

      await tester.pumpWidget(
        testApp(
          const ProfileEditorScreen(),
          client: testClient(
            handler: (request) async {
              if (request.url.path.contains('form-questions')) {
                return http.Response('{"questions":[]}', 200);
              }
              if (request.method == 'PATCH') {
                final body = jsonDecode(request.body) as Map<String, dynamic>;
                patches.add(body);
                if (failNextPatch) {
                  failNextPatch = false;
                  throw http.ClientException('Network error');
                }
                return http.Response('{"missing_profile_fields":[]}', 200);
              }
              final prof = _profile(
                confirmed: true,
                dryRunDefault: serverDryRunDefault,
              );
              (prof['applicant'] as Map<String, dynamic>)['phone'] = serverPhone;
              return http.Response(
                jsonEncode({'profile': prof, 'yaml': ''}),
                200,
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(_sendsSwitch(tester).value, isTrue);

      // Edit only the name field (leave safety switches untouched).
      await openProfileDetails(tester);
      await tester.ensureVisible(find.text('Location & Contact Details'));
      await tester.tap(find.text('Location & Contact Details'));
      await tester.pumpAndSettle();
      final nameField = find.byWidgetPredicate(
        (w) => w is TextField && w.decoration?.labelText == 'Full Name',
      );
      await tester.ensureVisible(nameField);
      await tester.enterText(nameField, 'Updated candidate');
      await tester.pumpAndSettle();

      // First save fails.
      await tester.tap(find.text('Save Profile'));
      await tester.pumpAndSettle();
      expect(patches, hasLength(1));
      expect(
        find.textContaining('Save failed', skipOffstage: false),
        findsOneWidget,
      );

      // Another client switches the server to preview and updates phone.
      serverDryRunDefault = true;
      serverPhone = '+91 9876543210';

      // Retry the name-only save.
      await tester.tap(find.text('Save Profile'));
      await tester.pumpAndSettle();

      expect(patches, [
        {
          'applicant': {'name': 'Updated candidate'},
        },
        {
          'applicant': {'name': 'Updated candidate'},
        },
      ]);
      expect(patches.last.containsKey('safety'), isFalse);
      await tester.ensureVisible(find.text(_sendsLabel));
      await tester.pumpAndSettle();
      expect(_sendsSwitch(tester).value, isFalse);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'N2: retrying failed live-send enable does not bypass concurrent confirmation revocation',
    (tester) async {
      tester.view.physicalSize = const Size(800, 1400);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      var serverConfirmed = true;
      var failNextPatch = true;
      final patches = <Map<String, dynamic>>[];

      await tester.pumpWidget(
        testApp(
          const ProfileEditorScreen(),
          client: testClient(
            handler: (request) async {
              if (request.url.path.contains('form-questions')) {
                return http.Response('{"questions":[]}', 200);
              }
              if (request.method == 'PATCH') {
                final body = jsonDecode(request.body) as Map<String, dynamic>;
                patches.add(body);
                if (failNextPatch) {
                  failNextPatch = false;
                  throw http.ClientException('Network error');
                }
                return http.Response('{"missing_profile_fields":[]}', 200);
              }
              return http.Response(
                jsonEncode({
                  'profile': _profile(
                    confirmed: serverConfirmed,
                    dryRunDefault: true,
                  ),
                  'yaml': '',
                }),
                200,
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.text(_sendsLabel));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Turn on sending'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Save Profile'));
      await tester.pumpAndSettle();
      expect(patches, [
        {
          'safety': {'dry_run_default': false},
        },
      ]);

      // Another client revokes confirmed_by_user before retry.
      serverConfirmed = false;
      await tester.tap(find.text('Save Profile'));
      await tester.pumpAndSettle();

      expect(patches, hasLength(1));
      expect(find.text('No profile changes to save.'), findsOneWidget);
      expect(_sendsSwitch(tester).value, isFalse);
      await tester.pumpWidget(const SizedBox());
    },
  );
}
