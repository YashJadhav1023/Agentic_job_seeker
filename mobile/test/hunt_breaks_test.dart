// Break points between the app and the server: a page of a proxy or a Wi-Fi
// sign-in, an older server, an unknown reply. Every one must end in words the
// owner understands, never in an error of the program itself.
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:agentic_job_seeker/api/client.dart';

ApiClient _client(int status, String body, {String type = 'application/json'}) =>
    ApiClient(
      baseUrl: 'https://hub.example',
      token: 'test',
      httpClient: MockClient(
        (_) async =>
            http.Response(body, status, headers: {'content-type': type}),
      ),
    );

const _page = '<html><body>Sign in to the Wi-Fi</body></html>';

Future<Object?> _error(Future<Object?> Function() ask) async {
  try {
    await ask();
  } catch (e) {
    return e;
  }
  return null;
}

void main() {
  final asks = <String, Future<Object?> Function(ApiClient)>{
    'health': (c) => c.health(),
    'tools': (c) => c.tools(),
    'runs': (c) => c.runs(),
    'questions': (c) => c.formQuestions(),
    'a tool': (c) => c.call('hub_status'),
  };
  for (final MapEntry(key: name, value: ask) in asks.entries) {
    test('$name: a page instead of an answer is told in words', () async {
      final e = await _error(() => ask(_client(200, _page, type: 'text/html')));
      expect(e, isA<ApiException>());
    });
    test('$name: an error page of the gateway is told in words', () async {
      final e = await _error(() => ask(_client(502, _page, type: 'text/html')));
      expect(e, isA<ApiException>());
    });
    test('$name: a server without this route is told in words', () async {
      final e = await _error(() => ask(_client(404, '{"detail":"Not Found"}')));
      expect(e, isA<ApiException>());
    });
  }
}
