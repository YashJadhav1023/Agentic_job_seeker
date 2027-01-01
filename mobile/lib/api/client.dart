import 'dart:async';
import 'dart:convert';
import 'dart:io' show HttpClient;
import 'dart:math';
import 'dart:typed_data';

import 'package:http/http.dart' as http;
import 'package:http/io_client.dart' show IOClient;

import '../models/answers.dart';
import '../models/job_fields.dart';
import 'tap_memory.dart';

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
    this.signInOptions = const {},
    this.pageNote = '',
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

  /// `X-Sign-In-Options`: what the server offers on this page.
  final Set<String> signInOptions;

  /// `X-Page-Note`: something to tell him about this page.
  final String pageNote;

  /// Nothing is known about the page without a picture of it. Keep what the
  /// last frame said then.
  bool get saysPage => statusCode != 204;

  /// Show [createAccountLabel] only then.
  bool get canCreateAccount => signInOptions.contains('create_account');

  bool get googleSignInBlocked => pageNote == 'google_sign_in_blocked';

  static const createAccountLabel = 'I have no account here, create one for me';
  static const googleSignInBlockedText =
      'Google sign-in does not work in this window. Go back and use an email and password.';
}

/// Error returned by the Agentic Job Seeker API (HTTP error or transport failure).
class ApiException implements Exception {
  ApiException(
    this.message, {
    this.status,
    this.detail,
    this.maybeDone = false,
    this.retryAfter,
  });
  final String message;
  final int? status;

  /// The request was a change and its answer never came: the server may have
  /// done it. Look before it is asked for again.
  final bool maybeDone;

  /// When the server said it can be asked again.
  final DateTime? retryAfter;

  /// What the system reported, for "Technical details" only.
  final String? detail;

  bool get unauthorized => status == 401;

  /// Too many wrong access codes: the server answers nobody here for a while.
  bool get lockedOut =>
      status == 429 && message.toLowerCase().contains('auth attempts');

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
    TapMemory? taps,
  }) : _tapMemory = taps,
       baseUrl = baseUrl.replaceAll(RegExp(r'/+$'), ''),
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
    'waiting_decisions',
  };

  void close() {
    _http.close();
    _reads.close();
  }

  /// A change is done or refused in a moment. The owner is told soon when no
  /// answer comes: a question on a form does not wait for long.
  static const _timeout = Duration(seconds: 20);
  static const _readTimeout = Duration(seconds: 30);

  /// Work with many jobs, or with a mail server.
  static const _longTimeout = Duration(seconds: 90);

  /// Searches, uploads and texts written by the AI really take minutes.
  static const _slowTimeout = Duration(seconds: 300);

  /// The only tools that may keep the owner waiting. The other ones answer at
  /// once or go on in the background.
  static const _toolTimeouts = {
    'hub_status': _statusTimeout,
    'attention_list': _statusTimeout,
    // STOP first waits up to 30 s for a run that is just starting.
    'autopilot_stop': _longTimeout,
    'cancel_run': _longTimeout,
    'guard_job_posting': _longTimeout,
    'apply_to_jobs': _longTimeout,
    'apply_jobs': _longTimeout,
    'career_apply': _longTimeout,
    'autopilot_run': _longTimeout,
    'alarm_run_now': _longTimeout,
    'login_platform': _longTimeout,
    'unlink_platform': _longTimeout,
    'job_detail': _longTimeout,
    'job_match': _longTimeout,
    'send_email': _longTimeout,
    'whatsapp_link': _longTimeout,
    'whatsapp_unlink': _longTimeout,
    'whatsapp_import_numbers': _longTimeout,
    'search_jobs': _slowTimeout,
    'multi_board_search': _slowTimeout,
    'lead_finder_search': _slowTimeout,
    'find_contact': _slowTimeout,
    'find_company_emails': _slowTimeout,
    'mailscout_find_emails': _slowTimeout,
    'verdict_email_tool': _slowTimeout,
    'verify_email': _slowTimeout,
    'compose_email': _slowTimeout,
    'tailor_application': _slowTimeout,
    'generate_linkedin_pitch': _slowTimeout,
    'send_hr_emails': _slowTimeout,
    'resume_to_profile': _slowTimeout,
    'verify_resume_pdf': _slowTimeout,
  };

  Map<String, String> get _headers => {
    'Authorization': 'Bearer $token',
    'Accept': 'application/json',
  };

  Uri _u(String path, [Map<String, String>? q]) =>
      Uri.parse('$baseUrl$path').replace(queryParameters: q);

  static const _statusTimeout = Duration(seconds: 15);

  /// Set after the server refused the access code. Every more try with it
  /// counts towards the server's lockout, which then also shuts out the right
  /// code. So the pages that refresh by themselves ask once a minute, until the
  /// owner asks again. What the owner does with a tap is always sent.
  ApiException? _refused;
  DateTime _askAgainAt = DateTime(0);

  /// The owner wants to know now whether the server takes the code.
  void askAgain() => _refused = null;

  void _checkRefused() {
    final refused = _refused;
    if (refused == null) return;
    final now = DateTime.now();
    if (now.isBefore(_askAgainAt)) throw refused;
    _askAgainAt = now.add(const Duration(minutes: 1));
  }

  /// The error in [r], in words. Null for a good answer.
  ApiException? _failure(http.Response r) {
    if (r.statusCode < 400) return null;
    dynamic body;
    try {
      body = jsonDecode(utf8.decode(r.bodyBytes));
    } on FormatException {
      body = null; // A page of the proxy, not of the app's server.
    }
    final wait = int.tryParse(r.headers['retry-after'] ?? '');
    final error = ApiException(
      _reason(body) ?? r.reasonPhrase ?? 'error',
      status: r.statusCode,
      retryAfter: wait == null || wait < 0
          ? null
          : DateTime.now().add(Duration(seconds: wait)),
    );
    if (error.unauthorized || error.lockedOut) {
      final minute = DateTime.now().add(const Duration(minutes: 1));
      final after = error.retryAfter;
      _refused = error;
      _askAgainAt = after != null && after.isAfter(minute) ? after : minute;
    }
    return error;
  }

  /// The sentence in an error body, whatever its form. A rejected value is
  /// named by its field and never repeated: it can be a password.
  static String? _reason(dynamic body) {
    if (body is! Map) return null;
    for (final key in const ['detail', 'message', 'reason', 'error']) {
      final found = body[key];
      if (found is String && found.trim().isNotEmpty) return found.trim();
      if (found is Map) return _reason(found);
      if (found is List) {
        final lines = [
          for (final item in found.whereType<Map>())
            if ('${item['msg'] ?? ''}'.trim() case final msg
                when msg.isNotEmpty)
              [
                if (item['loc'] case final List loc
                    when loc.length > 1 && loc.last is String)
                  '${loc.last}'.replaceAll('_', ' '),
                msg,
              ].join(': '),
        ];
        if (lines.isNotEmpty) return lines.join('. ');
      }
    }
    return null;
  }

  static ApiException _noAnswer(Object e, {bool change = false}) {
    final text = '$e';
    // These fail before anything was sent.
    final notSent = const [
      'refused',
      'host lookup',
      'unreachable',
      'no route to host',
      'handshake',
      'http connection timed out',
    ].any(text.toLowerCase().contains);
    return change && !notSent
        ? ApiException(
            'Your server did not answer, so this may or may not have been done. Check it before you try again.',
            detail: text,
            maybeDone: true,
          )
        : ApiException(
            'Cannot reach server. Check that this phone is online and your server is running.',
            detail: text,
          );
  }

  /// An error between the phone and the server, or a broken-off request, says
  /// nothing about what was done. A sentence of the server itself does, except
  /// that it is still busy with it.
  static ApiException _maybeAnyway(http.Response r, ApiException error) {
    if (r.statusCode < 500) return error;
    dynamic body;
    try {
      body = jsonDecode(utf8.decode(r.bodyBytes));
    } on FormatException {
      body = null;
    }
    final said = _reason(body);
    final busy = r.statusCode == 503 && error.retryAfter != null;
    if (said != null && !busy) return error;
    return ApiException(
      said ?? 'Your server had a problem, so this may or may not have been done. Check it before you try again.',
      status: error.status,
      detail: said == null ? error.message : null,
      retryAfter: error.retryAfter,
      maybeDone: true,
    );
  }

  /// [open]: this address takes no access code, so it says nothing about it.
  Future<dynamic> _send(
    Future<http.Response> Function() req, {
    Duration timeout = _readTimeout,
    bool change = false,
    bool open = false,
  }) async {
    if (!open && !change) _checkRefused();
    final http.Response r;
    try {
      r = await req().timeout(timeout);
    } on Exception catch (e) {
      throw _noAnswer(e, change: change);
    }
    if (_failure(r) case final error?) {
      throw change ? _maybeAnyway(r, error) : error;
    }
    if (!open) _refused = null;
    try {
      return r.body.isEmpty ? null : jsonDecode(utf8.decode(r.bodyBytes));
    } on FormatException {
      // A sign-in page of a Wi-Fi or a proxy: it is no answer of the server.
      throw ApiException(
        change
            ? 'Something between this phone and your server answered instead of it, so this may or may not have been done. Check it before you try again.'
            : 'Something between this phone and your server answered instead of it, for example a Wi-Fi sign-in page. Check the connection and try again.',
        maybeDone: change,
      );
    }
  }

  /// Changes whose result is not known yet, with the id each was sent with.
  /// The marks of those that hold a code or a password are never written down.
  late final Map<String, OpenTap> _taps = {...?_tapMemory?.load()};
  final TapMemory? _tapMemory;
  final _unwritten = <String>{};
  static final _random = Random.secure();

  /// Changes that are on their way right now.
  final _underWay = <String, Future<dynamic>>{};

  static final _private = RegExp(
    r'/(secrets|accounts|browser|notifications)/|/attention_resolve|/whatsapp_',
  );

  void _writeTaps() => _tapMemory?.save({
    for (final e in _taps.entries)
      if (!_unwritten.contains(e.key)) e.key: e.value,
  });

  /// One intention of the owner has one id. While it is open the same change is
  /// not sent a second time: a double tap gets the same answer. When no answer
  /// comes it keeps its id, also after the app was closed, so the next tap is a
  /// repeat for the server and not a second answer, alarm or application. After
  /// a clear answer a new tap gets a new id. Older servers do not read the id,
  /// so nothing is ever repeated without a tap.
  Future<dynamic> _once(
    String change,
    Future<http.Response> Function(String id) send, {
    required Duration timeout,
    bool private = false,
  }) {
    final open = _underWay[change];
    if (open != null) return open;
    final sent = _sendOnce(change, send, timeout: timeout, private: private);
    _underWay[change] = sent;
    return sent.whenComplete(() {
      _underWay.remove(change);
    });
  }

  Future<dynamic> _sendOnce(
    String change,
    Future<http.Response> Function(String id) send, {
    required Duration timeout,
    required bool private,
  }) async {
    final now = DateTime.now();
    _taps.removeWhere(
      (_, tap) => now.difference(tap.$2).abs() > const Duration(minutes: 10),
    );
    _unwritten.retainAll(_taps.keys);
    final id =
        _taps[change]?.$1 ??
        [
          for (var i = 0; i < 16; i++)
            _random.nextInt(256).toRadixString(16).padLeft(2, '0'),
        ].join();
    _taps[change] = (id, now);
    if (private) _unwritten.add(change);
    _writeTaps(); // Before it is sent: the app can be closed at any moment.
    var known = true;
    try {
      return await _send(() => send(id), timeout: timeout, change: true);
    } on ApiException catch (e) {
      // A gateway error says nothing about what the server did.
      known = e.status != null ? e.status! < 500 : !e.maybeDone;
      rethrow;
    } finally {
      if (known) {
        _taps.remove(change);
        _unwritten.remove(change);
        _writeTaps();
      }
    }
  }

  Future<dynamic> _change(
    String method,
    String path, {
    Object? body,
    Duration timeout = _timeout,
    Map<String, String> headers = const {},
  }) {
    final text = body == null ? '' : jsonEncode(body);
    return _once(
      // The text itself can hold a code or a password.
      digestOf('$method $path $text'),
      (id) async {
        final request = http.Request(method, _u(path))
          ..headers.addAll({
            ..._headers,
            ...headers,
            if (body != null) 'Content-Type': 'application/json',
            'Idempotency-Key': id,
          });
        if (body != null) request.body = text;
        return http.Response.fromStream(await _http.send(request));
      },
      timeout: timeout,
      private: _private.hasMatch(path),
    );
  }

  Future<dynamic> _upload(
    String path, {
    Map<String, String>? query,
    List<int>? bytes,
    String filename = '',
    Map<String, String> fields = const {},
  }) => _once(
    digestOf(
      'POST $path $query $filename $fields '
      '${bytes == null ? '' : digestBytes(bytes)}',
    ),
    (id) async => http.Response.fromStream(
      await _http.send(
        http.MultipartRequest('POST', _u(path, query))
          ..headers.addAll({..._headers, 'Idempotency-Key': id})
          ..fields.addAll(fields)
          ..files.addAll([
            if (bytes != null)
              http.MultipartFile.fromBytes('file', bytes, filename: filename),
          ]),
      ),
    ),
    timeout: _slowTimeout,
  );

  Future<Map<String, dynamic>> health() async => (await _send(
    () => _reads.get(_u('/health')),
    timeout: _statusTimeout,
    open: true,
  )) as Map<String, dynamic>;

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
    final path = '/api/v1/tools/$tool';
    final limit = _toolTimeouts[tool];
    final j = _readTools.contains(tool)
        ? await _send(
            () => _reads.post(
              _u(path),
              headers: {..._headers, 'Content-Type': 'application/json'},
              body: jsonEncode(args),
            ),
            timeout: limit ?? _readTimeout,
          )
        : await _change('POST', path, body: args, timeout: limit ?? _timeout);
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

  /// [version] is the one the change was made on, from [profile]. A server that
  /// counts versions refuses the save when it has a newer one (HTTP 409).
  Future<Map<String, dynamic>> saveProfile(
    String yaml, {
    Object? version,
  }) async => (await _once(
    digestOf('PUT /api/v1/profile yaml $version $yaml'),
    (id) => _http.put(
      _u('/api/v1/profile'),
      headers: {
        ..._headers,
        'Content-Type': 'application/x-yaml',
        'Idempotency-Key': id,
        if (version != null) 'If-Match': '$version',
      },
      body: utf8.encode(yaml),
    ),
    timeout: _longTimeout,
  )) as Map<String, dynamic>;

  Future<Map<String, dynamic>> saveProfileJson(
    Map<String, dynamic> data,
  ) async => (await _change(
    'PUT',
    '/api/v1/profile',
    body: data,
    timeout: _longTimeout,
  )) as Map<String, dynamic>;

  Future<Map<String, dynamic>> patchProfile(
    Map<String, dynamic> patch, {
    Object? version,
  }) async => (await _change(
    'PATCH',
    '/api/v1/profile',
    body: patch,
    timeout: _longTimeout,
    headers: {if (version != null) 'If-Match': '$version'},
  )) as Map<String, dynamic>;

  /// Where the answers on forms came from in the last [days] (1 to 30). Null
  /// with a server that does not count them.
  Future<AnswerSources?> answerSources({int days = 30}) => _ifKnown(
    () async => AnswerSources.of(
      await _send(
        () => _reads.get(
          _u('/api/v1/answer-sources', {'days': '${days.clamp(1, 30)}'}),
          headers: _headers,
        ),
      ),
    ),
  );

  /// A newer question to an older server: null instead of an error.
  static Future<T?> _ifKnown<T>(Future<T> Function() ask) async {
    try {
      return await ask();
    } on ApiException catch (e) {
      if (e.status == 404 || e.status == 405) return null;
      rethrow;
    }
  }

  /// What the profile does not say yet, one question each. Load it again after
  /// every save. Null with a server that does not have these questions.
  Future<GuidedQuestions?> guidedQuestions() => _ifKnown(
    () async => GuidedQuestions.of(
      await _send(
        () => _reads.get(
          _u('/api/v1/profile/guided-questions'),
          headers: _headers,
        ),
      ),
    ),
  );

  /// Shows what [answers] would change. Nothing is saved. An answer that does
  /// not fit is refused with a sentence (422).
  Future<GuidedPreview> previewGuidedAnswers(
    Map<String, Object> answers,
  ) async => GuidedPreview.of(
    await _send(
      () => _reads.post(
        _u('/api/v1/profile/guided-questions/preview'),
        headers: {..._headers, 'Content-Type': 'application/json'},
        body: jsonEncode({'answers': answers}),
      ),
    ),
    answers,
  );

  /// Saves exactly what [preview] showed. HTTP 409: the profile changed since,
  /// so make the preview again and show it. Returns the questions left.
  Future<GuidedQuestions> saveGuidedAnswers(GuidedPreview preview) async =>
      GuidedQuestions.of(
        await _change(
          'POST',
          '/api/v1/profile/guided-questions/save',
          body: {'answers': preview.answers, 'review': preview.review},
          timeout: _longTimeout,
        ),
      );

  /// Saves one standing answer. [StandingValue.ask]: he is asked each time.
  Future<Map<String, dynamic>> saveStandingAnswer(
    StandingAnswer rule,
    StandingValue value,
  ) => patchProfile({
    'answer_rules': {rule.id: value.stored},
  });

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
    final res = (await _change(
      'POST',
      '/api/v1/form-questions/answer',
      body: {'id': id, 'answer': answer, 'country': ?country},
    )) as Map<String, dynamic>;
    return res['saved'] == true;
  }

  /// The same as [answerFormQuestion]. [declined]: he said no to a suggested
  /// answer, so the question itself is still open.
  Future<({bool saved, bool declined})> answerQuestion(
    int id,
    String answer, {
    String? country,
  }) async {
    final res = (await _change(
      'POST',
      '/api/v1/form-questions/answer',
      body: {'id': id, 'answer': answer, 'country': ?country},
    )) as Map<String, dynamic>;
    return (saved: res['saved'] == true, declined: res['declined'] == true);
  }

  /// Today's applications and sent HR emails (GET /api/v1/today).
  Future<Map<String, dynamic>> todayActivity() async =>
      (await _send(() => _reads.get(_u('/api/v1/today'), headers: _headers)))
          as Map<String, dynamic>;

  Future<bool> addCustomFormQuestion(String question, String answer) async {
    final res = (await _change(
      'POST',
      '/api/v1/form-questions/custom',
      body: {'question': question, 'answer': answer},
    )) as Map<String, dynamic>;
    return res['ok'] == true;
  }

  Future<bool> deleteFormQuestion(int id) async {
    final res = (await _change(
      'DELETE',
      '/api/v1/form-questions/$id',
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
    return (await _upload(
      '/api/v1/resume',
      query: {
        'update_profile': '$updateProfile',
        'replace_search': '$replaceSearch',
        'sync_naukri': '$syncNaukri',
      },
      bytes: bytes,
      filename: filename,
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
    return (await _upload(
      '/api/v1/documents/$docType',
      bytes: bytes,
      filename: filename,
    )) as Map<String, dynamic>;
  }

  /// Remove a stored document from the vault.
  Future<Map<String, dynamic>> deleteDocument(String docType) async =>
      (await _change('DELETE', '/api/v1/documents/$docType'))
          as Map<String, dynamic>;

  /// Analyze a temporary PDF or the existing server resume without replacing it.
  Future<Map<String, dynamic>> checkResumeAts(
    String keywords, {
    List<int>? bytes,
    String? filename,
  }) async {
    return (await _upload(
      '/api/v1/resume/ats',
      fields: {'keywords': keywords},
      bytes: bytes,
      filename: filename ?? 'resume.pdf',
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
  }) async => (await _change(
    'POST',
    '/api/v1/browser/session',
    body: {'platform': platform, 'mode': ?mode},
    timeout: _longTimeout,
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
      (await _change(
        'PUT',
        '/api/v1/naukri-alerts',
        body: {'enabled': enabled},
        timeout: _statusTimeout,
      )) as Map<String, dynamic>;

  Future<Map<String, dynamic>> syncNaukriAlerts() async => (await _change(
    'POST',
    '/api/v1/naukri-alerts/sync',
    timeout: const Duration(seconds: 60),
  )) as Map<String, dynamic>;

  /// Phone alert channels: {ntfy: {configured, server, topic_hint}, telegram: {configured}, last_test}.
  Future<Map<String, dynamic>> notificationStatus() async => (await _send(
    () => _reads.get(_u('/api/v1/notifications/status'), headers: _headers),
  )) as Map<String, dynamic>;

  /// Creates (or with [rotate] replaces) the ntfy topic; returns topic, subscribe_url and install links.
  Future<Map<String, dynamic>> setupNtfy({bool rotate = false}) async =>
      (await _change(
        'POST',
        '/api/v1/notifications/ntfy/setup',
        body: {'rotate': rotate},
      )) as Map<String, dynamic>;

  /// Sends one test alert; returns {sent, channels: {ntfy, telegram}, message?}.
  Future<Map<String, dynamic>> testNotification() async => (await _change(
    'POST',
    '/api/v1/notifications/test',
    timeout: _longTimeout,
  )) as Map<String, dynamic>;

  /// Registers this device's FCM token so the server can send phone alerts.
  Future<bool> registerFcmToken(
    String token, {
    String platform = 'android',
  }) async {
    final res = (await _change(
      'POST',
      '/api/v1/notifications/fcm-token',
      body: {'token': token, 'platform': platform},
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
    return (await _upload(
      '/api/v1/whatsapp/numbers',
      query: {if (company.isNotEmpty) 'company': company},
      bytes: bytes,
      filename: filename,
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
  }) async => (await _change(
    'PUT',
    '/api/v1/accounts/gmail',
    body: {'email': email, 'app_password': appPassword, 'test': test},
    timeout: _longTimeout,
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

  Future<Map<String, dynamic>> scanRecruiterInbox() async =>
      (await _change('POST', '/api/v1/emails/scan', timeout: _slowTimeout))
          as Map<String, dynamic>;

  Future<void> saveReplyDraft(int id, String draft) async => _change(
    'PUT',
    '/api/v1/emails/replies/$id/draft',
    body: {'draft': draft},
  );

  Future<Map<String, dynamic>> ignoreReply(int id) async =>
      (await _change('POST', '/api/v1/email_replies/$id/ignore'))
          as Map<String, dynamic>;

  Future<Map<String, dynamic>> sendRecruiterReply(
    int id, {
    required String draft,
    required bool attachResume,
    required String expectedRecipient,
  }) async => (await _change(
    'POST',
    '/api/v1/emails/replies/$id/send',
    body: {
      'draft': draft,
      'attach_resume': attachResume,
      'expected_recipient': expectedRecipient,
    },
    timeout: _longTimeout,
  )) as Map<String, dynamic>;

  Future<void> setSecret(String name, String value) async =>
      _change('PUT', '/api/v1/secrets/$name', body: {'value': value});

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
    await _change(
      'POST',
      '/api/v1/conversion/opened',
      body: {'task_id': taskId},
    );
  }

  /// Needs-review inbox grouped by what the owner must do.
  Future<Map<String, dynamic>> review() async =>
      (await _send(() => _reads.get(_u('/api/v1/review'), headers: _headers)))
          as Map<String, dynamic>;

  /// Takes back the last "applied" or "not sent" about these jobs. Nothing is
  /// sent for them after it until he taps Apply or Retry. [ReviewResult.why]
  /// says why one can no longer be taken back.
  Future<ReviewResult> undoAnswers(List<int> jobIds) async =>
      ReviewResult.of(await reviewAction('undo', jobIds));

  /// The newest facts of one job. Null when the server does not know it.
  Future<Map<String, dynamic>?> job(int id) async {
    final r = await call('list_jobs', {
      'job_ids': [id],
    });
    if (r.isError) throw ApiException(r.error ?? 'list_jobs failed');
    final jobs = r.result is Map ? r.result['jobs'] : null;
    if (jobs is! List) throw ApiException('The server sent no job.');
    for (final row in jobs.whereType<Map>()) {
      if ('${row['id']}' == '$id') return row.cast<String, dynamic>();
    }
    return null;
  }

  /// Run a batch or single action on needs-review jobs (`retry`, `skip`, `mark_applied`, `not_applied`, `undo`).
  Future<Map<String, dynamic>> reviewAction(
    String action,
    List<int> jobIds, {
    bool? dryRun,
    Map<String, int>? taskIds,
  }) async => (await _change(
    'POST',
    '/api/v1/review/actions',
    body: {
      'action': action,
      'job_ids': jobIds,
      'task_ids': ?taskIds,
      'dry_run': ?dryRun,
    },
    timeout: _longTimeout,
  )) as Map<String, dynamic>;

  /// Read-only Gmail check for employer/ATS confirmation emails on unconfirmed submissions.
  Future<Map<String, dynamic>> confirmReviewEmails() async => (await _change(
    'POST',
    '/api/v1/review/confirm-email',
    timeout: _slowTimeout,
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
    _checkRefused();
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
      throw _noAnswer(e);
    }
    if (r.statusCode == 404) {
      throw ApiException('No resume is saved yet', status: 404);
    }
    if (_failure(r) case final error?) throw error;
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
  }) async => (await _change(
    'POST',
    '/api/v1/copilot/mark-submitted',
    body: {'job_id': jobId, 'task_id': ?taskId, 'url': ?url},
  )) as Map<String, dynamic>;

  /// Generate a draft Master Profile Prompt from resume, profile, global Q&A, and optional brief.
  Future<Map<String, dynamic>> generateMasterPrompt({
    String brief = '',
    String existingPrompt = '',
  }) async => (await _change(
    'POST',
    '/api/v1/master-prompt/generate',
    body: {'brief': brief, 'existing_prompt': existingPrompt},
    timeout: _slowTimeout,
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
  }) async => (await _change(
    'POST',
    '/api/v1/qa/preview',
    body: {
      'question': question,
      'kind': kind,
      if (options != null && options.isNotEmpty) 'options': options,
      'master_prompt': ?masterPrompt,
    },
    timeout: _slowTimeout,
  )) as Map<String, dynamic>;

  /// Draft grounded answers for visible non-sensitive Copilot form fields (never auto-submits).
  Future<Map<String, dynamic>> copilotDraftAnswers({
    required int jobId,
    required List<Map<String, dynamic>> questions,
  }) async => (await _change(
    'POST',
    '/api/v1/copilot/draft-answers',
    body: {'job_id': jobId, 'questions': questions},
    timeout: _slowTimeout,
  )) as Map<String, dynamic>;

  /// The owner's own answer to one field from the Copilot checklist. The reply carries the page script that fills it.
  Future<Map<String, dynamic>> copilotAnswer({
    required int jobId,
    required Map<String, dynamic> question,
    required Object answer,
    required bool save,
  }) async => (await _change(
    'POST',
    '/api/v1/copilot/answer',
    body: {
      'job_id': jobId,
      'question': question,
      'answer': answer,
      'save': save,
    },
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
    _checkRefused();
    final http.Response r;
    try {
      r = await _http
          .get(
            _u('/api/v1/attention/$id/image'),
            headers: {'Authorization': 'Bearer $token', 'Accept': 'image/png'},
          )
          .timeout(_remoteViewTimeout);
    } on Exception catch (e) {
      throw _noAnswer(e);
    }
    if (_failure(r) case final error?) throw error;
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

  static Set<String> _signInOptions(Map<String, String> headers) => {
    for (final option in (headers['x-sign-in-options'] ?? '').split(','))
      if (option.trim().isNotEmpty) option.trim().toLowerCase(),
  };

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
      throw _noAnswer(e);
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
    if (_failure(r) case final error?) throw error;
    final width = int.tryParse(r.headers['x-page-width'] ?? '') ?? 1280;
    final height = int.tryParse(r.headers['x-page-height'] ?? '') ?? 780;
    final url = _decodeHeaderValue(r.headers['x-page-url']);
    final title = _decodeHeaderValue(r.headers['x-page-title']);
    final options = _signInOptions(r.headers);
    final note = (r.headers['x-page-note'] ?? '').trim();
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
        signInOptions: options,
        pageNote: note,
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
      signInOptions: options,
      pageNote: note,
    );
  }

  /// "I have no account here, create one for me". Only when the last frame said
  /// [RemoteViewFrame.canCreateAccount]. The request then ends by itself: do
  /// not also send Done. 404: it is over already.
  Future<void> createAccountHere(int id) => _change(
    'POST',
    '/api/v1/attention/$id/view/input',
    body: {'type': 'create_account'},
    timeout: _remoteViewTimeout,
  );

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
      throw _noAnswer(e);
    }
    if (_failure(r) case final error?) throw error;
    dynamic body;
    try {
      body = r.body.isEmpty ? null : jsonDecode(utf8.decode(r.bodyBytes));
    } on FormatException {
      body = r.body;
    }
    return (body as Map?)?.cast<String, dynamic>() ?? const {};
  }
}
