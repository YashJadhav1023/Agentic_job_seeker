/// Building blocks shared by every NextRole screen. Exported by
/// `nextrole.dart`, so screens need only that import.
library;

import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/scheduler.dart';
import 'package:flutter/services.dart';

import '../kit/blocks.dart';
import '../kit/focus.dart';
import '../kit/panel.dart';
import '../kit/skeleton.dart';
import '../kit/states.dart';
import '../theme.dart';
import 'lucide_icon.dart';
import 'nextrole.dart'
    show
        NrBrandMark,
        NrIconTile,
        NrSwitch,
        NrTint,
        nrBlockGap,
        nrGutter,
        nrTintColors,
        nrType;
import 'nr_ambient.dart' show NrLight;
import 'nr_glass.dart';

// ---------------------------------------------------------------------------
// Layout, motion and dates

/// Large system text: lines that are normally cut to one may then wrap.
bool nrLargeText(BuildContext context) =>
    MediaQuery.textScalerOf(context).scale(10) > 12;

/// Very large system text: parts that only repeat what the words say go, and
/// things side by side stand one under the other.
bool nrVeryLargeText(BuildContext context) =>
    MediaQuery.textScalerOf(context).scale(10) > 15;

/// Animation length, zero when the phone asks for reduced motion.
Duration nrMotion(BuildContext context, [int milliseconds = 200]) =>
    MediaQuery.disableAnimationsOf(context)
    ? Duration.zero
    : Duration(milliseconds: milliseconds);

/// Light tap for a primary action.
void nrHaptic() => HapticFeedback.lightImpact();

/// Local time from an ISO string, epoch seconds or milliseconds, or a
/// [DateTime]. A string without a zone is read as local time unless
/// [assumeUtc] is set. Null, empty and unreadable values give null.
DateTime? nrParseDate(Object? raw, {bool assumeUtc = false}) {
  if (raw == null) return null;
  if (raw is DateTime) return raw.toLocal();
  final text = '$raw'.trim();
  final number = raw is num ? raw : num.tryParse(text);
  if (number != null) {
    if (number <= 0 || !number.isFinite) return null;
    final ms = number > 1e11 ? number : number * 1000;
    return DateTime.fromMillisecondsSinceEpoch(ms.round());
  }
  final parsed = DateTime.tryParse(text);
  if (parsed == null) return null;
  if (assumeUtc && !parsed.isUtc) {
    return DateTime.utc(
      parsed.year,
      parsed.month,
      parsed.day,
      parsed.hour,
      parsed.minute,
      parsed.second,
    ).toLocal();
  }
  return parsed.toLocal();
}

const _weekdays = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const _months = [
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
];

/// "3:23 PM", or [fallback] when there is no time to show.
String nrTime(Object? raw, {String fallback = '', bool assumeUtc = false}) {
  final at = nrParseDate(raw, assumeUtc: assumeUtc);
  if (at == null) return fallback;
  final hour = at.hour % 12 == 0 ? 12 : at.hour % 12;
  return '$hour:${at.minute.toString().padLeft(2, '0')} '
      '${at.hour < 12 ? 'AM' : 'PM'}';
}

/// "Today", "Yesterday", "Tomorrow", "Mon, 28 Dec", with the year only when it
/// is not the current one.
String nrDay(
  Object? raw, {
  DateTime? now,
  String fallback = '',
  bool assumeUtc = false,
}) {
  final at = nrParseDate(raw, assumeUtc: assumeUtc);
  if (at == null) return fallback;
  final ref = (now ?? DateTime.now()).toLocal();
  final days = DateTime.utc(
    at.year,
    at.month,
    at.day,
  ).difference(DateTime.utc(ref.year, ref.month, ref.day)).inDays;
  return switch (days) {
    0 => 'Today',
    -1 => 'Yesterday',
    1 => 'Tomorrow',
    _ =>
      '${_weekdays[at.weekday - 1]}, ${at.day} ${_months[at.month - 1]}'
          '${at.year == ref.year ? '' : ' ${at.year}'}',
  };
}

/// "Today, 3:23 PM" / "Mon, 28 Dec, 9:30 AM".
String nrWhen(
  Object? raw, {
  DateTime? now,
  String fallback = '',
  bool assumeUtc = false,
}) {
  final at = nrParseDate(raw, assumeUtc: assumeUtc);
  return at == null ? fallback : '${nrDay(at, now: now)}, ${nrTime(at)}';
}

/// "Just now", "12 min ago", "3 hr ago", then the day.
String nrAgo(
  Object? raw, {
  DateTime? now,
  String fallback = '',
  bool assumeUtc = false,
}) {
  final at = nrParseDate(raw, assumeUtc: assumeUtc);
  if (at == null) return fallback;
  final ref = now ?? DateTime.now();
  final gap = ref.difference(at);
  if (gap.isNegative) return nrWhen(at, now: ref);
  if (gap.inMinutes < 1) return 'Just now';
  if (gap.inMinutes < 60) return '${gap.inMinutes} min ago';
  if (gap.inHours < 12) return '${gap.inHours} hr ago';
  return nrDay(at, now: ref);
}

// ---------------------------------------------------------------------------
// Page and header

/// What a page tells the parts inside it.
class NrPageScope extends InheritedWidget {
  const NrPageScope({
    super.key,
    required this.pixels,
    required this.toTop,
    required super.child,
  });

  /// How far the page has scrolled, at most 65: enough to know whether the
  /// first block has left the screen.
  final ValueListenable<double> pixels;
  final VoidCallback toTop;

  static NrPageScope? maybeOf(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<NrPageScope>();

  @override
  bool updateShouldNotify(NrPageScope old) => old.pixels != pixels;
}

/// Body of every screen: one scrolling column of [children] with the side
/// margin, a [panel] on top that runs behind the status bar, and a [header] that
/// stays and gets its own ground once the page has scrolled.
/// Give it to a `Scaffold` without an app bar. Put the space between blocks
/// ([nrBlockGap]) between the children.
class NrPage extends StatefulWidget {
  const NrPage({
    super.key,
    required this.header,
    required this.children,
    this.panel,
    this.onRefresh,
    this.light = NrLight.page,
    this.controller,
    this.maxWidth = 720,
  });

  /// Usually an [NrHeader]. Null leaves only the strip under the status bar.
  final Widget? header;
  final List<Widget> children;

  /// The coloured top with the sentence of the page.
  final NrPanel? panel;
  final Future<void> Function()? onRefresh;

  /// Without effect. To be deleted.
  final NrLight light;
  final ScrollController? controller;
  final double maxWidth;

  @override
  State<NrPage> createState() => _NrPageState();
}

class _NrPageState extends State<NrPage> {
  final _pixels = ValueNotifier<double>(0);

  /// The header still lies on the panel.
  final _onPanel = ValueNotifier<bool>(true);
  final _panelKey = GlobalKey();
  final _headerKey = GlobalKey();
  ScrollController? _own;

  ScrollController get _controller =>
      widget.controller ?? (_own ??= ScrollController());

  @override
  void dispose() {
    _pixels.dispose();
    _onPanel.dispose();
    _own?.dispose();
    super.dispose();
  }

  bool _moved(ScrollMetrics m, int depth) {
    if (depth == 0 && m.axis == Axis.vertical) {
      _pixels.value = m.pixels.clamp(0, 65).toDouble();
      if (widget.panel != null) _seePanel(m.pixels);
    }
    return false;
  }

  /// Whether the header still lies on the panel.
  void _seePanel(double pixels) {
    // No size may be read while the list is laid out.
    if (SchedulerBinding.instance.schedulerPhase ==
        SchedulerPhase.persistentCallbacks) {
      SchedulerBinding.instance.addPostFrameCallback((_) {
        if (mounted) _seePanel(pixels);
      });
      return;
    }
    double height(GlobalKey key) {
      final box = key.currentContext?.findRenderObject();
      return box is RenderBox && box.hasSize ? box.size.height : 0;
    }

    _onPanel.value =
        pixels < 1 || height(_panelKey) - pixels > height(_headerKey);
  }

  void _toTop() {
    if (!_controller.hasClients) return;
    final motion = NrMotion.page.of(context);
    if (motion == Duration.zero) {
      _controller.jumpTo(0);
    } else {
      _controller.animateTo(0, duration: motion, curve: NrMotion.page.curve);
    }
  }

  Widget _centred(Widget child) => Align(
    alignment: Alignment.topCenter,
    heightFactor: 1,
    child: ConstrainedBox(
      constraints: BoxConstraints(maxWidth: widget.maxWidth),
      child: SizedBox(width: double.infinity, child: child),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final header = widget.header;
    final panel = widget.panel;
    final hint = header is NrHeader && nrLargeText(context)
        ? header.hint
        : null;
    // The hint stands where the header keeps room for its second line.
    final raised = hint == null || header is! NrHeader
        ? 0.0
        : header._lineRoom(context);
    final body = LayoutBuilder(
      builder: (context, box) {
        final top = (box as _BelowHeader).header;
        final bottom = MediaQuery.paddingOf(context).bottom;
        Widget block(Widget child) {
          final key = child.key;
          return _ClearOfBars(
            // The child keeps its state when another one appears above it.
            key: key is LocalKey ? ValueKey<(String, Key)>(('nr', key)) : null,
            top: top + s8,
            bottom: bottom + s8,
            child: panel == null
                ? _centred(child)
                : Padding(
                    padding: const EdgeInsets.symmetric(horizontal: s16),
                    child: _centred(child),
                  ),
          );
        }

        Widget list = ListView(
          controller: _controller,
          physics: const AlwaysScrollableScrollPhysics(),
          padding: panel != null
              ? EdgeInsets.only(bottom: bottom + s16)
              : EdgeInsets.fromLTRB(s16, top + s8 - raised, s16, bottom + s16),
          children: [
            if (panel != null)
              KeyedSubtree(
                key: _panelKey,
                child: panel.under(top, widget.maxWidth),
              ),
            if (panel != null) const SizedBox(height: s12),
            if (hint != null)
              block(
                Padding(
                  padding: const EdgeInsets.only(bottom: s16),
                  child: Text(hint, style: nrType(context, NrType.small)),
                ),
              ),
            for (final child in widget.children) block(child),
          ],
        );
        if (widget.onRefresh != null) {
          list = RefreshIndicator(
            edgeOffset: top,
            onRefresh: widget.onRefresh!,
            child: list,
          );
        }
        return NotificationListener<ScrollMetricsNotification>(
          onNotification: (n) => _moved(n.metrics, n.depth),
          child: NotificationListener<ScrollNotification>(
            onNotification: (n) => _moved(n.metrics, n.depth),
            child: list,
          ),
        );
      },
    );
    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: nrOverlayStyle(Theme.of(context).brightness),
      child: NrPageScope(
        pixels: _pixels,
        toTop: _toTop,
        child: CustomMultiChildLayout(
          delegate: _PageLayout(),
          children: [
            LayoutId(id: 0, child: const SizedBox.expand()),
            LayoutId(id: 1, child: body),
            LayoutId(
              id: 2,
              child: ListenableBuilder(
                key: _headerKey,
                listenable: Listenable.merge([_pixels, _onPanel]),
                child: SafeArea(
                  bottom: false,
                  child: header == null
                      ? const SizedBox(width: double.infinity)
                      : ConstrainedBox(
                          constraints: const BoxConstraints(minHeight: s56),
                          child: _centred(header),
                        ),
                ),
                builder: (context, child) {
                  final onPanel = panel != null && _onPanel.value;
                  return NrGlass(
                    edge: NrGlassEdge.bottom,
                    tint: NrColors.of(context).glassBar,
                    // No words reach the header in the first 16.
                    amount: onPanel ? 0 : (_pixels.value / s16).clamp(0.0, 1.0),
                    child: AnimatedContainer(
                      duration: NrMotion.toggle.fade(context),
                      // Words that pass under it on the panel are not seen
                      // through it.
                      color: panel == null
                          ? null
                          : nrPanelColor(
                              context,
                              panel.tone,
                            ).withValues(alpha: onPanel ? 1 : 0),
                      child: child,
                    ),
                  );
                },
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Tells the list how high the header turned out, so that a header of three
/// lines never covers the first block.
class _BelowHeader extends BoxConstraints {
  _BelowHeader(super.size, this.header) : super.tight();
  final double header;

  @override
  bool operator ==(Object other) =>
      other is _BelowHeader && super == other && other.header == header;

  @override
  int get hashCode => Object.hash(super.hashCode, header);
}

class _PageLayout extends MultiChildLayoutDelegate {
  @override
  void performLayout(Size size) {
    final header = layoutChild(
      2,
      BoxConstraints(
        minWidth: size.width,
        maxWidth: size.width,
        maxHeight: size.height,
      ),
    );
    layoutChild(0, BoxConstraints.tight(size));
    layoutChild(1, _BelowHeader(size, header.height));
    for (var id = 0; id < 3; id++) {
      positionChild(id, Offset.zero);
    }
  }

  @override
  bool shouldRelayout(_PageLayout old) => false;
}

/// Keeps a focused field, or anything else that is scrolled to, clear of the
/// bars that lie over the list.
class _ClearOfBars extends SingleChildRenderObjectWidget {
  const _ClearOfBars({
    super.key,
    required this.top,
    required this.bottom,
    required super.child,
  });
  final double top;
  final double bottom;

  @override
  RenderObject createRenderObject(BuildContext context) =>
      _RenderClearOfBars(top, bottom);

  @override
  void updateRenderObject(
    BuildContext context,
    _RenderClearOfBars renderObject,
  ) => renderObject
    ..top = top
    ..bottom = bottom;
}

class _RenderClearOfBars extends RenderProxyBox
    implements RenderAbstractViewport {
  _RenderClearOfBars(this.top, this.bottom);
  double top;
  double bottom;

  @override
  RevealedOffset getOffsetToReveal(
    RenderObject target,
    double alignment, {
    Rect? rect,
    Axis? axis,
  }) {
    final list = RenderAbstractViewport.of(parent);
    RevealedOffset at(double alignment) =>
        list.getOffsetToReveal(target, alignment, rect: rect, axis: axis);
    final first = at(0);
    final from = first.offset - top;
    final to = at(1).offset + bottom;
    return RevealedOffset(
      offset: from + (to - from) * alignment,
      rect: first.rect.translate(0, top),
    );
  }

  @override
  void showOnScreen({
    RenderObject? descendant,
    Rect? rect,
    Duration duration = Duration.zero,
    Curve curve = Curves.ease,
  }) {
    final target = descendant ?? this;
    final area = rect ?? target.paintBounds;
    super.showOnScreen(
      descendant: target,
      rect: Rect.fromLTRB(
        area.left,
        area.top - top,
        area.right,
        area.bottom + bottom,
      ),
      duration: duration,
      curve: curve,
    );
  }
}

/// The top bar of a page: 56, name and at most two [NrIconButton]s. Also works
/// outside [NrPage], for a screen with its own layout.
class NrHeader extends StatelessWidget {
  const NrHeader({
    super.key,
    required this.title,
    this.subtitle,
    this.hint,
    this.scrolledSubtitle,
    this.overline,
    this.mark = false,
    this.onBack,
    this.back,
    this.actions = const [],
  });

  final String title;

  /// Small line under the name.
  final String? subtitle;

  /// Like [subtitle], but [NrPage] moves it into the page with large text.
  final String? hint;

  /// Takes the place of the line under the name once the first block has
  /// scrolled away, such as "12 to apply" in place of the tabs.
  final String? scrolledSubtitle;

  /// Small line above the name. Goes with very large text, as does [mark].
  final String? overline;

  /// The app mark, on Home.
  final bool mark;

  /// What the arrow does. Leaves the page when it is not set.
  final VoidCallback? onBack;

  /// Shows the arrow. When not set: if there is a page to go back to.
  final bool? back;
  final List<Widget> actions;

  /// Large text: height kept free for the line that comes when the page moves,
  /// so that the header does not change its height for it.
  double _lineRoom(BuildContext context) =>
      nrLargeText(context) && scrolledSubtitle != null && subtitle == null
      ? MediaQuery.textScalerOf(context).scale(s16).ceilToDouble()
      : 0;

  @override
  Widget build(BuildContext context) {
    final large = nrLargeText(context);
    final veryLarge = nrVeryLargeText(context);
    final lineRoom = _lineRoom(context);
    final scope = NrPageScope.maybeOf(context);
    final arrow =
        back ??
        (onBack != null ||
            // A sheet over this page is no page to go back to.
            (ModalRoute.of(context)?.impliesAppBarDismissal ?? false));
    final small = nrType(context, NrType.small);
    Widget line(String text) => Text(
      text,
      // Two lines in turn: the header must not change its height for it.
      maxLines: scrolledSubtitle != null && !large ? 1 : null,
      overflow: scrolledSubtitle != null && !large
          ? TextOverflow.ellipsis
          : null,
      style: small,
    );
    Widget words(bool scrolled) {
      final under = scrolled && scrolledSubtitle != null
          ? scrolledSubtitle
          : subtitle ?? (large ? null : hint);
      final name = Semantics(
        header: true,
        child: Text(
          title,
          maxLines: large ? null : 2,
          overflow: large ? null : TextOverflow.ellipsis,
          style: nrType(context, NrType.title),
        ),
      );
      if (lineRoom > 0) {
        // Name and buttons keep their place when the line comes.
        return ConstrainedBox(
          constraints: BoxConstraints(minHeight: s48 - s8 + lineRoom),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              ConstrainedBox(
                constraints: const BoxConstraints(minHeight: s48 - s8),
                child: Align(
                  alignment: Alignment.centerLeft,
                  heightFactor: 1,
                  child: name,
                ),
              ),
              if (under == null) SizedBox(height: lineRoom) else line(under),
            ],
          ),
        );
      }
      return Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (overline != null && !veryLarge) line(overline!),
          name,
          if (under != null) line(under),
        ],
      );
    }

    // Two buttons beside very large words can leave less than one word of room.
    final below =
        veryLarge &&
        actions.length > 1 &&
        title
            .split(' ')
            .any(
              (word) =>
                  nrTextWidth(context, word, nrType(context, NrType.title)) >
                  MediaQuery.sizeOf(context).width -
                      (arrow ? s4 + s48 + s4 : s16) -
                      s48 * actions.length -
                      s4,
            );
    final bar = Row(
      crossAxisAlignment: lineRoom > 0
          ? CrossAxisAlignment.start
          : CrossAxisAlignment.center,
      children: [
        if (arrow) ...[
          NrIconButton(
            icon: 'arrow-left',
            tooltip: 'Back',
            onPressed: onBack ?? () => Navigator.maybePop(context),
          ),
          const SizedBox(width: s4),
        ],
        if (mark && !veryLarge) ...[
          const NrBrandMark(size: s32),
          const SizedBox(width: s12),
        ],
        Expanded(
          child: GestureDetector(
            behavior: HitTestBehavior.opaque,
            onTap: scope?.toTop,
            excludeFromSemantics: true,
            child: ConstrainedBox(
              constraints: const BoxConstraints(minHeight: s48),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: s4),
                child: Align(
                  alignment: Alignment.centerLeft,
                  heightFactor: 1,
                  child: scope == null || scrolledSubtitle == null
                      ? words(false)
                      : ValueListenableBuilder(
                          valueListenable: scope.pixels,
                          builder: (context, pixels, _) => words(pixels > 64),
                        ),
                ),
              ),
            ),
          ),
        ),
        if (!below) ...actions,
      ],
    );
    return Padding(
      padding: EdgeInsets.fromLTRB(
        arrow ? s4 : s16,
        s4,
        actions.isEmpty ? s16 : s4,
        s4,
      ),
      child: below
          ? Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                bar,
                Row(mainAxisSize: MainAxisSize.min, children: actions),
              ],
            )
          : bar,
    );
  }
}

/// System bar icons that read on a [ground] of the given brightness.
SystemUiOverlayStyle nrOverlayStyle(Brightness ground) =>
    (ground == Brightness.dark
            ? SystemUiOverlayStyle.light
            : SystemUiOverlayStyle.dark)
        .copyWith(
          statusBarColor: Colors.transparent,
          systemNavigationBarColor: Colors.transparent,
          systemNavigationBarContrastEnforced: false,
        );

/// Lets the bars of the app give way: while an [NrActionBar] is on screen, the
/// navigation bar is not.
class NrBarHost extends ChangeNotifier {
  final _bars = <Object>{};
  bool _disposed = false;

  bool get hasActionBar => _bars.isNotEmpty;

  /// Reported after the frame: a bar appears and goes while the tree builds.
  void _report(Object bar, bool shown) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_disposed) return;
      if (shown ? _bars.add(bar) : _bars.remove(bar)) notifyListeners();
    });
    WidgetsBinding.instance.ensureVisualUpdate();
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}

/// Supplied by the app shell.
class NrBarScope extends InheritedWidget {
  const NrBarScope({super.key, required this.host, required super.child});
  final NrBarHost host;

  @override
  bool updateShouldNotify(NrBarScope old) => old.host != host;
}

// ---------------------------------------------------------------------------
// Buttons

enum NrButtonKind {
  /// Filled. One per screen, and none while something needs the owner.
  primary,

  /// Kept for old calls: an outline in the colour of a link. New code uses
  /// `primary` with a null `onPressed` and words that say what is missing.
  primaryOutlined,

  /// The chosen or next-best action. Never on the panel: the two colours are
  /// nearly the same.
  tonal,

  /// Second action with an edge, such as Stop.
  outlined,

  /// Orange: only the first thing that needs the owner.
  needsYou,

  /// Words on a needs-you block.
  needsYouPlain,

  /// Red tint, for delete.
  danger,

  /// Words only.
  plain,
}

/// Button with round ends, 48 high. Grows with large text instead of clipping.
/// While [busy] the label says what happens ("Saving") and taps do nothing.
class NrButton extends StatefulWidget {
  const NrButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.icon,
    this.kind = NrButtonKind.primary,
    this.busy = false,
    this.busyLabel,
    this.small = false,
    this.height,
    this.expand = true,
  });

  final String label;

  /// Null: not ready. The label then says what is missing, such as "Choose an
  /// answer first".
  final VoidCallback? onPressed;
  final String? icon;
  final NrButtonKind kind;

  /// The request is open. The button keeps its place and blocks taps.
  final bool busy;

  /// What happens now: "Saving", "Sending", "Stopping". Always set it where a
  /// button can be [busy].
  final String? busyLabel;

  /// 36 high inside a 48 touch area, for a button at the end of a row.
  final bool small;

  /// Least height when it is not 48.
  final double? height;

  /// Fill the available width. Use false inside a Row or Wrap.
  final bool expand;

  @override
  State<NrButton> createState() => _NrButtonState();
}

class _NrButtonState extends State<NrButton> {
  bool _down = false;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final NrButton(:kind, :onPressed, :busy, :icon, :small) = widget;
    final expand = widget.expand && !small;
    final enabled = onPressed != null && !busy;
    final label = busy ? widget.busyLabel ?? widget.label : widget.label;
    var (Color? fill, Color ink, Color? edge) = switch (kind) {
      NrButtonKind.primary => (c.button, c.onButton, null),
      NrButtonKind.primaryOutlined => (null, c.link, c.selectedEdge),
      NrButtonKind.tonal => (c.selected, c.link, null),
      NrButtonKind.outlined => (c.card, c.text, c.controlEdge),
      NrButtonKind.needsYou => (c.needsYouFill, c.needsYouOn, null),
      NrButtonKind.needsYouPlain => (null, c.text, null),
      NrButtonKind.danger => (c.failedSoft, c.failed, null),
      NrButtonKind.plain => (null, c.link, null),
    };
    final words =
        kind == NrButtonKind.plain || kind == NrButtonKind.needsYouPlain;
    if (!enabled) {
      // Busy and not ready look the same: nothing to tap. The words differ.
      ink = c.text2;
      edge = null;
      if (!words) fill = c.soft;
    }
    void press() {
      if (!words && kind != NrButtonKind.tonal) nrHaptic();
      onPressed!();
    }

    final least = small ? 36.0 : math.max(s48, widget.height ?? s48);
    // The corner stays when the words need a second line.
    final shape = RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(least / 2),
      side: edge == null ? BorderSide.none : BorderSide(color: edge),
    );
    Widget drawn = NrBone(
      shape: shape,
      child: NrFocusRing(
        shape: shape,
        child: Material(
          color: fill ?? Colors.transparent,
          shape: shape,
          child: ConstrainedBox(
            constraints: BoxConstraints(
              minHeight: least,
              minWidth: small ? 76 : s48,
            ),
            child: Padding(
              padding: EdgeInsets.symmetric(
                horizontal: words
                    ? s8
                    : small
                    ? s16
                    : 20,
                vertical: small ? s4 : s8,
              ),
              child: Center(
                widthFactor: expand ? null : 1,
                heightFactor: 1,
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    if (icon != null) ...[
                      LucideIcon(icon, size: small ? s16 : s24, color: ink),
                      const SizedBox(width: s8),
                    ],
                    Flexible(
                      child: Text(
                        label,
                        textAlign: TextAlign.center,
                        // Keeps the icon beside the words when they wrap.
                        textWidthBasis: TextWidthBasis.longestLine,
                        style: nrType(
                          context,
                          small ? NrType.small : NrType.text,
                          strong: true,
                          color: ink,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
    if (small) drawn = NrTarget(child: drawn);
    return Semantics(
      container: true,
      button: true,
      enabled: enabled,
      liveRegion: busy,
      label: label,
      onTap: enabled ? press : null,
      child: ExcludeSemantics(
        child: AnimatedScale(
          scale: _down && !nrStill(context) ? NrMotion.pressScale : 1,
          duration: NrMotion.press.of(context),
          curve: NrMotion.press.curve,
          child: Material(
            type: MaterialType.transparency,
            child: InkWell(
              customBorder: small ? const StadiumBorder() : shape,
              onTap: enabled ? press : null,
              onHighlightChanged: (down) => setState(() => _down = down),
              child: drawn,
            ),
          ),
        ),
      ),
    );
  }
}

/// Two buttons, or two of anything, side by side; one under the other with
/// large text.
class NrPair extends StatelessWidget {
  const NrPair(this.first, this.second, {super.key, this.stack});
  final Widget first;
  final Widget second;

  /// Decides instead of the text size.
  final bool? stack;

  @override
  Widget build(BuildContext context) => stack ?? nrLargeText(context)
      ? Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            first,
            const SizedBox(height: s8),
            second,
          ],
        )
      : IntrinsicHeight(
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Expanded(child: first),
              const SizedBox(width: s8),
              Expanded(child: second),
            ],
          ),
        );
}

/// Words that can be tapped, at the end of a line: "All tasks", "See all".
/// 48 high, flush with the edge it stands at.
class NrLink extends StatelessWidget {
  const NrLink(
    this.label, {
    super.key,
    required this.onPressed,
    this.icon,
    this.leading,
    this.type = NrType.text,
  });
  final String label;
  final VoidCallback? onPressed;

  /// Small icon before the words, such as `search` for "Find jobs".
  final String? leading;

  /// `small` at the end of a section heading.
  final NrType type;

  /// Small icon after the words, such as `chevron-down` for a menu.
  final String? icon;

  @override
  Widget build(BuildContext context) {
    final ink = onPressed == null
        ? AppTheme.textSecondaryOf(context)
        : AppTheme.primaryTextOf(context);
    return Semantics(
      container: true,
      button: true,
      enabled: onPressed != null,
      child: InkWell(
        customBorder: nrShape(NrRadius.tile),
        onTap: onPressed,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: s48, minWidth: s48),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            mainAxisAlignment: MainAxisAlignment.end,
            children: [
              if (leading != null) ...[
                LucideIcon(
                  leading!,
                  size: type == NrType.small ? s16 : s24,
                  color: ink,
                ),
                const SizedBox(width: s8),
              ],
              Flexible(
                child: Text(
                  label,
                  style: nrType(context, type, strong: true, color: ink),
                ),
              ),
              if (icon != null) ...[
                const SizedBox(width: s4),
                LucideIcon(icon!, size: s16, color: ink),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

/// "Cancel" in a header while jobs are being ticked. It stands in the place of
/// the icons, so it takes their colour and not the one of a link.
class NrHeaderCancel extends StatelessWidget {
  const NrHeaderCancel({super.key, required this.onPressed});
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) => Semantics(
    container: true,
    button: true,
    enabled: onPressed != null,
    child: InkWell(
      customBorder: nrShape(NrRadius.tile),
      onTap: onPressed,
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: s48, minWidth: s48),
        child: Center(
          widthFactor: 1,
          heightFactor: 1,
          child: Text(
            'Cancel',
            style: nrType(context, NrType.text, strong: true),
          ),
        ),
      ),
    ),
  );
}

/// Orange "needs you" dot. The ring in the colour of a card shows it on any
/// background.
class NrDot extends StatelessWidget {
  const NrDot({super.key});

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    return IgnorePointer(
      child: Container(
        width: 12,
        height: 12,
        decoration: BoxDecoration(
          color: c.needsYouMark,
          shape: BoxShape.circle,
          border: Border.all(color: c.card, width: 2),
        ),
      ),
    );
  }
}

/// Orange number on an icon: how many things need the owner. The screen reader
/// skips it, so the icon must say it.
class NrCount extends StatelessWidget {
  const NrCount(this.value, {super.key, this.ring});
  final int value;

  /// Colour of the surface below, to part it from an icon.
  final Color? ring;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    return IgnorePointer(
      child: ExcludeSemantics(
        child: MediaQuery.withClampedTextScaling(
          maxScaleFactor: 1.15,
          child: Container(
            constraints: const BoxConstraints(minWidth: 20, minHeight: 20),
            padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 2),
            decoration: ShapeDecoration(
              color: c.needsYouFill,
              shape: StadiumBorder(
                side: ring == null
                    ? BorderSide.none
                    : BorderSide(
                        color: ring!,
                        width: 2,
                        strokeAlign: BorderSide.strokeAlignOutside,
                      ),
              ),
            ),
            child: Text(
              value > 99 ? '99+' : '$value',
              maxLines: 1,
              textAlign: TextAlign.center,
              style: nrType(
                context,
                NrType.small,
                strong: true,
                color: c.needsYouOn,
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Icon to tap, 48. [tooltip] is the accessible name.
class NrIconButton extends StatelessWidget {
  const NrIconButton({
    super.key,
    required this.icon,
    required this.tooltip,
    required this.onPressed,
    this.badge = false,
    this.count,
  });

  final String icon;
  final String tooltip;
  final VoidCallback? onPressed;

  /// Orange "needs you" dot. Also say it in [tooltip].
  final bool badge;

  /// How many things need the owner, in place of the dot. Null while unknown.
  final int? count;

  @override
  Widget build(BuildContext context) => Stack(
    children: [
      IconButton(
        tooltip: tooltip,
        onPressed: onPressed,
        style: IconButton.styleFrom(fixedSize: const Size.square(s48)),
        icon: LucideIcon(
          icon,
          size: s24,
          color: onPressed == null
              ? AppTheme.textSecondaryOf(context)
              : AppTheme.textOf(context),
        ),
      ),
      if (count != null && count! > 0)
        Positioned(top: 2, right: 0, child: NrCount(count!))
      else if (badge)
        const Positioned(top: 6, right: 6, child: NrDot()),
    ],
  );
}

// ---------------------------------------------------------------------------
// Sections and rows

/// Quiet heading line, 48, with its block right under it.
class NrSection extends StatelessWidget {
  const NrSection({
    super.key,
    required this.title,
    required this.child,
    this.actionLabel,
    this.onAction,
    this.trailing,
    this.top = 0,
  });

  final String title;
  final Widget child;

  /// Short text link on the right, such as "See all".
  final String? actionLabel;
  final VoidCallback? onAction;

  /// Used instead of the text link when set, such as an [NrLink].
  final Widget? trailing;
  final double top;

  @override
  Widget build(BuildContext context) => Padding(
    padding: EdgeInsets.only(top: top),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          constraints: const BoxConstraints(minHeight: s48),
          // Very large words fill the 48, and would touch the card above.
          padding: EdgeInsets.symmetric(
            vertical: nrVeryLargeText(context) ? s8 : 0,
          ),
          child: Align(
            alignment: Alignment.centerLeft,
            heightFactor: 1,
            child: SizedBox(
              width: double.infinity,
              // One under the other when both do not fit on a line.
              child: OverflowBar(
                alignment: MainAxisAlignment.spaceBetween,
                spacing: s16,
                children: [
                  Semantics(
                    header: true,
                    child: Text(
                      title,
                      style: nrType(
                        context,
                        NrType.small,
                        strong: true,
                        color: AppTheme.textSecondaryOf(context),
                      ),
                    ),
                  ),
                  if (trailing != null)
                    trailing!
                  else if (actionLabel != null)
                    NrLink(
                      actionLabel!,
                      onPressed: onAction,
                      type: NrType.small,
                    ),
                ],
              ),
            ),
          ),
        ),
        child,
      ],
    ),
  );
}

/// Rows on one card with hairlines between them: [NrListRow], [NrSwitchRow],
/// [NrDisclosure] or a widget of your own.
class NrGroup extends StatelessWidget {
  const NrGroup({
    super.key,
    required this.children,
    this.dividerIndent,
    this.band,
  });
  final List<Widget> children;

  /// Start of the hairline. When not set it follows the text of the rows.
  final double? dividerIndent;

  /// Place of a row with its own colour, whose edge needs no hairline.
  final int? band;

  @override
  Widget build(BuildContext context) {
    double indentOf(Widget row) =>
        dividerIndent ??
        (switch (row) {
              NrListRow() => row._hasTile(context),
              NrSwitchRow(:final icon) => icon != null && !nrLargeText(context),
              NrDisclosure(:final icon) =>
                icon != null && !nrVeryLargeText(context),
              _ => false,
            }
            ? 68
            : s16);
    return Container(
      decoration: AppTheme.cardDecoration(context),
      child: NrClip(
        child: Material(
          type: MaterialType.transparency,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              for (var i = 0; i < children.length; i++) ...[
                if (i > 0 && i != band && i - 1 != band)
                  Divider(
                    indent: math.min(
                      indentOf(children[i - 1]),
                      indentOf(children[i]),
                    ),
                    endIndent: s16,
                  ),
                children[i],
              ],
            ],
          ),
        ),
      ),
    );
  }
}

/// One row: tile, title, second line, then a time, a value, a control or a
/// chevron. The whole row is one target. Belongs in an [NrGroup].
class NrListRow extends StatelessWidget {
  const NrListRow({
    super.key,
    required this.title,
    this.titleType = NrType.text,
    this.subtitle,
    this.subtitleColor,
    this.lines = const [],
    this.icon,
    this.tint = NrTint.neutral,
    this.leading,
    this.meta,
    this.value,
    this.trailing,
    this.onTap,
    this.onLongPress,
    this.danger = false,
    this.titleMaxLines = 2,
    this.subtitleMaxLines,
    this.minHeight = s64,
    this.padding = const EdgeInsets.symmetric(horizontal: s16, vertical: s8),
  });

  final String title;

  /// `title` for the first row of More, else `text`.
  final NrType titleType;
  final String? subtitle;

  /// Only when the line says something different, waiting or failed.
  final Color? subtitleColor;

  /// More lines under the second one, such as an [NrStatusPill].
  final List<Widget> lines;

  /// Lucide icon name, drawn on a tile in [tint]. [leading] wins when both are
  /// set. With very large text there is no tile: the words say the same.
  final String? icon;
  final NrTint tint;

  /// 40 wide: [NrIconTile], [NrMonogram], [NrRing].
  final Widget? leading;

  /// Short time or date at the end of the title line. It takes the place of the
  /// chevron, and goes under the title with large text.
  final String? meta;

  /// Short current setting on the right. Goes under the title with large text.
  final String? value;

  /// Replaces the chevron, which shows by itself when [onTap] is set. A button
  /// goes under the words with large text, a switch with very large text.
  final Widget? trailing;
  final VoidCallback? onTap;
  final VoidCallback? onLongPress;
  final bool danger;

  /// Not used with large text: the title then takes the lines it needs.
  final int titleMaxLines;

  /// All lines when not set. Never set it for a status, a reason or a warning.
  final int? subtitleMaxLines;
  final double minHeight;
  final EdgeInsets padding;

  bool _hasTile(BuildContext context) {
    if (leading == null && icon == null) return false;
    final decoration =
        leading == null || leading is NrIconTile || leading is NrMonogram;
    if (!decoration) return true;
    return !nrVeryLargeText(context) &&
        !(trailing is NrSwitch && nrLargeText(context));
  }

  @override
  Widget build(BuildContext context) {
    final large = nrLargeText(context);
    final end = trailing;
    final below =
        (large && (end is NrButton || end is ButtonStyleButton)) ||
        (nrVeryLargeText(context) && end is NrSwitch);
    final muted = AppTheme.textSecondaryOf(context);
    final small = nrType(context, NrType.small, color: muted);
    final name = Text(
      title,
      maxLines: large ? null : titleMaxLines,
      overflow: large ? null : TextOverflow.ellipsis,
      style: nrType(
        context,
        titleType,
        strong: true,
        color: danger ? AppTheme.errorOf(context) : null,
      ),
    );
    final cut = subtitleMaxLines == null
        ? null
        : large
        ? subtitleMaxLines! * 2
        : subtitleMaxLines;
    return Material(
      type: MaterialType.transparency,
      child: InkWell(
        onTap: onTap,
        onLongPress: onLongPress,
        child: ConstrainedBox(
          constraints: BoxConstraints(minHeight: minHeight),
          child: Padding(
            padding: padding,
            child: Row(
              children: [
                if (_hasTile(context)) ...[
                  leading ??
                      NrIconTile(icon!, tint: danger ? NrTint.failed : tint),
                  const SizedBox(width: s12),
                ],
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (meta == null || large)
                        name
                      else
                        Row(
                          crossAxisAlignment: CrossAxisAlignment.baseline,
                          textBaseline: TextBaseline.alphabetic,
                          children: [
                            Expanded(child: name),
                            const SizedBox(width: s16),
                            Text(meta!, style: small),
                          ],
                        ),
                      if (large && meta != null) Text(meta!, style: small),
                      if (subtitle != null && subtitle!.isNotEmpty)
                        Text(
                          subtitle!,
                          maxLines: cut,
                          overflow: cut == null ? null : TextOverflow.ellipsis,
                          style: subtitleColor == null
                              ? small
                              : small.copyWith(color: subtitleColor),
                        ),
                      if (large && value != null) Text(value!, style: small),
                      ...lines,
                      if (below) ...[const SizedBox(height: s8), end!],
                    ],
                  ),
                ),
                if (value != null && !large) ...[
                  const SizedBox(width: s12),
                  ConstrainedBox(
                    constraints: BoxConstraints(
                      maxWidth: MediaQuery.sizeOf(context).width * .36,
                    ),
                    child: Text(value!, textAlign: TextAlign.end, style: small),
                  ),
                ],
                if (end != null && !below) ...[
                  const SizedBox(width: s12),
                  end,
                ] else if (end == null && onTap != null && meta == null) ...[
                  const SizedBox(width: s8),
                  LucideIcon('chevron-right', size: s16, color: muted),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// [NrListRow] whose whole width toggles a switch. Read as one control.
class NrSwitchRow extends StatelessWidget {
  const NrSwitchRow({
    super.key,
    required this.title,
    required this.value,
    required this.onChanged,
    this.subtitle,
    this.icon,
    this.tint = NrTint.neutral,
    this.switchKey,
  });

  final String title;
  final String? subtitle;
  final String? icon;
  final NrTint tint;
  final bool value;
  final ValueChanged<bool>? onChanged;
  final Key? switchKey;

  @override
  Widget build(BuildContext context) => MergeSemantics(
    child: NrListRow(
      title: title,
      subtitle: subtitle,
      icon: icon,
      tint: tint,
      onTap: onChanged == null ? null : () => onChanged!(!value),
      trailing: NrSwitch(key: switchKey, value: value, onChanged: onChanged),
    ),
  );
}

/// Row that opens more rows in place, for "Advanced" and "Options". Closed
/// children are not built, so give each control its own state holder.
class NrDisclosure extends StatefulWidget {
  const NrDisclosure({
    super.key,
    required this.title,
    required this.children,
    this.subtitle,
    this.icon,
    this.tint = NrTint.neutral,
    this.initiallyOpen = false,
    this.childrenPadding = EdgeInsets.zero,
  });

  final String title;
  final String? subtitle;
  final String? icon;
  final NrTint tint;
  final List<Widget> children;
  final bool initiallyOpen;
  final EdgeInsets childrenPadding;

  @override
  State<NrDisclosure> createState() => _NrDisclosureState();
}

class _NrDisclosureState extends State<NrDisclosure> {
  late bool _open = widget.initiallyOpen;

  @override
  Widget build(BuildContext context) {
    final motion = nrMotion(context);
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Semantics(
          expanded: _open,
          button: true,
          child: NrListRow(
            title: widget.title,
            subtitle: widget.subtitle,
            icon: widget.icon,
            tint: widget.tint,
            onTap: () => setState(() => _open = !_open),
            trailing: AnimatedRotation(
              turns: _open ? .5 : 0,
              duration: motion,
              child: LucideIcon(
                'chevron-down',
                size: s16,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
          ),
        ),
        AnimatedSize(
          duration: motion,
          curve: NrMotion.page.curve,
          alignment: Alignment.topCenter,
          child: !_open
              ? const SizedBox(width: double.infinity)
              : Padding(
                  padding: widget.childrenPadding,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: widget.children,
                  ),
                ),
        ),
      ],
    );
  }
}

/// In place of a part of a page that did not load. Never leave such a part out
/// and never show it as zero or empty.
class NrPartError extends StatelessWidget {
  const NrPartError(this.message, {super.key, required this.onRetry});
  final String message;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    final text = Text(
      message,
      style: nrType(
        context,
        NrType.small,
        color: AppTheme.textSecondaryOf(context),
      ),
    );
    final again = NrLink('Try again', onPressed: onRetry);
    return nrVeryLargeText(context)
        ? Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [text, again],
          )
        : Row(
            children: [
              Expanded(child: text),
              const SizedBox(width: s16),
              again,
            ],
          );
  }
}

// ---------------------------------------------------------------------------
// Tabs, chips, answers and status

/// One tab or chip of [NrTabs] or [NrChipBar].
class NrChipItem<T> {
  const NrChipItem(
    this.value,
    this.label, {
    this.count,
    this.needsYou = false,
    this.key,
  });
  final T value;
  final String label;

  /// Leave null while the count is unknown; never pass a guess.
  final int? count;

  /// Orange count while there is something for the owner to do.
  final bool needsYou;
  final Key? key;
}

/// Tabs in equal parts on one soft track, 48 high, or 56 with a number over each
/// name. When the words do not fit at the present text size they scroll instead.
class NrTabs<T> extends StatelessWidget {
  const NrTabs({
    super.key,
    required this.items,
    required this.selected,
    required this.onSelected,
    this.numbers = false,
  });

  final List<NrChipItem<T>> items;
  final T selected;
  final ValueChanged<T> onSelected;

  /// Number over the name. A number that is not known shows as a dash.
  final bool numbers;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final style = nrType(
        context,
        numbers ? NrType.small : NrType.text,
        strong: true,
      );
      bool fit(int n) => items.every(
        (i) =>
            nrTextWidth(context, i.label, style) <=
            (box.maxWidth - s8 - s4 * (n - 1)) / n - s8,
      );
      // With large text the numbers stand two by two: all of them stay in
      // sight.
      final columns = fit(items.length)
          ? items.length
          : numbers && items.length.isEven && fit(2)
          ? 2
          : 0;
      if (columns == 0) {
        return NrChipBar<T>(
          items: items,
          selected: selected,
          onSelected: onSelected,
          padding: EdgeInsets.zero,
          // Beside a button it must not run under it.
          clip: box.maxWidth < MediaQuery.sizeOf(context).width - s16 * 2 - .5,
          look: NrChipLook.tab,
        );
      }
      Widget tab(NrChipItem<T> item) => Expanded(
        child: NrChip(
          key: item.key,
          look: numbers ? NrChipLook.numberTab : NrChipLook.tab,
          sidePadding: s4,
          label: item.label,
          count: item.count,
          needsYou: item.needsYou,
          selected: item.value == selected,
          onTap: () => onSelected(item.value),
        ),
      );
      return DecoratedBox(
        decoration: ShapeDecoration(
          color: NrColors.of(context).soft,
          shape: nrShape(NrRadius.card),
        ),
        child: Padding(
          padding: const EdgeInsets.all(s4),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            spacing: s4,
            children: [
              for (var at = 0; at < items.length; at += columns)
                Row(
                  spacing: s4,
                  children: [
                    for (final item in items.skip(at).take(columns)) tab(item),
                  ],
                ),
            ],
          ),
        ),
      );
    },
  );
}

/// Width of [text] on one line at the text size of the phone.
double nrTextWidth(BuildContext context, String text, TextStyle style) {
  final painter = TextPainter(
    text: TextSpan(text: text, style: style),
    textDirection: TextDirection.ltr,
    textScaler: MediaQuery.textScalerOf(context),
    maxLines: 1,
  )..layout();
  final width = painter.width;
  painter.dispose();
  return width.ceilToDouble();
}

/// Single-choice chips in one horizontally scrolling line. It brings its own
/// side margin for a page without one; inside [NrPage] pass a zero [padding].
class NrChipBar<T> extends StatefulWidget {
  const NrChipBar({
    super.key,
    required this.items,
    required this.selected,
    required this.onSelected,
    this.padding = const EdgeInsets.symmetric(horizontal: nrGutter),
    this.look = NrChipLook.chip,
    this.clip = false,
  });

  final List<NrChipItem<T>> items;
  final T? selected;
  final ValueChanged<T> onSelected;
  final EdgeInsets padding;
  final NrChipLook look;

  /// Cuts the chips at the edges of the bar. Without it and with a zero
  /// [padding] they scroll to the edges of the page.
  final bool clip;

  @override
  State<NrChipBar<T>> createState() => _NrChipBarState<T>();
}

class _NrChipBarState<T> extends State<NrChipBar<T>> {
  final _selectedKey = GlobalKey();

  @override
  void initState() {
    super.initState();
    _reveal(animate: false);
  }

  @override
  void didUpdateWidget(NrChipBar<T> old) {
    super.didUpdateWidget(old);
    if (old.selected != widget.selected) {
      _reveal();
    } else if (!listEquals(_counts(old), _counts(widget))) {
      // Counts that arrive later widen the chips and can push the selected one
      // over the edge. A chip the owner scrolled away stays away.
      _reveal(animate: false, onlyIfShowing: true);
    }
  }

  List<int?> _counts(NrChipBar<T> bar) => [for (final i in bar.items) i.count];

  void _reveal({bool animate = true, bool onlyIfShowing = false}) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final target = _selectedKey.currentContext;
      if (!mounted || target == null) return;
      final position = Scrollable.maybeOf(target)?.position;
      final box = target.findRenderObject();
      if (position == null || box == null) return;
      final viewport = RenderAbstractViewport.maybeOf(box);
      if (viewport == null || !position.hasContentDimensions) return;
      // Moves only when the chip is cut off at one of the two edges, and then
      // keeps the page margin beside it.
      final atStart = viewport.getOffsetToReveal(box, 0).offset;
      final atEnd = viewport.getOffsetToReveal(box, 1).offset;
      final now = position.pixels;
      final width = position.viewportDimension;
      if (onlyIfShowing && (now >= atStart + width || now <= atEnd - width)) {
        return;
      }
      var to = now;
      if (to < atEnd + widget.padding.right) to = atEnd + widget.padding.right;
      if (to > atStart - widget.padding.left) {
        to = atStart - widget.padding.left;
      }
      to = to.clamp(position.minScrollExtent, position.maxScrollExtent);
      if ((to - now).abs() < .5) return;
      final motion = nrMotion(context);
      if (animate && motion > Duration.zero) {
        position.animateTo(to, duration: motion, curve: Curves.easeOutCubic);
      } else {
        position.jumpTo(to);
      }
    });
  }

  @override
  Widget build(BuildContext context) => SingleChildScrollView(
    scrollDirection: Axis.horizontal,
    padding: widget.padding,
    clipBehavior: widget.padding == EdgeInsets.zero && !widget.clip
        ? Clip.none
        : Clip.hardEdge,
    child: Row(
      children: [
        for (var i = 0; i < widget.items.length; i++) ...[
          if (i > 0) const SizedBox(width: s8),
          KeyedSubtree(
            key: widget.items[i].value == widget.selected ? _selectedKey : null,
            child: NrChip(
              key: widget.items[i].key,
              look: widget.look,
              label: widget.items[i].label,
              count: widget.items[i].count,
              needsYou: widget.items[i].needsYou,
              selected: widget.items[i].value == widget.selected,
              onTap: () => widget.onSelected(widget.items[i].value),
            ),
          ),
        ],
      ],
    ),
  );
}

enum NrChipLook {
  /// 36 high inside a 48 touch area: a job role, a filter.
  chip,

  /// 48 high tab, number before the name.
  tab,

  /// 56 high tab, number over the name.
  numberTab,
}

/// One chip or tab that can be chosen.
class NrChip extends StatelessWidget {
  const NrChip({
    super.key,
    required this.label,
    this.onTap,
    this.selected = false,
    this.count,
    this.needsYou = false,
    this.icon,
    this.look = NrChipLook.chip,
    this.sidePadding = s12,
    this.onRemove,
  });

  final String label;
  final VoidCallback? onTap;
  final bool selected;
  final int? count;
  final bool needsYou;
  final String? icon;
  final NrChipLook look;
  final double sidePadding;

  /// An active filter: the chip has a cross and a tap takes it off.
  final VoidCallback? onRemove;

  @override
  Widget build(BuildContext context) {
    final onRemove = this.onRemove;
    final onTap = onRemove ?? this.onTap;
    final selected = this.selected || onRemove != null;
    final c = NrColors.of(context);
    final chip = look == NrChipLook.chip;
    final numberTab = look == NrChipLook.numberTab;
    final ink = selected
        ? c.link
        : chip
        ? c.text
        : c.text2;
    final attention = needsYou && (count ?? 0) > 0;
    final numberInk = attention
        ? c.needsYouText
        : numberTab && !selected
        ? c.text
        : ink;
    void tap() {
      HapticFeedback.selectionClick();
      onTap?.call();
    }

    final name = Text(
      label,
      // A long answer or filter wraps when it is wider than the page.
      maxLines: chip ? null : 1,
      style: nrType(
        context,
        look == NrChipLook.tab ? NrType.text : NrType.small,
        strong: true,
        color: ink,
      ),
    );
    final Widget words;
    if (numberTab) {
      words = Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            count == null ? '–' : '$count',
            maxLines: 1,
            style: nrType(context, NrType.title, color: numberInk),
          ),
          name,
        ],
      );
    } else {
      words = Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (icon != null) ...[
            LucideIcon(icon!, size: s16, color: ink),
            const SizedBox(width: s8),
          ] else if (chip && selected && onRemove == null && count == null) ...[
            LucideIcon('check', size: s16, color: ink),
            const SizedBox(width: s8),
          ],
          if (count != null) ...[
            Text(
              '$count',
              maxLines: 1,
              style: nrType(
                context,
                NrType.small,
                strong: true,
                color: numberInk,
              ),
            ),
            const SizedBox(width: s4),
          ],
          Flexible(child: name),
          if (onRemove != null) ...[
            const SizedBox(width: s8),
            LucideIcon('x', size: s16, color: ink),
          ],
        ],
      );
    }
    final OutlinedBorder shape = chip
        ? const StadiumBorder()
        : nrShape(NrRadius.inside(NrRadius.card, s4));
    return Semantics(
      container: true,
      button: true,
      selected: selected,
      label: onRemove != null
          ? 'Remove filter $label'
          : count == null
          ? label
          : '$label, $count',
      onTap: onTap == null ? null : tap,
      excludeSemantics: true,
      child: NrBone(
        shape: shape,
        child: Material(
          type: MaterialType.transparency,
          child: InkWell(
            customBorder: shape,
            onTap: onTap == null ? null : tap,
            child: Padding(
              padding: EdgeInsets.symmetric(vertical: chip ? 6 : 0),
              child: NrFocusRing(
                shape: shape,
                child: AnimatedContainer(
                  duration: NrMotion.toggle.of(context),
                  constraints: BoxConstraints(
                    minHeight: switch (look) {
                      NrChipLook.chip => 36,
                      NrChipLook.tab => s48,
                      NrChipLook.numberTab => s56,
                    },
                  ),
                  decoration: ShapeDecoration(
                    color: chip
                        ? (selected ? c.selected : c.card)
                        : c.card.withValues(alpha: selected ? 1 : 0),
                    shape: shape.copyWith(
                      side: switch ((chip, selected)) {
                        (true, false) => BorderSide(color: c.controlEdge),
                        (_, true) when onRemove == null => BorderSide(
                          color: c.selectedEdge,
                          width: 2,
                        ),
                        _ => BorderSide(
                          color: c.selectedEdge.withValues(alpha: 0),
                        ),
                      },
                    ),
                  ),
                  padding: EdgeInsets.symmetric(
                    horizontal: sidePadding,
                    vertical: s4,
                  ),
                  child: Center(widthFactor: 1, heightFactor: 1, child: words),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// One answer of an [NrChoiceGrid].
class NrChoice<T> {
  const NrChoice(this.value, this.label, {this.detail, this.icon, this.key});
  final T value;
  final String label;

  /// Explains a large choice, 72 high, such as "Practice".
  final String? detail;

  /// Such as `sun` for Light. The tick then stands at the end.
  final String? icon;
  final Key? key;
}

/// Answers to choose from. In two equal columns when every word fits on one
/// line, else one under the other. A chosen one has a thick edge, a fill and a
/// tick.
class NrChoiceGrid<T> extends StatelessWidget {
  const NrChoiceGrid({
    super.key,
    required this.choices,
    required this.selected,
    required this.onSelected,
    this.multi = false,
    this.columns,
  });

  final List<NrChoice<T>> choices;

  /// What is chosen; empty when nothing is. Never choose for the owner.
  final Set<T> selected;

  /// The answer that was tapped. With [multi] it turns on or off.
  final ValueChanged<T>? onSelected;

  /// More than one can be chosen.
  final bool multi;

  /// 1 or 2 instead of what fits. Very large text always has one.
  final int? columns;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final style = nrType(context, NrType.text, strong: true);
      final (side, gap) = _ChoiceBox.sideOf(context);
      final icons = choices.any((c) => c.icon != null);
      // Beside the words: padding, tick and its gap.
      final beside =
          (box.maxWidth - s8) / 2 -
          side * 2 -
          s16 -
          gap -
          (icons ? s24 + gap : 0);
      // With large text a tick that finds no room goes into the corner.
      final corner = nrLargeText(context) && !icons;
      final room = corner ? beside + s16 + gap : beside;
      final two =
          !nrVeryLargeText(context) &&
          choices.length > 1 &&
          (columns == null
              ? choices.every(
                  (choice) =>
                      choice.detail == null &&
                      nrTextWidth(context, choice.label, style) <= room,
                )
              : columns == 2);
      Widget cell(NrChoice<T> choice) => _ChoiceBox(
        key: choice.key,
        label: choice.label,
        detail: choice.detail,
        icon: choice.icon,
        multi: multi,
        tickInCorner:
            corner && two && nrTextWidth(context, choice.label, style) > beside,
        selected: selected.contains(choice.value),
        onTap: onSelected == null ? null : () => onSelected!(choice.value),
      );
      final step = two ? 2 : 1;
      return Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (var i = 0; i < choices.length; i += step) ...[
            if (i > 0) const SizedBox(height: s8),
            if (two)
              Row(
                children: [
                  Expanded(child: cell(choices[i])),
                  const SizedBox(width: s8),
                  Expanded(
                    child: i + 1 < choices.length
                        ? cell(choices[i + 1])
                        : const SizedBox(),
                  ),
                ],
              )
            else
              cell(choices[i]),
          ],
        ],
      );
    },
  );
}

class _ChoiceBox extends StatelessWidget {
  const _ChoiceBox({
    super.key,
    required this.label,
    required this.detail,
    required this.icon,
    required this.multi,
    required this.tickInCorner,
    required this.selected,
    required this.onTap,
  });
  final String label;
  final String? detail;
  final String? icon;
  final bool multi;

  /// The words fill the box, so the tick stands above their end.
  final bool tickInCorner;
  final bool selected;
  final VoidCallback? onTap;

  /// Padding and gap of a short answer: less with large text, so that two still
  /// stand side by side on a small phone.
  static (double side, double gap) sideOf(BuildContext context) =>
      nrLargeText(context) && !nrVeryLargeText(context) ? (s4, s4) : (s16, s8);

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final (side, gap) = detail == null ? sideOf(context) : (s16, s16);
    void tap() {
      HapticFeedback.selectionClick();
      onTap!();
    }

    return Semantics(
      container: true,
      button: true,
      enabled: onTap != null,
      checked: multi ? selected : null,
      selected: multi ? null : selected,
      inMutuallyExclusiveGroup: !multi,
      label: detail == null ? label : '$label. $detail',
      onTap: onTap == null ? null : tap,
      excludeSemantics: true,
      child: Material(
        color: selected ? c.selected : c.card,
        shape: nrShape(
          NrRadius.control,
          side: BorderSide(
            color: selected ? c.selectedEdge : c.controlEdge,
            width: selected ? 2 : 1,
          ),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap == null ? null : tap,
          child: Stack(
            children: [
              ConstrainedBox(
                constraints: BoxConstraints(
                  minHeight: detail == null ? s48 : 72,
                ),
                child: Padding(
                  padding: EdgeInsets.symmetric(horizontal: side, vertical: s8),
                  child: Row(
                    mainAxisAlignment: detail == null
                        ? MainAxisAlignment.center
                        : MainAxisAlignment.start,
                    children: [
                      if (icon != null) ...[
                        LucideIcon(
                          icon!,
                          size: s24,
                          color: selected ? c.link : c.text,
                        ),
                        SizedBox(width: gap),
                      ] else if (selected &&
                          detail == null &&
                          !tickInCorner) ...[
                        LucideIcon('check', size: s16, color: c.link),
                        SizedBox(width: gap),
                      ],
                      Flexible(
                        // The tick of a large choice stands at the right edge.
                        fit: detail == null ? FlexFit.loose : FlexFit.tight,
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              label,
                              style: nrType(
                                context,
                                NrType.text,
                                strong: true,
                                color: selected
                                    ? c.link
                                    : onTap == null
                                    ? c.text2
                                    : c.text,
                              ),
                            ),
                            if (detail != null)
                              Text(
                                detail!,
                                style: nrType(context, NrType.small),
                              ),
                          ],
                        ),
                      ),
                      if (selected && (icon != null || detail != null)) ...[
                        SizedBox(width: gap),
                        LucideIcon('check', size: s16, color: c.link),
                      ],
                    ],
                  ),
                ),
              ),
              if (selected && tickInCorner)
                Positioned(
                  top: s4,
                  right: s8,
                  child: LucideIcon('check', size: s16, color: c.link),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

/// A form field with its label above it, also while it is empty. The label is
/// also the spoken name of the field, so [child] must not name itself again.
class NrLabelled extends StatelessWidget {
  const NrLabelled(this.label, {super.key, required this.child});
  final String label;

  /// A `TextField` or a drop-down without a `labelText`.
  final Widget child;

  @override
  Widget build(BuildContext context) => Column(
    mainAxisSize: MainAxisSize.min,
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      ExcludeSemantics(
        child: Text(label, style: nrType(context, NrType.text, strong: true)),
      ),
      const SizedBox(height: s8),
      Semantics(label: label, child: child),
    ],
  );
}

/// What a colour says. [needsYou] is the only orange, [success] only for a
/// confirmed result, [danger] only for a failure.
enum NrTone { neutral, info, success, needsYou, danger }

(Color fill, Color ink) nrToneColors(BuildContext context, NrTone tone) {
  final c = NrColors.of(context);
  return switch (tone) {
    NrTone.neutral => (c.soft, c.text2),
    NrTone.info => (c.selected, c.link),
    NrTone.success => (c.confirmedSoft, c.confirmed),
    NrTone.needsYou => (c.needsYouSoft, c.needsYouText),
    NrTone.danger => (c.failedSoft, c.failed),
  };
}

/// Status in words, with an icon where there is room. No pill, no dot.
class NrStatusPill extends StatelessWidget {
  const NrStatusPill(
    this.label, {
    super.key,
    this.tone = NrTone.neutral,
    this.icon,
  });
  final String label;
  final NrTone tone;
  final String? icon;

  @override
  Widget build(BuildContext context) {
    final (_, ink) = nrToneColors(context, tone);
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        if (icon != null) ...[
          LucideIcon(icon!, size: s16, color: ink),
          const SizedBox(width: s4),
        ],
        Flexible(
          child: Text(
            label,
            style: nrType(context, NrType.small, strong: true, color: ink),
          ),
        ),
      ],
    );
  }
}

/// Kept for old calls: an [NrBlock] with its one or two buttons.
class NrNeedsYou extends StatelessWidget {
  const NrNeedsYou({
    super.key,
    required this.title,
    required this.actionLabel,
    required this.onAction,
    this.message,
    this.overline,
    this.busy = false,
    this.actionKey,
    this.child,
    this.secondaryLabel,
    this.onSecondary,
    this.secondaryKey,
    this.titleType = NrType.title,
    this.quiet = false,
  });

  final String title;
  final String? message;

  /// Above the title, such as a clock and the time that is left.
  final Widget? overline;
  final String actionLabel;
  final VoidCallback? onAction;
  final bool busy;
  final Key? actionKey;

  /// Optional content between the message and the buttons.
  final Widget? child;

  /// Second action, as words beside the button; under it with large text.
  final String? secondaryLabel;
  final VoidCallback? onSecondary;
  final Key? secondaryKey;

  /// Pass `title` when something else on the screen has the largest size.
  final NrType titleType;

  /// Pass true while another button on the screen is the filled one.
  final bool quiet;

  @override
  Widget build(BuildContext context) {
    return NrBlock(
      title: title,
      message: message,
      overline: overline,
      titleType: titleType,
      actions: [
        NrButton(
          key: actionKey,
          label: actionLabel,
          onPressed: onAction,
          busy: busy,
          kind: quiet ? NrButtonKind.needsYouPlain : NrButtonKind.needsYou,
        ),
        if (secondaryLabel != null)
          NrButton(
            key: secondaryKey,
            label: secondaryLabel!,
            onPressed: onSecondary,
            kind: NrButtonKind.needsYouPlain,
          ),
      ],
      child: child,
    );
  }
}

// ---------------------------------------------------------------------------
// Figures

/// Number with what it counts underneath. Pass null for [value] when it is not
/// known; a dash is shown.
class NrStatFigure extends StatelessWidget {
  const NrStatFigure({
    super.key,
    required this.value,
    required this.label,
    this.detail,
    this.size = 20,
    this.color,
    this.labelColor,
    this.onTap,
    this.opens = false,
  });

  final int? value;
  final String label;

  /// Quiet text beside the number, such as "of 100".
  final String? detail;

  /// Kept for old calls; every figure has the size of a title.
  final double size;

  final Color? color;
  final Color? labelColor;
  final VoidCallback? onTap;

  /// Draws a small chevron after the label, for a figure that opens its list.
  final bool opens;

  @override
  Widget build(BuildContext context) {
    final quiet = labelColor ?? AppTheme.textSecondaryOf(context);
    final small = nrType(context, NrType.small, color: quiet);
    final figure = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        FittedBox(
          fit: BoxFit.scaleDown,
          alignment: Alignment.centerLeft,
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.baseline,
            textBaseline: TextBaseline.alphabetic,
            children: [
              AnimatedSwitcher(
                duration: nrMotion(context),
                child: Text(
                  value == null ? '–' : '$value',
                  key: ValueKey(value),
                  style: nrType(context, NrType.title, color: color),
                ),
              ),
              if (detail != null) ...[
                const SizedBox(width: s4),
                Text(detail!, style: small),
              ],
            ],
          ),
        ),
        Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Flexible(
              child: Text(
                label,
                textWidthBasis: TextWidthBasis.longestLine,
                style: small,
              ),
            ),
            if (opens) ...[
              const SizedBox(width: s4),
              LucideIcon('chevron-right', size: s16, color: quiet),
            ],
          ],
        ),
      ],
    );
    final merged = MergeSemantics(child: figure);
    if (onTap == null) return merged;
    return InkWell(
      customBorder: nrShape(NrRadius.tile),
      onTap: onTap,
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: s48),
        child: merged,
      ),
    );
  }
}

/// Ring of 40 with an icon in it, for a daily limit. Say the numbers beside it.
class NrRing extends StatelessWidget {
  const NrRing({
    super.key,
    required this.value,
    required this.icon,
    this.tint = NrTint.jobs,
  });

  /// 0 to 1, and it stops at full. Null when there is no limit: no progress.
  final double? value;
  final String icon;
  final NrTint tint;

  @override
  Widget build(BuildContext context) {
    final (track, ink) = nrTintColors(context, tint);
    return ExcludeSemantics(
      child: CustomPaint(
        size: const Size.square(40),
        painter: _RingPainter(track, ink, (value ?? 0).clamp(0, 1).toDouble()),
        child: SizedBox.square(
          dimension: 40,
          child: Center(
            child: LucideIcon(icon, size: s16, color: ink),
          ),
        ),
      ),
    );
  }
}

class _RingPainter extends CustomPainter {
  const _RingPainter(this.track, this.ink, this.value);
  final Color track;
  final Color ink;
  final double value;

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = s4
      ..strokeCap = StrokeCap.round
      ..color = track;
    final ring = (Offset.zero & size).deflate(2);
    canvas.drawOval(ring, paint);
    if (value > 0) {
      canvas.drawArc(
        ring,
        -math.pi / 2,
        math.pi * 2 * value,
        false,
        paint..color = ink,
      );
    }
  }

  @override
  bool shouldRepaint(_RingPainter old) =>
      old.track != track || old.ink != ink || old.value != value;
}

class NrBar {
  const NrBar(this.label, this.value, {this.highlight = false});

  /// Axis label under the bar, such as "Mon".
  final String label;
  final int value;

  /// The day in focus, normally today.
  final bool highlight;
}

/// One-series bar chart from zero. The highlighted and tallest bars carry
/// their value; an empty day keeps a short stub so the rhythm stays readable.
class NrBarChart extends StatelessWidget {
  const NrBarChart({
    super.key,
    required this.bars,
    this.semanticLabel,
    this.height = 96,
    this.showAll = false,
  });

  final List<NrBar> bars;

  /// Leads the spoken summary, such as "Applications in the last 7 days".
  final String? semanticLabel;

  /// Height of the plot, without the day labels.
  final double height;

  /// A number above every bar, for the full chart in a sheet.
  final bool showAll;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final top = bars.fold<int>(0, (m, b) => math.max(m, b.value));
    final values = [for (final b in bars) '${b.label} ${b.value}'].join(', ');
    return Semantics(
      container: true,
      label: semanticLabel == null ? values : '$semanticLabel: $values',
      excludeSemantics: true,
      child: MediaQuery.withClampedTextScaling(
        maxScaleFactor: 1.3,
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.end,
          children: [
            for (final bar in bars)
              Expanded(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    if (bar.value > 0 &&
                        (showAll || bar.highlight || bar.value == top))
                      Text(
                        '${bar.value}',
                        maxLines: 1,
                        style: nrType(context, NrType.small, strong: true),
                      ),
                    const SizedBox(height: s4),
                    Padding(
                      padding: const EdgeInsets.symmetric(horizontal: s4),
                      child: AnimatedContainer(
                        duration: NrMotion.line.of(context),
                        curve: NrMotion.line.curve,
                        constraints: const BoxConstraints(maxWidth: s32),
                        height: bar.value <= 0
                            ? s4
                            : math.max(s8, (height - s24) * bar.value / top),
                        decoration: BoxDecoration(
                          color: bar.value <= 0
                              ? c.hairline
                              : bar.highlight
                              ? c.button
                              : c.barOther,
                          borderRadius: BorderRadius.circular(s4),
                        ),
                      ),
                    ),
                    const SizedBox(height: s8),
                    FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Text(
                        bar.label,
                        maxLines: 1,
                        style: nrType(
                          context,
                          NrType.small,
                          strong: bar.highlight,
                          color: c.text2,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
          ],
        ),
      ),
    );
  }
}

/// First letter of a person or company on a 40 tile. Decorative: the name itself
/// must be on screen as text.
class NrMonogram extends StatelessWidget {
  const NrMonogram(this.name, {super.key, this.size = 40});
  final String name;
  final double size;

  static String initials(String name) {
    final words = name
        .split(RegExp(r'[^\p{L}\p{N}]+', unicode: true))
        .where((w) => w.isNotEmpty)
        .toList();
    if (words.isEmpty) return '?';
    String first(String w) => String.fromCharCode(w.runes.first).toUpperCase();
    return words.length == 1
        ? first(words.first)
        : first(words[0]) + first(words[1]);
  }

  @override
  Widget build(BuildContext context) {
    final (fill, ink) = nrTintColors(context, NrTint.jobs);
    return ExcludeSemantics(
      child: Container(
        width: size,
        height: size,
        alignment: Alignment.center,
        decoration: ShapeDecoration(color: fill, shape: nrShape(NrRadius.tile)),
        child: Text(
          initials(name).characters.first,
          textScaler: TextScaler.noScaling,
          style: nrType(context, NrType.text, strong: true, color: ink),
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// Loading and empty states

/// One still grey block. New code builds the real layout in an [NrSkeletonOf]
/// instead.
class NrSkeleton extends StatelessWidget {
  const NrSkeleton({
    super.key,
    this.width,
    this.height = s16,
    this.radius = NrRadius.tile,
  });
  final double? width;
  final double height;
  final double radius;

  @override
  Widget build(BuildContext context) => SizedBox(
    width: width,
    height: height,
    child: DecoratedBox(
      decoration: ShapeDecoration(
        color: NrColors.of(context).bone,
        shape: nrShape(radius),
      ),
    ),
  );
}

/// A card of rows while a list loads.
class NrSkeletonList extends StatelessWidget {
  const NrSkeletonList({
    super.key,
    this.rows = 6,
    this.leading = true,
    this.padding = const EdgeInsets.symmetric(
      horizontal: nrGutter,
      vertical: s8,
    ),
  });
  final int rows;
  final bool leading;
  final EdgeInsets padding;

  @override
  Widget build(BuildContext context) => NrSkeletonOf(
    // Clips instead of overflowing in a short space.
    child: SingleChildScrollView(
      primary: false,
      physics: const NeverScrollableScrollPhysics(),
      padding: padding,
      child: NrGroup(
        children: [
          for (var i = 0; i < rows; i++)
            NrListRow(
              icon: leading ? 'circle' : null,
              title: nrFake(i.isEven ? 20 : 15),
              subtitle: nrFake(i.isEven ? 14 : 22),
            ),
        ],
      ),
    ),
  );
}

/// Kept for old calls of [NrEmpty]. To be deleted.
enum NrIllustrationKind { disconnected, jobs, search, done, quiet }

/// Kept for old calls and empty: pages without data have words and one button.
/// To be deleted.
class NrIllustration extends StatelessWidget {
  const NrIllustration(this.kind, {super.key});
  final NrIllustrationKind kind;

  @override
  Widget build(BuildContext context) => const SizedBox.shrink();
}

/// Kept for old calls: [NrNothing], without a picture. To be deleted.
class NrEmpty extends StatelessWidget {
  const NrEmpty({
    super.key,
    required this.title,
    required this.message,
    this.kind = NrIllustrationKind.jobs,
    this.actionLabel,
    this.onAction,
    this.actionKey,
    this.secondary,
  });

  final String title;
  final String message;

  /// Without effect.
  final NrIllustrationKind kind;
  final String? actionLabel;
  final VoidCallback? onAction;
  final Key? actionKey;
  final Widget? secondary;

  @override
  Widget build(BuildContext context) => NrNothing(
    title: title,
    message: message,
    actionLabel: actionLabel,
    onAction: onAction,
    actionKey: actionKey,
    secondary: secondary,
  );
}

// ---------------------------------------------------------------------------
// Inputs, bars and sheets

/// Search field, 56.
class NrSearchField extends StatelessWidget {
  const NrSearchField({
    super.key,
    required this.controller,
    required this.hint,
    this.fieldKey,
    this.onChanged,
    this.onSubmitted,
    this.focusNode,
    this.trailing,
    this.clearTooltip = 'Clear search',
    this.onCleared,
    this.enabled = true,
    this.icon = 'search',
    this.autofocus = false,
    this.textInputAction = TextInputAction.search,
  });

  final TextEditingController controller;
  final String hint;
  final Key? fieldKey;
  final ValueChanged<String>? onChanged;
  final ValueChanged<String>? onSubmitted;
  final FocusNode? focusNode;

  /// Shown at the end, after the clear button.
  final Widget? trailing;
  final String clearTooltip;
  final VoidCallback? onCleared;
  final bool enabled;

  /// Lucide name, for a field that narrows the search, such as a place.
  final String icon;
  final bool autofocus;
  final TextInputAction textInputAction;

  @override
  Widget build(BuildContext context) {
    final muted = AppTheme.textSecondaryOf(context);
    return ValueListenableBuilder(
      valueListenable: controller,
      builder: (context, text, _) => TextField(
        key: fieldKey,
        controller: controller,
        focusNode: focusNode,
        enabled: enabled,
        onChanged: onChanged,
        onSubmitted: onSubmitted,
        autofocus: autofocus,
        textInputAction: textInputAction,
        style: nrType(context, NrType.text),
        decoration: InputDecoration(
          hintText: hint,
          prefixIcon: Padding(
            padding: const EdgeInsets.symmetric(horizontal: s16),
            child: Center(
              widthFactor: 1,
              heightFactor: 1,
              child: LucideIcon(icon, size: s24, color: muted),
            ),
          ),
          prefixIconConstraints: const BoxConstraints(minHeight: s48),
          suffixIcon: text.text.isEmpty && trailing == null
              ? null
              : Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    if (text.text.isNotEmpty)
                      IconButton(
                        tooltip: clearTooltip,
                        icon: LucideIcon('x', size: s24, color: muted),
                        onPressed: () {
                          controller.clear();
                          onChanged?.call('');
                          onCleared?.call();
                        },
                      ),
                    if (trailing != null)
                      Padding(
                        padding: const EdgeInsets.only(right: s4),
                        child: trailing,
                      ),
                  ],
                ),
        ),
      ),
    );
  }
}

/// Bar at the bottom of a screen for its main or selection actions. Give
/// it to `Scaffold.bottomNavigationBar` of a Scaffold with `extendBody: true`.
/// In a tab it takes the place of the navigation bar by itself. With very large
/// text keep only the main button in it.
class NrActionBar extends StatefulWidget {
  const NrActionBar({super.key, required this.child});
  final Widget child;

  @override
  State<NrActionBar> createState() => _NrActionBarState();
}

class _NrActionBarState extends State<NrActionBar> {
  NrBarHost? _host;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final scope = context.dependOnInheritedWidgetOfExactType<NrBarScope>();
    // A page under another one, or in another tab, keeps its bar but must not
    // hide the navigation there.
    final host = TickerMode.valuesOf(context).enabled ? scope?.host : null;
    if (host == _host) return;
    _host?._report(this, false);
    _host = host?.._report(this, true);
  }

  @override
  void dispose() {
    _host?._report(this, false);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => NrGlass(
    edge: NrGlassEdge.top,
    tint: NrColors.of(context).glassBar,
    child: Padding(
      padding: EdgeInsets.fromLTRB(
        s16,
        s12,
        s16,
        s12 + MediaQuery.paddingOf(context).bottom,
      ),
      child: widget.child,
    ),
  );
}
