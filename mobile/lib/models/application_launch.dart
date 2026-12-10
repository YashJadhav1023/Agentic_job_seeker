/// The server's routing decision for a reviewed batch of applications.
class ApplicationLaunch {
  const ApplicationLaunch({
    required this.acceptedIds,
    required this.skipped,
  });

  final Set<int> acceptedIds;
  final List<Map<String, dynamic>> skipped;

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
            : requestedIds;
    return ApplicationLaunch(
      acceptedIds: accepted.difference(skippedIds),
      skipped: skipped,
    );
  }

  String message({required bool preview}) {
    final start = acceptedIds.isEmpty
        ? 'No application task started.'
        : preview
            ? 'Preview started. ${acceptedIds.length} selected job(s) queued.'
            : 'Application task started. ${acceptedIds.length} selected job(s) queued; check Progress for confirmed outcomes.';
    if (skipped.isEmpty) return start;
    final reasons = skipped
        .map((item) => '${item['reason'] ?? 'Needs review'}')
        .toSet()
        .take(2)
        .join(' ');
    return '$start ${skipped.length} skipped. $reasons';
  }
}
