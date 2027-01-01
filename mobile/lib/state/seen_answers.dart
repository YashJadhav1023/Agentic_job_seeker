import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'last_known_store.dart';
import 'providers.dart';

typedef SeenAnswer = ({Object value, DateTime at, int order});

/// The clock of the data layer, for tests.
final clockProvider = Provider<DateTime Function()>((ref) => DateTime.now);

/// The last good answers of the connected server, since the app was opened.
/// Another server starts with none.
final seenAnswersProvider = Provider<SeenAnswers>((ref) {
  ref.watch(clientProvider);
  final seen = SeenAnswers(
    folder: ref.watch(lastKnownFolderProvider),
    clock: ref.watch(clockProvider),
  );
  ref.onDispose(seen._close);
  return seen;
});

/// Tells one list of jobs from another.
String jobsVariant(JobFilter f) => [
  f.status,
  f.minScore,
  f.offset,
  f.needsReview,
  f.excludeFailed,
  f.activeOnly,
  f.runId,
  f.sort,
].join('|');
String jobsSlot(JobFilter f) => 'jobs:${jobsVariant(f)}';
const questionsSlot = 'questions';

class SeenAnswers {
  SeenAnswers({this.folder, this.clock = DateTime.now});
  final LastKnownFolder? folder;
  final DateTime Function() clock;
  final _seen = <String, SeenAnswer>{};

  /// The last answer each page got by itself. It still holds it after a newer
  /// one was fetched ahead, and must not put it back.
  final _told = <String, Object>{};
  int _order = 0;
  bool _closed = false;

  static const _most = 120;

  /// Another server is connected now. Late answers are dropped.
  bool get closed => _closed;
  void _close() {
    _closed = true;
    _seen.clear();
    _told.clear();
  }

  /// The number of the newest answer.
  int get order => _order;

  SeenAnswer? operator [](String slot) => _seen[slot];

  /// Before a request is sent. Give it to [look] with the answer: one that was
  /// asked for earlier never replaces one that was asked for later.
  int ask() => ++_order;

  void look(
    String slot,
    Object value, {
    KeptAnswer? keep,
    String variant = '',
    Object? Function(Object value)? encode,
    int? asked,
  }) {
    final before = _seen[slot];
    if (_closed || identical(before?.value, value)) return;
    if (asked == null) {
      if (before != null && identical(_told[slot], value)) return;
      _told[slot] = value;
    }
    final order = asked ?? ++_order;
    if (before != null && before.order > order) return;
    final at = clock();
    _seen.remove(slot); // So that the newest stands last.
    _seen[slot] = (value: value, at: at, order: order);
    if (_seen.length > _most) {
      final oldest = _seen.keys.first;
      _seen.remove(oldest);
      _told.remove(oldest);
    }
    final store = folder;
    if (keep == null || store == null) return;
    unawaited(
      store.write(keep, variant, encode == null ? value : encode(value), at),
    );
  }

  /// The newest row of this job in a list that was seen.
  SeenAnswer? jobRow(int id) {
    SeenAnswer? found;
    for (final MapEntry(:key, :value) in _seen.entries) {
      final data = value.value;
      if (!key.startsWith('jobs:') ||
          data is! Map ||
          data['jobs'] is! List ||
          value.order < (found?.order ?? 0)) {
        continue;
      }
      for (final job in data['jobs'] as List) {
        if (job is Map<String, dynamic> && job['id'] == id) {
          found = (value: job, at: value.at, order: value.order);
          break;
        }
      }
    }
    return found;
  }

  Future<SavedAnswer?> saved(KeptAnswer kind, String variant) async =>
      _closed ? null : await folder?.read(kind, variant);
}
