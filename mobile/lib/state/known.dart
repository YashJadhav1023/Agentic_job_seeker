import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show ProviderOrFamily;

import '../api/client.dart';
import '../models/tool_spec.dart';
import '../ui/screens/recruiter_inbox_screen.dart' show recruiterInboxProvider;
import '../ui/widgets/review_widgets.dart' show reviewProvider;
import 'decisions.dart';
import 'last_known_store.dart';
import 'own_changes.dart';
import 'providers.dart';
import 'seen_answers.dart';

/// An answer of the server as the app knows it now: shown at once when it was
/// seen before, and refreshed behind it.
@immutable
class Known<T extends Object> {
  const Known({
    this.value,
    this.at,
    this.refreshing = false,
    this.failed,
    this.current = false,
    this.order = 0,
  });

  final T? value;

  /// When [value] came from the server.
  final DateTime? at;

  /// The server is being asked again.
  final bool refreshing;

  /// Why the last try failed. [value] can still be there: then it is old.
  final Object? failed;

  /// [value] may be shown as how it is now.
  final bool current;

  /// Which answer this is. A later one has a higher number.
  final int order;

  /// Nothing to show yet: grey shapes, no number, no "nothing needs you".
  bool get loading => value == null && failed == null;

  /// Nothing to show, and the server could not be asked. Never an empty list.
  bool get broken => value == null && failed != null;

  /// Show [value] in the past, with [asOf].
  bool get old => value != null && !current;

  /// [value], only when it is how it is now. For what runs, who has to sign in
  /// and whether sending is on: there is no old answer to these.
  T? get now => current ? value : null;

  /// "As of 9:05", "As of yesterday, 9:05", "As of 3 Jan, 9:05".
  String asOf({DateTime? now}) => switch (at) {
    null => '',
    final at => 'As of ${knownTime(at, now: now)}',
  };

  Known<R> map<R extends Object>(R Function(T value) change) => Known(
    value: switch (value) {
      null => null,
      final value => change(value),
    },
    at: at,
    refreshing: refreshing,
    failed: failed,
    current: current,
    order: order,
  );
}

/// "9:05", "yesterday, 9:05" or "3 Jan, 9:05", for "At 9:05, 6 things needed
/// you."
String knownTime(DateTime at, {DateTime? now}) {
  final t = at.toLocal();
  final today = (now ?? DateTime.now()).toLocal();
  final clock = '${t.hour}:${'${t.minute}'.padLeft(2, '0')}';
  // Noon, so that a day with 23 or 25 hours is still one day.
  final days = DateTime(
    today.year,
    today.month,
    today.day,
    12,
  ).difference(DateTime(t.year, t.month, t.day, 12)).inHours;
  if (days < 12) return clock;
  if (days < 36) return 'yesterday, $clock';
  const months = [
    'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', //
    'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec',
  ];
  return '${t.day} ${months[t.month - 1]}, $clock';
}

final _savedProvider = FutureProvider.autoDispose
    .family<SavedAnswer?, (KeptAnswer, String)>(
      (ref, what) async =>
          ref.watch(seenAnswersProvider).saved(what.$1, what.$2),
      retry: (_, _) => null,
    );

/// How long an answer counts as now while the next one is on its way.
const _liveFor = Duration(seconds: 90);
const _listFor = Duration(minutes: 10);

Known<T> _known<T extends Object>(
  Ref ref,
  AsyncValue<T> live,
  String slot, {
  KeptAnswer? keep,
  String variant = '',
  Object? Function(T value)? encode,
  T Function(Object? data)? decode,
  Duration currentFor = _listFor,
}) {
  final seen = ref.watch(seenAnswersProvider);
  if (live.hasValue && !live.isLoading && !live.hasError) {
    seen.look(
      slot,
      live.requireValue,
      keep: keep,
      variant: variant,
      encode: encode == null ? null : (value) => encode(value as T),
    );
  }
  final error = live.hasError ? live.error : null;
  if (error is ApiException && (error.unauthorized || error.lockedOut)) {
    // Nothing works until the access code is right, as on every page today.
    return Known(failed: error, refreshing: live.isLoading);
  }
  final entry = seen[slot];
  if (entry != null) {
    final value = entry.value;
    if (value is T) {
      final left = currentFor - seen.clock().difference(entry.at).abs();
      if (currentFor == _liveFor && error == null && !left.isNegative) {
        // It gets old by itself when nobody asks again.
        final end = Timer(
          left + const Duration(seconds: 1),
          ref.invalidateSelf,
        );
        ref.onDispose(end.cancel);
      }
      return Known(
        value: value,
        at: entry.at,
        order: entry.order,
        refreshing: live.isLoading,
        failed: error,
        current:
            error == null &&
            (!left.isNegative ||
                // A page that is not refreshed by itself was right when asked.
                (!live.isLoading && currentFor == _listFor)),
      );
    }
  }
  if (keep != null) {
    final saved = ref.watch(_savedProvider((keep, variant))).value;
    if (saved != null) {
      try {
        return Known(
          value: decode!(saved.data),
          at: saved.at,
          refreshing: live.isLoading,
          failed: error,
        );
      } catch (_) {
        // Written by an older app in another form: as if it was not there.
      }
    }
  }
  return Known(refreshing: live.isLoading, failed: error);
}

/// For lists that stay in memory after their page is closed: opening them again
/// shows the old one and asks the server behind it.
void _askAgainWhenOld(
  Ref ref,
  ProviderOrFamily list,
  AsyncValue<Object?> live,
  DateTime? at,
) {
  if (at == null || live.isLoading || live.hasError) return;
  final age = ref.read(clockProvider)().difference(at);
  if (age.abs() < const Duration(minutes: 1)) return;
  Future.microtask(() {
    if (ref.mounted) ref.invalidate(list);
  });
}

Map<String, dynamic> _map(Object? data) =>
    (data as Map).cast<String, dynamic>();
List<Map<String, dynamic>> _list(Object? data) => [
  for (final row in data as List) _map(row),
];

// ------------------------------------------------------------ only for now
// Never written down. Use [Known.now]; [Known.value] with [Known.asOf] is for
// "last seen 9:05".

/// hub_status: automatic mode, whether sending is on, paused services.
final knownStatusProvider = Provider.autoDispose<Known<Map<String, dynamic>>>(
  (ref) =>
      _known(ref, ref.watch(statusProvider), 'status', currentFor: _liveFor),
);

/// What runs and what ran.
final knownRunsProvider =
    Provider.autoDispose<Known<List<Map<String, dynamic>>>>(
      (ref) =>
          _known(ref, ref.watch(runsProvider), 'runs', currentFor: _liveFor),
    );

final knownQueueProvider = Provider.autoDispose<Known<Map<String, dynamic>>>(
  (ref) => _known(ref, ref.watch(queueProvider), 'queue', currentFor: _liveFor),
);

/// Open requests: a sign-in, a check, a code or an answer a form waits for.
final knownAttentionProvider =
    Provider.autoDispose<Known<List<Map<String, dynamic>>>>((ref) {
      final known = _known(
        ref,
        ref.watch(attentionProvider),
        'attention',
        currentFor: _liveFor,
      );
      final changes = ref.watch(ownChangesProvider);
      return known.map((rows) => changes.without(rows, 'request', known.order));
    });

// --------------------------------------------- only while the app is open
// Private or about access, so never written down.

final knownProfileProvider = Provider.autoDispose<Known<Map<String, dynamic>>>(
  (ref) => _known(ref, ref.watch(profileProvider), 'profile'),
);

final knownMemoryVaultProvider =
    Provider.autoDispose<Known<List<Map<String, dynamic>>>>((ref) {
      final known = _known(ref, ref.watch(memoryVaultProvider), 'vault');
      final changes = ref.watch(ownChangesProvider);
      return known.map(
        (rows) => changes.without(rows, 'question', known.order),
      );
    });

final knownAccountsProvider = Provider.autoDispose<Known<Map<String, dynamic>>>(
  (ref) => _known(ref, ref.watch(accountsProvider), 'accounts'),
);

final knownSiteAccountsProvider =
    Provider.autoDispose<Known<List<Map<String, dynamic>>>>(
      (ref) => _known(ref, ref.watch(siteAccountsProvider), 'site_accounts'),
    );

/// The start times say whether they send for real, so no old ones are shown.
final knownAlarmsProvider = Provider.autoDispose<Known<Map<String, dynamic>>>(
  (ref) => _known(ref, ref.watch(alarmsProvider), 'alarms'),
);

// ------------------------------------------------- also after a new start

/// One page of the job list. The first page of each group is also there at the
/// next start of the app. Jobs he just skipped are already gone.
final knownJobsProvider = Provider.autoDispose
    .family<Known<Map<String, dynamic>>, JobFilter>((ref, filter) {
      final variant = jobsVariant(filter);
      final live = ref.watch(jobsProvider(filter));
      final known = _known(
        ref,
        live,
        jobsSlot(filter),
        keep: filter.offset == 0 && (filter.runId ?? '').isEmpty
            ? KeptAnswer.jobs
            : null,
        variant: variant,
        decode: _map,
      );
      _askAgainWhenOld(ref, jobsProvider(filter), live, known.at);
      final changes = ref.watch(ownChangesProvider);
      return filter.status == jobsArchivedGroup
          ? known
          : known.map((data) => changes.inJobList(data, known.order));
    });

/// One job. An empty map: the server does not know it any more.
final knownJobProvider = Provider.autoDispose
    .family<Known<Map<String, dynamic>>, int>((ref, id) {
      final known = _known(
        ref,
        ref.watch(jobProvider(id)),
        'job:$id',
        keep: KeptAnswer.job,
        variant: '$id',
        decode: _map,
      );
      if (known.loading) {
        // The page opens with what the list showed.
        if (ref.watch(seenAnswersProvider).jobRow(id) case final row?) {
          final job = row.value as Map<String, dynamic>;
          return Known(
            value: ref.watch(ownChangesProvider).inJob(job, row.order),
            at: row.at,
            order: row.order,
            refreshing: true,
          );
        }
      }
      final changes = ref.watch(ownChangesProvider);
      return known.map((job) => changes.inJob(job, known.order));
    });

/// Everything under "Need you" in Jobs.
final knownReviewProvider = Provider.autoDispose<Known<Map<String, dynamic>>>((
  ref,
) {
  final known = _known(
    ref,
    ref.watch(reviewProvider),
    'review',
    keep: KeptAnswer.review,
    decode: _map,
  );
  final changes = ref.watch(ownChangesProvider);
  return known.map((data) => changes.inReview(data, known.order));
});

/// Questions without an answer.
final knownQuestionsProvider =
    Provider.autoDispose<Known<List<Map<String, dynamic>>>>((ref) {
      final known = _known(
        ref,
        ref.watch(pendingQuestionsProvider),
        questionsSlot,
        keep: KeptAnswer.questions,
        decode: _list,
      );
      final changes = ref.watch(ownChangesProvider);
      return known.map(
        (rows) => changes.without(rows, 'question', known.order),
      );
    });

/// "Please check".
final knownDecisionsProvider = Provider.autoDispose<Known<WaitingDecisions>>(
  (ref) => _known(
    ref,
    ref.watch(waitingDecisionsProvider),
    'decisions',
    keep: KeptAnswer.decisions,
    encode: (value) => value.toJson(),
    decode: (data) => WaitingDecisions.of(_map(data)),
  ),
);

/// Applications and emails of today, one by one.
final knownTodayProvider = Provider.autoDispose<Known<Map<String, dynamic>>>(
  (ref) => _known(
    ref,
    ref.watch(todayActivityProvider),
    'today',
    keep: KeptAnswer.today,
    decode: _map,
  ),
);

/// The counters of today. The only part of the status with an old answer.
@immutable
class TodayNumbers {
  const TodayNumbers({
    required this.applications,
    required this.emails,
    this.limit,
    this.noLimit = false,
  });
  final int? applications;
  final int? emails;

  /// How many applications a day. Null: not set, or [noLimit].
  final int? limit;
  final bool noLimit;

  static TodayNumbers ofStatus(Map<String, dynamic> status) {
    final today = status['today'];
    final caps = today is Map ? today['caps'] : null;
    int? number(Object? raw) => raw is num ? raw.toInt() : null;
    return TodayNumbers(
      applications: number(today is Map ? today['applications'] : null),
      emails: number(today is Map ? today['emails_sent'] : null),
      limit: number(caps is Map ? caps['applications'] : null),
      noLimit: hasNoLimit(status, 'applications'),
    );
  }

  Map<String, dynamic> toJson() => {
    'applications': applications,
    'emails': emails,
    'limit': limit,
    'no_limit': noLimit,
  };

  static TodayNumbers fromJson(Object? data) {
    final map = _map(data);
    return TodayNumbers(
      applications: map['applications'] as int?,
      emails: map['emails'] as int?,
      limit: map['limit'] as int?,
      noLimit: map['no_limit'] == true,
    );
  }

  @override
  bool operator ==(Object other) =>
      other is TodayNumbers &&
      other.applications == applications &&
      other.emails == emails &&
      other.limit == limit &&
      other.noLimit == noLimit;

  @override
  int get hashCode => Object.hash(applications, emails, limit, noLimit);
}

final _todayNumbersProvider = Provider.autoDispose<AsyncValue<TodayNumbers>>(
  (ref) => ref.watch(statusProvider).whenData(TodayNumbers.ofStatus),
);

final knownTodayNumbersProvider = Provider.autoDispose<Known<TodayNumbers>>(
  (ref) => _known(
    ref,
    ref.watch(_todayNumbersProvider),
    'today_numbers',
    keep: KeptAnswer.todayNumbers,
    encode: (value) => value.toJson(),
    decode: TodayNumbers.fromJson,
  ),
);

/// Reports.
final knownTrackerProvider = Provider.autoDispose<Known<Map<String, dynamic>>>(
  (ref) => _known(
    ref,
    ref.watch(trackerProvider),
    'tracker',
    keep: KeptAnswer.tracker,
    decode: _map,
  ),
);

final knownFunnelProvider = Provider.autoDispose<Known<Map<String, dynamic>>>(
  (ref) => _known(
    ref,
    ref.watch(funnelProvider),
    'funnel',
    keep: KeptAnswer.funnel,
    decode: _map,
  ),
);

final knownContactsProvider =
    Provider.autoDispose<Known<List<Map<String, dynamic>>>>((ref) {
      final live = ref.watch(contactsProvider);
      final known = _known(
        ref,
        live,
        'contacts',
        keep: KeptAnswer.contacts,
        decode: _list,
      );
      _askAgainWhenOld(ref, contactsProvider, live, known.at);
      return known;
    });

/// Replies of recruiters, by status or all. One he just dismissed is gone.
final knownRepliesProvider = Provider.autoDispose
    .family<Known<List<Map<String, dynamic>>>, String?>((ref, status) {
      final known = _known(
        ref,
        ref.watch(recruiterInboxProvider(status)),
        'replies:$status',
        keep: KeptAnswer.replies,
        variant: '$status',
        decode: _list,
      );
      if (status == 'ignored') return known;
      final changes = ref.watch(ownChangesProvider);
      return known.map((rows) => changes.without(rows, 'reply', known.order));
    });

/// The tools of the server.
final knownToolsProvider = Provider.autoDispose<Known<List<ToolSpec>>>(
  (ref) => _known(
    ref,
    ref.watch(toolsProvider),
    'tools',
    keep: KeptAnswer.tools,
    encode: (tools) => [for (final tool in tools) tool.toJson()],
    decode: (data) => [for (final tool in _list(data)) ToolSpec.fromJson(tool)],
  ),
);
