import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../api/client.dart';
import '../notifications/fcm_service.dart';
import '../state/providers.dart';

import 'screens/contacts_screen.dart';
import 'screens/feature_menu_screen.dart';
import 'screens/global_search_screen.dart';
import 'screens/home_screen.dart';
import 'screens/jobs_screen.dart';
import 'screens/link_account_screen.dart';
import 'screens/report_screen.dart';
import 'screens/recruiter_inbox_screen.dart';
import 'screens/schedule_screen.dart';
import 'screens/runs_screen.dart';
import 'screens/settings_screen.dart';
import 'screens/tool_run_screen.dart';
import 'screens/whatsapp_screen.dart';
import 'screens/tools_screen.dart';
import 'theme.dart';
import 'widgets/review_widgets.dart';

GoRouter buildRouter({String initialLocation = '/'}) => GoRouter(
  initialLocation: initialLocation,
  routes: [
    StatefulShellRoute.indexedStack(
      builder: (context, state, shell) => _Shell(shell: shell),
      branches: [
        StatefulShellBranch(
          routes: [GoRoute(path: '/', builder: (_, _) => const HomeScreen())],
        ),
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: '/search',
              builder: (_, _) => const GlobalSearchScreen(),
            ),
          ],
        ),
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: '/jobs',
              builder: (_, s) => JobsScreen(
                initialRunId: s.uri.queryParameters['run_id'],
              ),
            ),
          ],
        ),
        StatefulShellBranch(
          routes: [
            GoRoute(path: '/runs', builder: (_, _) => const RunsScreen()),
          ],
        ),
        StatefulShellBranch(
          initialLocation: '/menu',
          routes: [
            GoRoute(
              path: '/menu',
              builder: (_, _) => const FeatureMenuScreen(),
            ),
            GoRoute(
              path: '/settings',
              builder: (_, _) => const SettingsScreen(),
              routes: [
                GoRoute(
                  path: 'resume',
                  builder: (_, _) => const SettingsScreen(resumeOnly: true),
                ),
              ],
            ),
          ],
        ),
      ],
    ),
    // Full-screen editor on the root navigator. It must be pushable from
    // another root-level screen (e.g. Autopilot) without replacing that
    // screen with a different shell branch. Keep the existing URL.
    GoRoute(
      path: '/settings/profile',
      builder: (_, _) => const ProfileEditorScreen(),
    ),
    // Purpose-built screens for tools that used to open as a raw form + JSON dump.
    GoRoute(path: '/contacts', builder: (_, _) => const ContactsScreen()),
    GoRoute(path: '/tools', builder: (_, _) => const ToolsScreen()),
    GoRoute(
      path: '/review',
      builder: (_, s) => JobsScreen(
        reviewOnly: true,
        initialJobId: int.tryParse(s.uri.queryParameters['job_id'] ?? ''),
        initialTaskId: int.tryParse(s.uri.queryParameters['task_id'] ?? ''),
      ),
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
    GoRoute(path: '/schedule', builder: (_, _) => const ScheduleScreen()),
    GoRoute(
      path: '/tools/alarm_list',
      builder: (_, _) => const ScheduleScreen(),
    ),
    GoRoute(
      path: '/tools/alarm_set',
      builder: (_, _) => const ScheduleScreen(),
    ),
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
      path: '/runs/:id',
      builder: (_, s) => RunDetailScreen(runId: s.pathParameters['id']!),
    ),
  ],
);

class _Shell extends StatelessWidget {
  const _Shell({required this.shell});
  final StatefulNavigationShell shell;

  static const _dest = [
    NavigationDestination(
      icon: Icon(Icons.home_outlined),
      selectedIcon: Icon(Icons.home_rounded),
      label: 'Home',
    ),
    NavigationDestination(
      icon: Icon(Icons.search_outlined),
      selectedIcon: Icon(Icons.travel_explore_rounded),
      label: 'Search',
    ),
    NavigationDestination(
      icon: Icon(Icons.work_outline_rounded),
      selectedIcon: Icon(Icons.work_rounded),
      label: 'Jobs',
    ),
    NavigationDestination(
      icon: Icon(Icons.history_outlined),
      selectedIcon: Icon(Icons.history_rounded),
      label: 'Runs',
    ),
    NavigationDestination(
      icon: Icon(Icons.grid_view_outlined),
      selectedIcon: Icon(Icons.grid_view_rounded),
      label: 'Menu',
    ),
  ];

  @override
  Widget build(BuildContext context) {
    final width = MediaQuery.sizeOf(context).width;
    final largeText = MediaQuery.textScalerOf(context).scale(14) > 21;
    void select(int index) => shell.goBranch(
      index,
      initialLocation: index == shell.currentIndex || index == 4,
    );
    if (width >= 840) {
      return Scaffold(
        body: Row(
          children: [
            SafeArea(
              child: NavigationRail(
                selectedIndex: shell.currentIndex,
                onDestinationSelected: select,
                extended: width >= 1120 && !largeText,
                labelType: width >= 1120 && !largeText
                    ? NavigationRailLabelType.none
                    : NavigationRailLabelType.all,
                leading: const Padding(
                  padding: EdgeInsets.symmetric(vertical: 20),
                  child: Icon(
                    Icons.north_east_rounded,
                    color: AppTheme.primaryLight,
                    size: 28,
                  ),
                ),
                destinations: [
                  for (final destination in _dest)
                    NavigationRailDestination(
                      icon: destination.icon,
                      selectedIcon: destination.selectedIcon,
                      label: Text(destination.label),
                    ),
                ],
              ),
            ),
            const VerticalDivider(width: 1),
            Expanded(child: shell),
          ],
        ),
      );
    }
    return Scaffold(
      body: shell,
      bottomNavigationBar: Container(
        decoration: const BoxDecoration(
          border: Border(
            top: BorderSide(color: AppTheme.borderSubtle, width: 1),
          ),
        ),
        child: MediaQuery.withClampedTextScaling(
          // Keep short labels visible on narrow phones without clobbering
          // Scaffold's top-padding removal on NavigationBar. The rest of the
          // application continues to honor the user's full text scale.
          maxScaleFactor: 1.3,
          child: NavigationBar(
            selectedIndex: shell.currentIndex,
            labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
            destinations: _dest,
            onDestinationSelected: select,
          ),
        ),
      ),
    );
  }
}

class JobSeekerApp extends ConsumerStatefulWidget {
  const JobSeekerApp({super.key, this.router});
  final GoRouter? router;

  @override
  ConsumerState<JobSeekerApp> createState() => _JobSeekerAppState();
}

class _JobSeekerAppState extends ConsumerState<JobSeekerApp> {
  late final GoRouter _router = widget.router ?? buildRouter();
  late final FcmController _fcm = FcmController(
    fcm: ref.read(fcmClientProvider),
    onOpenRoute: (location) {
      if (mounted) {
        if (location.startsWith('/review')) ref.invalidate(reviewProvider);
        _router.push(location);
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

  @override
  void initState() {
    super.initState();
    unawaited(_fcm.start());
    _syncFcmPermissionPrompted();
    unawaited(_fcm.setClient(ref.read(clientProvider)));
  }

  @override
  void dispose() {
    _fcm.dispose();
    if (widget.router == null) _router.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    ref.listen<ApiClient?>(clientProvider, (_, next) {
      _syncFcmPermissionPrompted();
      unawaited(_fcm.setClient(next));
    });
    return MaterialApp.router(
      title: 'NextRole — Job Seeker',
      debugShowCheckedModeBanner: false,
      theme: AppTheme.lightTheme,
      darkTheme: AppTheme.darkTheme,
      // Keep dark mode active until all legacy screens migrate from hardcoded dark constants to ColorScheme.
      themeMode: ThemeMode.dark,
      routerConfig: _router,
    );
  }
}
