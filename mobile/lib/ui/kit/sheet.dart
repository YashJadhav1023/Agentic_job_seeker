import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../theme.dart';
import '../widgets/nr_kit.dart'
    show NrButton, NrButtonKind, NrIconButton, NrPair, nrVeryLargeText;

/// Text typed into sheets, kept until it was accepted or dropped. Only in the
/// memory of the app, never on the phone. Call [clear] on disconnect.
abstract final class NrDrafts {
  static final _texts = <String, String>{};

  static String? read(String key) => _texts[key];
  static void keep(String key, String text) =>
      text.trim().isEmpty ? _texts.remove(key) : _texts[key] = text;

  /// After the server accepted the text.
  static void drop(String key) => _texts.remove(key);
  static void clear() => _texts.clear();
}

/// The typed text of a sheet. Closing the sheet asks once whether to keep it.
class NrDraft {
  const NrDraft({
    required this.id,
    required this.controller,
    this.initial = '',
  });

  /// Names the text, such as `reply:42`.
  final String id;
  final TextEditingController controller;

  /// What stands in the field without the owner: a saved value, a suggestion.
  final String initial;
}

/// Turns the movement of the page behind a sheet off, for a phone that is too
/// slow for it. The shell sets it.
class NrDepthScope extends InheritedWidget {
  const NrDepthScope({super.key, required this.enabled, required super.child});
  final bool enabled;

  static bool of(BuildContext context) =>
      !nrStill(context) &&
      (context.dependOnInheritedWidgetOfExactType<NrDepthScope>()?.enabled ??
          true);

  @override
  bool updateShouldNotify(NrDepthScope old) => old.enabled != enabled;
}

/// Bottom sheet: handle, title and Close, a part that scrolls and a pinned
/// [footer]. Open it with [showNrSheet]. It closes with a swipe down from
/// anywhere, with back, with a tap outside and with Close.
class NrSheet extends StatefulWidget {
  const NrSheet({
    super.key,
    required this.title,
    required this.child,
    this.subtitle,
    this.footer,
    this.footerNote,
    this.onClose,
    this.card = true,
    this.bodyPadding,
    this.draft,
    this.panel,
  });

  final String title;

  /// One short line. Moves into the scrolling part with very large text.
  final String? subtitle;
  final Widget child;

  /// Only the main button, and under it the second one.
  final Widget? footer;

  /// Lines above [footer]: the warning, where an answer is saved. Moves into
  /// the scrolling part with very large text.
  final Widget? footerNote;

  /// Defaults to leaving the sheet.
  final VoidCallback? onClose;

  /// Kept for old calls. The sheet itself is the surface now.
  final bool card;
  final EdgeInsets? bodyPadding;

  /// Text that is typed in this sheet.
  final NrDraft? draft;

  /// Coloured top with facts, under the title, as on a job.
  final Widget? panel;

  @override
  State<NrSheet> createState() => _NrSheetState();
}

class _NrSheetState extends State<NrSheet> {
  bool _asking = false;

  TextEditingController? get _text => widget.draft?.controller;
  bool get _typed {
    final draft = widget.draft;
    if (draft == null) return false;
    final text = draft.controller.text.trim();
    return text.isNotEmpty && text != draft.initial.trim();
  }

  @override
  void initState() {
    super.initState();
    final draft = widget.draft;
    if (draft == null) return;
    final kept = NrDrafts.read(draft.id);
    if (kept != null && draft.controller.text.trim() == draft.initial.trim()) {
      draft.controller.value = TextEditingValue(
        text: kept,
        selection: TextSelection.collapsed(offset: kept.length),
      );
    }
    draft.controller.addListener(_changed);
  }

  void _changed() {
    // Kept with every letter, so nothing is lost when the page below changes.
    final draft = widget.draft!;
    if (_typed) {
      NrDrafts.keep(draft.id, draft.controller.text);
    } else {
      NrDrafts.drop(draft.id);
    }
    if (mounted) setState(() => _asking = false);
  }

  @override
  void dispose() {
    _text?.removeListener(_changed);
    super.dispose();
  }

  void _close() {
    final close = widget.onClose;
    if (close != null && !_typed) return close();
    Navigator.of(context).maybePop();
  }

  void _leave({required bool keep}) {
    final draft = widget.draft!;
    if (!keep) {
      _text!.removeListener(_changed);
      NrDrafts.drop(draft.id);
    }
    final close = widget.onClose;
    close == null ? Navigator.of(context).pop() : close();
  }

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final media = MediaQuery.of(context);
    final keyboard = media.viewInsets.bottom;
    final inset = media.padding.bottom;
    final small = NrType.small.style(color: c.text2);
    final veryLarge = nrVeryLargeText(context);
    final note = widget.footerNote;
    final subtitle = widget.subtitle;
    final edge =
        widget.bodyPadding ?? const EdgeInsets.fromLTRB(s16, s4, s16, s16);
    final body = SingleChildScrollView(
      controller: _SheetMotion.maybeOf(context)?.scroll,
      physics: const ClampingScrollPhysics(),
      padding: edge,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (veryLarge && subtitle != null)
            Padding(
              padding: EdgeInsets.fromLTRB(
                math.max(0, s16 - edge.left),
                0,
                math.max(0, s16 - edge.right),
                s16,
              ),
              child: Text(subtitle, style: small),
            ),
          // A list in here scrolls with the sheet, not by itself.
          PrimaryScrollController.none(child: widget.child),
          if (veryLarge && note != null) ...[const SizedBox(height: s16), note],
        ],
      ),
    );
    final words = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Semantics(
          header: true,
          child: Text(widget.title, style: NrType.title.style(color: c.text)),
        ),
        if (subtitle != null && !veryLarge)
          Text(subtitle, style: NrType.text.style(color: c.text2)),
      ],
    );
    // A very long title must leave room for the rest: it scrolls by itself.
    final longTitle = widget.title.length + (subtitle?.length ?? 0) > 100;
    final head = Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        ExcludeSemantics(
          child: SizedBox(
            height: 20,
            child: Center(
              child: DecoratedBox(
                decoration: ShapeDecoration(
                  color: c.controlEdge,
                  shape: const StadiumBorder(),
                ),
                child: const SizedBox(width: s32, height: s4),
              ),
            ),
          ),
        ),
        Padding(
          padding: const EdgeInsetsDirectional.fromSTEB(s16, 0, s4, s8),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.only(top: s12),
                  child: longTitle
                      ? ConstrainedBox(
                          constraints: BoxConstraints(
                            maxHeight: media.size.height * .25,
                          ),
                          child: SingleChildScrollView(child: words),
                        )
                      : words,
                ),
              ),
              NrIconButton(icon: 'x', tooltip: 'Close', onPressed: _close),
            ],
          ),
        ),
        ?widget.panel,
      ],
    );
    final Widget? foot = _asking
        ? _KeepText(
            onKeep: () => _leave(keep: true),
            onDrop: () => _leave(keep: false),
          )
        : widget.footer;
    return PopScope(
      canPop: !_typed || _asking,
      onPopInvokedWithResult: (left, _) {
        if (left) return;
        HapticFeedback.lightImpact();
        setState(() => _asking = true);
      },
      child: DecoratedBox(
        decoration: ShapeDecoration(
          color: c.card,
          shape: nrShapeOf(
            const BorderRadius.vertical(top: Radius.circular(NrRadius.sheet)),
          ),
          shadows: [
            if (c.sheetShadow.a > 0)
              BoxShadow(
                color: c.sheetShadow,
                offset: const Offset(0, -8),
                blurRadius: 32,
              ),
          ],
        ),
        child: ClipRSuperellipse(
          borderRadius: const BorderRadius.vertical(
            top: Radius.circular(NrRadius.sheet),
          ),
          child: Material(
            type: MaterialType.transparency,
            // The surface also fills the space behind the keyboard.
            child: Padding(
              padding: EdgeInsets.only(bottom: keyboard),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  _SheetHandle(
                    child: widget.panel == null
                        ? head
                        : ColoredBox(color: c.panel, child: head),
                  ),
                  Flexible(child: body),
                  if (foot == null)
                    SizedBox(height: inset)
                  else
                    DecoratedBox(
                      decoration: BoxDecoration(
                        border: Border(top: BorderSide(color: c.hairline)),
                      ),
                      child: Padding(
                        padding: EdgeInsets.fromLTRB(
                          s16,
                          s12,
                          s16,
                          s12 + inset,
                        ),
                        // Whatever stands here, the text above keeps its room.
                        child: ConstrainedBox(
                          constraints: BoxConstraints(
                            maxHeight:
                                (media.size.height - keyboard) *
                                (veryLarge ? .4 : .6),
                          ),
                          child: SingleChildScrollView(
                            primary: false,
                            child: Column(
                              mainAxisSize: MainAxisSize.min,
                              crossAxisAlignment: CrossAxisAlignment.stretch,
                              children: [
                                if (note != null && !veryLarge && !_asking) ...[
                                  note,
                                  const SizedBox(height: s12),
                                ],
                                foot,
                              ],
                            ),
                          ),
                        ),
                      ),
                    ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// One line in the place of the footer, before typed text goes out of sight.
class _KeepText extends StatelessWidget {
  const _KeepText({required this.onKeep, required this.onDrop});
  final VoidCallback onKeep;
  final VoidCallback onDrop;

  @override
  Widget build(BuildContext context) => Column(
    mainAxisSize: MainAxisSize.min,
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Semantics(
        liveRegion: true,
        child: Text(
          'Keep what you typed for next time?',
          style: NrType.text.style(
            strong: true,
            color: NrColors.of(context).text,
          ),
        ),
      ),
      const SizedBox(height: s12),
      NrPair(
        NrButton(
          key: const ValueKey('draft-drop'),
          label: 'Drop it',
          kind: NrButtonKind.outlined,
          onPressed: onDrop,
        ),
        NrButton(
          key: const ValueKey('draft-keep'),
          label: 'Keep it',
          onPressed: onKeep,
        ),
      ),
    ],
  );
}

/// Opens [builder], normally an [NrSheet], over the whole app. The page behind
/// it is set back while it is open, tied to the finger.
Future<T?> showNrSheet<T>(
  BuildContext context, {
  required WidgetBuilder builder,
  bool isDismissible = true,
}) {
  final navigator = Navigator.of(context, rootNavigator: true);
  return navigator.push(
    NrSheetRoute<T>(
      builder: builder,
      isDismissible: isDismissible,
      themes: InheritedTheme.capture(from: context, to: navigator.context),
      barrierColor: NrColors.of(context).scrim,
      barrierLabel: MaterialLocalizations.of(context).modalBarrierDismissLabel,
      still: nrStill(context),
    ),
  );
}

/// The route of a sheet. 1 is open and 0 is closed; everything that moves it
/// (finger, spring, back swipe) moves this one value.
class NrSheetRoute<T> extends PopupRoute<T> {
  NrSheetRoute({
    required this.builder,
    required this.isDismissible,
    required this.themes,
    required this.barrierColor,
    required this.barrierLabel,
    required this.still,
  });
  final WidgetBuilder builder;
  final bool isDismissible;
  final CapturedThemes themes;

  /// Reduced motion: a fade of 100 ms and no movement.
  final bool still;
  final _box = GlobalKey();

  @override
  final Color barrierColor;
  @override
  final String barrierLabel;
  @override
  bool get barrierDismissible => isDismissible;
  @override
  Curve get barrierCurve => Curves.linear;
  @override
  Duration get transitionDuration => const Duration(milliseconds: 100);

  @override
  Simulation? createSimulation({required bool forward}) => still
      ? null
      : NrSpring.simulation(
          forward ? NrSpring.sheetIn : NrSpring.sheetOut,
          controller!.value,
          forward ? 1 : 0,
          controller!.velocity,
        );

  double get _height {
    final box = _box.currentContext?.findRenderObject();
    return box is RenderBox && box.hasSize && box.size.height > 0
        ? box.size.height
        : 1;
  }

  // The finger.

  /// Not wholly open.
  bool get _moved => (controller?.value ?? 1) < 1;
  bool get _moving => controller?.isAnimating ?? false;

  void _hold() => controller!.stop();

  void _dragBy(double dy) =>
      controller!.value = (controller!.value - dy / _height).clamp(0.0, 1.0);

  /// [speed] in dp per second, downwards.
  void _letGo(double speed) {
    if (!isCurrent) return;
    final away = speed > 700 || (speed > -200 && controller!.value < .6);
    if (!away) return _settle(speed);
    if (popDisposition == RoutePopDisposition.doNotPop) {
      // Something typed: the sheet comes back and asks.
      _settle(0);
      navigator?.maybePop();
      return;
    }
    if (still) {
      navigator?.pop();
      return;
    }
    // Runs as a forward animation, so that the sheet can be caught again. Once
    // it is nearly gone it is popped, and the page below is free at once.
    final motion = controller!;
    void nearlyGone() {
      if (motion.value > .35) return;
      motion.removeListener(nearlyGone);
      if (isCurrent) navigator?.pop();
    }

    _falling?.call();
    _falling = () => motion.removeListener(nearlyGone);
    motion.addListener(nearlyGone);
    NrSpring.run(
      motion,
      0,
      spring: NrSpring.sheetOut,
      velocity: -math.max(speed, 300) / _height,
    );
    nearlyGone();
  }

  VoidCallback? _falling;

  void _caught() {
    _falling?.call();
    _falling = null;
    _hold();
  }

  void _settle(double speed) => NrSpring.run(
    controller!,
    1,
    spring: NrSpring.snap,
    velocity: -speed / _height,
    still: still,
  );

  // The back swipe of Android 14 and newer.

  @override
  void handleStartBackGesture({double progress = 0}) => _hold();

  @override
  void handleUpdateBackGestureProgress({required double progress}) {
    if (!isCurrent || still) return;
    // The sheet gives way a little. The rest happens when the finger lets go.
    controller!.value = 1 - Curves.easeOut.transform(1 - progress) * .18;
  }

  @override
  void handleCancelBackGesture() {
    if (isCurrent) _settle(0);
  }

  @override
  void handleCommitBackGesture() {
    if (isCurrent) navigator?.pop();
  }

  @override
  void dispose() {
    _falling?.call();
    super.dispose();
  }

  @override
  DelegatedTransitionBuilder? get delegatedTransition => _setBack;

  static Widget? _setBack(
    BuildContext context,
    Animation<double> animation,
    Animation<double> secondaryAnimation,
    bool allowSnapshotting,
    Widget? child,
  ) => !NrDepthScope.of(context) || child == null
      ? null
      : _PageBehind(sheet: secondaryAnimation, child: child);

  @override
  Widget buildPage(
    BuildContext context,
    Animation<double> animation,
    Animation<double> secondaryAnimation,
  ) {
    final media = MediaQuery.of(context);
    return themes.wrap(
      NrBackSwipe(
        route: this,
        child: Align(
          alignment: Alignment.bottomCenter,
          child: Semantics(
            scopesRoute: true,
            namesRoute: true,
            explicitChildNodes: true,
            child: ConstrainedBox(
              constraints: BoxConstraints(
                maxWidth: 640,
                maxHeight:
                    media.size.height - math.max(s32, media.padding.top + s8),
              ),
              child: _SheetMotion(
                route: this,
                child: MediaQuery.removePadding(
                  context: context,
                  removeTop: true,
                  // Old code looks for this type.
                  child: BottomSheet(
                    key: _box,
                    enableDrag: false,
                    showDragHandle: false,
                    constraints: const BoxConstraints(
                      minWidth: double.infinity,
                    ),
                    onClosing: () {},
                    builder: builder,
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  @override
  Widget buildTransitions(
    BuildContext context,
    Animation<double> animation,
    Animation<double> secondaryAnimation,
    Widget child,
  ) => still
      ? FadeTransition(opacity: animation, child: child)
      : AnimatedBuilder(
          animation: animation,
          child: child,
          builder: (context, child) => Transform.translate(
            offset: Offset(0, _height * (1 - animation.value)),
            child: child,
          ),
        );
}

/// The page behind a sheet: a little smaller, with round corners. It moves with
/// the value of the sheet, so it follows the finger.
class _PageBehind extends StatelessWidget {
  const _PageBehind({required this.sheet, required this.child});
  final Animation<double> sheet;
  final Widget child;

  static const _scale = .94;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final wide = MediaQuery.sizeOf(context).width >= 840;
    return ColoredBox(
      color: c.scrim.withValues(alpha: 1),
      child: AnimatedBuilder(
        animation: sheet,
        child: child,
        builder: (context, child) {
          // On a wide screen the sheet covers only its middle.
          final v = wide ? 0.0 : sheet.value.clamp(0.0, 1.0);
          return Transform.scale(
            scale: 1 - (1 - _scale) * v,
            alignment: const Alignment(0, -.6),
            child: ClipRSuperellipse(
              borderRadius: BorderRadius.circular(NrRadius.sheet * v),
              child: child,
            ),
          );
        },
      ),
    );
  }
}

/// Passes the back swipe of Android on to [route].
class NrBackSwipe extends StatefulWidget {
  const NrBackSwipe({super.key, required this.route, required this.child});
  final ModalRoute<dynamic> route;
  final Widget child;

  @override
  State<NrBackSwipe> createState() => _NrBackSwipeState();
}

class _NrBackSwipeState extends State<NrBackSwipe> with WidgetsBindingObserver {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  bool handleStartBackGesture(PredictiveBackEvent event) {
    final route = widget.route;
    if (event.isButtonEvent || !route.isCurrent || !route.popGestureEnabled) {
      return false;
    }
    route.handleStartBackGesture(progress: 1 - event.progress);
    return true;
  }

  @override
  void handleUpdateBackGestureProgress(PredictiveBackEvent event) => widget
      .route
      .handleUpdateBackGestureProgress(progress: 1 - event.progress);

  @override
  void handleCancelBackGesture() => widget.route.handleCancelBackGesture();

  @override
  void handleCommitBackGesture() => widget.route.handleCommitBackGesture();

  @override
  Widget build(BuildContext context) => widget.child;
}

/// Lets what is in the sheet move it.
class _SheetMotion extends StatefulWidget {
  const _SheetMotion({required this.route, required this.child});
  final NrSheetRoute<dynamic> route;
  final Widget child;

  static _SheetMotionState? maybeOf(BuildContext context) =>
      context.findAncestorStateOfType<_SheetMotionState>();

  @override
  State<_SheetMotion> createState() => _SheetMotionState();
}

class _SheetMotionState extends State<_SheetMotion> {
  late final scroll = _SheetScroll(widget.route);

  @override
  void dispose() {
    scroll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) =>
      PrimaryScrollController(controller: scroll, child: widget.child);
}

/// Top of the sheet: always moves it, also when the text below is scrolled.
class _SheetHandle extends StatelessWidget {
  const _SheetHandle({required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final route = _SheetMotion.maybeOf(context)?.widget.route;
    if (route == null || !route.isDismissible) return child;
    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      excludeFromSemantics: true,
      onVerticalDragDown: (_) {
        // Catches the sheet, also while it is on its way.
        if (route._moving) route._caught();
      },
      onVerticalDragStart: (_) => route._caught(),
      onVerticalDragUpdate: (d) => route._dragBy(d.delta.dy),
      onVerticalDragEnd: (d) => route._letGo(d.velocity.pixelsPerSecond.dy),
      onVerticalDragCancel: () {
        if (route._moved && !route._moving) route._letGo(0);
      },
      child: child,
    );
  }
}

/// Scrolls the text, and moves the sheet once the text is at its top.
class _SheetScroll extends ScrollController {
  _SheetScroll(this.route);
  final NrSheetRoute<dynamic> route;

  @override
  ScrollPosition createScrollPosition(
    ScrollPhysics physics,
    ScrollContext context,
    ScrollPosition? oldPosition,
  ) => _SheetPosition(
    route: route,
    physics: physics,
    context: context,
    oldPosition: oldPosition,
  );
}

class _SheetPosition extends ScrollPositionWithSingleContext {
  _SheetPosition({
    required this.route,
    required super.physics,
    required super.context,
    super.oldPosition,
  });
  final NrSheetRoute<dynamic> route;

  @override
  void applyUserOffset(double delta) {
    final sheet =
        route.isDismissible &&
        route.isCurrent &&
        (route._moved || (delta > 0 && pixels <= minScrollExtent));
    if (!sheet) return super.applyUserOffset(delta);
    route
      .._caught()
      .._dragBy(delta);
  }

  @override
  void goBallistic(double velocity) {
    if (route._moved && route.isDismissible && route.isCurrent) {
      if (!route._moving) route._letGo(-velocity);
      super.goBallistic(0);
    } else {
      super.goBallistic(velocity);
    }
  }
}
