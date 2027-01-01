import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import '../api/client.dart';
import '../ui/widgets/nr_kit.dart' show nrParseDate, nrTime;
import 'providers.dart';

/// A message the server started to send without hearing if it arrived.
class UnsureMessage {
  const UnsureMessage({
    required this.kind,
    required this.id,
    required this.to,
    required this.subject,
    required this.check,
    required this.at,
  });

  /// `email`, `whatsapp` or `reply`.
  final String kind;
  final int id;
  final String to;
  final String subject;

  /// Where the owner can see if it was sent.
  final String check;
  final Object? at;

  static UnsureMessage? of(Object? raw) {
    if (raw is! Map) return null;
    final kind = raw['kind'];
    final id = raw['id'];
    if (id is! int || !const {'email', 'whatsapp', 'reply'}.contains(kind)) {
      return null;
    }
    return UnsureMessage(
      kind: '$kind',
      id: id,
      to: '${raw['to'] ?? ''}'.trim(),
      subject: '${raw['subject'] ?? ''}'.trim(),
      check: '${raw['check'] ?? ''}'.trim(),
      at: raw['at'],
    );
  }

  Map<String, dynamic> toJson() => {
    'kind': kind,
    'id': id,
    'to': to,
    'subject': subject,
    'check': check,
    'at': at,
  };

  String get what => switch (kind) {
    'whatsapp' => 'WhatsApp message',
    'reply' => 'Reply by email',
    _ => 'Email',
  };
}

/// An old job that failed only because a service was down.
class OutageJob {
  const OutageJob({
    required this.jobId,
    required this.title,
    required this.company,
    required this.to,
    required this.at,
    required this.maybeSent,
  });
  final int jobId;
  final String title;
  final String company;
  final String to;
  final Object? at;

  /// The email may have left before the service went down.
  final bool maybeSent;

  Map<String, dynamic> toJson() => {
    'job_id': jobId,
    'title': title,
    'company': company,
    'to': to,
    'at': at,
    'maybe_sent': maybeSent,
  };

  static OutageJob? of(Object? raw) {
    if (raw is! Map) return null;
    final id = raw['job_id'];
    if (id is! int) return null;
    return OutageJob(
      jobId: id,
      title: '${raw['title'] ?? ''}'.trim(),
      company: '${raw['company'] ?? ''}'.trim(),
      to: '${raw['to'] ?? ''}'.trim(),
      at: raw['at'],
      maybeSent: raw['maybe_sent'] == true,
    );
  }
}

class WaitingDecisions {
  const WaitingDecisions({
    this.messages = const [],
    this.outageJobs = const [],
  });
  final List<UnsureMessage> messages;
  final List<OutageJob> outageJobs;

  /// The form [WaitingDecisions.of] reads.
  Map<String, dynamic> toJson() => {
    'messages': [for (final message in messages) message.toJson()],
    'outage_jobs': [for (final job in outageJobs) job.toJson()],
  };

  static WaitingDecisions of(Object? raw) {
    if (raw is! Map) return const WaitingDecisions();
    List<T> rows<T extends Object>(String key, T? Function(Object?) read) {
      final list = raw[key];
      return list is List ? list.map(read).nonNulls.toList() : const [];
    }

    return WaitingDecisions(
      messages: rows('messages', UnsureMessage.of),
      outageJobs: rows('outage_jobs', OutageJob.of),
    );
  }
}

/// What only the owner can decide. Empty with an older server, which does not
/// know this question.
final waitingDecisionsProvider = FutureProvider.autoDispose<WaitingDecisions>((
  ref,
) async {
  try {
    final r = await requireClient(ref).call('waiting_decisions');
    if (r.isError) throw ApiException(r.error ?? 'waiting_decisions failed');
    return WaitingDecisions.of(r.result);
  } on ApiException catch (e) {
    if (e.status == 404) return const WaitingDecisions();
    rethrow;
  } on TypeError {
    return const WaitingDecisions(); // Not the answer of a tool.
  }
});

/// A mail that is probably the receipt for the job in [item], or null.
Map<String, dynamic>? maybeReceipt(Map<String, dynamic> item) {
  final raw = item['maybe_receipt'];
  return item['need'] == 'check_sent' && raw is Map && raw.isNotEmpty
      ? raw.cast<String, dynamic>()
      : null;
}

String _receiptKey(Map<String, dynamic> item) {
  final mail = maybeReceipt(item);
  return '${item['task_id'] ?? item['job_id']}|'
      '${mail?['key'] ?? mail?['at'] ?? ''}';
}

/// Where the phone keeps the mails the owner said No to.
abstract class ReceiptStore {
  Future<List<String>> load();
  Future<void> save(List<String> keys);
}

class SecureReceiptStore implements ReceiptStore {
  const SecureReceiptStore();
  static const _s = FlutterSecureStorage();
  static const _key = 'mails_not_for_job';

  @override
  Future<List<String>> load() async {
    final raw = jsonDecode(await _s.read(key: _key) ?? '[]');
    return raw is List ? raw.map((e) => '$e').toList() : const [];
  }

  @override
  Future<void> save(List<String> keys) =>
      _s.write(key: _key, value: jsonEncode(keys));
}

final receiptStoreProvider = Provider<ReceiptStore>(
  (ref) => const SecureReceiptStore(),
);

/// Mails that are not for the job they were asked about. The server keeps this
/// answer. An older one has no place for it: then the phone remembers it.
class RefusedReceipts extends Notifier<Set<String>> {
  @override
  Set<String> build() {
    _load();
    return const {};
  }

  Future<void> _load() async {
    try {
      final saved = await ref.read(receiptStoreProvider).load();
      if (ref.mounted && saved.isNotEmpty) state = {...saved, ...state};
    } catch (_) {
      // Storage unavailable: the question is asked again.
    }
  }

  /// The server has the No: the question goes now, not after the next look.
  void hide(Map<String, dynamic> item) => state = {...state, _receiptKey(item)};

  /// For a server that cannot keep the No.
  Future<void> refuse(Map<String, dynamic> item) async {
    hide(item);
    try {
      final all = state.toList();
      await ref
          .read(receiptStoreProvider)
          .save(all.length > 200 ? all.sublist(all.length - 200) : all);
    } catch (_) {
      // Kept until the app closes.
    }
  }
}

final refusedReceiptsProvider = NotifierProvider<RefusedReceipts, Set<String>>(
  RefusedReceipts.new,
);

/// The question of [item] is still open.
bool asksAboutReceipt(Map<String, dynamic> item, Set<String> refused) =>
    maybeReceipt(item) != null && !refused.contains(_receiptKey(item));

/// The limit on [key] (`applications`, `emails`) is turned off. Only a server
/// that lists its services means that by null. An older one then sends no real
/// application at all.
bool hasNoLimit(Map<String, dynamic> status, String key) {
  final today = status['today'];
  final caps = today is Map ? today['caps'] : null;
  return status.containsKey('services_down') &&
      caps is Map &&
      caps.containsKey(key) &&
      caps[key] == null;
}

/// A shared service that is down or paused, in words for the owner.
class PausedService {
  const PausedService({
    required this.id,
    required this.title,
    required this.line,
    this.icon = 'circle-pause',
    this.route,
  });
  final String id;
  final String title;
  final String line;
  final String icon;

  /// Where the owner can do something about it.
  final String? route;
}

/// Reads `services_down` and the AI state of hub_status. Both are missing with
/// an older server: then nothing is shown.
List<PausedService> pausedServices(
  Map<String, dynamic> status, {
  DateTime? now,
}) {
  final out = <PausedService>[];
  final down = status['services_down'] is Map
      ? status['services_down'] as Map
      : const {};
  // The server lists a service only when it is really down, not after one slow
  // page.
  bool isDown(String name) => down[name] is Map;

  final refused = ['mail', 'mail_read'].any((name) {
    final entry = down[name];
    return entry is Map &&
        '${entry['reason'] ?? ''}'.toLowerCase().contains('password');
  });
  if (refused) {
    out.add(
      const PausedService(
        id: 'mail',
        title: 'Gmail is paused',
        line:
            'Google refused the saved app password, so emails wait. '
            'Tap to link Gmail again. Then it goes on by itself.',
        route: '/settings',
      ),
    );
  } else if (isDown('mail')) {
    out.add(
      const PausedService(
        id: 'mail',
        title: 'Sending email is paused',
        line:
            'Gmail takes no emails now. They wait and go out by themselves when '
            'it works again. Nothing for you to do.',
      ),
    );
  } else if (isDown('mail_read')) {
    out.add(
      const PausedService(
        id: 'mail',
        title: 'Reading email is paused',
        line:
            'Gmail does not answer. Replies are read by themselves when it '
            'works again. Nothing for you to do.',
      ),
    );
  }

  if (isDown('whatsapp')) {
    out.add(
      const PausedService(
        id: 'whatsapp',
        title: 'WhatsApp is paused',
        line:
            'It takes no messages now. They wait and nobody is left out. '
            'Tap to check that WhatsApp is still linked.',
        route: '/whatsapp',
      ),
    );
  }

  final llm = status['llm'] is Map ? status['llm'] as Map : const {};
  final breaker = llm['breaker'];
  final until = breaker is Map ? nrParseDate(breaker['open_until']) : null;
  final reason = '${llm['reason'] ?? ''}'.toLowerCase();
  final noCredit = reason.contains('credits exhausted');
  if (llm['ready'] == false &&
      (noCredit || reason.contains('rejected by the provider'))) {
    out.add(
      PausedService(
        id: 'ai',
        title: 'The AI is paused',
        line:
            '${noCredit ? 'Your AI credit is used up' : 'The AI key was refused'}. '
            'It is tried again by itself after some hours. '
            'Tap to change the key.',
        route: '/settings',
      ),
    );
  } else if (breaker is Map &&
      breaker['state'] == 'open' &&
      (until == null || until.isAfter(now ?? DateTime.now()))) {
    out.add(
      PausedService(
        id: 'ai',
        title: 'The AI is paused',
        line:
            'Scores and written texts wait. It tries again by itself'
            '${until == null ? '' : ' at ${nrTime(until)}'}. '
            'Nothing for you to do.',
      ),
    );
  }

  if (isDown('browser')) {
    out.add(
      const PausedService(
        id: 'browser',
        title: 'Applying is paused',
        line:
            'The browser on your server does not start. It is tried again by '
            'itself. If this stays for a day, restart the server.',
      ),
    );
  }

  final cooldowns = (status['autopilot'] is Map
      ? (status['autopilot'] as Map)['cooldowns']
      : null);
  final naukriPaused =
      cooldowns is Map && cooldowns.containsKey('naukri_search');
  if (!naukriPaused && isDown('naukri_search')) {
    out.add(
      const PausedService(
        id: 'naukri_search',
        title: 'Naukri search finds nothing',
        line:
            'The page could not be read. Other sites go on. Tap to get new '
            'Naukri jobs from job alert mails.',
        route: '/naukri-alerts',
      ),
    );
  }

  if (isDown('disk')) {
    final free = status['disk_free_mb'];
    out.add(
      PausedService(
        id: 'disk',
        title: 'Your server is almost full',
        icon: 'server',
        line:
            '${free is num ? '${free.round()} MB of space left. ' : ''}'
            'New work can fail. Free some space on the server or make its '
            'disk bigger.',
      ),
    );
  }
  return out;
}
