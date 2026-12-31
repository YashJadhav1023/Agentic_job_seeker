import 'package:agentic_job_seeker/models/automation_status.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  const status = <String, dynamic>{
    'real_actions_allowed': true,
    'dry_run_default': false,
    'scheduler': {
      'thread_running': true,
      'autopilot': {'every_hours': 2.0, 'next_at': '2030-05-01T05:00:00Z'},
      'alarms': [
        {'enabled': false, 'time': '03:00'},
      ],
    },
  };

  test(
    'enabled interval survives disabled alarms and uses device local time',
    () {
      final summary = AutomationStatus(status);
      expect(summary.state, 'Scheduled');
      expect(summary.intervals, ['Autopilot every 2 h']);
      final local = DateTime.utc(2030, 5, 1, 5).toLocal();
      expect(summary.next, contains(local.toString().substring(0, 16)));
      expect(summary.next, contains(local.timeZoneName));
      expect(summary.next, endsWith('Live sends on'));
    },
  );

  test('earliest named alarm can override live with preview', () {
    final summary = AutomationStatus(
      status,
      alarms: [
        {
          'enabled': true,
          'label': 'Early',
          'next_at': '2030-05-01T04:00:00Z',
          'dry_run': true,
        },
      ],
    );
    expect(summary.next, contains('Early'));
    expect(summary.next, endsWith('Practice'));
    expect(summary.mode(), 'Live sends on');
  });

  test('paused, offline, idle, running and blocked have distinct states', () {
    final paused = AutomationStatus({
      ...status,
      'autopilot': {'stopped': true},
    });
    expect(paused.state, 'Paused');
    expect(paused.next, contains('Resume'));
    expect(
      AutomationStatus({
        ...status,
        'scheduler': {'thread_running': false},
      }).state,
      'Scheduler offline',
    );
    expect(
      AutomationStatus({
        ...status,
        'scheduler': {'thread_running': true},
      }).state,
      'Idle',
    );
    expect(
      AutomationStatus({
        ...status,
        'runs': {
          'running': ['autopilot-1'],
        },
      }).state,
      'Running',
    );
    expect(
      AutomationStatus({...status, 'real_actions_allowed': false}).mode(),
      'Live sends blocked',
    );
  });
}
