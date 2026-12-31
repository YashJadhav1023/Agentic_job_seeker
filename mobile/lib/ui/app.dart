import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../api/client.dart';
import '../notifications/fcm_service.dart';
import '../state/decisions.dart';
import '../state/providers.dart';

import 'screens/contacts_screen.dart';
import 'screens/copilot_screen.dart';
import 'screens/decisions_screen.dart';
import 'screens/documents_screen.dart';
import 'screens/feature_menu_screen.dart';
import 'screens/global_search_screen.dart';
import 'screens/home_screen.dart';
import 'screens/jobs_screen.dart';
import 'screens/link_account_screen.dart';
import 'screens/pending_questions_screen.dart';
import 'screens/naukri_alerts_screen.dart';
import 'screens/report_screen.dart';
import 'screens/recruiter_inbox_screen.dart';
import 'screens/remote_view_screen.dart';
import 'screens/runs_screen.dart';
import 'screens/settings_screen.dart';
import 'screens/tool_run_screen.dart';
import 'screens/whatsapp_screen.dart';
import 'screens/tools_screen.dart';
import 'theme.dart';
import 'widgets/device_registration_scope.dart';
import 'widgets/lucide_icon.dart';
import 'widgets/nextrole.dart';
import 'widgets/nextrole_nav.dart';
import 'widgets/nr_glass.dart';
import 'widgets/review_widgets.dart';

GoRouter buildRouter({String initialLocation = '/'}) {
  final openSheets = ValueNotifier<int>(0);
  return _routerFor(initialLocation, openSheets);
}

GoRouter _routerFor(
  String initialLocation,
  ValueNotifier<int> openSheets,
) => GoRouter(
  initialLocation: initialLocation,
  // Every sheet opens on the root navigator.
  observers: [NrSheetObserver(openSheets)],
  routes: [
    StatefulShellRoute.indexedStack(
      builder: (context, state, shell) =>
          _Shell(shell: shell, path: state.uri.path, openSheets: openSheets),
      branches: [
        StatefulShellBranch(
          routes: [GoRoute(path: '/', builder: (_, _) => const HomeScreen())],
        ),
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: '/search',
              builder: (_, s) => GlobalSearchScreen(
                key: ValueKey('search:${s.uri.query}'),
                initialMode: s.uri.queryParameters['mode'],
              ),
            ),
          ],
        ),
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: '/jobs',
              builder: (_, s) => JobsScreen(
                key: ValueKey('jobs:${s.uri.query}'),
                initialStage: s.uri.queryParameters['stage'],
                initialJobId: int.tryParse(
                  s.uri.queryParameters['job_id'] ?? '',
                ),
                initialTaskId: int.tryParse(
                  s.uri.queryParameters['task_id'] ?? '',
                ),
                initialRunId: s.uri.queryParameters['run_id'],
              ),
            ),
          ],
        ),
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: '/runs',
              builder: (_, s) => RunsScreen(
                key: ValueKey('runs:${s.uri.query}'),
                initialSchedule: s.uri.queryParameters['view'] == 'schedule',
              ),
            ),
          ],
        ),
        StatefulShellBranch(
          initialLocation: '/menu',
          routes: [
            GoRoute(
              path: '/menu',
              builder: (_, _) => const FeatureMenuScreen(),
            ),
            // A sibling, not a child, of /settings: Back from Resume & ATS
            // returns to Menu instead of stepping through Settings.
            GoRoute(
              path: '/settings/resume',
              builder: (_, _) => const SettingsScreen(resumeOnly: true),
            ),
            GoRoute(
              path: '/documents',
              builder: (_, _) => const DocumentsScreen(),
            ),
          ],
        ),
      ],
    ),
    GoRoute(
      path: '/naukri-alerts',
      builder: (_, _) => const NaukriAlertsScreen(),
    ),
    // Settings sits on the root navigator so pushing /settings from any tab
    // leaves the active bottom-nav tab intact and Back returns to it.
    GoRoute(
      path: '/settings',
      builder: (_, s) => SettingsScreen(
        key: ValueKey('settings:${s.uri.query}'),
        focusServer: s.uri.queryParameters['focus'] == 'server',
        focusToken: s.uri.queryParameters['focus'] == 'token',
        focusAppearance: s.uri.queryParameters['focus'] == 'appearance',
      ),
    ),
    // Full-screen editor on the root navigator. It must be pushable from
    // another root-level screen (e.g. Autopilot) without replacing that
    // screen with a different shell branch. Keep the existing URL.
    GoRoute(
      path: '/settings/profile',
      builder: (_, s) => ProfileEditorScreen(
        key: ValueKey('profile:${s.uri.query}'),
        initialSection: s.uri.queryParameters['section'],
      ),
    ),
    // Purpose-built screens for tools that used to open as a raw form + JSON dump.
    GoRoute(
      path: '/questions',
      builder: (_, s) => PendingQuestionsScreen(
        key: ValueKey('questions:${s.uri.query}'),
        attentionId: int.tryParse(s.uri.queryParameters['attention_id'] ?? ''),
      ),
    ),
    GoRoute(path: '/decisions', builder: (_, _) => const DecisionsScreen()),
    GoRoute(path: '/contacts', builder: (_, _) => const ContactsScreen()),
    GoRoute(
      path: '/copilot',
      builder: (_, s) {
        final extra = (s.extra as Map?)?.cast<String, dynamic>() ?? const {};
        return CopilotScreen(
          jobId: (extra['job_id'] as num?)?.toInt() ?? 0,
          taskId: (extra['task_id'] as num?)?.toInt(),
          url: '${extra['url'] ?? ''}',
          title: '${extra['title'] ?? ''}',
          company: '${extra['company'] ?? ''}',
        );
      },
    ),
    GoRoute(path: '/tools', builder: (_, _) => const ToolsScreen()),
    GoRoute(
      path: '/review',
      redirect: (_, s) {
        final params = <String, String>{'stage': 'review'};
        final jobId = s.uri.queryParameters['job_id'];
        final taskId = s.uri.queryParameters['task_id'];
        if (jobId != null && jobId.isNotEmpty) params['job_id'] = jobId;
        if (taskId != null && taskId.isNotEmpty) params['task_id'] = taskId;
        return Uri(path: '/jobs', queryParameters: params).toString();
      },
    ),
    GoRoute(path: '/inbox', builder: (_, _) => const RecruiterInboxScreen()),
    GoRoute(
      path: '/tools/global_search',
      builder: (_, _) => const GlobalSearchScreen(),
    ),
    GoRoute(
      path: '/tools/multi_board_search',
      builder: (_, _) => const GlobalSearchScreen(),
    ),
    GoRoute(path: '/whatsapp', builder: (_, _) => const WhatsAppScreen()),
    GoRoute(
      path: '/tools/whatsapp_status',
      builder: (_, _) => const WhatsAppScreen(),
    ),
    GoRoute(
      path: '/tools/whatsapp_link',
      builder: (_, _) => const WhatsAppScreen(),
    ),
    // Alarms have one home: Runs -> Schedule. Old links open it there.
    GoRoute(path: '/schedule', redirect: (_, _) => _scheduleLocation),
    GoRoute(path: '/tools/alarm_list', redirect: (_, _) => _scheduleLocation),
    GoRoute(path: '/tools/alarm_set', redirect: (_, _) => _scheduleLocation),
    GoRoute(path: '/report', builder: (_, _) => const ReportScreen()),
    GoRoute(
      path: '/tools/tracker_report',
      builder: (_, _) => const ReportScreen(),
    ),
    GoRoute(path: '/status', builder: (_, _) => const StatusScreen()),
    GoRoute(path: '/tools/hub_status', builder: (_, _) => const StatusScreen()),
    GoRoute(
      path: '/tools/login_platform',
      builder: (_, s) => LinkAccountScreen(
        platform: (s.extra as Map?)?['platform'] as String?,
      ),
    ),
    GoRoute(
      path: '/tools/:name',
      builder: (_, s) => ToolRunScreen(
        name: s.pathParameters['name']!,
        initial: (s.extra as Map?)?.cast<String, dynamic>() ?? const {},
      ),
    ),
    GoRoute(
      path: '/attention/:id/view',
      builder: (_, s) {
        final extra = (s.extra as Map?)?.cast<String, dynamic>() ?? const {};
        return RemoteViewScreen(
          attentionId: int.tryParse(s.pathParameters['id'] ?? '') ?? 0,
          site: extra['site'] as String?,
          job: extra['job'] as String?,
          fallbackUrl: extra['open_url'] as String?,
          kind: extra['kind'] as String?,
        );
      },
    ),
    GoRoute(
      path: '/runs/:id',
      builder: (_, s) => RunDetailScreen(runId: s.pathParameters['id']!),
    ),
  ],
);

const _scheduleLocation = '/runs?view=schedule';

/// System Back inside the tab shell: a sub-page of a tab (Settings under
/// Menu) returns to that tab, any other tab returns to Home, and only Home
/// leaves the app. Pushed screens above the shell pop normally first.
class _ShellBack extends StatelessWidget {
  const _ShellBack({
    required this.shell,
    required this.path,
    required this.child,
  });
  final StatefulNavigationShell shell;
  final String path;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final atHome = shell.currentIndex == 0 && path == '/';
    return PopScope(
      canPop: atHome,
      onPopInvokedWithResult: (didPop, _) {
        if (didPop) return;
        if (path.startsWith('/settings')) {
          context.go('/menu');
        } else {
          shell.goBranch(0);
        }
      },
      child: child,
    );
  }
}

class _Shell extends ConsumerStatefulWidget {
  const _Shell({
    required this.shell,
    required this.path,
    required this.openSheets,
  });
  final StatefulNavigationShell shell;
  final String path;
  final ValueNotifier<int> openSheets;

  @override
  ConsumerState<_Shell> createState() => _ShellState();
}

class _ShellState extends ConsumerState<_Shell> {
  final _bars = NrBarHost();

  @override
  void dispose() {
    _bars.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => NrBarScope(
    host: _bars,
    child: _ShellBack(
      shell: widget.shell,
      path: widget.path,
      child: _layout(context),
    ),
  );

  Widget _layout(BuildContext context) {
    final _Shell(:shell, :path, :openSheets) = widget;
    final width = MediaQuery.sizeOf(context).width;
    final largeText = nrVeryLargeText(context);
    void select(int index) => shell.goBranch(
      index,
      initialLocation: index == shell.currentIndex || index == 4,
    );
    // The dot on Jobs matches Home's review count and the Needs review stage.
    final pending = ref.watch(clientProvider) == null
        ? 0
        : reviewNeedsCount(ref.watch(reviewProvider).value) ?? 0;
    if (width >= 840) {
      return Scaffold(
        body: Row(
          children: [
            // The rail's colour reaches the edges of the screen, also behind
            // the system bars.
            ColoredBox(
              color: NrColors.of(context).card,
              child: SafeArea(
                child: LayoutBuilder(
                  builder: (context, constraints) => SingleChildScrollView(
                    child: ConstrainedBox(
                      constraints: BoxConstraints(
                        minHeight: constraints.maxHeight,
                      ),
                      child: IntrinsicHeight(
                        child: NavigationRail(
                          selectedIndex: shell.currentIndex,
                          onDestinationSelected: select,
                          extended: width >= 1120 && !largeText,
                          labelType: width >= 1120 && !largeText
                              ? NavigationRailLabelType.none
                              : NavigationRailLabelType.all,
                          // A phone on its side has room for the five names or
                          // for the mark, not for both.
                          leading: constraints.maxHeight < 440
                              ? null
                              : const Padding(
                                  padding: EdgeInsets.symmetric(vertical: s16),
                                  child: NrBrandMark(),
                                ),
                          destinations: [
                            for (final (i, item) in nextRoleNavItems.indexed)
                              NavigationRailDestination(
                                icon: i == 2 && pending > 0
                                    ? Stack(
                                        clipBehavior: Clip.none,
                                        children: [
                                          LucideIcon(item.icon, size: s24),
                                          Positioned(
                                            top: -2,
                                            right: -6,
                                            child: Semantics(
                                              label: 'Needs you',
                                              child: const NrDot(),
                                            ),
                                          ),
                                        ],
                                      )
                                    : LucideIcon(item.icon, size: s24),
                                label: Text(item.label),
                              ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
            const VerticalDivider(width: 1),
            Expanded(child: shell),
          ],
        ),
      );
    }
    // Pages with an action bar of their own, or with one task to finish.
    final onlyPage = path == '/documents' || path == '/settings/resume';
    return ListenableBuilder(
      listenable: Listenable.merge([openSheets, _bars]),
      builder: (context, _) => Scaffold(
        extendBody: true,
        // A page places its messages by the view padding, which knows nothing
        // of the bar the page runs under.
        body: Builder(
          builder: (context) {
            final media = MediaQuery.of(context);
            return MediaQuery(
              data: media.copyWith(
                viewPadding: media.viewPadding.copyWith(
                  bottom: math.max(
                    media.viewPadding.bottom,
                    media.padding.bottom,
                  ),
                ),
              ),
              child: shell,
            );
          },
        ),
        bottomNavigationBar: onlyPage || _bars.hasActionBar
            ? null
            : openSheets.value > 0
            // Glass never lies on glass. The space stays, or a page that is
            // scrolled to its end would jump.
            ? SizedBox(height: NextRoleNavBar.heightOf(context))
            : NextRoleNavBar(
                selectedIndex: shell.currentIndex,
                onSelected: select,
                badgeIndexes: {if (pending > 0) 2},
              ),
      ),
    );
  }
}

/// Colours of the first moment, before the saved theme is read.
const _opening = NrColors.morningBlueLight;

class JobSeekerApp extends ConsumerStatefulWidget {
  const JobSeekerApp({super.key, this.router});
  final GoRouter? router;

  @override
  ConsumerState<JobSeekerApp> createState() => _JobSeekerAppState();
}

class _JobSeekerAppState extends ConsumerState<JobSeekerApp> {
  /// The pages with tabs an alert can open.
  static final _inShell = RegExp(r'^/(jobs|review|runs)?(\?|$)');
  late final GoRouter _router = widget.router ?? buildRouter();
  late final FcmController _fcm = FcmController(
    fcm: ref.read(fcmClientProvider),
    onOpenRoute: (location) {
      if (mounted) {
        if (location.startsWith('/questions')) {
          ref.invalidate(attentionProvider);
          ref.invalidate(pendingQuestionsProvider);
        }
        if (location.startsWith('/review') ||
            location.contains('stage=review')) {
          ref.invalidate(reviewProvider);
        }
        if (location == '/decisions') {
          ref.invalidate(waitingDecisionsProvider);
        }
        if (location == '/') ref.invalidate(statusProvider);
        _dismissRootPopups();
        if (_inShell.hasMatch(location)) {
          _router.go(location);
          return;
        }
        // Other pages have no tabs. They need Home below them, or there is no
        // way back.
        _router.go('/');
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (mounted) unawaited(_router.push(location));
        });
        WidgetsBinding.instance.ensureVisualUpdate();
      }
    },
    onSyncMessage: (data) {
      if (!mounted) return;
      final kind = '${data['kind'] ?? ''}'.trim().toLowerCase();
      ref.invalidate(statusProvider);
      ref.invalidate(pendingQuestionsProvider);
      ref.invalidate(attentionProvider);
      ref.invalidate(reviewProvider);
      ref.invalidate(waitingDecisionsProvider);
      ref.invalidate(runsProvider);
      if (kind == 'application') {
        ref.invalidate(todayActivityProvider);
      }
      if (kind == 'application' || kind == 'job_match' || kind == 'question') {
        ref.invalidate(jobsProvider);
      }
      if (kind == 'email_reply' || kind == 'reply') {
        ref.invalidate(recruiterInboxProvider);
      }
      if (kind == 'whatsapp_reply') {
        ref.invalidate(whatsappProvider);
      }
    },
    permissionAlreadyPrompted:
        ref.read(settingsProvider).value?.fcmPermissionPrompted ?? false,
    onPermissionPrompted: () async {
      await ref.read(settingsProvider.notifier).markFcmPermissionPrompted();
    },
  );

  void _syncFcmPermissionPrompted() {
    final prompted = ref.read(settingsProvider).value?.fcmPermissionPrompted;
    if (prompted != null) _fcm.permissionAlreadyPrompted = prompted;
  }

  bool _scheduled = false;
  bool _started = false;
  bool _openSettingsOnError = false;
  Uri? _lastRouteUri;

  void _dismissRootPopups() {
    final nav = _router.routerDelegate.navigatorKey.currentState;
    if (nav != null && nav.mounted) {
      nav.popUntil((r) => r is! PopupRoute);
    }
  }

  void _onRouteChanged() {
    final uri = _router.routerDelegate.currentConfiguration.uri;
    if (_lastRouteUri == null) {
      _lastRouteUri = uri;
      return;
    }
    if (uri != _lastRouteUri) {
      _lastRouteUri = uri;
      _dismissRootPopups();
    }
  }

  @override
  void initState() {
    super.initState();
    _lastRouteUri = _router.routerDelegate.currentConfiguration.uri;
    _router.routerDelegate.addListener(_onRouteChanged);
    // Android 15 draws behind the system bars by itself. Older versions leave
    // a white strip under the glass bar unless they are asked.
    unawaited(SystemChrome.setEnabledSystemUIMode(SystemUiMode.edgeToEdge));
  }

  void _startAlerts() {
    if (_scheduled) return;
    _scheduled = true;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      _started = true;
      unawaited(_fcm.start());
      _syncFcmPermissionPrompted();
      unawaited(_fcm.setClient(ref.read(clientProvider)));
    });
  }

  @override
  void dispose() {
    _router.routerDelegate.removeListener(_onRouteChanged);
    if (_scheduled) {
      _fcm.dispose();
    }
    if (widget.router == null) _router.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    // Avoid building a disconnected Home and starting an update check while
    // the saved connection and appearance are still being read.
    if (widget.router == null &&
        !_scheduled &&
        !_openSettingsOnError &&
        ref.watch(clientProvider) == null &&
        !ref.watch(settingsProvider).hasValue) {
      if (!ref.read(settingsProvider).isLoading) {
        return MaterialApp(
          debugShowCheckedModeBanner: false,
          theme: AppTheme.lightTheme,
          home: Scaffold(
            body: Center(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Text('Could not open your saved settings.'),
                  TextButton(
                    onPressed: () => ref.invalidate(settingsProvider),
                    child: const Text('Try again'),
                  ),
                  TextButton(
                    onPressed: () {
                      _router.go('/settings?focus=server');
                      setState(() => _openSettingsOnError = true);
                    },
                    child: const Text('Open Settings'),
                  ),
                ],
              ),
            ),
          ),
        );
      }
      return Directionality(
        textDirection: TextDirection.ltr,
        child: AnnotatedRegion<SystemUiOverlayStyle>(
          value: nrOverlayStyle(Brightness.light),
          child: ColoredBox(
            // The saved theme is not known yet.
            color: _opening.ground,
            child: Center(
              child: Text(
                'Opening NextRole…',
                style: NrType.title.style(color: _opening.button),
              ),
            ),
          ),
        ),
      );
    }
    _startAlerts();
    ref.listen<ApiClient?>(clientProvider, (_, next) {
      if (!_started) return;
      _syncFcmPermissionPrompted();
      unawaited(_fcm.setClient(next));
    });
    final mode = ref.watch(themeModeProvider);
    final bars = ref.watch(seeThroughBarsProvider);
    return DeviceRegistrationScope(
      controller: _fcm,
      child: MaterialApp.router(
        title: 'NextRole',
        debugShowCheckedModeBanner: false,
        theme: AppTheme.themeFor(
          ref.watch(paletteProvider),
          mode == ThemeMode.dark ? Brightness.dark : Brightness.light,
        ),
        themeMode: mode,
        themeAnimationDuration:
            MediaQuery.maybeDisableAnimationsOf(context) ?? false
            ? Duration.zero
            : const Duration(milliseconds: 200),
        routerConfig: _router,
        builder: (context, child) => AnnotatedRegion<SystemUiOverlayStyle>(
          value: nrOverlayStyle(Theme.of(context).brightness),
          child: NrGlassScope(
            glass: bars.glass,
            child: NrGlassGuard(
              active: bars == SeeThroughBars.auto,
              onSlow: ref.read(seeThroughBarsProvider.notifier).markSlow,
              child: child ?? const SizedBox.shrink(),
            ),
          ),
        ),
      ),
    );
  }
}
