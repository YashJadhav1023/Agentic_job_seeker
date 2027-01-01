// A small server for the tests of the data layer, with invented data.
import 'dart:async';
import 'dart:convert';

import 'package:agentic_job_seeker/state/last_known_store.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/state/seen_answers.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show ProviderListenable;
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

http.Response jsonReply(Object? body, [int status = 200]) => http.Response(
  jsonEncode(body),
  status,
  headers: {'content-type': 'application/json; charset=utf-8'},
);
http.Response toolReply(Object? result) =>
    jsonReply({'tool': 't', 'is_error': false, 'result': result});

class MemorySettings implements SettingsStore {
  MemorySettings(this.saved);
  ServerSettings saved;
  @override
  Future<ServerSettings> load() async => saved;
  @override
  Future<void> save(ServerSettings settings) async => saved = settings;
}

const firstServer = ServerSettings(
  baseUrl: 'https://jobs.example.com',
  token: 'tttttttttttttttttttttttttttttttttttttttt',
);
const secondServer = ServerSettings(
  baseUrl: 'https://other.example.com',
  token: 'tttttttttttttttttttttttttttttttttttttttt',
);

/// Answers by "METHOD /path". Anything else is 404. [gate] holds one back.
class FakeServer {
  final answers = <String, FutureOr<http.Response> Function(http.Request r)>{};
  final asked = <http.Request>[];

  int count(String what) =>
      asked.where((r) => '${r.method} ${r.url.path}' == what).length;
  List<Map<String, dynamic>> bodies(String what) => [
    for (final r in asked)
      if ('${r.method} ${r.url.path}' == what)
        jsonDecode(r.body) as Map<String, dynamic>,
  ];

  late final client = MockClient((r) async {
    asked.add(r);
    final answer = answers['${r.method} ${r.url.path}'];
    return answer == null
        ? jsonReply({'detail': 'Not Found'}, 404)
        : await answer(r);
  });
}

class DataWorld {
  DataWorld({LastKnownFiles? files, ServerSettings start = firstServer})
    : store = MemorySettings(start) {
    container = ProviderContainer(
      retry: (_, _) => null,
      overrides: [
        settingsStoreProvider.overrideWithValue(store),
        httpClientProvider.overrideWithValue(server.client),
        lastKnownFilesProvider.overrideWithValue(files ?? LastKnownFiles(null)),
        clockProvider.overrideWithValue(() => now),
      ],
    );
  }
  final server = FakeServer();
  final MemorySettings store;
  late final ProviderContainer container;
  DateTime now = DateTime(2027, 1, 1, 12);

  Future<void> connect() async {
    await container.read(settingsProvider.future);
  }

  /// Keeps it alive, as a page does, and gives every value it had.
  List<T> watch<T>(ProviderListenable<T> provider) {
    final values = <T>[];
    container.listen(
      provider,
      (_, next) => values.add(next),
      fireImmediately: true,
    );
    return values;
  }

  void dispose() => container.dispose();
}

/// Lets everything that waits for nothing but the event loop finish.
Future<void> settle([int turns = 30]) async {
  for (var i = 0; i < turns; i++) {
    await Future<void>.delayed(Duration.zero);
  }
}

Map<String, dynamic> row(int id, String title, {String company = 'Globex'}) => {
  'id': id,
  'title': title,
  'company': company,
  'location': 'Oslo',
  'status': 'scored',
};
