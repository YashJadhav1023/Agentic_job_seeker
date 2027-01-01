import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;

import '../api/client.dart';
import '../models/answers.dart';
import '../models/tool_spec.dart';
import '../notifications/fcm_service.dart';
import '../ui/theme.dart' show NrPalette;
import 'last_known_store.dart';

/// Runtime Light / Dark theme mode. Defaults to Light (the NextRole design)
/// and is persisted with the other app settings so it survives a restart.
class ThemeModeNotifier extends Notifier<ThemeMode> {
  @override
  ThemeMode build() =>
      ref.watch(settingsProvider).value?.themeMode ?? ThemeMode.light;

  void toggle() =>
      setMode(state == ThemeMode.dark ? ThemeMode.light : ThemeMode.dark);

  void setMode(ThemeMode mode) {
    state = mode;
    unawaited(ref.read(settingsProvider.notifier).saveThemeMode(mode));
  }
}

final themeModeProvider = NotifierProvider<ThemeModeNotifier, ThemeMode>(
  ThemeModeNotifier.new,
);

ThemeMode _themeFromName(String? name) =>
    name == 'dark' ? ThemeMode.dark : ThemeMode.light;

/// The theme chosen in Settings, Appearance. Kept like [themeModeProvider].
class PaletteNotifier extends Notifier<NrPalette> {
  @override
  NrPalette build() =>
      ref.watch(settingsProvider).value?.palette ?? NrPalette.blue;

  void setPalette(NrPalette palette) {
    state = palette;
    unawaited(ref.read(settingsProvider.notifier).savePalette(palette));
  }
}

final paletteProvider = NotifierProvider<PaletteNotifier, NrPalette>(
  PaletteNotifier.new,
);

/// Glass bars. [auto] is glass until this phone proves too slow for it, which
/// is remembered as [slow]. [on] and [off] are the owner's own choice.
enum SeeThroughBars {
  auto,
  on,
  off,
  slow;

  bool get glass => this == auto || this == on;
}

class SeeThroughBarsNotifier extends Notifier<SeeThroughBars> {
  @override
  SeeThroughBars build() =>
      ref.watch(settingsProvider).value?.seeThroughBars ?? SeeThroughBars.auto;

  void setBars(SeeThroughBars bars) {
    state = bars;
    unawaited(ref.read(settingsProvider.notifier).saveSeeThroughBars(bars));
  }

  /// The phone was slow with glass. Never overrides the owner's own choice.
  void markSlow() {
    if (state == SeeThroughBars.auto) setBars(SeeThroughBars.slow);
  }
}

final seeThroughBarsProvider =
    NotifierProvider<SeeThroughBarsNotifier, SeeThroughBars>(
      SeeThroughBarsNotifier.new,
    );

/// Where the backend lives and how to authenticate. The token is kept in Android Keystore-backed secure storage.
class ServerSettings {
  const ServerSettings({
    this.baseUrl = '',
    this.token = '',
    this.fcmPermissionPrompted = false,
    this.themeMode = ThemeMode.light,
    this.palette = NrPalette.blue,
    this.seeThroughBars = SeeThroughBars.auto,
  });
  final String baseUrl;
  final String token;
  final bool fcmPermissionPrompted;

  /// Light or Dark appearance chosen in Settings.
  final ThemeMode themeMode;
  final NrPalette palette;
  final SeeThroughBars seeThroughBars;

  bool get configured => baseUrl.isNotEmpty && token.isNotEmpty;

  ServerSettings copyWith({
    String? baseUrl,
    String? token,
    bool? fcmPermissionPrompted,
    ThemeMode? themeMode,
    NrPalette? palette,
    SeeThroughBars? seeThroughBars,
  }) => ServerSettings(
    baseUrl: baseUrl ?? this.baseUrl,
    token: token ?? this.token,
    fcmPermissionPrompted: fcmPermissionPrompted ?? this.fcmPermissionPrompted,
    themeMode: themeMode ?? this.themeMode,
    palette: palette ?? this.palette,
    seeThroughBars: seeThroughBars ?? this.seeThroughBars,
  );
}

/// Storage seam so widget tests can run without platform channels.
abstract class SettingsStore {
  Future<ServerSettings> load();
  Future<void> save(ServerSettings s);
}

class SecureSettingsStore implements SettingsStore {
  static const _s = FlutterSecureStorage();

  @override
  Future<ServerSettings> load() async {
    // Fetch the connection and appearance in one platform round trip.
    final values = await _s.readAll();
    return ServerSettings(
      baseUrl: values['base_url'] ?? '',
      token: values['api_token'] ?? '',
      fcmPermissionPrompted: values['fcm_permission_prompted'] == 'true',
      themeMode: _themeFromName(values['theme_mode']),
      palette:
          NrPalette.values.asNameMap()[values['palette']] ?? NrPalette.blue,
      seeThroughBars:
          SeeThroughBars.values.asNameMap()[values['see_through_bars']] ??
          SeeThroughBars.auto,
    );
  }

  @override
  Future<void> save(ServerSettings s) async {
    await _s.write(key: 'base_url', value: s.baseUrl);
    await _s.write(key: 'api_token', value: s.token);
    await _s.write(
      key: 'fcm_permission_prompted',
      value: s.fcmPermissionPrompted ? 'true' : 'false',
    );
    await _s.write(
      key: 'theme_mode',
      value: s.themeMode == ThemeMode.dark ? 'dark' : 'light',
    );
    await _s.write(key: 'palette', value: s.palette.name);
    await _s.write(key: 'see_through_bars', value: s.seeThroughBars.name);
  }
}

final settingsStoreProvider = Provider<SettingsStore>(
  (ref) => SecureSettingsStore(),
);

/// The last good answers of the server. On Android this folder is the app's own
/// code cache: private, never in a backup, and emptied by an app update.
final lastKnownFilesProvider = Provider<LastKnownFiles>(
  (ref) => LastKnownFiles(
    Platform.isAndroid || Platform.isIOS
        ? Directory(
            '${Directory.systemTemp.path}${Platform.pathSeparator}nextrole_last_known',
          )
        : null,
  ),
);

/// The part of it that belongs to the connected server. Null without one.
final lastKnownFolderProvider = Provider<LastKnownFolder?>((ref) {
  final connection = ref.watch(_connectionProvider);
  return connection == null
      ? null
      : ref.watch(lastKnownFilesProvider).open(connection.$1);
});

/// The address and the access code. Changing the theme or saving the permission
/// flag must not close the client and restart all outstanding requests,
/// including registration.
final _connectionProvider = Provider<(String, String)?>(
  (ref) => ref.watch(
    settingsProvider.select((settings) {
      final s = settings.value;
      return s != null && s.configured ? (s.baseUrl, s.token) : null;
    }),
  ),
);

class SettingsNotifier extends AsyncNotifier<ServerSettings> {
  @override
  Future<ServerSettings> build() async {
    final settings = await _load();
    // The app can be closed while it disconnects.
    if (!settings.configured && ref.mounted) {
      unawaited(ref.read(lastKnownFilesProvider).wipe());
    }
    return settings;
  }

  Future<ServerSettings> _load() async {
    // A cold start right after an upgrade can make the first Keystore read
    // slow or fail once. Retry once silently; a second failure surfaces.
    var disposed = false;
    Timer? pending;
    Completer<void>? backoff;
    ref.onDispose(() {
      disposed = true;
      pending?.cancel();
      final b = backoff;
      if (b != null && !b.isCompleted) b.complete();
    });
    try {
      return await _loadOnce(const Duration(seconds: 10), (t) => pending = t);
    } catch (_) {
      if (disposed) rethrow;
      backoff = Completer<void>();
      pending = Timer(const Duration(milliseconds: 50), backoff.complete);
      await backoff.future;
      if (disposed) rethrow;
      return _loadOnce(const Duration(seconds: 5), (t) => pending = t);
    }
  }

  /// One load attempt; stops waiting for an unresponsive platform channel
  /// after [limit]. The deadline timer is always cancelled when the attempt
  /// ends, and handed to [track] so dispose can cancel it too.
  Future<ServerSettings> _loadOnce(
    Duration limit,
    void Function(Timer) track,
  ) async {
    final deadline = Completer<ServerSettings>();
    final timer = Timer(limit, () {
      deadline.completeError(TimeoutException('Settings unavailable'));
    });
    track(timer);
    try {
      return await Future.any([
        ref.read(settingsStoreProvider).load(),
        deadline.future,
      ]);
    } finally {
      timer.cancel();
    }
  }

  Future<void> save(ServerSettings s) async {
    final before = state.value;
    if (before == null ||
        before.baseUrl != s.baseUrl ||
        before.token != s.token) {
      // Another server, another code, or none: nothing of the old one stays.
      await ref.read(lastKnownFilesProvider).wipe();
    }
    await ref.read(settingsStoreProvider).save(s);
    state = AsyncData(s);
  }

  Future<void> markFcmPermissionPrompted() async {
    final current = state.value;
    if (current == null || current.fcmPermissionPrompted) return;
    await save(current.copyWith(fcmPermissionPrompted: true));
  }

  Future<void> saveThemeMode(ThemeMode mode) =>
      _saveLook((s) => s.themeMode == mode, (s) => s.copyWith(themeMode: mode));

  Future<void> savePalette(NrPalette palette) => _saveLook(
    (s) => s.palette == palette,
    (s) => s.copyWith(palette: palette),
  );

  Future<void> saveSeeThroughBars(SeeThroughBars bars) => _saveLook(
    (s) => s.seeThroughBars == bars,
    (s) => s.copyWith(seeThroughBars: bars),
  );

  /// Persist the appearance without touching the server address or token.
  Future<void> _saveLook(
    bool Function(ServerSettings) same,
    ServerSettings Function(ServerSettings) change,
  ) async {
    try {
      final current = state.value ?? await future;
      if (same(current)) return;
      // Update state before the write so a quick second choice compares
      // against this one and a slower earlier write cannot revert it.
      final next = change(current);
      state = AsyncData(next);
      await ref.read(settingsStoreProvider).save(next);
    } catch (_) {
      // Storage unavailable: keep the in-memory choice for this session.
    }
  }
}

final settingsProvider =
    AsyncNotifierProvider<SettingsNotifier, ServerSettings>(
      SettingsNotifier.new,
      // A locked or unavailable keystore needs an explicit user retry.
      retry: (_, _) => null,
    );

final httpClientProvider = Provider<http.Client?>((ref) => null);

final fcmClientProvider = Provider<FcmClient>((ref) => const NoopFcmClient());

/// Null until the server is configured in Settings.
final clientProvider = Provider<ApiClient?>((ref) {
  final connection = ref.watch(_connectionProvider);
  if (connection == null) return null;
  final client = ApiClient(
    baseUrl: connection.$1,
    token: connection.$2,
    httpClient: ref.watch(httpClientProvider),
    taps: ref.watch(lastKnownFolderProvider)?.taps,
  );
  ref.onDispose(client.close);
  return client;
});

ApiClient requireClient(Ref ref) {
  final c = ref.watch(clientProvider);
  if (c == null) throw ApiException('Server not configured - open Settings');
  return c;
}

/// The server address the app is using (or has saved), for error messages.
final savedBaseUrlProvider = Provider<String>((ref) {
  final client = ref.watch(clientProvider);
  if (client != null) return client.baseUrl;
  return ref.watch(settingsProvider).value?.baseUrl ?? '';
});

final toolsProvider = FutureProvider<List<ToolSpec>>((ref) async {
  final raw = await requireClient(ref).tools();
  return raw.map(ToolSpec.fromJson).toList();
});

final statusProvider = FutureProvider<Map<String, dynamic>>((ref) async {
  final r = await requireClient(ref).call('hub_status');
  if (r.isError) throw ApiException(r.error ?? 'hub_status failed');
  return (r.result as Map).cast<String, dynamic>();
});

final trackerProvider = FutureProvider.autoDispose<Map<String, dynamic>>((
  ref,
) async {
  final r = await requireClient(ref).call('tracker_report');
  if (r.isError || r.result is! Map) {
    throw ApiException(r.error ?? 'tracker_report failed');
  }
  return (r.result as Map).cast<String, dynamic>();
});

final runsProvider = FutureProvider<List<Map<String, dynamic>>>(
  (ref) => requireClient(ref).runs(),
);

final runDetailProvider = FutureProvider.autoDispose
    .family<Map<String, dynamic>, String>(
      (ref, runId) => requireClient(ref).run(runId, tail: 500),
    );

/// The saved profile (GET /api/v1/profile); the task screen reads safety.dry_run_default from it.
final profileProvider = FutureProvider.autoDispose<Map<String, dynamic>>(
  (ref) async => requireClient(ref).profile(),
);

Future<List<Map<String, dynamic>>> loadOpenQuestions(ApiClient client) async =>
    (await client.formQuestions())
        .whereType<Map>()
        .map((r) => r.cast<String, dynamic>())
        .toList();

/// Screening questions waiting for a one-time answer (GET /api/v1/form-questions).
final pendingQuestionsProvider =
    FutureProvider.autoDispose<List<Map<String, dynamic>>>(
      (ref) => loadOpenQuestions(requireClient(ref)),
    );

/// A started answer to a question of a form.
class AnswerDraft {
  const AnswerDraft({
    this.text = '',
    this.picked = const [],
    this.country = '',
  });
  final String text;
  final List<String> picked;
  final String country;

  bool get isEmpty => text.isEmpty && picked.isEmpty && country.isEmpty;
}

/// Started answers, until the server has them: a failed refresh, another page
/// or a new layout must not throw away what the owner typed. Only in memory,
/// only for this server, and never a code or a captcha.
final answerDraftsProvider = Provider<AnswerDrafts>((ref) {
  ref.watch(clientProvider);
  return AnswerDrafts();
});

class AnswerDrafts {
  final _drafts = <String, AnswerDraft>{};

  /// [question] is part of the key: a draft for other words is no answer.
  static String _key(String kind, Object? id, Object? question) =>
      '$kind $id $question';

  AnswerDraft? read(String kind, Object? id, Object? question) =>
      _drafts[_key(kind, id, question)];

  void write(String kind, Object? id, Object? question, AnswerDraft? draft) {
    final key = _key(kind, id, question);
    if (draft == null || draft.isEmpty) {
      _drafts.remove(key);
    } else {
      _drafts[key] = draft;
    }
  }
}

/// Saves the answer to one form question and looks at the list again, so the
/// app never calls something saved that is not. False: the server took the
/// answer, but the question is still open. That is so after a No to a suggested
/// answer. Throws when the answer was not saved.
Future<bool> saveFormAnswer(
  WidgetRef ref,
  int id,
  String answer, {
  String? country,
}) async {
  final client = ref.read(clientProvider);
  if (client == null) {
    throw ApiException('Server not configured - open Settings');
  }
  Future<bool> open() async => (await client.formQuestions()).any(
    (q) => q is Map && q['id'] == id && '${q['answer'] ?? ''}'.trim().isEmpty,
  );
  try {
    if (!await client.answerFormQuestion(id, answer, country: country)) {
      throw ApiException('The server did not save the answer.');
    }
  } on ApiException catch (e) {
    if (!e.maybeDone) rethrow;
    final bool stillOpen;
    try {
      stillOpen = await open();
    } catch (_) {
      throw e;
    }
    if (!stillOpen) return true;
    throw ApiException(
      'Your server did not confirm it and the question is still open. Check your answer and save it again.',
      detail: e.detail,
    );
  }
  try {
    return !await open();
  } catch (_) {
    return true; // The server said it is saved.
  }
}

/// What the owner reads when [saveFormAnswer] was false.
const answerStillOpen =
    'The suggested answer is not used. Now give your own answer to this question.';

/// What was applied to / emailed today (GET /api/v1/today).
final todayActivityProvider = FutureProvider.autoDispose<Map<String, dynamic>>(
  (ref) => requireClient(ref).todayActivity(),
);

/// Every saved and pending screening question; answered ones form the
/// AI Memory Vault.
final memoryVaultProvider =
    FutureProvider.autoDispose<List<Map<String, dynamic>>>((ref) async {
      final rows = await requireClient(ref).formQuestions(all: true);
      return rows
          .whereType<Map>()
          .map((r) => r.cast<String, dynamic>())
          .where((r) => '${r['answer'] ?? ''}'.trim().isNotEmpty)
          .toList();
    });

/// Learned structural form layouts (GET /api/v1/form-layouts — zero PII/answers).
final formLayoutsProvider =
    FutureProvider.autoDispose<List<Map<String, dynamic>>>((ref) async {
      final rows = await requireClient(ref).formLayouts();
      return rows
          .whereType<Map>()
          .map((r) => r.cast<String, dynamic>())
          .toList();
    });

/// Saved career-site login status list (GET /api/v1/site-accounts — never passwords/emails).
final siteAccountsProvider =
    FutureProvider.autoDispose<List<Map<String, dynamic>>>((ref) async {
      final rows = await requireClient(ref).siteAccounts();
      return rows
          .whereType<Map>()
          .map((r) => r.cast<String, dynamic>())
          .toList();
    });

/// Filters for the Jobs tab.
class JobFilter {
  const JobFilter({
    this.status,
    this.minScore,
    this.offset = 0,
    this.needsReview = false,
    this.excludeFailed = false,
    this.activeOnly = false,
    this.runId,
    this.sort,
  });
  final String? status;
  final double? minScore;
  final int offset;
  final bool needsReview;

  /// With [needsReview]: leave technical failures to the Failed tab.
  final bool excludeFailed;

  /// Exclude skipped and closed postings from the default active pipeline view.
  final bool activeOnly;
  final String? runId;
  final String? sort;

  @override
  bool operator ==(Object other) =>
      other is JobFilter &&
      other.status == status &&
      other.minScore == minScore &&
      other.offset == offset &&
      other.needsReview == needsReview &&
      other.excludeFailed == excludeFailed &&
      other.activeOnly == activeOnly &&
      other.runId == runId &&
      other.sort == sort;
  @override
  int get hashCode => Object.hash(
    status,
    minScore,
    offset,
    needsReview,
    excludeFailed,
    activeOnly,
    runId,
    sort,
  );
}

/// Jobs Pipeline "To apply" tab: new, scored, previewed, running, and retryable jobs.
const jobsToApplyGroup = 'to_apply_group';
const jobsToApplyStatuses = [
  'new',
  'scored',
  'previewed',
  'queued',
  'running',
  'retryable',
];

/// Jobs Pipeline "Applied" tab: submitted and emailed applications.
const jobsAppliedGroup = 'applied_group';
const jobsAppliedStatuses = [
  'applied',
  'already_applied',
  'emailed',
  'replied',
];

/// Jobs Pipeline "Failed" tab: every failed outcome, retryable or not.
const jobsFailedGroup = 'failed_group';
const jobsFailedStatuses = ['error', 'failed', 'retryable'];

/// Jobs Pipeline "Skipped" tab: archived postings kept for deduplication.
const jobsArchivedGroup = 'archived_group';
const jobsArchivedStatuses = ['skip', 'closed'];

/// The list the Jobs page opens with.
const firstJobsFilter = JobFilter(status: jobsToApplyGroup, sort: 'newest');

final jobsProvider = FutureProvider.family<Map<String, dynamic>, JobFilter>(
  (ref, filter) => loadJobs(requireClient(ref), filter),
);

/// The newest facts of one job. Empty when the server does not know it.
final jobProvider = FutureProvider.autoDispose
    .family<Map<String, dynamic>, int>(
      (ref, id) async => await requireClient(ref).job(id) ?? const {},
    );

/// Where the answers of the last days came from, by number of days. Null with
/// an older server: then leave the part out.
final answerSourcesProvider = FutureProvider.autoDispose
    .family<AnswerSources?, int>(
      (ref, days) => requireClient(ref).answerSources(days: days),
    );

/// What the profile does not say yet. Invalidate it after every save. Null with
/// an older server: then leave the part out.
final guidedQuestionsProvider = FutureProvider.autoDispose<GuidedQuestions?>(
  (ref) => requireClient(ref).guidedQuestions(),
);

Future<Map<String, dynamic>> loadJobs(ApiClient client, JobFilter f) async {
  final r = await client.call('list_jobs', {
    'limit': 30,
    'offset': f.offset,
    if (f.needsReview) 'needs_review': true,
    if (f.needsReview && f.excludeFailed) 'exclude_failed': true,
    if (f.status == jobsToApplyGroup)
      'statuses': jobsToApplyStatuses
    else if (f.status == jobsAppliedGroup)
      'statuses': jobsAppliedStatuses
    else if (f.status == jobsArchivedGroup)
      'statuses': jobsArchivedStatuses
    else if (f.status == jobsFailedGroup)
      'statuses': jobsFailedStatuses
    else if (f.status != null)
      'status': f.status
    else if (f.activeOnly)
      'active_only': true,
    if (f.status == 'scored') 'ready_only': true,
    if (f.minScore != null) 'min_score': f.minScore,
    if (f.runId != null && f.runId!.isNotEmpty) 'run_id': f.runId,
    if (f.sort != null && f.sort!.isNotEmpty) 'sort': f.sort,
  });
  if (r.isError) throw ApiException(r.error ?? 'list_jobs failed');
  return (r.result as Map).cast<String, dynamic>();
}

final contactsProvider = FutureProvider<List<Map<String, dynamic>>>((
  ref,
) async {
  final r = await requireClient(ref).call('list_hr_contacts', {'limit': 200});
  if (r.isError) throw ApiException(r.error ?? 'list_hr_contacts failed');
  final res = r.result;
  final rows = res is Map ? res['contacts'] : res;
  if (rows is! List || rows.any((row) => row is! Map<String, dynamic>)) {
    throw ApiException('Invalid recruiter directory response.');
  }
  return rows.cast<Map<String, dynamic>>();
});

/// Run queue (running now / waiting / limit). Screens that show it refresh it on a timer.
final queueProvider = FutureProvider.autoDispose<Map<String, dynamic>>(
  (ref) => requireClient(ref).queue(),
);

/// Zero-PII application conversion funnel analytics.
final funnelProvider = FutureProvider.autoDispose<Map<String, dynamic>>(
  (ref) => requireClient(ref).funnel(),
);

/// Linked accounts: LinkedIn / Naukri / Indeed sessions and Gmail.
final accountsProvider = FutureProvider.autoDispose<Map<String, dynamic>>(
  (ref) => requireClient(ref).accounts(),
);

/// Alarms (clock-time schedule) plus the task catalogue.
final alarmsProvider = FutureProvider.autoDispose<Map<String, dynamic>>((
  ref,
) async {
  final r = await requireClient(ref).call('alarm_list');
  if (r.isError) throw ApiException(r.error ?? 'alarm_list failed');
  return (r.result as Map).cast<String, dynamic>();
});

/// Open "the bot needs you" requests (a site wants your login or a human check during a run).
/// Fails when the server reports an error, so a screen can say that it does not
/// know instead of showing that nobody is waiting.
final attentionProvider =
    FutureProvider.autoDispose<List<Map<String, dynamic>>>((ref) async {
      final r = await requireClient(ref).call('attention_list');
      if (r.isError) throw ApiException(r.error ?? 'attention_list failed');
      return (((r.result as Map?)?['requests'] as List?) ?? const [])
          .cast<Map<String, dynamic>>();
    });
