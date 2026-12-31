import 'dart:async';
import 'dart:convert';
import 'dart:io' show HttpClient;
import 'dart:typed_data';

import 'package:http/http.dart' as http;
import 'package:http/io_client.dart' show IOClient;

/// Single frame response from the in-app remote browser bridge.
class RemoteViewFrame {
  const RemoteViewFrame({
    required this.statusCode,
    this.bytes,
    this.width = 1280,
    this.height = 780,
    this.url = '',
    this.title = '',
    this.etag,
    this.sessionState = '',
    this.captureError = '',
    this.features,
  });

  final int statusCode;
  final Uint8List? bytes;
  final int width;
  final int height;
  final String url;
  final String title;
  final String? etag;
  final String sessionState;
  final String captureError;

  /// Lower-case tokens of `X-Remote-Features`; null when the server did not send it (older server).
  final Set<String>? features;
}

/// Error returned by the Agentic Job Seeker API (HTTP error or transport failure).
class ApiException implements Exception {
  ApiException(this.message, {this.status, this.detail});
  final String message;
  final int? status;

  /// What the system reported, for "Technical details" only.
  final String? detail;

  bool get unauthorized => status == 401;

  @override
  String toString() => status == null ? message : 'HTTP $status: $message';
}

/// Result of running one hub tool.
class ToolResult {
  ToolResult({required this.tool, required this.isError, required this.result});
  final String tool;
  final bool isError;
  final dynamic result;

  /// Background tools (apply_jobs, autopilot_run, ...) return a run id to poll.
  String? get runId => result is Map ? result['run_id'] as String? : null;

  /// Multi-lane tools return run_ids / job_run_ids in addition to run_id.
  List<String> get runIds {
    if (result is! Map) return const [];
    final seen = <String>{};
    final out = <String>[];
    void add(dynamic raw) {
      final id = raw?.toString().trim() ?? '';
      if (id.isNotEmpty && seen.add(id)) out.add(id);
    }

    if (result['run_ids'] is List) {
      for (final item in result['run_ids'] as List) {
        add(item);
      }
    }
    if (result['job_run_ids'] is Map) {
      for (final value in (result['job_run_ids'] as Map).values) {
        add(value);
      }
    }
    add(runId);
    return out;
  }

  String? get error => result is Map ? result['error']?.toString() : null;

  factory ToolResult.fromJson(Map<String, dynamic> j) => ToolResult(
    tool: j['tool'] as String,
    isError: j['is_error'] == true,
    result: j['result'],
  );
}

/// Connections for reading. They stay open for a minute, because a new secure connection costs about three round trips on
/// a phone network.
///
/// Dart does not notice when the server closes a secure connection that is not in use, or when the network drops it
/// while the phone sleeps: the next request on it fails at once. Reading twice does no harm, so that request is
/// repeated on a new connection.
class _ReadClient extends http.BaseClient {
  _ReadClient(this._fixed);

  /// The client of a test. Null: own connections.
  final http.Client? _fixed;
  HttpClient? _pool;

  static bool _staleConnection(http.ClientException e) => const [
    'closed before full header',
    'connection reset',
    'broken pipe',
  ].any(e.message.toLowerCase().contains);

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    final fixed = _fixed;
    if (fixed != null) return fixed.send(request);
    HttpClient open() => ApiClient._newPool(const Duration(minutes: 1));
    final body = request is http.Request ? request.bodyBytes : null;
    final pool = _pool ??= open();
    try {
      return await IOClient(pool).send(request);
    } on http.ClientException catch (e) {
      if (!_staleConnection(e) || body == null) rethrow;
      // The others are as old. Requests under way finish on them.
      if (identical(pool, _pool)) {
        _pool = open();
        pool.close();
      }
      return IOClient(_pool!).send(
        http.Request(request.method, request.url)
          ..headers.addAll(request.headers)
          ..bodyBytes = body,
      );
    }
  }

  @override
  void close() {
    _fixed?.close();
    _pool?.close(force: true);
  }
}

/// Thin typed client over the FastAPI backend (hub/api.py). All calls send the bearer token.
class ApiClient {
  ApiClient({
    required String baseUrl,
    required this.token,
    http.Client? httpClient,
  }) : baseUrl = baseUrl.replaceAll(RegExp(r'/+$'), ''),
       _http = httpClient ?? IOClient(_newPool(const Duration(seconds: 4))),
       _reads = _ReadClient(httpClient);

  static HttpClient _newPool(Duration idle) => HttpClient()
    ..idleTimeout = idle
    ..connectionTimeout = const Duration(seconds: 15);

  final String baseUrl;
  final String token;

  /// For everything that changes something. A request like that must never be sent twice, so it cannot be repeated when
  /// it meets a connection the server has already closed (see [_ReadClient]). Its connections are therefore given up
  /// before a server does: uvicorn, the shortest, closes them after 5 seconds.
  final http.Client _http;

  /// For everything that only reads.
  final _ReadClient _reads;

  /// Tools that only read, although every tool is a POST.
  static const _readTools = {
    'hub_status',
    'attention_list',
    'alarm_list',
    'list_jobs',
    'list_hr_contacts',
    'search_results',
    'tracker_report',
    'whatsapp_status',
  };

  void close() {
    _http.close();
    _reads.close();
  }

  static const _timeout = Duration(
    seconds: 300,
  ); // search_jobs / find_company_emails can be slow

  Map<String, String> get _headers => {
    'Authorization': 'Bearer $token',
    'Accept': 'application/json',
  };

  Uri _u(String path, [Map<String, String>? q]) =>
      Uri.parse('$baseUrl$path').replace(queryParameters: q);

  static const _statusTimeout = Duration(seconds: 15);

  Future<dynamic> _send(
    Future<http.Response> Function() req, {
    Duration timeout = _timeout,
  }) async {
    final http.Response r;
    try {
      r = await req().timeout(timeout);
    } on Exception catch (e) {
      throw ApiException(
        'Cannot reach server. Check that this phone is online and your server is running.',
        detail: '$e',
      );
    }
    dynamic body;
    try {
      body = r.body.isEmpty ? null : jsonDecode(utf8.decode(r.bodyBytes));
    } on FormatException {
      body = r.body;
    }
    if (r.statusCode >= 400) {
      final detail = body is Map && body['detail'] != null
          ? body['detail'].toString()
          : r.reasonPhrase ?? 'error';
      throw ApiException(detail, status: r.statusCode);
    }
    return body;
  }

  Future<Map<String, dynamic>> health() async =>
      (await _send(() => _reads.get(_u('/health')), timeout: _statusTimeout))
          as Map<String, dynamic>;

  Future<List<Map<String, dynamic>>> tools() async {
    final j = await _send(
      () => _reads.get(_u('/api/v1/tools'), headers: _headers),
      timeout: _statusTimeout,
    ) as Map<String, dynamic>;
    return (j['tools'] as List).cast<Map<String, dynamic>>();
  }

  Future<ToolResult> call(
    String tool, [
    Map<String, dynamic> args = const {},
  ]) async {
    final j = await _send(
      () => (_readTools.contains(tool) ? _reads : _http).post(
        _u('/api/v1/tools/$tool'),
        headers: {..._headers, 'Content-Type': 'application/json'},
        body: jsonEncode(args),
      ),
      timeout: tool == 'hub_status' ? _statusTimeout : _timeout,
    );
    return ToolResult.fromJson(j as Map<String, dynamic>);
  }

  Future<List<Map<String, dynamic>>> runs({int limit = 30}) async {
    final j = await _send(
      () => _reads.get(
        _u('/api/v1/runs', {'limit': '$limit'}),
        headers: _headers,
      ),
    ) as Map<String, dynamic>;
    return (j['runs'] as List).cast<Map<String, dynamic>>();
  }

  Future<Map<String, dynamic>> run(String id, {int tail = 120}) async =>
      (await _send(
        () => _reads.get(
          _u('/api/v1/runs/${Uri.encodeComponent(id)}', {'tail': '$tail'}),
          headers: _headers,
        ),
        timeout: _statusTimeout,
      )) as Map<String, dynamic>;

  Future<Map<String, dynamic>> profile() async =>
      (await _send(() => _reads.get(_u('/api/v1/profile'), headers: _headers)))
          as Map<String, dynamic>;

  Future<Map<String, dynamic>> saveProfile(String yaml) async => (await _send(
    () => _http.put(
      _u('/api/v1/profile'),
      headers: {..._headers, 'Content-Type': 'application/x-yaml'},
      body: utf8.encode(yaml),
    ),
  )) as Map<String, dynamic>;

  Future<Map<String, dynamic>> saveProfileJson(
    Map<String, dynamic> data,
  ) async => (await _send(
    () => _http.put(
      _u('/api/v1/profile'),
      headers: {..._headers, 'Content-Type': 'application/json'},
      body: jsonEncode(data),
    ),
  )) as Map<String, dynamic>;

  Future<Map<String, dynamic>> patchProfile(Map<String, dynamic> patch) async =>
      (await _send(
        () => _http.patch(
          _u('/api/v1/profile'),
          headers: {..._headers, 'Content-Type': 'application/json'},
          body: jsonEncode(patch),
        ),
      )) as Map<String, dynamic>;

  Future<List<dynamic>> formQuestions({bool all = false}) async {
    final res = (await _send(
      () => _reads.get(
        _u('/api/v1/form-questions', {'all': '$all'}),
        headers: _headers,
      ),
    )) as Map<String, dynamic>;
    return (res['questions'] as List?) ?? const [];
  }

  Future<bool> answerFormQuestion(
    int id,
    String answer, {
    String? country,
  }) async {
    final res = (await _send(
      () => _http.post(
        _u('/api/v1/form-questions/answer'),
        headers: {..._headers, 'Content-Type': 'application/json'},
        body: jsonEncode({'id': id, 'answer': answer, 'country': ?country}),
      ),
    )) as Map<String, dynamic>;
    return res['saved'] == true;
  }

  /// Today's applications and sent HR emails (GET /api/v1/today).
  Future<Map<String, dynamic>> todayActivity() async =>
      (await _send(() => _reads.get(_u('/api/v1/today'), headers: _headers)))
          as Map<String, dynamic>;

  Future<bool> addCustomFormQuestion(String question, String answer) async {
    final res = (await _send(
      () => _http.post(
        _u('/api/v1/form-questions/custom'),
        headers: {..._headers, 'Content-Type': 'application/json'},
        body: jsonEncode({'question': question, 'answer': answer}),
      ),
    )) as Map<String, dynamic>;
    return res['ok'] == true;
  }

  Future<bool> deleteFormQuestion(int id) async {
    final res = (await _send(
      () => _http.delete(_u('/api/v1/form-questions/$id'), headers: _headers),
    )) as Map<String, dynamic>;
    return res['deleted'] == true;
  }

  /// Learned structural form layouts (GET /api/v1/form-layouts — no PII or answers).
  Future<List<dynamic>> formLayouts({int limit = 100}) async {
    final res = (await _send(
      () => _reads.get(
        _u('/api/v1/form-layouts', {'limit': '$limit'}),
        headers: _headers,
      ),
    )) as Map<String, dynamic>;
    return (res['layouts'] as List?) ?? const [];
  }

  /// Logins on employer sites and job boards (GET /api/v1/site-accounts): state and times only, never emails,
  /// passwords or cookies. Older servers send only host, status and created.
  Future<List<dynamic>> siteAccounts() async {
    final res = (await _send(
      () => _reads.get(_u('/api/v1/site-accounts'), headers: _headers),
    )) as Map<String, dynamic>;
    return (res['accounts'] as List?) ?? const [];
  }

  /// Upload the resume. By default the server refreshes profile skills from it; [replaceSearch] also lets it pick
  /// the job titles to search, [syncNaukri] pushes it to the Naukri profile.
  Future<Map<String, dynamic>> uploadResume(
    List<int> bytes,
    String filename, {
    bool updateProfile = true,
    bool replaceSearch = false,
    bool syncNaukri = false,
  }) async {
    final req =
        http.MultipartRequest(
            'POST',
            _u('/api/v1/resume', {
              'update_profile': '$updateProfile',
              'replace_search': '$replaceSearch',
              'sync_naukri': '$syncNaukri',
            }),
          )
          ..headers.addAll(_headers)
          ..files.add(
            http.MultipartFile.fromBytes('file', bytes, filename: filename),
          );
    return (await _send(
      () async => http.Response.fromStream(await _http.send(req)),
    )) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> resumeInfo() async =>
      (await _send(() => _reads.get(_u('/api/v1/resume'), headers: _headers)))
          as Map<String, dynamic>;

  /// List Document Vault categories (auto / ask / blocked tiers) and upload status.
  Future<Map<String, dynamic>> listDocuments() async => (await _send(
    () => _reads.get(_u('/api/v1/documents'), headers: _headers),
  )) as Map<String, dynamic>;

  /// Upload a non-resume application document into the vault (KYC types are rejected server-side).
  Future<Map<String, dynamic>> uploadDocument(
    String docType,
    List<int> bytes,
    String filename,
  ) async {
    final req = http.MultipartRequest('POST', _u('/api/v1/documents/$docType'))
      ..headers.addAll(_headers)
      ..files.add(
        http.MultipartFile.fromBytes('file', bytes, filename: filename),
      );
    return (await _send(
      () async => http.Response.fromStream(await _http.send(req)),
    )) as Map<String, dynamic>;
  }

  /// Remove a stored document from the vault.
  Future<Map<String, dynamic>> deleteDocument(String docType) async =>
      (await _send(
        () => _http.delete(_u('/api/v1/documents/$docType'), headers: _headers),
      )) as Map<String, dynamic>;

  /// Analyze a temporary PDF or the existing server resume without replacing it.
  Future<Map<String, dynamic>> checkResumeAts(
    String keywords, {
    List<int>? bytes,
    String? filename,
  }) async {
    final req = http.MultipartRequest('POST', _u('/api/v1/resume/ats'))
      ..headers.addAll(_headers)
      ..fields['keywords'] = keywords;
    if (bytes != null) {
      req.files.add(
        http.MultipartFile.fromBytes(
          'file',
          bytes,
          filename: filename ?? 'resume.pdf',
        ),
      );
    }
    return (await _send(
      () async => http.Response.fromStream(await _http.send(req)),
    )) as Map<String, dynamic>;
  }

  /// Run queue: what is running, what waits (FIFO) and the limit.
  Future<Map<String, dynamic>> queue() async =>
      (await _send(() => _reads.get(_u('/api/v1/queue'), headers: _headers)))
          as Map<String, dynamic>;

  /// Starts the sign-in browser for [platform] on the server.
  /// Pass [mode]: `'inapp'` to render inside `RemoteViewScreen` (no VNC); omit or `'vnc'` for legacy link.
  Future<Map<String, dynamic>> browserSession(
    String platform, {
    String? mode,
  }) async => (await _send(
    () => _http.post(
      _u('/api/v1/browser/session'),
      headers: {..._headers, 'Content-Type': 'application/json'},
      body: jsonEncode({'platform': platform, 'mode': ?mode}),
    ),
  )) as Map<String, dynamic>;

  /// Poll the in-app login `attention_id` bound to a running `login_platform` run (no VNC ticket minted).
  Future<Map<String, dynamic>> browserSessionAttention(String runId) async =>
      (await _send(
        () => _reads.get(
          _u('/api/v1/browser/session/${Uri.encodeComponent(runId)}/attention'),
          headers: _headers,
        ),
        timeout: _statusTimeout,
      )) as Map<String, dynamic>;

  Future<Map<String, dynamic>> naukriAlertStatus() async => (await _send(
    () => _reads.get(_u('/api/v1/naukri-alerts'), headers: _headers),
    timeout: _statusTimeout,
  )) as Map<String, dynamic>;

  Future<Map<String, dynamic>> setNaukriAlerts(bool enabled) async =>
      (await _send(
        () => _http.put(
          _u('/api/v1/naukri-alerts'),
          headers: {..._headers, 'Content-Type': 'application/json'},
          body: jsonEncode({'enabled': enabled}),
        ),
        timeout: _statusTimeout,
      )) as Map<String, dynamic>;

  Future<Map<String, dynamic>> syncNaukriAlerts() async => (await _send(
    () => _http.post(_u('/api/v1/naukri-alerts/sync'), headers: _headers),
    timeout: const Duration(seconds: 60),
  )) as Map<String, dynamic>;

  /// Phone alert channels: {ntfy: {configured, server, topic_hint}, telegram: {configured}, last_test}.
  Future<Map<String, dynamic>> notificationStatus() async => (await _send(
    () => _reads.get(_u('/api/v1/notifications/status'), headers: _headers),
  )) as Map<String, dynamic>;

  /// Creates (or with [rotate] replaces) the ntfy topic; returns topic, subscribe_url and install links.
  Future<Map<String, dynamic>> setupNtfy({bool rotate = false}) async =>
      (await _send(
        () => _http.post(
          _u('/api/v1/notifications/ntfy/setup'),
          headers: {..._headers, 'Content-Type': 'application/json'},
          body: jsonEncode({'rotate': rotate}),
        ),
      )) as Map<String, dynamic>;

  /// Sends one test alert; returns {sent, channels: {ntfy, telegram}, message?}.
  Future<Map<String, dynamic>> testNotification() async => (await _send(
    () => _http.post(_u('/api/v1/notifications/test'), headers: _headers),
  )) as Map<String, dynamic>;

  /// Registers this device's FCM token so the server can send phone alerts.
  Future<bool> registerFcmToken(
    String token, {
    String platform = 'android',
  }) async {
    final res = (await _send(
      () => _http.post(
        _u('/api/v1/notifications/fcm-token'),
        headers: {..._headers, 'Content-Type': 'application/json'},
        body: jsonEncode({'token': token, 'platform': platform}),
      ),
      timeout: _statusTimeout,
    )) as Map<String, dynamic>;
    return res['saved'] == true;
  }

  /// Upload a PDF / Word / Excel / CSV / text file; every phone number in it joins the WhatsApp list.
  Future<Map<String, dynamic>> uploadWhatsappNumbers(
    List<int> bytes,
    String filename, {
    String company = '',
  }) async {
    final req =
        http.MultipartRequest(
            'POST',
            _u('/api/v1/whatsapp/numbers', {
              if (company.isNotEmpty) 'company': company,
            }),
          )
          ..headers.addAll(_headers)
          ..files.add(
            http.MultipartFile.fromBytes('file', bytes, filename: filename),
          );
    return (await _send(
      () async => http.Response.fromStream(await _http.send(req)),
    )) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> accounts() async =>
      (await _send(() => _reads.get(_u('/api/v1/accounts'), headers: _headers)))
          as Map<String, dynamic>;

  /// Link Gmail: the address is saved in the profile, the app password as a write-only secret. [test] checks the
  /// login against smtp.gmail.com first.
  Future<Map<String, dynamic>> linkGmail(
    String email,
    String appPassword, {
    bool test = true,
  }) async => (await _send(
    () => _http.put(
      _u('/api/v1/accounts/gmail'),
      headers: {..._headers, 'Content-Type': 'application/json'},
      body: jsonEncode({
        'email': email,
        'app_password': appPassword,
        'test': test,
      }),
    ),
  )) as Map<String, dynamic>;

  Future<Map<String, dynamic>> secrets() async =>
      (await _send(() => _reads.get(_u('/api/v1/secrets'), headers: _headers)))
          as Map<String, dynamic>;

  Future<List<Map<String, dynamic>>> recruiterReplies({String? status}) async {
    final response = await _send(
      () => _reads.get(
        _u('/api/v1/emails/replies', {'limit': '50', 'status': ?status}),
        headers: _headers,
      ),
    ) as Map<String, dynamic>;
    return (response['replies'] as List? ?? const [])
        .whereType<Map>()
        .map((item) => item.cast<String, dynamic>())
        .toList();
  }

  Future<Map<String, dynamic>> scanRecruiterInbox() async => (await _send(
    () => _http.post(_u('/api/v1/emails/scan'), headers: _headers),
  )) as Map<String, dynamic>;

  Future<void> saveReplyDraft(int id, String draft) async => _send(
    () => _http.put(
      _u('/api/v1/emails/replies/$id/draft'),
      headers: {..._headers, 'Content-Type': 'application/json'},
      body: jsonEncode({'draft': draft}),
    ),
  );

  Future<Map<String, dynamic>> ignoreReply(int id) async => (await _send(
    () => _http.post(_u('/api/v1/email_replies/$id/ignore'), headers: _headers),
  )) as Map<String, dynamic>;

  Future<Map<String, dynamic>> sendRecruiterReply(
    int id, {
    required String draft,
    required bool attachResume,
    required String expectedRecipient,
  }) async => (await _send(
    () => _http.post(
      _u('/api/v1/emails/replies/$id/send'),
      headers: {..._headers, 'Content-Type': 'application/json'},
      body: jsonEncode({
        'draft': draft,
        'attach_resume': attachResume,
        'expected_recipient': expectedRecipient,
      }),
    ),
  )) as Map<String, dynamic>;

  Future<void> setSecret(String name, String value) async => _send(
    () => _http.put(
      _u('/api/v1/secrets/$name'),
      headers: {..._headers, 'Content-Type': 'application/json'},
      body: jsonEncode({'value': value}),
    ),
  );

  Future<Map<String, dynamic>> conversion() async {
    final res = await _send(
      () => _reads.get(_u('/api/v1/conversion'), headers: _headers),
    );
    if (res is! Map<String, dynamic> ||
        res['platforms'] is! List ||
        res['phone'] is! Map) {
      throw ApiException('Unexpected conversion response format');
    }
    return res;
  }

  Future<void> phoneHandoffOpened(int taskId) async {
    await _send(
      () => _http.post(
        _u('/api/v1/conversion/opened'),
        headers: {..._headers, 'Content-Type': 'application/json'},
        body: jsonEncode({'task_id': taskId}),
      ),
    );
  }

  /// Needs-review inbox grouped by what the owner must do.
  Future<Map<String, dynamic>> review() async =>
      (await _send(() => _reads.get(_u('/api/v1/review'), headers: _headers)))
          as Map<String, dynamic>;

  /// Run a batch or single action on needs-review jobs (`retry`, `skip`, `mark_applied`, `not_applied`).
  Future<Map<String, dynamic>> reviewAction(
    String action,
    List<int> jobIds, {
    bool? dryRun,
    Map<String, int>? taskIds,
  }) async => (await _send(
    () => _http.post(
      _u('/api/v1/review/actions'),
      headers: {..._headers, 'Content-Type': 'application/json'},
      body: jsonEncode({
        'action': action,
        'job_ids': jobIds,
        'task_ids': ?taskIds,
        'dry_run': ?dryRun,
      }),
    ),
  )) as Map<String, dynamic>;

  /// Read-only Gmail check for employer/ATS confirmation emails on unconfirmed submissions.
  Future<Map<String, dynamic>> confirmReviewEmails() async => (await _send(
    () => _http.post(_u('/api/v1/review/confirm-email'), headers: _headers),
  )) as Map<String, dynamic>;

  /// Read-only zero-PII conversion funnel analytics over existing hub.db tables.
  Future<Map<String, dynamic>> funnel() async => (await _send(
    () => _reads.get(_u('/api/v1/analytics/funnel'), headers: _headers),
  )) as Map<String, dynamic>;

  /// Safe autofill payload for the in-app WebView Copilot (no KYC or unapproved HR docs).
  Future<Map<String, dynamic>> copilotPayload(int jobId) async => (await _send(
    () => _reads.get(
      _u('/api/v1/copilot/payload', {'job_id': '$jobId'}),
      headers: _headers,
    ),
  )) as Map<String, dynamic>;

  /// The saved resume as a PDF, for attaching to a form in the Copilot.
  Future<({Uint8List bytes, String filename})> resumeFile() async {
    final http.Response r;
    try {
      r = await _http
          .get(
            _u('/api/v1/resume/file'),
            headers: {
              'Authorization': 'Bearer $token',
              'Accept': 'application/pdf',
            },
          )
          .timeout(const Duration(seconds: 60));
    } on Exception catch (e) {
      throw ApiException(
        'Cannot reach server. Check that this phone is online and your server is running.',
        detail: '$e',
      );
    }
    if (r.statusCode == 404) {
      throw ApiException('No resume is saved yet', status: 404);
    }
    if (r.statusCode >= 400) {
      throw ApiException(
        r.reasonPhrase ?? 'Resume unavailable',
        status: r.statusCode,
      );
    }
    final bytes = r.bodyBytes;
    if (bytes.length < 5 || String.fromCharCodes(bytes.take(5)) != '%PDF-') {
      throw ApiException('The saved resume is not a readable PDF');
    }
    return (
      bytes: bytes,
      filename: attachmentName(r.headers['content-disposition']),
    );
  }

  /// Plain PDF file name from a Content-Disposition header. Never a path.
  static String attachmentName(String? header) {
    final text = header ?? '';
    var name = '';
    final star = RegExp(
      r"filename\*\s*=\s*utf-8''([^;]+)",
      caseSensitive: false,
    ).firstMatch(text);
    if (star != null) {
      try {
        name = Uri.decodeComponent(star[1]!.trim());
      } catch (_) {
        // Fall through to the plain form or the default.
      }
    }
    if (name.isEmpty) {
      name =
          RegExp(
            r'filename\s*=\s*"?([^";]+)"?',
            caseSensitive: false,
          ).firstMatch(text)?[1] ??
          '';
    }
    name = name
        .split(RegExp(r'[/\\]'))
        .last
        .replaceAll(RegExp(r'[\x00-\x1f<>:"|?*]'), '')
        .trim();
    final stem = name.replaceFirst(RegExp(r'\.pdf$', caseSensitive: false), '');
    if (stem.replaceAll('.', '').trim().isEmpty) return 'Resume.pdf';
    return '${stem.length > 80 ? stem.substring(0, 80) : stem}.pdf';
  }

  /// Mark a Copilot submission as `form_unconfirmed` so the Gmail sweep auto-confirms receipt.
  Future<Map<String, dynamic>> copilotMarkSubmitted({
    required int jobId,
    int? taskId,
    String? url,
  }) async => (await _send(
    () => _http.post(
      _u('/api/v1/copilot/mark-submitted'),
      headers: {..._headers, 'Content-Type': 'application/json'},
      body: jsonEncode({'job_id': jobId, 'task_id': ?taskId, 'url': ?url}),
    ),
  )) as Map<String, dynamic>;

  /// Generate a draft Master Profile Prompt from resume, profile, global Q&A, and optional brief.
  Future<Map<String, dynamic>> generateMasterPrompt({
    String brief = '',
    String existingPrompt = '',
  }) async => (await _send(
    () => _http.post(
      _u('/api/v1/master-prompt/generate'),
      headers: {..._headers, 'Content-Type': 'application/json'},
      body: jsonEncode({'brief': brief, 'existing_prompt': existingPrompt}),
    ),
  )) as Map<String, dynamic>;

  /// Read-only list of global learned answers synced from form_qa.
  Future<Map<String, dynamic>> masterPromptAdditions({
    String company = '',
    String location = '',
    bool globalOnly = true,
  }) async => (await _send(
    () => _reads.get(
      _u('/api/v1/master-prompt/additions', {
        if (company.isNotEmpty) 'company': company,
        if (location.isNotEmpty) 'location': location,
        'global_only': '$globalOnly',
      }),
      headers: _headers,
    ),
  )) as Map<String, dynamic>;

  /// Dry-run preview of how the Master Profile Prompt answers (or abstains on) one question.
  Future<Map<String, dynamic>> previewMasterPromptQa({
    required String question,
    String kind = 'text',
    List<String>? options,
    String? masterPrompt,
  }) async => (await _send(
    () => _http.post(
      _u('/api/v1/qa/preview'),
      headers: {..._headers, 'Content-Type': 'application/json'},
      body: jsonEncode({
        'question': question,
        'kind': kind,
        if (options != null && options.isNotEmpty) 'options': options,
        'master_prompt': ?masterPrompt,
      }),
    ),
  )) as Map<String, dynamic>;

  /// Draft grounded answers for visible non-sensitive Copilot form fields (never auto-submits).
  Future<Map<String, dynamic>> copilotDraftAnswers({
    required int jobId,
    required List<Map<String, dynamic>> questions,
  }) async => (await _send(
    () => _http.post(
      _u('/api/v1/copilot/draft-answers'),
      headers: {..._headers, 'Content-Type': 'application/json'},
      body: jsonEncode({'job_id': jobId, 'questions': questions}),
    ),
  )) as Map<String, dynamic>;

  /// The owner's own answer to one field from the Copilot checklist. The reply carries the page script that fills it.
  Future<Map<String, dynamic>> copilotAnswer({
    required int jobId,
    required Map<String, dynamic> question,
    required Object answer,
    required bool save,
  }) async => (await _send(
    () => _http.post(
      _u('/api/v1/copilot/answer'),
      headers: {..._headers, 'Content-Type': 'application/json'},
      body: jsonEncode({
        'job_id': jobId,
        'question': question,
        'answer': answer,
        'save': save,
      }),
    ),
    timeout: const Duration(seconds: 30),
  )) as Map<String, dynamic>;

  static String _decodeHeaderValue(String? raw) {
    if (raw == null || raw.isEmpty) return '';
    try {
      return Uri.decodeFull(raw);
    } on ArgumentError {
      return raw;
    }
  }

  static const _remoteViewTimeout = Duration(seconds: 12);

  /// Fetch the bearer-token-protected captcha PNG for an open attention request.
  Future<Uint8List> attentionImage(int id) async {
    final http.Response r;
    try {
      r = await _http
          .get(
            _u('/api/v1/attention/$id/image'),
            headers: {'Authorization': 'Bearer $token', 'Accept': 'image/png'},
          )
          .timeout(_remoteViewTimeout);
    } on Exception catch (e) {
      throw ApiException(
        'Cannot reach server. Check that this phone is online and your server is running.',
        detail: '$e',
      );
    }
    if (r.statusCode >= 400) {
      throw ApiException(
        r.reasonPhrase ?? 'image unavailable',
        status: r.statusCode,
      );
    }
    return r.bodyBytes;
  }

  static Set<String>? _remoteFeatures(Map<String, String> headers) {
    final raw = headers['x-remote-features'] ?? headers['X-Remote-Features'];
    if (raw == null) return null;
    return raw
        .toLowerCase()
        .split(RegExp(r'[\s,;]+'))
        .where((token) => token.isNotEmpty)
        .toSet();
  }

  /// Opens a second kept-alive connection so the first tap in the live window does not wait for a TLS handshake
  /// while the frame request occupies the other one. Never throws.
  Future<bool> warmUp() async {
    try {
      await _reads.get(_u('/health')).timeout(_statusTimeout);
      return true;
    } catch (_) {
      return false; // Only a head start; the real request reports any problem.
    }
  }

  /// Fetch the latest JPEG frame (or 204/304) for an open browser attention request.
  ///
  /// With [waitMs] a newer server holds the request until the picture changes; older servers ignore it and answer at
  /// once. [quality] is `low`, `auto` or `high`; [maxWidth] caps the picture width. [abort] cancels a held request.
  Future<RemoteViewFrame> attentionViewFrame(
    int id, {
    String? etag,
    int waitMs = 0,
    String? quality,
    int? maxWidth,
    Future<void>? abort,
  }) async {
    final query = <String, String>{
      if (waitMs > 0) 'wait_ms': '${waitMs.clamp(0, 10000)}',
      'q': ?quality,
      if (maxWidth != null) 'w': '$maxWidth',
    };
    final timedOut = Completer<void>();
    final req =
        http.AbortableRequest(
            'GET',
            _u(
              '/api/v1/attention/$id/view/frame',
              query.isEmpty ? null : query,
            ),
            abortTrigger: abort == null
                ? timedOut.future
                : Future.any([abort, timedOut.future]),
          )
          ..headers.addAll({
            'Authorization': 'Bearer $token',
            'Accept': 'image/jpeg',
            if (etag != null && etag.isNotEmpty) 'If-None-Match': etag,
          });
    final http.Response r;
    try {
      r = await _http
          .send(req)
          .then(http.Response.fromStream)
          .timeout(_remoteViewTimeout + Duration(milliseconds: waitMs));
    } on Exception catch (e) {
      if (!timedOut.isCompleted) timedOut.complete();
      throw ApiException(
        'Cannot reach server. Check that this phone is online and your server is running.',
        detail: '$e',
      );
    }
    final features = _remoteFeatures(r.headers);
    if (r.statusCode == 204) {
      final metadata = r.headers.map(
        (key, value) => MapEntry(key.toLowerCase(), value.trim().toLowerCase()),
      );
      return RemoteViewFrame(
        statusCode: 204,
        sessionState: metadata['x-session-state'] ?? '',
        captureError: metadata['x-capture-error'] ?? '',
        features: features,
      );
    }
    if (r.statusCode >= 400) {
      dynamic body;
      try {
        body = r.body.isEmpty ? null : jsonDecode(utf8.decode(r.bodyBytes));
      } on FormatException {
        body = r.body;
      }
      final detail = body is Map && body['detail'] != null
          ? body['detail'].toString()
          : r.reasonPhrase ?? 'error';
      throw ApiException(detail, status: r.statusCode);
    }
    final width = int.tryParse(r.headers['x-page-width'] ?? '') ?? 1280;
    final height = int.tryParse(r.headers['x-page-height'] ?? '') ?? 780;
    final url = _decodeHeaderValue(r.headers['x-page-url']);
    final title = _decodeHeaderValue(r.headers['x-page-title']);
    final nextEtag = r.statusCode == 304
        ? (r.headers['etag'] ?? etag)
        : r.headers['etag'];
    if (r.statusCode == 304) {
      return RemoteViewFrame(
        statusCode: 304,
        width: width > 0 ? width : 1280,
        height: height > 0 ? height : 780,
        url: url,
        title: title,
        etag: nextEtag,
        features: features,
      );
    }
    return RemoteViewFrame(
      statusCode: 200,
      bytes: r.bodyBytes,
      width: width > 0 ? width : 1280,
      height: height > 0 ? height : 780,
      url: url,
      title: title,
      etag: nextEtag,
      features: features,
    );
  }

  /// Queue up to 20 commands in order with one request. Only for servers that advertise `X-Remote-Features`.
  Future<Map<String, dynamic>> attentionViewInputBatch(
    int id,
    List<Map<String, dynamic>> commands,
    int seq,
  ) => attentionViewInput(id, {'commands': commands, 'seq': seq});

  /// Queue one allowlisted touch/keyboard/navigation command for the live browser session.
  Future<Map<String, dynamic>> attentionViewInput(
    int id,
    Map<String, dynamic> cmd,
  ) async {
    final http.Response r;
    try {
      r = await _http
          .post(
            _u('/api/v1/attention/$id/view/input'),
            headers: {..._headers, 'Content-Type': 'application/json'},
            body: jsonEncode(cmd),
          )
          .timeout(_remoteViewTimeout);
    } on Exception catch (e) {
      throw ApiException(
        'Cannot reach server. Check that this phone is online and your server is running.',
        detail: '$e',
      );
    }
    dynamic body;
    try {
      body = r.body.isEmpty ? null : jsonDecode(utf8.decode(r.bodyBytes));
    } on FormatException {
      body = r.body;
    }
    if (r.statusCode >= 400) {
      final detail = body is Map && body['detail'] != null
          ? body['detail'].toString()
          : r.reasonPhrase ?? 'error';
      throw ApiException(detail, status: r.statusCode);
    }
    return (body as Map?)?.cast<String, dynamic>() ?? const {};
  }
}
