import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';

import '../api/client.dart';
import '../ui/screens/copilot_page.dart';
import 'resume_file.dart';

/// The web view, reduced to what autofill needs.
abstract class CopilotBrowser {
  Future<String> currentUrl();
  Future<Object> run(String script);
  Future<void> open(Uri url);
}

enum CopilotWork { none, checking, filling, attaching, drafting }

/// Autofill for one job's web page: checks the page, fills it, attaches the
/// saved resume, and keeps the list of what is still open.
///
/// Nothing is put into a page unless its address is on the server's list for
/// this job, and every script checks the page again before it changes anything.
/// It never submits.
class CopilotSession extends ChangeNotifier {
  CopilotSession({
    required this.jobId,
    required this.client,
    required this.browser,
    required this.resumeFile,
    this.pollEvery = const Duration(milliseconds: 500),
    this.watchEvery = const Duration(seconds: 3),
    this.stepDelay = const Duration(milliseconds: 700),
  });

  final int jobId;
  final ApiClient Function() client;
  final CopilotBrowser browser;
  final CopilotResumeFile resumeFile;
  final Duration pollEvery;
  final Duration watchEvery;
  final Duration stepDelay;

  Map<String, dynamic> _payload = const {};
  Set<String> _origins = const {};
  String _fillJs = '';

  CopilotPage? page;
  CopilotWork work = CopilotWork.none;
  bool loading = true;

  /// A short plain sentence about the last action, when there is one.
  String notice = '';

  /// Empty fields that appeared after the page was filled.
  int freshFields = 0;

  /// By question id: what the owner answered to a similar question before.
  final suggestions = <String, ({String question, String answer})>{};

  /// False while the app is in the background.
  bool active = true;

  bool _closed = false;
  int _turn = 0;
  int _visit = 0;
  int _filledBefore = 0;
  int _draftedBefore = 0;
  String _step = '';
  bool _peeking = false;
  final _drafted = <String>{};
  Timer? _watcher;
  Timer? _stepTimer;

  static const _maxPolls = 80;
  static const _maxDrafts = 25;

  /// Something is changing the page. Looking up answers is not: the owner can
  /// carry on meanwhile.
  bool get busy =>
      work != CopilotWork.none && work != CopilotWork.drafting;

  bool get newStep => freshFields >= 3;

  bool get canAttachHere =>
      page?.state == 'upload' &&
      page?.resume?.attached != true &&
      _resumeAvailable;

  bool get resumeAvailable => _resumeAvailable;

  /// Older servers do not say, so only a listed "no" counts.
  bool get resumeMissing => _resumeInfo?['available'] == false;

  String get resumeName => '${_resumeInfo?['name'] ?? ''}';

  Map? get _resumeInfo => _payload['resume'] as Map?;
  bool get _resumeAvailable =>
      _resumeInfo?['available'] == true && _js('resume_js').isNotEmpty;

  bool get _hasWorkLeft {
    final p = page;
    if (p == null) return false;
    return p.missing > 0 ||
        p.questions.isNotEmpty ||
        p.resume?.needed == true ||
        p.resume?.canRetry == true;
  }

  /// What the main button does now.
  String get action {
    final p = page;
    if (p == null) return 'Check page';
    if (p.canOpen) {
      return p.state == 'embedded' ? 'Open the form' : 'Open application';
    }
    if (canAttachHere) return 'Attach resume';
    if (p.canFill && freshFields > 0) {
      return newStep ? 'Autofill this step' : 'Fill new fields';
    }
    if (p.canFill && p.filled != null) {
      return _hasWorkLeft ? 'Fill what is left' : 'Autofill again';
    }
    return p.action;
  }

  String _js(String key) => _payload[key] is String ? _payload[key] : '';

  void start(Map<String, dynamic> payload) {
    _payload = payload;
    _origins = copilotOrigins(payload);
    _fillJs = _js('js');
  }

  bool onSite(String url) => _origins.contains(copilotOrigin(url));

  bool _on(int turn) => !_closed && turn == _turn;

  void _changed() {
    if (!_closed) notifyListeners();
  }

  void _reset() {
    _turn++;
    _visit++;
    page = null;
    work = CopilotWork.none;
    notice = '';
    freshFields = 0;
    _filledBefore = 0;
    _draftedBefore = 0;
    _drafted.clear();
    suggestions.clear();
    _watcher?.cancel();
    _stepTimer?.cancel();
  }

  // Query and "#/route" can both be a new step; a plain "#section" is not.
  static String _stepOf(String url) {
    final uri = Uri.tryParse(url);
    if (uri == null) return url;
    final hash = uri.fragment.startsWith(RegExp('[/!]')) ? uri.fragment : '';
    return '${uri.scheme}://${uri.authority}${uri.path}?${uri.query}#$hash';
  }

  void pageStarted(String url) {
    _reset();
    loading = true;
    _step = _stepOf(url);
    _changed();
  }

  Future<void> pageFinished(String url) async {
    // A "#section" link reports finished again without loading anything.
    if (!loading && work != CopilotWork.none) return;
    loading = false;
    _step = _stepOf(url);
    _changed();
    await check();
  }

  /// A single-page site moved to another address without loading a page.
  void urlChanged(String url) {
    if (loading || _closed || _payload.isEmpty) return;
    final step = _stepOf(url);
    if (step == _step) return;
    _step = step;
    _reset();
    _changed();
    _stepTimer = Timer(stepDelay, check);
  }

  Future<CopilotPage> _probe(String url) async {
    if (!onSite(url)) return const CopilotPage('foreign');
    final probe = _js('probe_js');
    if (probe.isEmpty || _fillJs.isEmpty) {
      return const CopilotPage('unavailable');
    }
    return CopilotPage.decode(await browser.run(probe));
  }

  void _adopt(CopilotPage probed) {
    final now = page;
    final same =
        now != null &&
        now.state == probed.state &&
        (now.filled != null || now.resume != null);
    if (!same) {
      page = probed;
      freshFields = 0;
      _filledBefore = 0;
      _draftedBefore = 0;
    }
  }

  /// Read-only look at the page. Results of an earlier fill stay.
  Future<void> check() => _during(CopilotWork.checking, (turn) async {
    final probed = await _probe(await browser.currentUrl());
    if (_on(turn)) _adopt(probed);
  });

  Future<void> _during(
    CopilotWork kind,
    Future<void> Function(int turn) body,
  ) async {
    if (loading || _closed || _payload.isEmpty) return;
    final turn = ++_turn;
    _watcher?.cancel();
    work = kind;
    _changed();
    try {
      await body(turn);
    } catch (_) {
      if (_on(turn)) {
        if (page?.filled == null) {
          page = const CopilotPage('empty');
        } else {
          notice = 'The page stopped responding. Check it, then try again.';
          if (page!.resume?.busy == true) _resumeProblem('interrupted', '');
        }
      }
    } finally {
      if (_on(turn)) {
        work = CopilotWork.none;
        _changed();
        _watch();
      }
    }
  }

  /// The main button. Only ever called from the owner's tap.
  Future<void> act() async {
    final expected = page;
    if (busy) return;
    if (expected == null ||
        !(expected.canOpen || expected.canFill || canAttachHere)) {
      return check();
    }
    await _during(CopilotWork.filling, (turn) async {
      notice = '';
      final url = await browser.currentUrl();
      final probed = await _probe(url);
      if (!_on(turn)) return;
      if (await browser.currentUrl() != url) {
        if (_on(turn)) page = null;
        return;
      }
      if (!_on(turn)) return;
      if (expected.canOpen &&
          probed.canOpen &&
          expected.next == probed.next &&
          onSite(probed.next!)) {
        await browser.open(Uri.parse(probed.next!));
      } else if (expected.canFill && probed.canFill) {
        await _fill(turn, probed);
      } else if (expected.state == 'upload' && probed.state == 'upload') {
        await _attach(turn);
      } else {
        _adopt(probed);
      }
    });
  }

  Future<void> _fill(int turn, CopilotPage probed) async {
    // Fetched while the fields are being filled, so attaching does not wait.
    if (_resumeAvailable && probed.upload) {
      unawaited(resumeFile.load().then((_) {}, onError: (_) {}));
    }
    if (newStep) {
      page = probed;
      _drafted.clear();
    }
    freshFields = 0;
    await _run(turn, _fillJs);
    if (_on(turn) &&
        (page?.resume?.needed == true || page?.resume?.canRetry == true)) {
      await _attach(turn);
    }
    if (_on(turn)) await _draft(turn);
  }

  /// Runs a page script and follows it until menus and late fields are done.
  Future<void> _run(int turn, String script) async {
    _filledBefore = page?.filled ?? 0;
    _draftedBefore = page?.drafted ?? 0;
    final resume = page?.resume;
    final report = CopilotPage.decode(await browser.run(script));
    if (!_on(turn)) return;
    _take(report);
    // The script reads the field again; keep why the last upload failed.
    if (resume?.failed == true && page?.resume?.needed == true) {
      page = page!.copyWith(resume: resume);
    }
    _changed();
    await _settle(turn);
  }

  void _take(CopilotPage report) {
    page = report.canFill
        ? report.copyWith(
            filled: _filledBefore + (report.filled ?? 0),
            drafted: _draftedBefore + report.drafted,
          )
        : report;
  }

  Future<void> _settle(int turn) async {
    final status = _js('status_js');
    if (status.isEmpty) return;
    for (var i = 0; i < _maxPolls; i++) {
      final now = page;
      if (now == null || !(now.pending || now.resume?.busy == true)) return;
      await Future<void>.delayed(pollEvery);
      if (!_on(turn)) return;
      final url = await browser.currentUrl();
      if (!_on(turn)) return;
      if (!onSite(url)) {
        page = const CopilotPage('foreign');
        return;
      }
      final report = CopilotPage.decode(await browser.run(status));
      if (!_on(turn)) return;
      if (report.state != 'none') {
        _take(report);
      } else if (report.resume != null) {
        page = now.copyWith(resume: report.resume);
      } else {
        return;
      }
      _changed();
    }
    if (page?.resume?.busy == true) {
      page = page!.copyWith(
        resume: const CopilotResumeState(
          'unconfirmed',
          reason: 'still_uploading',
        ),
      );
    }
  }

  void _resumeProblem(String reason, String message) =>
      page = page?.copyWith(
        resume: CopilotResumeState('failed', reason: reason, message: message),
      );

  Future<void> _attach(int turn) async {
    if (!_resumeAvailable) {
      if (_resumeInfo != null) {
        final why = '${_resumeInfo!['reason'] ?? ''}'.trim();
        _resumeProblem(
          'no_saved_resume',
          why.isEmpty ? 'Upload your resume in the app first.' : why,
        );
      }
      return;
    }
    work = CopilotWork.attaching;
    page = page?.copyWith(
      resume: const CopilotResumeState('attaching', pending: true),
    );
    _changed();
    final SavedResume file;
    try {
      file = await resumeFile.load();
    } on ApiException catch (e) {
      if (_on(turn)) {
        e.status == 404
            ? _resumeProblem(
                'no_saved_resume',
                'No resume is saved yet. Upload it in the app first.',
              )
            : _resumeProblem(
                'download_failed',
                'Your saved resume could not be downloaded. Check your connection and try again.',
              );
      }
      return;
    }
    if (!_on(turn)) return;
    final url = await browser.currentUrl();
    if (!_on(turn)) return;
    if (!onSite(url)) {
      page = const CopilotPage('foreign');
      return;
    }
    final encoded = base64Encode(file.bytes);
    final result = CopilotResumeState.decode(
      decodeCopilotJson(
        await browser.run('(${_js('resume_js')})("$encoded")'),
      ),
    );
    if (!_on(turn)) return;
    page = page?.copyWith(resume: result);
    _changed();
    await _settle(turn);
  }

  /// Asks the server for answers it can take from the owner's own profile.
  Future<void> _draft(int turn) async {
    final now = page;
    if (now == null || !now.canFill || !now.detailed) return;
    final ask = now.questions
        .where((q) => !_drafted.contains(q.id))
        .take(_maxDrafts)
        .toList();
    if (ask.isEmpty) return;
    work = CopilotWork.drafting;
    _changed();
    final Map<String, dynamic> reply;
    try {
      reply = await client()
          .copilotDraftAnswers(
            jobId: jobId,
            questions: [for (final q in ask) q.toJson()],
          )
          .timeout(const Duration(seconds: 90));
    } catch (_) {
      if (_on(turn)) {
        notice = 'The other answers could not be looked up. Fill them in here or on the page.';
      }
      return;
    }
    if (!_on(turn)) return;
    _drafted.addAll(ask.map((q) => q.id));
    for (final item in reply['answers'] as List? ?? const []) {
      final before = item is Map ? item['suggestion'] : null;
      if (before is! Map) continue;
      final answer = '${before['answer'] ?? ''}'.trim();
      if (answer.isEmpty) continue;
      suggestions['${item['id']}'] = (
        question: '${before['question'] ?? ''}'.trim(),
        answer: answer,
      );
    }
    final script = reply['js'];
    if (script is! String || script.isEmpty) return;
    final url = await browser.currentUrl();
    if (!_on(turn)) return;
    if (!onSite(url)) {
      page = const CopilotPage('foreign');
      return;
    }
    work = CopilotWork.filling;
    _changed();
    await _run(turn, script);
  }

  /// Fills one listed field with the owner's own answer. Returns what went
  /// wrong in plain words, or null.
  Future<String?> answer(
    CopilotQuestion question,
    Object value, {
    required bool save,
  }) async {
    final visit = _visit;
    notice = '';
    final Map<String, dynamic> reply;
    try {
      reply = await client().copilotAnswer(
        jobId: jobId,
        question: question.toJson(),
        answer: value,
        save: save,
      );
    } on ApiException catch (e) {
      return switch (e.status) {
        422 => e.message,
        null =>
          'The answer did not reach the server. Check your connection and try again.',
        404 || 405 => 'Fill this one in on the page. The server needs an update to do it here.',
        _ => 'The server could not take this answer. Try again.',
      };
    }
    const moved = 'The page changed. Check it, then fill this in there.';
    final script = reply['js'];
    if (_closed || visit != _visit || busy) return moved;
    if (script is! String || script.isEmpty) return moved;
    var ran = false;
    await _during(CopilotWork.filling, (turn) async {
      final url = await browser.currentUrl();
      if (!_on(turn)) return;
      if (!onSite(url)) {
        page = const CopilotPage('foreign');
        return;
      }
      _fillJs = script; // It also carries what was just saved.
      await _run(turn, script);
      ran = _on(turn) && page?.canFill == true;
    });
    if (!ran) return moved;
    final note = '${reply['note'] ?? ''}'.trim();
    if (save && reply['saved'] != true && note.isNotEmpty) {
      notice = 'Filled, but not saved. $note';
      _changed();
    }
    return page!.questions.any((q) => q.id == question.id)
        ? 'The page did not take this answer. Tap “Show on page” and fill it in there.'
        : null;
  }

  /// Scrolls the page to a listed field, or to the resume field.
  Future<bool> show(String id) async {
    if (id != 'resume' && !CopilotQuestion.validId(id)) return false;
    try {
      if (!onSite(await browser.currentUrl())) return false;
      final done = await browser.run(
        'String(!!(window.__nrCopilot&&window.__nrCopilot.show&&window.__nrCopilot.show("$id")))',
      );
      return '$done'.replaceAll('"', '') == 'true';
    } catch (_) {
      return false;
    }
  }

  Future<void> retryResume() async {
    if (busy) return;
    await _during(CopilotWork.attaching, _attach);
  }

  /// True when a file may be given to this page now. Also explains a refusal.
  Future<bool> mayChooseFile() async {
    final visit = _visit;
    if (loading || _closed) return false;
    try {
      final probed = await _probe(await browser.currentUrl());
      if (_closed || visit != _visit) return false;
      if (probed.canFill || probed.state == 'upload') return true;
    } catch (_) {
      // Same as a page that cannot be checked.
    }
    notice =
        'Files are only added on the checked application form of this job. To upload here, open the page in Chrome.';
    _changed();
    return false;
  }

  /// Changes whenever the owner reaches another page or step.
  int get visit => _visit;

  void savedResumeChosen() {
    final now = page;
    if (now == null) return;
    if (now.state == 'upload' ||
        now.resume?.needed == true ||
        now.resume?.failed == true) {
      page = now.copyWith(resume: const CopilotResumeState('attached'));
      _changed();
      _watch();
    }
  }

  void say(String text) {
    notice = text;
    _changed();
  }

  // After a fill the owner goes on by hand. Look now and then for a next step
  // and for answers that are no longer open.
  void _watch() {
    _watcher?.cancel();
    final now = page;
    final filled = now?.canFill == true && now?.filled != null && now!.detailed;
    final sent = now?.state == 'upload' && now?.resume?.attached == true;
    if (_closed || !(filled || sent)) return;
    _watcher = Timer.periodic(watchEvery, (_) => _peek());
  }

  Future<void> _peek() async {
    final now = page;
    if (now == null || !active || _peeking || work != CopilotWork.none) return;
    final turn = _turn;
    _peeking = true;
    try {
      final url = await browser.currentUrl();
      if (!_on(turn)) return;
      if (!onSite(url)) {
        page = const CopilotPage('foreign');
        _watcher?.cancel();
        _changed();
        return;
      }
      if (now.state == 'upload') {
        final probed = await _probe(url);
        if (_on(turn) && probed.canFill) {
          _adopt(probed);
          _watcher?.cancel();
          _changed();
        }
        return;
      }
      // Late fields are still filled for a few seconds after the first result.
      final report = CopilotPage.decode(await browser.run(_js('status_js')));
      if (!_on(turn)) return;
      final seen = decodeCopilotJson(
        await browser.run(
          'JSON.stringify((window.__nrCopilot&&window.__nrCopilot.peek&&window.__nrCopilot.peek())||{})',
        ),
      );
      if (!_on(turn) || work != CopilotWork.none) return;
      final before = page!;
      var next = before;
      if (report.canFill) {
        _take(report);
        next = page!;
        if (before.resume != null && next.resume?.attached != true) {
          next = next.copyWith(resume: before.resume);
        }
      }
      final left = seen['left'];
      if (left is List) {
        next = next.onlyOpen({for (final id in left) '$id'});
      }
      if (seen['resume'] == true && next.resume?.attached != true) {
        next = next.copyWith(resume: const CopilotResumeState('attached'));
      }
      final fresh = (seen['fresh'] as num?)?.toInt() ?? 0;
      final same =
          fresh == freshFields &&
          next.filled == before.filled &&
          next.drafted == before.drafted &&
          next.questions.length == before.questions.length &&
          next.manual.length == before.manual.length &&
          next.resume?.status == before.resume?.status;
      page = next;
      freshFields = fresh;
      if (!same) _changed();
    } catch (_) {
      // The page is busy or gone. The next look, or the next page, sorts it out.
    } finally {
      _peeking = false;
    }
  }

  @override
  void dispose() {
    _closed = true;
    _turn++;
    _watcher?.cancel();
    _stepTimer?.cancel();
    resumeFile.dispose();
    super.dispose();
  }
}
