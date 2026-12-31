import 'package:agentic_job_seeker/ui/screens/home_screen.dart';
import 'package:flutter_test/flutter_test.dart';

Map<String, dynamic> _run(
  DateTime at, {
  int applied = 0,
  int emails = 0,
  bool dry = false,
}) => {
  'started': at.toIso8601String(),
  'dry_run': dry,
  'outcome_summary': {'applications_submitted': applied, 'emails_sent': emails},
};

void main() {
  final now = DateTime(2026, 12, 30, 15);
  List<int> values(List<Map<String, dynamic>>? runs, [Map today = const {}]) =>
      [for (final b in homeWeek(runs, today, now: now).bars) b.value];

  test('adds real runs per day and leaves practice runs out', () {
    final runs = [
      _run(DateTime(2026, 12, 30, 9), applied: 2),
      _run(DateTime(2026, 12, 29, 9), applied: 3),
      _run(DateTime(2026, 12, 29, 18), applied: 1),
      _run(DateTime(2026, 12, 28, 9), applied: 9, dry: true),
      _run(DateTime(2026, 12, 20, 9), applied: 50),
    ];
    expect(values(runs), [0, 0, 0, 0, 0, 4, 2]);
    final week = homeWeek(runs, const {}, now: now);
    expect(week.total, 6);
    expect(week.bars.last.label, 'Today');
    expect(week.bars.last.highlight, isTrue);
  });

  test("today uses the server's own count, so it matches the figure above", () {
    expect(
      values(
        [_run(DateTime(2026, 12, 30, 9), applied: 2)],
        {'applications': 5},
      ).last,
      5,
    );
  });

  test('emails are drawn only when nothing was applied to', () {
    final week = homeWeek(
      [_run(DateTime(2026, 12, 29), emails: 7)],
      const {'applications': 0, 'emails_sent': 1},
      now: now,
    );
    expect(week.emails, isTrue);
    expect(week.total, 8);
  });

  test('days a full page of history does not reach are left out, not zero', () {
    final runs = [
      for (var i = 0; i < 30; i++)
        _run(
          DateTime(2026, 12, 30, 12).subtract(Duration(hours: 2 * i)),
          applied: 1,
        ),
    ];
    // The oldest run is on the 28th, a day that may be cut short.
    expect(homeWeek(runs, const {}, now: now).bars, hasLength(2));
  });

  test('history that did not load gives no chart', () {
    expect(homeWeek(null, const {'applications': 3}, now: now).ready, isFalse);
  });
}
