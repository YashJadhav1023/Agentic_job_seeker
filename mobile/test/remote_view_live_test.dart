import 'dart:async';
import 'dart:convert';

import 'package:agentic_job_seeker/api/client.dart';
import 'package:agentic_job_seeker/state/providers.dart';
import 'package:agentic_job_seeker/ui/screens/remote_view_screen.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/remote_controls.dart';
import 'package:agentic_job_seeker/ui/widgets/remote_frame_loop.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

final _png = base64Decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==',
);

const _allFeatures =
    'wait_ms,quality,batch,seq,dblclick,longpress,drag,scroll,paste,clear,forward,shortcuts';

/// A server [oneWay] away. Each accepted input changes the page, and the page title says how often (`v0`, `v1`, ...).
class _Server {
  _Server({this.modern = true, this.oneWay = Duration.zero});

  final bool modern;
  final Duration oneWay;

  /// Newer server: time from input to picture. The older one drains and captures every 350 ms.
  static const capture = Duration(milliseconds: 60);
  static const oldTick = Duration(milliseconds: 350);

  final frameQueries = <Map<String, String>>[];
  final frameTags = <String?>[];
  final posts = <Map<String, dynamic>>[];
  final applied = <Map<String, dynamic>>[];
  final resolved = <Map<String, dynamic>>[];
  final _seen = <int>{};
  final _waiters = <Completer<void>>[];
  int version = 0;
  int _pending = 0;
  int heldNow = 0;
  bool dropFrames = false;
  int loseReplies = 0;
  int busyReplies = 0;
  Timer? _ticker;

  void start() {
    if (modern) return;
    _ticker = Timer.periodic(oldTick, (_) => _show());
  }

  void stop() => _ticker?.cancel();

  void _show() {
    if (_pending == 0) return;
    version += _pending;
    _pending = 0;
    for (final w in _waiters) {
      if (!w.isCompleted) w.complete();
    }
    _waiters.clear();
  }

  Map<String, String> get _headers => {
    'etag': '"v$version"',
    'x-page-width': '1280',
    'x-page-height': '640',
    'x-page-title': 'v$version',
    if (modern) 'x-remote-features': _allFeatures,
  };

  Future<http.Response> _frame(http.Request req) async {
    frameQueries.add(req.url.queryParameters);
    final tag = req.headers['if-none-match'];
    frameTags.add(tag);
    if (dropFrames) throw http.ClientException('synthetic drop');
    final wait = int.parse(req.url.queryParameters['wait_ms'] ?? '0');
    if (modern && wait > 0 && tag == '"v$version"') {
      final changed = Completer<void>();
      _waiters.add(changed);
      heldNow++;
      final deadline = Timer(Duration(milliseconds: wait), () {
        if (!changed.isCompleted) changed.complete();
      });
      await changed.future;
      deadline.cancel();
      heldNow--;
    }
    return tag == '"v$version"'
        ? http.Response('', 304, headers: _headers)
        : http.Response.bytes(_png, 200, headers: _headers);
  }

  http.Response _input(http.Request req) {
    final body = jsonDecode(req.body) as Map<String, dynamic>;
    posts.add(body);
    if (busyReplies > 0) {
      busyReplies--;
      return http.Response('{"detail":"busy"}', 429);
    }
    final commands = modern
        ? (body['commands'] as List).cast<Map<String, dynamic>>()
        : [body];
    if (!modern || _seen.add(body['seq'] as int)) {
      applied.addAll(commands);
      _pending += commands.length;
      if (modern) Timer(capture, _show);
    }
    if (loseReplies > 0) {
      loseReplies--;
      throw http.ClientException('synthetic lost reply');
    }
    return http.Response(
      modern
          ? jsonEncode({'ok': true, 'seq': body['seq']})
          : jsonEncode({'queued': true, 'type': body['type']}),
      200,
    );
  }

  ApiClient client() => ApiClient(
    baseUrl: 'https://jobs.example.com',
    token: 't' * 40,
    httpClient: MockClient((req) async {
      if (oneWay > Duration.zero) await Future<void>.delayed(oneWay);
      http.Response reply;
      if (req.url.path.endsWith('/view/frame')) {
        reply = await _frame(req);
      } else if (req.url.path.endsWith('/view/input')) {
        reply = _input(req);
      } else if (req.url.path.endsWith('/attention_resolve')) {
        resolved.add(jsonDecode(req.body) as Map<String, dynamic>);
        reply = http.Response(
          jsonEncode({
            'tool': 'attention_resolve',
            'is_error': false,
            'result': {'closed': true},
          }),
          200,
        );
      } else {
        reply = http.Response('{}', 200);
      }
      if (oneWay > Duration.zero) await Future<void>.delayed(oneWay);
      return reply;
    }),
  );
}

Future<void> _open(
  WidgetTester tester,
  _Server server, {
  Size size = const Size(400, 800),
  ThemeData? theme,
}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  server.start();
  await tester.pumpWidget(
    ProviderScope(
      overrides: [clientProvider.overrideWithValue(server.client())],
      child: MaterialApp(
        theme: theme,
        home: const RemoteViewScreen(attentionId: 9, kind: 'login'),
      ),
    ),
  );
  await tester.pump(const Duration(milliseconds: 1));
  await tester.pump(server.oneWay);
  await tester.pump(server.oneWay);
  // Second request: the long poll, or the old server's next poll.
  await tester.pump(const Duration(milliseconds: 1));
  await tester.pump(const Duration(milliseconds: 1));
}

Future<void> _close(WidgetTester tester, _Server server) async {
  await tester.pumpWidget(const SizedBox());
  server.stop();
  // Replies still travelling to nobody.
  await tester.pump(const Duration(seconds: 12));
}

final _canvas = find.byKey(const ValueKey('remote-view-canvas'));
final _box = find.byKey(const ValueKey('remote-view-text-input'));
final _send = find.byKey(const ValueKey('remote-view-send'));

String _typed(WidgetTester tester) =>
    tester.widget<TextField>(_box).controller!.text;

/// Page position under a point on the screen, at zoom 1 (1280 x 640 page, whole width).
Offset _pageAt(WidgetTester tester, Offset global) {
  final r = tester.getRect(_canvas);
  final h = r.width / 2;
  return Offset(
    (global.dx - r.left) / r.width,
    (global.dy - r.top - (r.height - h) / 2) / h,
  );
}

void _expectAt(
  Map<String, dynamic> cmd,
  Offset at, [
  String x = 'x',
  String y = 'y',
]) {
  expect((cmd[x] as num).toDouble(), closeTo(at.dx, .01));
  expect((cmd[y] as num).toDouble(), closeTo(at.dy, .01));
}

Future<void> _tapChip(WidgetTester tester, String label) async {
  await _showKeys(tester);
  final chip = find.text(label);
  await tester.ensureVisible(chip);
  await tester.pump();
  await tester.tap(chip);
  await tester.pump();
}

/// Taps one entry of the page menu.
Future<void> _fromMenu(WidgetTester tester, String entry) async {
  await tester.tap(find.byKey(const ValueKey('remote-view-menu')));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 400));
  await tester.tap(find.text(entry));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 400));
}

/// Shows the page keys when they are folded away.
Future<void> _showKeys(WidgetTester tester) async {
  final show = find.byTooltip('Show page keys');
  if (show.evaluate().isEmpty) return;
  await tester.tap(show);
  await tester.pump();
}

void main() {
  group('speed at 300 ms round trip', () {
    Future<List<int>> measure(WidgetTester tester, _Server server) async {
      await _open(tester, server);
      await tester.pump(const Duration(seconds: 1));
      final times = <int>[];
      for (var i = 0; i < 12; i++) {
        await tester.pump(Duration(milliseconds: 900 + 37 * i));
        final want = 'v${server.version + 1}';
        await tester.tapAt(tester.getCenter(_canvas));
        var ms = 0;
        while (find.text(want).evaluate().isEmpty && ms < 5000) {
          await tester.pump(const Duration(milliseconds: 10));
          ms += 10;
        }
        times.add(ms);
      }
      await _close(tester, server);
      return times..sort();
    }

    testWidgets('a tap shows on the picture in about one round trip', (
      tester,
    ) async {
      final t = await measure(
        tester,
        _Server(oneWay: const Duration(milliseconds: 150)),
      );
      debugPrint('newer server, tap to picture ms: $t');
      expect(t.last, lessThanOrEqualTo(420));
    });

    testWidgets('an older server still answers through quick polling', (
      tester,
    ) async {
      final t = await measure(
        tester,
        _Server(modern: false, oneWay: const Duration(milliseconds: 150)),
      );
      debugPrint('older server, tap to picture ms: $t');
      expect(t.last, lessThan(1200));
    });

    testWidgets('quick inputs are all kept, in order, and travel together', (
      tester,
    ) async {
      final server = _Server(oneWay: const Duration(milliseconds: 150));
      await _open(tester, server);
      await tester.tapAt(tester.getCenter(_canvas));
      await tester.pump(const Duration(milliseconds: 20));
      await tester.enterText(_box, 'user@example.com');
      await tester.tap(_send);
      await tester.pump(const Duration(milliseconds: 20));
      expect(_typed(tester), isEmpty, reason: 'ready for the next field');
      expect(find.text('Sending your text'), findsOneWidget);
      await tester.tap(find.text('Tab'));
      await tester.pump(const Duration(milliseconds: 20));
      await tester.enterText(_box, 'synthetic-pass');
      await tester.tap(_send);
      await tester.tap(find.text('Enter'));
      for (var i = 0; i < 70; i++) {
        await tester.pump(const Duration(milliseconds: 10));
      }
      expect(
        [for (final c in server.applied) c['text'] ?? c['key'] ?? c['type']],
        ['click', 'user@example.com', 'Tab', 'synthetic-pass', 'Enter'],
      );
      expect(server.posts, hasLength(2));
      expect(
        server.posts[1]['seq'] as int,
        greaterThan(server.posts[0]['seq'] as int),
      );
      expect(find.text('Enter sent'), findsOneWidget);
      await _close(tester, server);
    });

    testWidgets('a held frame request does not hold back input', (
      tester,
    ) async {
      final server = _Server();
      await _open(tester, server);
      expect(server.heldNow, 1);
      await tester.tapAt(tester.getCenter(_canvas));
      await tester.pump();
      expect(server.heldNow, 1);
      expect(server.applied.single['type'], 'click');
      await _close(tester, server);
    });
  });

  testWidgets(
    'a still page costs one held request, not a poll twice a second',
    (tester) async {
      final server = _Server();
      await _open(tester, server);
      final before = server.frameQueries.length;
      await tester.pump(const Duration(seconds: 7));
      expect(server.frameQueries.length, before);
      expect(server.frameQueries.last['wait_ms'], '8000');
      await tester.pump(const Duration(milliseconds: 1100));
      await tester.pump(const Duration(milliseconds: 1));
      expect(server.frameQueries.length, before + 1);
      await _close(tester, server);
    },
  );

  testWidgets('a server that answers "no change" at once is not hammered', (
    tester,
  ) async {
    var calls = 0;
    final loop = RemoteFrameLoop(
      fetch:
          ({
            String? etag,
            required int waitMs,
            String? quality,
            int? maxWidth,
            required Future<void> abort,
          }) async {
            calls++;
            return RemoteViewFrame(
              statusCode: calls == 1 ? 200 : 304,
              bytes: _png,
              etag: '"a"',
              features: const {'wait_ms'},
            );
          },
      onFrame: (_) {},
      onError: (_) => true,
    )..start();
    await tester.pump(const Duration(milliseconds: 1));
    for (var i = 0; i < 20; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
    loop.stop();
    expect(calls, inInclusiveRange(4, 7));
  });

  group('touch', () {
    testWidgets('double tap, press and hold, and drag send the right command', (
      tester,
    ) async {
      final server = _Server();
      await _open(tester, server);
      await _showKeys(tester);
      final r = tester.getRect(_canvas);
      final a = r.center + const Offset(-60, 20);
      final b = r.center + const Offset(70, -30);

      await _tapChip(tester, 'Double tap');
      expect(find.text(RemoteTouch.doubleTap.hint!), findsOneWidget);
      await tester.tapAt(a);
      await tester.pump(const Duration(milliseconds: 100));
      expect(server.applied.last['type'], 'dblclick');
      _expectAt(server.applied.last, _pageAt(tester, a));

      // One use, then back to a plain tap.
      await tester.tapAt(b);
      await tester.pump(const Duration(milliseconds: 100));
      expect(server.applied.last['type'], 'click');
      _expectAt(server.applied.last, _pageAt(tester, b));

      await tester.longPressAt(a);
      await tester.pump(const Duration(milliseconds: 100));
      expect(server.applied.last['type'], 'longpress');
      _expectAt(server.applied.last, _pageAt(tester, a));

      // Hold, then move: a drag without changing mode.
      final hold = await tester.startGesture(a);
      await tester.pump(const Duration(milliseconds: 600));
      await hold.moveTo(b);
      await tester.pump();
      await hold.up();
      await tester.pump(const Duration(milliseconds: 100));
      expect(server.applied.last['type'], 'drag');
      _expectAt(server.applied.last, _pageAt(tester, a));
      _expectAt(server.applied.last, _pageAt(tester, b), 'x2', 'y2');

      await _tapChip(tester, 'Drag');
      final count = server.applied.length;
      final slide = await tester.startGesture(a);
      await slide.moveBy(const Offset(40, 0));
      await tester.pump();
      await slide.moveTo(b);
      await tester.pump();
      await slide.up();
      await tester.pump(const Duration(milliseconds: 100));
      expect(server.applied, hasLength(count + 1));
      expect(server.applied.last['type'], 'drag');
      _expectAt(server.applied.last, _pageAt(tester, b), 'x2', 'y2');
      await _close(tester, server);
    });

    testWidgets('sliding a finger scrolls the page under it', (tester) async {
      final server = _Server();
      await _open(tester, server);
      final g = await tester.startGesture(tester.getCenter(_canvas));
      for (var i = 0; i < 10; i++) {
        await g.moveBy(const Offset(0, -12));
        await tester.pump(const Duration(milliseconds: 30));
      }
      await tester.pump(const Duration(milliseconds: 200));
      await g.up();
      await tester.pump(const Duration(milliseconds: 200));
      expect(server.applied.map((c) => c['type']).toSet(), {'scroll'});
      final total = server.applied.fold<num>(0, (s, c) => s + (c['dy'] as num));
      // 1280 page pixels across 400 on screen: 3.2 each. The first few pixels only start the gesture.
      expect(total, inInclusiveRange(80 * 3.2, 121 * 3.2));
      expect(server.applied.length, lessThanOrEqualTo(6));
      expect(server.applied.every((c) => c['dx'] == 0), isTrue);
      await _close(tester, server);
    });

    testWidgets('a tap after pinch zoom hits the enlarged spot', (
      tester,
    ) async {
      final server = _Server();
      await _open(tester, server);
      final c = tester.getCenter(_canvas);
      final one = await tester.startGesture(
        c + const Offset(-20, 0),
        pointer: 1,
      );
      final two = await tester.startGesture(
        c + const Offset(20, 0),
        pointer: 2,
      );
      for (var i = 0; i < 6; i++) {
        await one.moveBy(const Offset(-10, 0));
        await two.moveBy(const Offset(10, 0));
        await tester.pump();
      }
      await one.up();
      await two.up();
      await tester.pump(const Duration(milliseconds: 100));
      final picture = tester.getRect(find.byType(RemoteFrameImage));
      final view = tester.getRect(_canvas);
      expect(picture.width, greaterThan(view.width * 1.8));

      server.applied.clear();
      final at = view.center + const Offset(80, 40);
      await tester.tapAt(at);
      await tester.pump(const Duration(milliseconds: 100));
      _expectAt(
        server.applied.single,
        Offset(
          (at.dx - picture.left) / picture.width,
          (at.dy - picture.top) / picture.height,
        ),
      );

      await tester.tap(find.byTooltip('Show whole page'));
      await tester.pump();
      expect(
        tester.getRect(find.byType(RemoteFrameImage)).width,
        closeTo(view.width, .01),
      );
      await _close(tester, server);
    });

    test('zoomed picture moves first and passes the rest on to scrolling', () {
      final l = RemotePictureLayout(page: const Size(1280, 640))
        ..resize(const Size(400, 600), const Size(1280, 640));
      expect(l.rect, const Rect.fromLTWH(0, 200, 400, 200));
      expect(l.pan(const Offset(0, -30)), const Offset(0, -30));
      l.zoomTo(4, const Offset(200, 300));
      expect(l.rect.size, const Size(1600, 800));
      expect(l.toPage(const Offset(200, 300)), const Offset(.5, .5));
      expect(l.pan(const Offset(0, -150)), const Offset(0, -50));
      const spot = Offset(.37, .81);
      final back = l.toPage(l.toView(spot));
      expect(back.dx, closeTo(spot.dx, 1e-9));
      expect(back.dy, closeTo(spot.dy, 1e-9));
    });

    test(
      'rotation keeps the middle, and the field just tapped stays in sight',
      () {
        const page = Size(1280, 640);
        final l = RemotePictureLayout(page: page)
          ..resize(const Size(400, 600), page)
          ..zoomTo(4, const Offset(200, 300));
        l.resize(const Size(700, 300), page);
        expect(l.toPage(const Offset(350, 150)).dx, closeTo(.5, 1e-9));
        l.resize(const Size(400, 600), page);
        final low = l.toPage(const Offset(200, 580));
        l.resize(const Size(400, 250), page, keep: low); // phone keyboard opens
        expect(
          (Offset.zero & const Size(400, 250)).contains(l.toView(low)),
          isTrue,
        );
      },
    );
  });

  testWidgets('every page key, paste, clear and forward are offered and sent', (
    tester,
  ) async {
    final server = _Server();
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      SystemChannels.platform,
      (call) async =>
          call.method == 'Clipboard.getData' ? {'text': '123456'} : null,
    );
    addTearDown(
      () => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        SystemChannels.platform,
        null,
      ),
    );
    await _open(tester, server);
    const keys = {
      'Enter': 'Enter',
      'Tab': 'Tab',
      'Back-tab': 'Shift+Tab',
      'Backspace': 'Backspace',
      'Space': 'Space',
      'Left': 'ArrowLeft',
      'Up': 'ArrowUp',
      'Down': 'ArrowDown',
      'Right': 'ArrowRight',
      'Select all': 'Ctrl+A',
      'Undo': 'Ctrl+Z',
      'Esc': 'Escape',
      'Delete': 'Delete',
      'Line start': 'Home',
      'Line end': 'End',
      'Page up': 'PageUp',
      'Page down': 'PageDown',
    };
    for (final e in keys.entries) {
      await _tapChip(tester, e.key);
      await tester.pump();
      expect(server.applied.last, {'type': 'key', 'key': e.value});
    }
    await _tapChip(tester, 'Clear');
    await tester.pump();
    expect(server.applied.last, {'type': 'clear'});
    await _tapChip(tester, 'Paste');
    await tester.pump();
    expect(server.applied.last, {'type': 'paste', 'text': '123456'});
    expect(find.textContaining('123456'), findsNothing);
    await _fromMenu(tester, 'Page forward');
    await tester.pump();
    expect(server.applied.last, {'type': 'nav', 'action': 'forward'});
    await _close(tester, server);
  });

  testWidgets('an older server gets only old commands, one at a time', (
    tester,
  ) async {
    final server = _Server(modern: false);
    await _open(tester, server);
    for (final label in [
      'Double tap',
      'Press and hold',
      'Drag',
      'Back-tab',
      'Clear',
      'Select all',
      'Undo',
    ]) {
      expect(find.text(label), findsNothing, reason: label);
    }
    await tester.tap(find.byKey(const ValueKey('remote-view-menu')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));
    expect(find.text('Page back'), findsOneWidget);
    expect(find.text('Page forward'), findsNothing);
    expect(find.text('Picture quality'), findsNothing);
    await tester.tapAt(const Offset(4, 4)); // closes the menu
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));
    final g = await tester.startGesture(tester.getCenter(_canvas));
    await g.moveBy(const Offset(0, -40));
    await tester.pump(const Duration(milliseconds: 50));
    await g.moveBy(const Offset(0, -40));
    await tester.pump(const Duration(milliseconds: 200));
    await g.up();
    await tester.pump(const Duration(milliseconds: 100));
    await tester.tapAt(tester.getCenter(_canvas));
    await _showKeys(tester);
    await tester.tap(find.text('Tab'));
    await tester.pump(const Duration(milliseconds: 100));
    expect(server.posts.map((p) => p['type']).toSet(), {
      'wheel',
      'click',
      'key',
    });
    expect(server.posts.any((p) => p.containsKey('commands')), isFalse);
    expect(server.frameQueries.every((q) => q.isEmpty), isTrue);
    await _close(tester, server);
  });

  group('weak connection', () {
    testWidgets(
      'a lost reply is repeated with the same number and typed once',
      (tester) async {
        final server = _Server()..loseReplies = 1;
        await _open(tester, server);
        await tester.enterText(_box, 'once only');
        await tester.tap(_send);
        await tester.pump();
        expect(find.text('Reconnecting'), findsOneWidget);
        await tester.pump(const Duration(milliseconds: 350));
        await tester.pump();
        expect(server.posts, hasLength(2));
        expect(server.posts[1], server.posts[0]);
        expect(server.applied, hasLength(1));
        expect(find.text('Text sent'), findsOneWidget);
        expect(find.text('Good'), findsOneWidget);
        await _close(tester, server);
      },
    );

    testWidgets('a busy server is asked again', (tester) async {
      final server = _Server()..busyReplies = 2;
      await _open(tester, server);
      await _showKeys(tester);
      await tester.tap(find.text('Enter'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 350));
      await tester.pump(const Duration(milliseconds: 650));
      await tester.pump();
      expect(server.applied, hasLength(1));
      expect(find.byType(SnackBar), findsNothing);
      await _close(tester, server);
    });

    testWidgets('an older server is not repeated; the text comes back', (
      tester,
    ) async {
      final server = _Server(modern: false)..loseReplies = 1;
      await _open(tester, server);
      await tester.enterText(_box, 'try me');
      await tester.tap(_send);
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));
      expect(server.posts, hasLength(1));
      expect(_typed(tester), 'try me');
      expect(
        find.text('No reply. Look at the page before you try again.'),
        findsOneWidget,
      );
      await _close(tester, server);
    });

    testWidgets('a dropped picture stays on screen and the session goes on', (
      tester,
    ) async {
      final server = _Server();
      await _open(tester, server);
      await _showKeys(tester);
      server.dropFrames = true;
      await tester.tap(find.text('Enter')); // releases the held request
      await tester.pump(const Duration(milliseconds: 100));
      await tester.pump(const Duration(milliseconds: 10));
      await tester.pump(const Duration(milliseconds: 10));
      expect(find.text('Reconnecting'), findsOneWidget);
      expect(find.text('Connection interrupted. Retrying...'), findsOneWidget);
      expect(_canvas, findsOneWidget);
      server.dropFrames = false;
      await tester.pump(const Duration(seconds: 2));
      await tester.pump(const Duration(milliseconds: 10));
      expect(server.frameTags.last, '"v1"', reason: 'same session and tag');
      expect(find.text('Reconnecting'), findsNothing);
      expect(find.text('Connection interrupted. Retrying...'), findsNothing);
      await _close(tester, server);
    });

    test('words follow the measured round trip', () {
      final m = RemoteLinkMeter();
      expect(m.link, RemoteLink.connecting);
      m.add(const Duration(milliseconds: 350));
      expect(m.link, RemoteLink.good);
      m
        ..add(const Duration(milliseconds: 1500))
        ..add(const Duration(milliseconds: 1500));
      expect(m.link, RemoteLink.slow);
      for (var i = 0; i < 8; i++) {
        m.add(const Duration(seconds: 3));
      }
      expect(m.link, RemoteLink.verySlow);
      m.failed();
      expect(m.link, RemoteLink.lost);
    });
  });

  testWidgets('reading a code in the notification shade keeps the typed text', (
    tester,
  ) async {
    final server = _Server();
    await _open(tester, server);
    await tester.enterText(_box, '12');
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    await tester.pump();
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump();
    expect(_typed(tester), '12');
    expect(server.heldNow, 1);
    await _close(tester, server);
  });

  testWidgets('"I\'m done" waits until the last text has arrived', (
    tester,
  ) async {
    final server = _Server(oneWay: const Duration(milliseconds: 150));
    await _open(tester, server);
    await tester.enterText(_box, 'last field');
    await tester.tap(_send);
    await tester.pump(const Duration(milliseconds: 20));
    await tester.tap(find.text("I'm done"));
    await tester.pump(const Duration(milliseconds: 100));
    expect(server.resolved, isEmpty);
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pump(const Duration(milliseconds: 200));
    expect(server.applied.single['text'], 'last field');
    expect(server.resolved.single['status'], 'done');
    await _close(tester, server);
  });

  testWidgets('picture quality asks again at once, without the old tag', (
    tester,
  ) async {
    final server = _Server();
    await _open(tester, server);
    expect(server.frameQueries.last['q'], 'auto');
    await tester.tap(find.byKey(const ValueKey('remote-view-menu')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));
    await tester.tap(find.text('Fast'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 1));
    final i = server.frameQueries.lastIndexWhere((q) => q['q'] == 'low');
    expect(i, isNonNegative);
    expect(server.frameQueries[i]['w'], '720');
    expect(
      server.frameTags[server.frameQueries.indexWhere((q) => q['q'] == 'low')],
      isNull,
    );
    expect(_canvas, findsOneWidget);
    await tester.pump(const Duration(milliseconds: 400));
    await _close(tester, server);
  });

  testWidgets('rotation keeps text, zoom and session; full screen and back', (
    tester,
  ) async {
    final server = _Server();
    await _open(tester, server, theme: AppTheme.darkTheme);
    await tester.enterText(_box, 'half typed');
    await tester.tap(find.byTooltip('Zoom in'));
    await tester.pump();
    final held = server.frameQueries.length;

    tester.view.physicalSize = const Size(800, 360);
    await tester.pump();
    await tester.pump();
    expect(tester.takeException(), isNull);
    expect(_typed(tester), 'half typed');
    expect(find.byTooltip('Show whole page'), findsOneWidget);
    expect(tester.getRect(_canvas).height, greaterThan(250));
    expect(server.frameQueries, hasLength(held));

    await tester.tap(find.byTooltip('Full screen'));
    await tester.pump();
    expect(tester.getRect(_canvas), const Rect.fromLTWH(0, 0, 800, 360));
    expect(_box, findsNothing);
    await tester.tap(find.byTooltip('Show keyboard and keys'));
    await tester.pump();
    expect(_typed(tester), 'half typed');
    expect(tester.takeException(), isNull);

    await tester.binding.handlePopRoute();
    await tester.pump();
    expect(find.byType(RemoteViewScreen), findsOneWidget);
    expect(find.byTooltip('Full screen'), findsOneWidget);
    await _close(tester, server);
  });

  testWidgets('no overflow on small, large-text and keyboard-open screens', (
    tester,
  ) async {
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    for (final (size, scale, keyboard) in [
      (const Size(320, 640), 1.3, 0.0),
      (const Size(360, 740), 1.0, 320.0),
      (const Size(640, 320), 1.3, 0.0),
      (const Size(740, 360), 1.0, 190.0),
    ]) {
      tester.platformDispatcher.textScaleFactorTestValue = scale;
      final server = _Server();
      await _open(tester, server, size: size, theme: AppTheme.lightTheme);
      tester.view.viewInsets = FakeViewPadding(bottom: keyboard);
      await tester.pump();
      expect(tester.takeException(), isNull, reason: '$size $scale $keyboard');
      expect(_canvas, findsOneWidget);
      expect(_box, findsOneWidget);
      if (keyboard > 0) expect(find.text("I'm done"), findsNothing);
      await _close(tester, server);
      tester.view.resetViewInsets();
    }
  });

  testWidgets('the old picture stays until the next one is decoded', (
    tester,
  ) async {
    Widget app(Uint8List bytes) => Directionality(
      textDirection: TextDirection.ltr,
      child: RemoteFrameImage(bytes: bytes),
    );
    RawImage raw() => tester.widget<RawImage>(find.byType(RawImage));
    Future<void> decoded() => tester.runAsync(
      () => Future<void>.delayed(const Duration(milliseconds: 200)),
    );

    await tester.runAsync(() => tester.pumpWidget(app(_png)));
    await decoded();
    await tester.pump();
    final first = raw().image;
    expect(first, isNotNull);

    await tester.pumpWidget(app(Uint8List.fromList([1, 2, 3])));
    await decoded();
    await tester.pump();
    expect(raw().image, same(first), reason: 'a broken frame changes nothing');
    await tester.pumpWidget(const SizedBox());
  });

  test('long text is split without breaking a character', () {
    final text = '${'a' * 499}\u{1F600}${'b' * 10}';
    final parts = splitRemoteText(text);
    expect(parts.join(), text);
    expect(parts.map((p) => p.length), [499, 12]);
    expect(splitRemoteText(''), isEmpty);
  });

  test(
    'client sends wait, quality and width, and reads the feature list',
    () async {
      late Uri seen;
      final client = ApiClient(
        baseUrl: 'https://jobs.example.com',
        token: 't' * 40,
        httpClient: MockClient((req) async {
          seen = req.url;
          expect(req.headers['authorization'], 'Bearer ${'t' * 40}');
          return http.Response.bytes(
            _png,
            200,
            headers: {'x-remote-features': 'wait_ms, Batch', 'etag': '"a"'},
          );
        }),
      );
      final frame = await client.attentionViewFrame(
        3,
        waitMs: 8000,
        quality: 'low',
        maxWidth: 720,
      );
      expect(seen.queryParameters, {'wait_ms': '8000', 'q': 'low', 'w': '720'});
      expect(frame.features, {'wait_ms', 'batch'});
      await client.attentionViewFrame(3);
      expect(seen.hasQuery, isFalse);
    },
  );
}
