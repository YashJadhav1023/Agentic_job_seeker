import 'dart:async';
import 'dart:math' as math;
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../theme.dart';
import 'lucide_icon.dart';
import 'nextrole.dart';
import 'remote_frame_loop.dart';

/// What the next touch on the picture means. Scrolling and pinching work in every mode except [drag], where one
/// finger draws the drag.
enum RemoteTouch {
  tap('Tap', null),
  doubleTap('Double tap', 'Tap the picture once where you want a double tap.'),
  hold('Press and hold', 'Tap the picture where you want to press and hold.'),
  drag('Drag', 'Slide one finger from the start to the end of the drag.');

  const RemoteTouch(this.label, this.hint);
  final String label;

  /// Replaces the screen's own hint while this mode is on.
  final String? hint;
}

/// Shows frames without a blank between them. Decodes one at a time, skips frames that are already out of date, and
/// frees the previous picture, so page pictures never pile up in Flutter's image cache.
class RemoteFrameImage extends StatefulWidget {
  const RemoteFrameImage({super.key, required this.bytes});
  final Uint8List bytes;

  @override
  State<RemoteFrameImage> createState() => _RemoteFrameImageState();
}

class _RemoteFrameImageState extends State<RemoteFrameImage> {
  ui.Image? _image;
  bool _decoding = false;

  @override
  void initState() {
    super.initState();
    unawaited(_decode());
  }

  @override
  void didUpdateWidget(RemoteFrameImage old) {
    super.didUpdateWidget(old);
    if (!identical(old.bytes, widget.bytes)) unawaited(_decode());
  }

  Future<void> _decode() async {
    // The running decode picks up the newest bytes when it ends.
    if (_decoding) return;
    _decoding = true;
    Uint8List? done;
    while (mounted && !identical(done, widget.bytes)) {
      final bytes = done = widget.bytes;
      try {
        final codec = await ui.instantiateImageCodec(bytes);
        final ui.Image next;
        try {
          next = (await codec.getNextFrame()).image;
        } finally {
          codec.dispose();
        }
        if (!mounted) {
          next.dispose();
          return;
        }
        final old = _image;
        setState(() => _image = next);
        old?.dispose();
      } catch (_) {
        // A broken frame: keep the last good picture.
      }
    }
    _decoding = false;
  }

  @override
  void dispose() {
    _image?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => RawImage(
    image: _image,
    fit: BoxFit.fill,
    width: double.infinity,
    height: double.infinity,
    filterQuality: FilterQuality.medium,
  );
}

/// Where the page picture sits in the view. Zoom 1 shows the whole page; positions are 0..1 across the page.
class RemotePictureLayout {
  RemotePictureLayout({required this.page});

  static const minZoom = 1.0;
  static const maxZoom = 6.0;

  Size page;
  Size view = Size.zero;
  double zoom = 1;
  Offset _topLeft = Offset.zero;

  Size get _fit {
    if (view.isEmpty || page.isEmpty) return Size.zero;
    final k = math.min(view.width / page.width, view.height / page.height);
    return page * k;
  }

  Rect get rect => _topLeft & (_fit * zoom);

  /// Page pixels under one view pixel.
  double get pagePerView => rect.width <= 0 ? 0 : page.width / rect.width;

  bool contains(Offset p) => !rect.isEmpty && rect.contains(p);

  Offset toPage(Offset p) {
    final r = rect;
    if (r.isEmpty) return const Offset(.5, .5);
    return Offset(
      ((p.dx - r.left) / r.width).clamp(0.0, 1.0),
      ((p.dy - r.top) / r.height).clamp(0.0, 1.0),
    );
  }

  Offset toView(Offset n) {
    final r = rect;
    return Offset(r.left + n.dx * r.width, r.top + n.dy * r.height);
  }

  Offset _clamp(Offset p) {
    final s = _fit * zoom;
    double axis(double at, double size, double room) => size <= room
        ? (room - size) / 2
        : at.clamp(room - size, 0.0).toDouble();
    return Offset(
      axis(p.dx, s.width, view.width),
      axis(p.dy, s.height, view.height),
    );
  }

  /// Applies a new view or page size (rotation, keyboard). Keeps the same spot in the middle and [keep] in sight.
  void resize(Size newView, Size newPage, {Offset? keep}) {
    if (newView == view && newPage == page) return;
    final first = view.isEmpty;
    final centre = toPage(view.center(Offset.zero));
    final keepVisible =
        !first && keep != null && (Offset.zero & view).contains(toView(keep));
    view = newView;
    page = newPage;
    if (first) {
      _topLeft = _clamp(Offset.zero);
      return;
    }
    _topLeft = Offset.zero;
    _topLeft = _clamp(newView.center(Offset.zero) - toView(centre));
    if (keepVisible) {
      final at = toView(keep);
      final margin = math.min(48.0, newView.shortestSide / 4);
      final wanted = Offset(
        at.dx.clamp(margin, newView.width - margin),
        at.dy.clamp(margin, newView.height - margin),
      );
      _topLeft = _clamp(_topLeft + (wanted - at));
    }
  }

  void zoomTo(double value, Offset focal) {
    final next = value.clamp(minZoom, maxZoom).toDouble();
    final k = next / zoom;
    zoom = next;
    _topLeft = _clamp(focal - (focal - _topLeft) * k);
  }

  /// Moves the picture and returns the part of [delta] it could not use, which scrolls the page instead.
  Offset pan(Offset delta) {
    final wanted = _topLeft + delta;
    _topLeft = _clamp(wanted);
    return wanted - _topLeft;
  }
}

class _Mark {
  _Mark(this.at, this.touch);
  final Offset at;
  final RemoteTouch touch;
  bool seen = false;
  bool answered = false;
  Timer? timer;
}

/// The live picture: tap, hold, drag, scroll with a finger, pinch to zoom. Every touch is drawn at once, and its
/// dot stays until the server has it.
class RemoteCanvas extends StatefulWidget {
  const RemoteCanvas({
    super.key,
    required this.bytes,
    required this.page,
    required this.touch,
    required this.onTouch,
    required this.onScroll,
    this.onDrag,
    this.allowHold = false,
  });

  final Uint8List bytes;
  final Size page;
  final RemoteTouch touch;

  /// A tap, double tap or press at 0..1 page coordinates. Completes when the server has answered.
  final Future<void> Function(RemoteTouch touch, Offset at) onTouch;

  /// Scroll by page pixels at a page position.
  final void Function(Offset at, Offset pagePixels) onScroll;
  final Future<void> Function(Offset from, Offset to)? onDrag;

  /// Pressing the picture for a moment presses the page, and moving after that drags.
  final bool allowHold;

  @override
  State<RemoteCanvas> createState() => _RemoteCanvasState();
}

class _RemoteCanvasState extends State<RemoteCanvas> {
  static const _markTime = Duration(milliseconds: 450);
  static const _scrollEvery = Duration(milliseconds: 100);

  late final _layout = RemotePictureLayout(page: widget.page);
  final _marks = <_Mark>[];
  Offset? _lastTouch;
  double _zoomAtStart = 1;
  Offset? _dragFrom;
  Offset? _dragTo;
  Offset _scrollLeft = Offset.zero;
  Offset _scrollAt = Offset.zero;
  bool _scrolling = false;
  Timer? _scrollTimer;

  @override
  void dispose() {
    _scrollTimer?.cancel();
    for (final mark in _marks) {
      mark.timer?.cancel();
    }
    super.dispose();
  }

  void _mark(RemoteTouch touch, Offset at, Future<void> sent) {
    final mark = _Mark(at, touch);
    void settle() {
      if (mounted && mark.seen && mark.answered) {
        setState(() => _marks.remove(mark));
      }
    }

    mark.timer = Timer(_markTime, () {
      mark.seen = true;
      settle();
    });
    unawaited(
      sent.whenComplete(() {
        mark.answered = true;
        settle();
      }),
    );
    setState(() {
      _lastTouch = at;
      _marks.add(mark);
    });
  }

  void _tap(TapUpDetails d) {
    if (!_layout.contains(d.localPosition)) return;
    final at = _layout.toPage(d.localPosition);
    final touch = widget.touch == RemoteTouch.drag
        ? RemoteTouch.tap
        : widget.touch;
    if (touch == RemoteTouch.hold) HapticFeedback.mediumImpact();
    _mark(touch, at, widget.onTouch(touch, at));
  }

  void _holdStart(LongPressStartDetails d) {
    if (!_layout.contains(d.localPosition)) return;
    HapticFeedback.mediumImpact();
    setState(() => _dragFrom = _dragTo = _layout.toPage(d.localPosition));
  }

  void _holdMove(LongPressMoveUpdateDetails d) {
    if (_dragFrom == null) return;
    setState(() => _dragTo = _layout.toPage(d.localPosition));
  }

  void _holdEnd(LongPressEndDetails d) => _finishDrag(holdIfStill: true);

  void _finishDrag({bool holdIfStill = false}) {
    final from = _dragFrom;
    final to = _dragTo;
    setState(() => _dragFrom = _dragTo = null);
    if (from == null || to == null) return;
    final moved = (_layout.toView(to) - _layout.toView(from)).distance;
    final onDrag = widget.onDrag;
    if (moved > 12 && onDrag != null) {
      _mark(RemoteTouch.drag, to, onDrag(from, to));
    } else if (holdIfStill && moved <= 12) {
      _mark(RemoteTouch.hold, from, widget.onTouch(RemoteTouch.hold, from));
    }
  }

  bool get _dragMode =>
      widget.touch == RemoteTouch.drag && widget.onDrag != null;

  void _scaleStart(ScaleStartDetails d) {
    _zoomAtStart = _layout.zoom;
    _scrolling = false;
    if (_dragMode && d.pointerCount == 1) {
      final at = _layout.toPage(d.localFocalPoint);
      setState(() {
        _dragFrom = _dragTo = at;
      });
    }
  }

  void _scaleUpdate(ScaleUpdateDetails d) {
    if (d.pointerCount >= 2) {
      setState(() {
        _dragFrom = _dragTo = null;
        _layout.pan(d.focalPointDelta);
        _layout.zoomTo(_zoomAtStart * d.scale, d.localFocalPoint);
      });
      return;
    }
    if (_dragFrom != null) {
      setState(() => _dragTo = _layout.toPage(d.localFocalPoint));
      return;
    }
    if (_dragMode) return; // The finger left over from a pinch.
    late Offset rest;
    setState(() {
      rest = _layout.pan(d.focalPointDelta);
    });
    // One direction at a time, so a slightly slanted slide does not shake the page sideways.
    rest = rest.dx.abs() > rest.dy.abs()
        ? Offset(rest.dx, 0)
        : Offset(0, rest.dy);
    _scrolling = rest != Offset.zero;
    if (_scrolling) {
      _scrollAt = _layout.toPage(d.localFocalPoint);
      _addScroll(-rest * _layout.pagePerView);
    }
  }

  void _scaleEnd(ScaleEndDetails d) {
    if (_dragFrom != null) {
      _finishDrag();
      return;
    }
    if (_scrolling) {
      final v = d.velocity.pixelsPerSecond;
      if (v.dy.abs() > 300 && v.dy.abs() > v.dx.abs()) {
        final fling = (-v.dy * .25 * _layout.pagePerView).clamp(
          -1500.0,
          1500.0,
        );
        _addScroll(Offset(0, fling));
      }
    }
    _scrolling = false;
  }

  void _addScroll(Offset pagePixels) {
    _scrollLeft += pagePixels;
    if (_scrollTimer?.isActive ?? false) return;
    _flushScroll();
  }

  void _flushScroll() {
    if (_scrollLeft.distance < 3) return;
    final send = _scrollLeft;
    _scrollLeft = Offset.zero;
    widget.onScroll(_scrollAt, send);
    _scrollTimer = Timer(_scrollEvery, () {
      if (mounted) _flushScroll();
    });
  }

  void _zoomBy(double k) => setState(() {
    final last = _lastTouch;
    final centre = _layout.view.center(Offset.zero);
    final focal = last == null ? centre : _layout.toView(last);
    _layout.zoomTo(
      _layout.zoom * k,
      (Offset.zero & _layout.view).contains(focal) ? focal : centre,
    );
  });

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) {
      final view = constraints.biggest;
      _layout.resize(view, widget.page, keep: _lastTouch);
      final rect = _layout.rect;
      final from = _dragFrom;
      final to = _dragTo;
      return Stack(
        clipBehavior: Clip.hardEdge,
        fit: StackFit.expand,
        children: [
          Semantics(
            label: 'Live page',
            hint:
                widget.touch.hint ??
                'Tap to click, slide to scroll, pinch to zoom',
            child: GestureDetector(
              key: const ValueKey('remote-view-canvas'),
              behavior: HitTestBehavior.opaque,
              onTapUp: _tap,
              onLongPressStart: widget.allowHold ? _holdStart : null,
              onLongPressMoveUpdate: widget.allowHold ? _holdMove : null,
              onLongPressEnd: widget.allowHold ? _holdEnd : null,
              onScaleStart: _scaleStart,
              onScaleUpdate: _scaleUpdate,
              onScaleEnd: _scaleEnd,
              child: ClipRect(
                child: Stack(
                  children: [
                    Positioned.fromRect(
                      rect: rect,
                      child: RemoteFrameImage(bytes: widget.bytes),
                    ),
                    if (from != null && to != null)
                      Positioned.fill(
                        child: CustomPaint(
                          painter: _DragPainter(
                            _layout.toView(from),
                            _layout.toView(to),
                          ),
                        ),
                      ),
                    for (final mark in _marks)
                      Positioned(
                        key: ObjectKey(mark),
                        left: _layout.toView(mark.at).dx - 28,
                        top: _layout.toView(mark.at).dy - 28,
                        child: IgnorePointer(
                          child: _TouchMark(touch: mark.touch),
                        ),
                      ),
                  ],
                ),
              ),
            ),
          ),
          if (view.height >= 120)
            Positioned(
              right: 8,
              bottom: 8,
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  if (_layout.zoom > 1.01) ...[
                    _CanvasButton(
                      tooltip: 'Show whole page',
                      icon: Icons.zoom_out_map_rounded,
                      onTap: () => setState(
                        () => _layout.zoomTo(1, view.center(Offset.zero)),
                      ),
                    ),
                    const SizedBox(width: 6),
                  ],
                  _CanvasButton(
                    tooltip: 'Zoom in',
                    icon: Icons.add_rounded,
                    onTap: _layout.zoom < RemotePictureLayout.maxZoom
                        ? () => _zoomBy(1.6)
                        : null,
                  ),
                ],
              ),
            ),
        ],
      );
    },
  );
}

class _DragPainter extends CustomPainter {
  _DragPainter(this.from, this.to);
  final Offset from;
  final Offset to;

  @override
  void paint(Canvas canvas, Size size) {
    void line(Color color, double width) {
      final p = Paint()
        ..color = color
        ..strokeWidth = width
        ..strokeCap = StrokeCap.round;
      canvas.drawLine(from, to, p);
    }

    line(Colors.white, 7);
    line(AppTheme.primary, 4);
    for (final (at, radius) in [(from, 7.0), (to, 12.0)]) {
      canvas.drawCircle(at, radius + 2, Paint()..color = Colors.white);
      canvas.drawCircle(at, radius, Paint()..color = AppTheme.primary);
    }
  }

  @override
  bool shouldRepaint(_DragPainter old) => old.from != from || old.to != to;
}

class _TouchMark extends StatelessWidget {
  const _TouchMark({required this.touch});
  final RemoteTouch touch;

  @override
  Widget build(BuildContext context) {
    final still = MediaQuery.disableAnimationsOf(context);
    return SizedBox.square(
      dimension: 56,
      child: TweenAnimationBuilder<double>(
        tween: Tween(begin: still ? 1 : 0, end: 1),
        duration: Duration(milliseconds: still ? 0 : 320),
        curve: Curves.easeOut,
        builder: (_, t, child) => Stack(
          alignment: Alignment.center,
          children: [
            Container(
              width: 20 + 36 * t,
              height: 20 + 36 * t,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: AppTheme.primary.withValues(alpha: .3 * (1 - t)),
                border: Border.all(
                  color: AppTheme.primary.withValues(alpha: 1 - .6 * t),
                  width: 2,
                ),
              ),
            ),
            child!,
          ],
        ),
        child: Container(
          width: touch == RemoteTouch.tap ? 18 : 24,
          height: touch == RemoteTouch.tap ? 18 : 24,
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            color: AppTheme.primary,
            border: Border.all(color: Colors.white, width: 2.5),
          ),
        ),
      ),
    );
  }
}

/// Short note drawn over the picture.
class RemoteBubble extends StatelessWidget {
  const RemoteBubble({super.key, required this.text, this.icon});
  final String text;
  final IconData? icon;

  @override
  Widget build(BuildContext context) => Semantics(
    liveRegion: true,
    child: Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
      decoration: BoxDecoration(
        color: const Color(0xE6101319),
        borderRadius: BorderRadius.circular(14),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (icon != null) ...[
            Icon(icon, size: 16, color: Colors.white),
            const SizedBox(width: 7),
          ],
          Flexible(
            child: Text(
              text,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                color: Colors.white,
                fontSize: 12.5,
                height: 1.3,
                fontWeight: FontWeight.w600,
              ),
            ),
          ),
        ],
      ),
    ),
  );
}

class _CanvasButton extends StatelessWidget {
  const _CanvasButton({
    required this.tooltip,
    required this.icon,
    required this.onTap,
  });
  final String tooltip;
  final IconData icon;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => IconButton(
    tooltip: tooltip,
    onPressed: onTap,
    style: IconButton.styleFrom(
      backgroundColor: const Color(0xE6101319),
      disabledBackgroundColor: const Color(0x80101319),
      foregroundColor: Colors.white,
      disabledForegroundColor: Colors.white38,
      fixedSize: const Size.square(48),
    ),
    icon: Icon(icon, size: 21),
  );
}

/// Buttons over the picture in full screen.
class RemoteFullScreenButtons extends StatelessWidget {
  const RemoteFullScreenButtons({
    super.key,
    required this.controlsShown,
    required this.onControls,
    required this.onExit,
  });
  final bool controlsShown;
  final VoidCallback onControls;
  final VoidCallback onExit;

  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      _CanvasButton(
        tooltip: controlsShown
            ? 'Hide keyboard and keys'
            : 'Show keyboard and keys',
        icon: controlsShown
            ? Icons.keyboard_hide_rounded
            : Icons.keyboard_rounded,
        onTap: onControls,
      ),
      const SizedBox(width: 6),
      _CanvasButton(
        tooltip: 'Exit full screen',
        icon: Icons.fullscreen_exit_rounded,
        onTap: onExit,
      ),
    ],
  );
}

/// Connection quality in words, with a colour that is never the only sign.
class RemoteLinkPill extends StatelessWidget {
  const RemoteLinkPill({super.key, required this.link});
  final RemoteLink link;

  @override
  Widget build(BuildContext context) {
    final (tone, icon) = switch (link) {
      RemoteLink.good => (NrTone.success, 'wifi'),
      RemoteLink.connecting => (NrTone.neutral, 'wifi'),
      RemoteLink.slow || RemoteLink.verySlow => (NrTone.needsYou, 'wifi'),
      RemoteLink.lost => (NrTone.danger, 'wifi-off'),
    };
    return Semantics(
      liveRegion: true,
      label: 'Connection: ${link.label}',
      excludeSemantics: true,
      child: NrStatusPill(link.label, tone: tone, icon: icon),
    );
  }
}

/// Back, forward, reload, connection, picture quality and full screen.
class RemoteBrowserBar extends StatelessWidget {
  const RemoteBrowserBar({
    super.key,
    required this.link,
    required this.features,
    required this.quality,
    required this.onQuality,
    required this.onNav,
    required this.onFullScreen,
  });

  final RemoteLink link;
  final RemoteFeatures features;
  final RemoteQuality quality;
  final ValueChanged<RemoteQuality> onQuality;

  /// `back`, `forward` or `reload`; null while the page cannot take it.
  final ValueChanged<String>? onNav;
  final VoidCallback? onFullScreen;

  static const _qualityText = {
    RemoteQuality.auto: ('Automatic', 'Follows your connection'),
    RemoteQuality.high: ('Sharp', 'Easier to read, uses more data'),
    RemoteQuality.low: ('Fast', 'Smaller picture, uses less data'),
  };

  @override
  Widget build(BuildContext context) {
    final nav = onNav;
    Widget button(String tooltip, String icon, String action) => IconButton(
      tooltip: tooltip,
      icon: LucideIcon(
        icon,
        size: 20,
        color: nav == null
            ? AppTheme.textMutedOf(context).withValues(alpha: .5)
            : AppTheme.textOf(context),
      ),
      onPressed: nav == null ? null : () => nav(action),
    );
    final pill = RemoteLinkPill(link: link);
    Widget bar(bool ownLine) => Row(
      children: [
        button('Page back', 'arrow-left', 'back'),
        if (features.forward) button('Page forward', 'arrow-right', 'forward'),
        button('Reload page', 'refresh-cw', 'reload'),
        const SizedBox(width: 4),
        Expanded(
          child: ownLine
              ? const SizedBox()
              : Align(alignment: Alignment.centerLeft, child: pill),
        ),
        if (features.quality)
          PopupMenuButton<RemoteQuality>(
            tooltip: 'Picture quality',
            icon: LucideIcon(
              'sliders-horizontal',
              size: 20,
              color: AppTheme.textOf(context),
            ),
            initialValue: quality,
            onSelected: onQuality,
            itemBuilder: (_) => [
              for (final q in RemoteQuality.values)
                PopupMenuItem(
                  value: q,
                  child: ListTile(
                    contentPadding: EdgeInsets.zero,
                    title: Text(_qualityText[q]!.$1),
                    subtitle: Text(_qualityText[q]!.$2),
                    trailing: q == quality
                        ? const Icon(Icons.check_rounded, size: 20)
                        : null,
                  ),
                ),
            ],
          ),
        IconButton(
          tooltip: 'Full screen',
          icon: const Icon(Icons.fullscreen_rounded, size: 23),
          onPressed: onFullScreen,
        ),
      ],
    );
    return LayoutBuilder(
      builder: (context, constraints) {
        final buttons =
            3 + (features.forward ? 1 : 0) + (features.quality ? 1 : 0);
        final need =
            buttons * 48 + 12 + MediaQuery.textScalerOf(context).scale(84);
        if (constraints.maxWidth >= need) return bar(false);
        return Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            bar(true),
            Padding(
              padding: const EdgeInsets.fromLTRB(10, 0, 10, 6),
              child: pill,
            ),
          ],
        );
      },
    );
  }
}

/// Touch modes and page keys. One sideways-scrolling line each, or wrapped when [wrap] is set (landscape panel).
class RemoteKeyPanel extends StatelessWidget {
  const RemoteKeyPanel({
    super.key,
    required this.enabled,
    required this.features,
    required this.touch,
    required this.onTouchMode,
    required this.onKey,
    required this.onPaste,
    required this.onClear,
    required this.onScroll,
    this.showTouch = true,
    this.wrap = false,
  });

  final bool enabled;
  final RemoteFeatures features;
  final RemoteTouch touch;
  final ValueChanged<RemoteTouch> onTouchMode;

  /// Protocol key name and the words shown to the owner.
  final void Function(String key, String label) onKey;
  final VoidCallback onPaste;
  final VoidCallback onClear;

  /// -1 up, 1 down.
  final ValueChanged<int> onScroll;
  final bool showTouch;
  final bool wrap;

  Widget _line(List<Widget> children) => wrap
      ? Wrap(
          spacing: 6,
          children: [
            // Very large text must shrink rather than leave the narrow panel.
            for (final child in children)
              FittedBox(fit: BoxFit.scaleDown, child: child),
          ],
        )
      : SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: Row(
            children: [
              for (final child in children)
                Padding(padding: const EdgeInsets.only(right: 6), child: child),
            ],
          ),
        );

  @override
  Widget build(BuildContext context) {
    Widget chip(String label, VoidCallback onTap) =>
        ActionChip(label: Text(label), onPressed: enabled ? onTap : null);
    Widget key(String label, [String? name]) =>
        chip(label, () => onKey(name ?? label, label));

    Widget pad(String tooltip, String icon, VoidCallback onTap) => Opacity(
      opacity: enabled ? 1 : .4,
      child: NrIconButton(
        tooltip: tooltip,
        icon: icon,
        onPressed: enabled ? onTap : null,
      ),
    );

    final modes = [
      RemoteTouch.tap,
      if (features.doubleTap) RemoteTouch.doubleTap,
      if (features.longPress) RemoteTouch.hold,
      if (features.drag) RemoteTouch.drag,
    ];
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (showTouch && modes.length > 1)
          _line([
            for (final mode in modes)
              NrChip(
                label: mode.label,
                selected: touch == mode,
                onTap: enabled ? () => onTouchMode(mode) : null,
              ),
          ]),
        _line([
          pad('Scroll up', 'chevron-up', () => onScroll(-1)),
          pad('Scroll down', 'chevron-down', () => onScroll(1)),
          key('Enter'),
          key('Tab'),
          if (features.comboKeys) key('Back-tab', 'Shift+Tab'),
          key('Backspace'),
          if (features.clear) chip('Clear', onClear),
          chip('Paste', onPaste),
          key('Space'),
          key('Left', 'ArrowLeft'),
          key('Up', 'ArrowUp'),
          key('Down', 'ArrowDown'),
          key('Right', 'ArrowRight'),
          if (features.comboKeys) ...[
            key('Select all', 'Ctrl+A'),
            key('Undo', 'Ctrl+Z'),
          ],
          key('Esc', 'Escape'),
          key('Delete'),
          key('Line start', 'Home'),
          key('Line end', 'End'),
          key('Page up', 'PageUp'),
          key('Page down', 'PageDown'),
        ]),
      ],
    );
  }
}

/// Local typing box. Masked until the owner shows it; nothing typed is stored, suggested or learned.
class RemoteTypeBox extends StatelessWidget {
  const RemoteTypeBox({
    super.key,
    required this.controller,
    required this.enabled,
    required this.obscure,
    required this.onObscure,
    required this.onSend,
  });

  final TextEditingController controller;
  final bool enabled;
  final bool obscure;
  final ValueChanged<bool> onObscure;
  final VoidCallback onSend;

  @override
  Widget build(BuildContext context) => Row(
    children: [
      Expanded(
        child: TextField(
          key: const ValueKey('remote-view-text-input'),
          controller: controller,
          enabled: enabled,
          obscureText: obscure,
          autocorrect: false,
          enableSuggestions: false,
          enableIMEPersonalizedLearning: false,
          textInputAction: TextInputAction.send,
          // Keeps the phone keyboard open for the next field.
          onEditingComplete: () {},
          onSubmitted: (_) => onSend(),
          decoration: InputDecoration(
            hintText: 'Tap a field, then type here',
            suffixIcon: IconButton(
              tooltip: obscure ? 'Show text' : 'Hide text',
              icon: Icon(
                obscure
                    ? Icons.visibility_outlined
                    : Icons.visibility_off_outlined,
                size: 20,
              ),
              onPressed: () => onObscure(!obscure),
            ),
          ),
        ),
      ),
      const SizedBox(width: 8),
      FilledButton(
        key: const ValueKey('remote-view-send'),
        style: FilledButton.styleFrom(
          backgroundColor: AppTheme.primarySoftOf(context),
          foregroundColor: AppTheme.primaryTextOf(context),
        ),
        onPressed: enabled ? onSend : null,
        child: const Text('Send'),
      ),
    ],
  );
}

/// Skip and "I'm done". Stacked when there is no room side by side.
class RemoteFinishRow extends StatelessWidget {
  const RemoteFinishRow({
    super.key,
    required this.busy,
    required this.onDone,
    required this.onSkip,
  });

  final bool busy;
  final VoidCallback onDone;
  final VoidCallback onSkip;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) {
      final skip = OutlinedButton(
        onPressed: busy ? null : onSkip,
        child: const Text(
          'Skip job',
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
        ),
      );
      final done = FilledButton.icon(
        key: const ValueKey('remote-view-done'),
        icon: busy
            ? const SizedBox.square(
                dimension: 18,
                child: CircularProgressIndicator(strokeWidth: 2.2),
              )
            : const LucideIcon('check', size: 19, color: Colors.white),
        label: const Text(
          "I'm done",
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
        ),
        onPressed: busy ? null : onDone,
      );
      if (constraints.maxWidth < 310 ||
          MediaQuery.textScalerOf(context).scale(1) > 1.3) {
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [done, const SizedBox(height: 8), skip],
        );
      }
      return Row(
        children: [
          Expanded(child: skip),
          const SizedBox(width: 8),
          Expanded(flex: 2, child: done),
        ],
      );
    },
  );
}
