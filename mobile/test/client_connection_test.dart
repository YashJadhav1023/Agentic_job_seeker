import 'dart:convert';
import 'dart:io';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:flutter_test/flutter_test.dart';

/// Answers one request on every connection and drops the connection when a
/// second one comes, like a server that closed it while it was not in use.
/// (Dart does not see that on a secure connection until it sends again.)
class _ForgetfulServer {
  late final ServerSocket _socket;
  final answered = <String>[];
  int connections = 0;

  Future<String> start({bool keepsConnections = false}) async {
    _socket = await ServerSocket.bind(InternetAddress.loopbackIPv4, 0);
    _socket.listen((client) {
      connections++;
      var used = false;
      client.listen((data) {
        final head = utf8.decode(data, allowMalformed: true);
        if (!head.contains(' HTTP/1.1\r\n')) return;
        if (used && !keepsConnections) return client.destroy();
        used = true;
        answered.add(head.split(' HTTP/1.1').first);
        const body = '{"runs":[],"result":{},"tool":"t","ok":true}';
        client.write(
          'HTTP/1.1 200 OK\r\ncontent-type: application/json\r\n'
          'content-length: ${body.length}\r\n\r\n$body',
        );
      }, onError: (_) {});
    });
    return 'http://127.0.0.1:${_socket.port}';
  }

  Future<void> stop() => _socket.close();
}

void main() {
  late _ForgetfulServer server;
  setUp(() => server = _ForgetfulServer());
  tearDown(() => server.stop());

  test('reading works on when the server dropped the connection', () async {
    final client = ApiClient(baseUrl: await server.start(), token: 'x' * 32);
    addTearDown(client.close);
    await client.runs();
    await client.runs();
    await client.call('hub_status');
    expect(server.connections, 3);
    expect(server.answered, [
      'GET /api/v1/runs?limit=30',
      'GET /api/v1/runs?limit=30',
      'POST /api/v1/tools/hub_status',
    ]);
  });

  test('a change is never sent twice', () async {
    final client = ApiClient(baseUrl: await server.start(), token: 'x' * 32);
    addTearDown(client.close);
    await client.call('apply_to_jobs');
    await expectLater(
      client.call('apply_to_jobs'),
      throwsA(isA<ApiException>()),
    );
    expect(server.answered, ['POST /api/v1/tools/apply_to_jobs']);
    expect(server.connections, 1);
  });

  test(
    'a change after a pause gets a connection the server did not close yet',
    () async {
      final client = ApiClient(
        baseUrl: await server.start(keepsConnections: true),
        token: 'x' * 32,
      );
      addTearDown(client.close);
      await client.call('apply_to_jobs');
      await client.call('apply_to_jobs');
      expect(server.connections, 1);
      await Future<void>.delayed(const Duration(milliseconds: 4500));
      await client.call('apply_to_jobs');
      expect(server.connections, 2);
    },
  );

  test('the message says what to do, the details keep the cause', () async {
    final base = await server.start();
    await server.stop();
    final client = ApiClient(baseUrl: base, token: 'x' * 32);
    addTearDown(client.close);
    try {
      await client.runs();
      fail('must not be reached');
    } on ApiException catch (e) {
      expect('$e', startsWith('Cannot reach server. '));
      expect('$e', isNot(contains('Exception')));
      expect('$e', isNot(contains('127.0.0.1')));
      expect(e.detail, contains('127.0.0.1'));
    }
  });
}
