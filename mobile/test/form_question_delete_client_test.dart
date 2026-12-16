import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'ui_regression_test.dart' show testClient;

void main() {
  test('deleteFormQuestion uses DELETE and reads deleted boolean', () async {
    final requests = <http.Request>[];
    final client = testClient(
      handler: (request) async {
        requests.add(request);
        return http.Response(
          request.url.path.endsWith('/7')
              ? '{"deleted":true}'
              : '{"deleted":false}',
          200,
        );
      },
    );
    addTearDown(client.close);

    expect(await client.deleteFormQuestion(7), isTrue);
    expect(await client.deleteFormQuestion(8), isFalse);
    expect(requests.map((r) => r.method), ['DELETE', 'DELETE']);
    expect(requests.map((r) => r.url.path), [
      '/api/v1/form-questions/7',
      '/api/v1/form-questions/8',
    ]);
    expect(requests.every((r) => r.body.isEmpty), isTrue);
    expect(
      requests.every((r) => r.headers.containsKey('authorization')),
      isTrue,
    );
  });
}
