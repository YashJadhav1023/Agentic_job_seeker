import 'dart:io';
import 'dart:typed_data';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/copilot/resume_file.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

final _pdf = Uint8List.fromList('%PDF-1.7 sample'.codeUnits);

void main() {
  late Directory cache;
  setUp(() => cache = Directory.systemTemp.createTempSync('copilot_test_'));
  tearDown(() {
    if (cache.existsSync()) cache.deleteSync(recursive: true);
  });

  test('resumeFile sends the bearer token and reads name and bytes', () async {
    late http.Request seen;
    final client = ApiClient(
      baseUrl: 'https://server.example',
      token: 'synthetic',
      httpClient: MockClient((req) async {
        seen = req;
        return http.Response.bytes(
          _pdf,
          200,
          headers: {
            'content-disposition': 'attachment; filename="Sample_Resume.pdf"',
          },
        );
      }),
    );
    final file = await client.resumeFile();
    expect(seen.url.path, '/api/v1/resume/file');
    expect(seen.headers['Authorization'], 'Bearer synthetic');
    expect(file.filename, 'Sample_Resume.pdf');
    expect(file.bytes, _pdf);
  });

  test('a missing resume and a page that is not a PDF are errors', () async {
    ApiClient client(http.Response r) => ApiClient(
      baseUrl: 'https://server.example',
      token: 't',
      httpClient: MockClient((_) async => r),
    );
    await expectLater(
      client(http.Response('{}', 404)).resumeFile(),
      throwsA(isA<ApiException>().having((e) => e.status, 'status', 404)),
    );
    await expectLater(
      client(http.Response('<html>sign in</html>', 200)).resumeFile(),
      throwsA(isA<ApiException>()),
    );
  });

  test('attachment names can never point outside the folder', () {
    String name(String? h) => ApiClient.attachmentName(h);
    expect(name(null), 'Resume.pdf');
    expect(name('attachment; filename="../../x/evil.pdf"'), 'evil.pdf');
    expect(name("attachment; filename*=utf-8''A%20B.pdf"), 'A B.pdf');
    expect(name("attachment; filename*=utf-8''..%2F..%2Fb"), 'b.pdf');
    expect(name("attachment; filename*=utf-8''%E0%A4%A"), 'Resume.pdf');
    expect(name('attachment; filename=".."'), 'Resume.pdf');
    expect(name('attachment; filename="${'a' * 300}.pdf"').length, 84);
  });

  test('one download, a readable copy, and nothing left afterwards', () async {
    var downloads = 0;
    final resume = CopilotResumeFile(() async {
      downloads++;
      return (bytes: _pdf, filename: 'Sample Resume.pdf');
    }, cache: cache);
    await resume.load();
    expect(cache.listSync(), isEmpty, reason: 'no copy until it is needed');
    final uri = await resume.tempUri();
    expect(await resume.tempUri(), uri);
    expect(uri, startsWith('file:'));
    final file = File.fromUri(Uri.parse(uri));
    expect(file.readAsBytesSync(), _pdf);
    expect(downloads, 1);
    resume.dispose();
    expect(cache.listSync(), isEmpty);
  });

  test('closing during the download leaves no copy', () async {
    late CopilotResumeFile resume;
    resume = CopilotResumeFile(() async {
      resume.dispose();
      return (bytes: _pdf, filename: 'a.pdf');
    }, cache: cache);
    await expectLater(resume.tempUri(), throwsStateError);
    expect(cache.listSync(), isEmpty);
  });

  test('a failed download is tried again on the next tap', () async {
    var tries = 0;
    final resume = CopilotResumeFile(() async {
      if (tries++ == 0) throw ApiException('offline');
      return (bytes: _pdf, filename: 'a.pdf');
    }, cache: cache);
    await expectLater(resume.load(), throwsA(isA<ApiException>()));
    expect((await resume.load()).bytes, _pdf);
  });

  test('sweep removes only copies left by an ended app', () async {
    final keep = Directory('${cache.path}/other')..createSync();
    final left = CopilotResumeFile(
      () async => (bytes: _pdf, filename: 'a.pdf'),
      cache: cache,
    );
    await left.tempUri();
    CopilotResumeFile.sweep(cache);
    expect(cache.listSync().map((e) => e.path), [
      isA<String>().having((p) => p.endsWith('other'), 'other', isTrue),
    ]);
    expect(keep.existsSync(), isTrue);
  });
}
