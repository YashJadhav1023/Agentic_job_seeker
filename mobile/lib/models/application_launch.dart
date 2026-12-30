/// The server's routing decision for a reviewed batch of applications.
class ApplicationLaunch {
  const ApplicationLaunch({
    required this.acceptedIds,
    required this.skipped,
    this.jobRunIds = const {},
    this.runIds = const [],
  });

  final Set<int> acceptedIds;
  final List<Map<String, dynamic>> skipped;
  final Map<int, String> jobRunIds;
  final List<String> runIds;

  String? runIdFor(int id) => jobRunIds[id];

  factory ApplicationLaunch.fromResult(
    dynamic payload,
    Iterable<int> requested, {
    bool failed = false,
  }) {
    final data = payload is Map ? payload : const {};
    final skipped = (data['skipped'] as List? ?? const [])
        .whereType<Map>()
        .map((item) => item.cast<String, dynamic>())
        .toList();
    final skippedIds = skipped
        .map((item) => int.tryParse('${item['job_id'] ?? ''}'))
        .whereType<int>()
        .toSet();
    final requestedIds = requested.toSet();
    final accepted = failed
        ? <int>{}
        : data['routes'] is List
        ? (data['routes'] as List)
              .whereType<Map>()
              .map((route) => int.tryParse('${route['job_id'] ?? ''}'))
              .whereType<int>()
              .where(requestedIds.contains)
              .toSet()
        : data['done'] is List
        ? (data['done'] as List)
              .map((id) => int.tryParse('$id'))
              .whereType<int>()
              .where(requestedIds.contains)
              .toSet()
        : requestedIds;
    final acceptedIds = accepted.difference(skippedIds);
    final fallbackRunId = data['run_id']?.toString().trim() ?? '';
    final jobRunIds = <int, String>{};
    final runIds = <String>[];
    final seenRuns = <String>{};
    void addRun(dynamic raw) {
      final id = raw?.toString().trim() ?? '';
      if (id.isNotEmpty && seenRuns.add(id)) runIds.add(id);
    }

    if (!failed) {
      final rawJobRuns = data['job_run_ids'];
      if (rawJobRuns is Map) {
        for (final entry in rawJobRuns.entries) {
          final id = int.tryParse('${entry.key}');
          final runId = entry.value?.toString().trim() ?? '';
          if (id != null && runId.isNotEmpty && acceptedIds.contains(id)) {
            jobRunIds[id] = runId;
          }
        }
      }
      // Fall back to run_id only when the server started one run: with several lane runs, guessing could open or
      // cancel another job's run. Every place a run id can come from counts.
      final serverRuns = <String>{
        fallbackRunId,
        if (data['run_ids'] is List)
          for (final item in data['run_ids'] as List)
            item?.toString().trim() ?? '',
        if (data['lanes'] is List)
          for (final lane in (data['lanes'] as List).whereType<Map>())
            lane['run_id']?.toString().trim() ?? '',
        if (rawJobRuns is Map)
          for (final value in rawJobRuns.values) value?.toString().trim() ?? '',
      }..remove('');
      if (fallbackRunId.isNotEmpty && serverRuns.length == 1) {
        for (final id in acceptedIds) {
          jobRunIds.putIfAbsent(id, () => fallbackRunId);
        }
      }
      if (data['run_ids'] is List) {
        for (final item in data['run_ids'] as List) {
          addRun(item);
        }
      }
      if (data['lanes'] is List) {
        for (final lane in (data['lanes'] as List).whereType<Map>()) {
          addRun(lane['run_id']);
        }
      }
      if (rawJobRuns is Map) {
        for (final value in rawJobRuns.values) {
          addRun(value);
        }
      }
      addRun(fallbackRunId);
    }
    return ApplicationLaunch(
      acceptedIds: acceptedIds,
      skipped: skipped,
      jobRunIds: jobRunIds,
      runIds: runIds,
    );
  }

  String message({required bool preview}) {
    final jobs =
        '${acceptedIds.length} selected job${acceptedIds.length == 1 ? '' : 's'}';
    final start = acceptedIds.isEmpty
        ? 'No application task started.'
        : preview
        ? 'Practice run started. $jobs queued.'
        : 'Application task started. $jobs queued; check Progress for confirmed outcomes.';
    if (skipped.isEmpty) return start;
    final reasons = skipped
        .map((item) => '${item['reason'] ?? 'Needs review'}')
        .toSet()
        .take(2)
        .join(' ');
    return '$start ${skipped.length} skipped. $reasons';
  }
}
