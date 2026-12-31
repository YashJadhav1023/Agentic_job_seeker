/// Interpret hub_status in one place. Alarm overrides affect that alarm only.
class AutomationStatus {
  AutomationStatus(this.data, {List? alarms}) {
    final scheduler = data['scheduler'] as Map? ?? const {};
    paused = (data['autopilot'] as Map?)?['stopped'] == true;
    offline = scheduler['thread_running'] == false;
    final running = (data['runs'] as Map?)?['running'] as List? ?? const [];
    final active = running.any((id) => '$id'.startsWith('autopilot-'));
    for (final (key, name) in [
      ('autopilot', 'Autopilot'),
      ('posts', 'Hiring posts'),
    ]) {
      final item = scheduler[key] as Map?;
      final hours = item?['every_hours'];
      if (item == null || hours is! num || hours <= 0) continue;
      final interval = hours == hours.toInt() ? hours.toInt() : hours;
      intervals.add('$name every $interval h');
      _add(item, '$name interval');
    }
    for (final alarm
        in (alarms ?? scheduler['alarms'] as List? ?? const [])
            .whereType<Map>()) {
      if (alarm['enabled'] != true) continue;
      final label = '${alarm['label'] ?? ''}'.trim();
      _add(alarm, label.isEmpty ? 'Alarm' : 'Alarm · $label');
    }
    _triggers.sort((a, b) => a.$1.compareTo(b.$1));
    state = paused
        ? 'Paused'
        : active
        ? 'Running'
        : offline
        ? 'Scheduler offline'
        : _triggers.isNotEmpty
        ? 'Scheduled'
        : scheduler.isEmpty
        ? 'Status unavailable'
        : 'Idle';
  }

  final Map<String, dynamic> data;
  late final String state;
  late final bool paused;
  late final bool offline;
  final intervals = <String>[];
  final _triggers = <(DateTime, String)>[];

  String mode([Object? override]) {
    final dry = override ?? data['dry_run_default'];
    if (dry == true) return 'Practice';
    if (dry != false || data['real_actions_allowed'] == null) {
      return 'Mode unknown';
    }
    return data['real_actions_allowed'] == true
        ? 'Live sends on'
        : 'Live sends blocked';
  }

  void _add(Map item, String name) {
    final parsed = DateTime.tryParse(
      '${item['next_at'] ?? item['next'] ?? ''}',
    );
    final local = parsed?.toLocal();
    final when = local == null
        ? 'Due on next check'
        : '${local.toIso8601String().substring(0, 16).replaceFirst('T', ' ')} '
              '${parsed!.isUtc ? local.timeZoneName : 'server time'}';
    _triggers.add((
      local ?? DateTime(1970),
      '$name · $when · ${mode(item['dry_run'])}',
    ));
  }

  String get nextForHero {
    final line = next;
    final suffix = ' · ${mode()}';
    return line.endsWith(suffix)
        ? line.substring(0, line.length - suffix.length)
        : line;
  }

  String get next {
    if (paused) {
      return 'Scheduled alarms and intervals are paused. Resume on Home.';
    }
    if (offline) {
      return 'The scheduler is offline. Check the server before relying on a scheduled run.';
    }
    if (_triggers.isEmpty) {
      return data['scheduler'] == null
          ? 'Schedule unavailable'
          : 'No alarms or intervals enabled';
    }
    return 'Next · ${_triggers.first.$2}';
  }
}
