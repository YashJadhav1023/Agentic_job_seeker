/// Building blocks shared by every NextRole screen. Exported by
/// `nextrole.dart`, so screens need only that import.
library;

import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';

import '../theme.dart';
import 'lucide_icon.dart';
import 'nextrole.dart'
    show
        NrBrandMark,
        NrCard,
        NrIconTile,
        NrSwitch,
        NrTint,
        nrBlockGap,
        nrGutter,
        nrTintColors,
        nrType;
import 'nr_ambient.dart';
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

/// Body of every screen: the light, one scrolling column of [children] with the
/// side margin, and a [header] that turns to glass once the page has scrolled.
/// Give it to a `Scaffold` without an app bar. Put the space between blocks
/// ([nrBlockGap]) between the children.
class NrPage extends StatefulWidget {
  const NrPage({
    super.key,
    required this.header,
    required this.children,
    this.onRefresh,
    this.light = NrLight.page,
    this.controller,
    this.maxWidth = 720,
  });

  /// Usually an [NrHeader]. Null leaves only the strip under the status bar.
  final Widget? header;
  final List<Widget> children;
  final Future<void> Function()? onRefresh;
  final NrLight light;
  final ScrollController? controller;
  final double maxWidth;

  @override
  State<NrPage> createState() => _NrPageState();
}

class _NrPageState extends State<NrPage> {
  final _pixels = ValueNotifier<double>(0);
  ScrollController? _own;

  ScrollController get _controller =>
      widget.controller ?? (_own ??= ScrollController());

  @override
  void dispose() {
    _pixels.dispose();
    _own?.dispose();
    super.dispose();
  }

  bool _moved(ScrollMetrics m, int depth) {
    if (depth == 0 && m.axis == Axis.vertical) {
      _pixels.value = m.pixels.clamp(0, 65).toDouble();
    }
    return false;
  }

  void _toTop() {
    if (!_controller.hasClients) return;
    final motion = nrMotion(context, 300);
    if (motion == Duration.zero) {
      _controller.jumpTo(0);
    } else {
      _controller.animateTo(0, duration: motion, curve: Curves.easeOutCubic);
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
            child: _centred(child),
          );
        }

        Widget list = ListView(
          controller: _controller,
          physics: const AlwaysScrollableScrollPhysics(),
          padding: EdgeInsets.fromLTRB(
            s16,
            top + s8 - raised,
            s16,
            bottom + s16,
          ),
          children: [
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
            LayoutId(id: 0, child: NrAmbient(light: widget.light)),
            LayoutId(id: 1, child: body),
            LayoutId(
              id: 2,
              child: ValueListenableBuilder(
                valueListenable: _pixels,
                child: SafeArea(
                  bottom: false,
                  child: header == null
                      ? const SizedBox(width: double.infinity)
                      : ConstrainedBox(
                          constraints: const BoxConstraints(minHeight: s56),
                          child: _centred(header),
                        ),
                ),
                builder: (context, pixels, child) => NrGlass(
                  edge: NrGlassEdge.bottom,
                  tint: NrColors.of(context).glassBar,
                  // No words reach the header in the first 16.
                  amount: (pixels / s16).clamp(0.0, 1.0),
                  child: child!,
                ),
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
    final arrow = back ?? (onBack != null || Navigator.canPop(context));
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
                  _textWidth(context, word, nrType(context, NrType.title)) >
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
          const NrBrandMark(),
          const SizedBox(width: s16),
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
  /// Filled, 56. One per screen, and none while something needs the owner.
  primary,

  /// The main button while something is still missing, 56, no fill. It can be
  /// tapped and says what is missing.
  primaryOutlined,

  /// Second action, 48.
  tonal,

  /// Quiet action with an edge, 48, such as Stop.
  outlined,

  /// Orange, 48, only inside a needs-you block.
  needsYou,

  /// Words in the orange of a needs-you block, 48.
  needsYouPlain,

  /// Red tint, 48, for delete.
  danger,

  /// Words only, 48.
  plain,
}

/// Button with round ends. Grows with large text instead of clipping.
class NrButton extends StatefulWidget {
  const NrButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.icon,
    this.kind = NrButtonKind.primary,
    this.busy = false,
    this.height,
    this.expand = true,
  });

  final String label;
  final VoidCallback? onPressed;
  final String? icon;
  final NrButtonKind kind;

  /// Shows a spinner and blocks taps.
  final bool busy;

  /// Least height when it is not the one of the [kind].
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
    final NrButton(:kind, :label, :onPressed, :busy, :icon, :expand) = widget;
    final enabled = onPressed != null && !busy;
    var (Color? fill, Color ink, Color? edge) = switch (kind) {
      NrButtonKind.primary => (c.button, c.onButton, null),
      NrButtonKind.primaryOutlined => (null, c.link, c.selectedEdge),
      NrButtonKind.tonal => (c.selected, c.link, c.selectedEdge),
      NrButtonKind.outlined => (null, c.text, c.controlEdge),
      NrButtonKind.needsYou => (c.needsYouFill, c.needsYouOn, c.needsYouMark),
      NrButtonKind.needsYouPlain => (null, c.needsYouText, null),
      NrButtonKind.danger => (c.failedSoft, c.failed, null),
      NrButtonKind.plain => (null, c.link, null),
    };
    final words =
        kind == NrButtonKind.plain || kind == NrButtonKind.needsYouPlain;
    if (onPressed == null && !busy) {
      ink = c.text2;
      edge = null;
      if (!words) fill = c.soft;
    }
    void press() {
      if (!words && kind != NrButtonKind.tonal) nrHaptic();
      onPressed!();
    }

    final main =
        kind == NrButtonKind.primary || kind == NrButtonKind.primaryOutlined;
    // The corner stays when the words need a second line.
    final corner = BorderRadius.circular((main ? s56 : s48) / 2);
    final motion = nrMotion(context, 120);
    return Semantics(
      container: true,
      button: true,
      enabled: enabled,
      label: label,
      onTap: enabled ? press : null,
      child: ExcludeSemantics(
        child: AnimatedScale(
          scale: _down && motion > Duration.zero ? .98 : 1,
          duration: motion,
          child: Material(
            color: fill ?? Colors.transparent,
            shape: RoundedRectangleBorder(
              borderRadius: corner,
              side: edge == null ? BorderSide.none : BorderSide(color: edge),
            ),
            child: InkWell(
              borderRadius: corner,
              onTap: enabled ? press : null,
              onHighlightChanged: (down) => setState(() => _down = down),
              child: ConstrainedBox(
                constraints: BoxConstraints(
                  minHeight: math.max(s48, widget.height ?? (main ? s56 : s48)),
                  minWidth: s48,
                ),
                child: Padding(
                  padding: EdgeInsets.symmetric(
                    horizontal: switch (kind) {
                      NrButtonKind.primary ||
                      NrButtonKind.primaryOutlined => s24,
                      NrButtonKind.needsYouPlain => s8,
                      _ => s16,
                    },
                    vertical: s8,
                  ),
                  child: Center(
                    widthFactor: expand ? null : 1,
                    heightFactor: 1,
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        if (busy)
                          SizedBox.square(
                            dimension: s16,
                            child: CircularProgressIndicator(
                              strokeWidth: 2,
                              color: ink,
                            ),
                          )
                        else if (icon != null)
                          LucideIcon(icon, size: s24, color: ink),
                        if (busy || icon != null) const SizedBox(width: s8),
                        Flexible(
                          child: Text(
                            label,
                            textAlign: TextAlign.center,
                            // Keeps the icon beside the words when they wrap.
                            textWidthBasis: TextWidthBasis.longestLine,
                            style: nrType(
                              context,
                              NrType.text,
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
  const NrLink(this.label, {super.key, required this.onPressed, this.icon});
  final String label;
  final VoidCallback? onPressed;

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
        borderRadius: BorderRadius.circular(AppTheme.radiusTile),
        onTap: onPressed,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: s48, minWidth: s48),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            mainAxisAlignment: MainAxisAlignment.end,
            children: [
              Flexible(
                child: Text(
                  label,
                  style: nrType(context, NrType.text, strong: true, color: ink),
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
      borderRadius: BorderRadius.circular(AppTheme.radiusTile),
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

/// Icon to tap, 48. [tooltip] is the accessible name.
class NrIconButton extends StatelessWidget {
  const NrIconButton({
    super.key,
    required this.icon,
    required this.tooltip,
    required this.onPressed,
    this.badge = false,
  });

  final String icon;
  final String tooltip;
  final VoidCallback? onPressed;

  /// Orange "needs you" dot. Also say it in [tooltip].
  final bool badge;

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
      if (badge) const Positioned(top: 6, right: 6, child: NrDot()),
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
                        NrType.text,
                        strong: true,
                        color: AppTheme.textSecondaryOf(context),
                      ),
                    ),
                  ),
                  if (trailing != null)
                    trailing!
                  else if (actionLabel != null)
                    NrLink(actionLabel!, onPressed: onAction),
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
            ? 72
            : s16);
    return Container(
      decoration: AppTheme.cardDecoration(context),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(AppTheme.radiusObject),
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
                  const SizedBox(width: s16),
                ],
                Expanded(
                  flex: 3,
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
                  const SizedBox(width: s16),
                  Flexible(
                    flex: 2,
                    child: Text(value!, textAlign: TextAlign.end, style: small),
                  ),
                ],
                if (end != null && !below) ...[
                  const SizedBox(width: s16),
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
          curve: Curves.easeOutCubic,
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

/// Tabs in equal parts, 48 high, or 64 with a number over each name. When the
/// words do not fit at the present text size they scroll instead.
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
      final room = (box.maxWidth - s8 * (items.length - 1)) / items.length;
      final fits = items.every(
        (i) => _textWidth(context, i.label, style) <= room - s8,
      );
      if (!fits) {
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
      return Row(
        children: [
          for (var i = 0; i < items.length; i++) ...[
            if (i > 0) const SizedBox(width: s8),
            Expanded(
              child: NrChip(
                key: items[i].key,
                look: numbers ? NrChipLook.numberTab : NrChipLook.tab,
                sidePadding: s4,
                label: items[i].label,
                count: items[i].count,
                needsYou: items[i].needsYou,
                selected: items[i].value == selected,
                onTap: () => onSelected(items[i].value),
              ),
            ),
          ],
        ],
      );
    },
  );
}

double _textWidth(BuildContext context, String text, TextStyle style) {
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
  /// 32 high inside a 48 touch area: a job role, a filter.
  chip,

  /// 48 high tab, number before the name.
  tab,

  /// 64 high tab, number over the name.
  numberTab,
}

/// One chip or tab that can be chosen.
class NrChip extends StatelessWidget {
  const NrChip({
    super.key,
    required this.label,
    required this.onTap,
    this.selected = false,
    this.count,
    this.needsYou = false,
    this.icon,
    this.look = NrChipLook.chip,
    this.sidePadding = s16,
  });

  final String label;
  final VoidCallback? onTap;
  final bool selected;
  final int? count;
  final bool needsYou;
  final String? icon;
  final NrChipLook look;
  final double sidePadding;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final chip = look == NrChipLook.chip;
    final numberTab = look == NrChipLook.numberTab;
    final ink = selected
        ? c.link
        : chip
        ? c.text
        : c.text2;
    final attention = needsYou && (count ?? 0) > 0;
    final numberInk = attention ? c.needsYouText : ink;
    void tap() {
      HapticFeedback.selectionClick();
      onTap!();
    }

    final name = Text(
      label,
      // A long answer or filter wraps when it is wider than the page.
      maxLines: chip ? null : 1,
      style: nrType(
        context,
        look == NrChipLook.tab ? NrType.text : NrType.small,
        strong: !chip || selected,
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
            style: nrType(
              context,
              NrType.title,
              color: numberInk,
            ).copyWith(fontFeatures: const [FontFeature.tabularFigures()]),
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
        ],
      );
    }
    final radius = BorderRadius.circular(AppTheme.radiusObject);
    return Semantics(
      container: true,
      button: true,
      selected: selected,
      label: count == null ? label : '$label, $count',
      onTap: onTap == null ? null : tap,
      excludeSemantics: true,
      child: Material(
        type: MaterialType.transparency,
        child: InkWell(
          borderRadius: radius,
          onTap: onTap == null ? null : tap,
          child: Padding(
            padding: EdgeInsets.symmetric(vertical: chip ? s8 : 0),
            child: AnimatedContainer(
              duration: nrMotion(context, 160),
              constraints: BoxConstraints(
                minHeight: switch (look) {
                  NrChipLook.chip => s32,
                  NrChipLook.tab => s48,
                  NrChipLook.numberTab => s64,
                },
              ),
              clipBehavior: Clip.antiAlias,
              decoration: BoxDecoration(
                color: selected
                    ? c.selected
                    : chip
                    ? c.soft
                    : c.selected.withValues(alpha: 0),
                borderRadius: radius,
                border: chip
                    ? Border.all(color: selected ? c.selectedEdge : c.soft)
                    : null,
              ),
              child: Stack(
                alignment: Alignment.center,
                children: [
                  Padding(
                    padding: EdgeInsets.symmetric(
                      horizontal: sidePadding,
                      vertical: chip ? s4 : s8,
                    ),
                    child: words,
                  ),
                  if (selected && !chip)
                    Positioned(
                      bottom: 0,
                      child: Container(
                        width: s24,
                        height: s4,
                        decoration: BoxDecoration(
                          color: c.link,
                          borderRadius: const BorderRadius.vertical(
                            top: Radius.circular(s4),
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
                      _textWidth(context, choice.label, style) <= room,
                )
              : columns == 2);
      Widget cell(NrChoice<T> choice) => _ChoiceBox(
        key: choice.key,
        label: choice.label,
        detail: choice.detail,
        icon: choice.icon,
        multi: multi,
        tickInCorner:
            corner && two && _textWidth(context, choice.label, style) > beside,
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
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(AppTheme.radiusObject),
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
        child: Text(
          label,
          style: nrType(
            context,
            NrType.small,
            strong: true,
            color: AppTheme.textSecondaryOf(context),
          ),
        ),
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

/// Orange block for the thing only the owner can do. The first thing on its
/// screen, so its title has the largest size.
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
    this.titleType = NrType.display,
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
    final stack = secondaryLabel == null || nrLargeText(context);
    final action = NrButton(
      key: actionKey,
      label: actionLabel,
      onPressed: onAction,
      busy: busy,
      kind: quiet ? NrButtonKind.needsYouPlain : NrButtonKind.needsYou,
      expand: stack,
    );
    final second = secondaryLabel == null
        ? null
        : NrButton(
            key: secondaryKey,
            label: secondaryLabel!,
            onPressed: onSecondary,
            kind: NrButtonKind.needsYouPlain,
            expand: stack,
          );
    return Container(
      padding: const EdgeInsets.all(s16),
      decoration: BoxDecoration(
        color: NrColors.of(context).needsYouSoft,
        borderRadius: BorderRadius.circular(AppTheme.radiusObject),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          if (overline != null) ...[overline!, const SizedBox(height: s8)],
          Text(title, style: nrType(context, titleType)),
          if (message != null) ...[
            const SizedBox(height: s8),
            Text(message!, style: nrType(context, NrType.small)),
          ],
          if (child != null) ...[const SizedBox(height: s16), child!],
          const SizedBox(height: s16),
          if (second == null)
            action
          else if (stack)
            NrPair(action, second)
          else
            // One under the other when the words are too long for one line.
            OverflowBar(
              spacing: s8,
              overflowSpacing: s8,
              children: [action, second],
            ),
        ],
      ),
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
                  style: nrType(context, NrType.title, color: color).copyWith(
                    fontFeatures: const [FontFeature.tabularFigures()],
                  ),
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
      borderRadius: BorderRadius.circular(AppTheme.radiusTile),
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
                        duration: nrMotion(context, 250),
                        curve: Curves.easeOutCubic,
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

/// Initials of a person or company on a 40 tile. Decorative: the name itself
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
    final (fill, ink) = nrTintColors(context, NrTint.profile);
    return ExcludeSemantics(
      child: Container(
        width: size,
        height: size,
        alignment: Alignment.center,
        decoration: BoxDecoration(
          color: fill,
          borderRadius: BorderRadius.circular(AppTheme.radiusTile),
        ),
        child: Text(
          initials(name),
          textScaler: TextScaler.noScaling,
          style: nrType(context, NrType.text, strong: true, color: ink),
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// Loading and empty states

/// Gently pulsing block. Still when animations are off.
class NrSkeleton extends StatefulWidget {
  const NrSkeleton({
    super.key,
    this.width,
    this.height = s16,
    this.radius = s8,
  });
  final double? width;
  final double height;
  final double radius;

  @override
  State<NrSkeleton> createState() => _NrSkeletonState();
}

class _NrSkeletonState extends State<NrSkeleton>
    with SingleTickerProviderStateMixin {
  late final _pulse = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 900),
    lowerBound: .55,
    value: 1,
  );

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (MediaQuery.disableAnimationsOf(context)) {
      _pulse
        ..stop()
        ..value = 1;
    } else if (!_pulse.isAnimating) {
      _pulse.repeat(reverse: true);
    }
  }

  @override
  void dispose() {
    _pulse.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FadeTransition(
    opacity: _pulse,
    child: Container(
      width: widget.width,
      height: widget.height,
      decoration: BoxDecoration(
        color: AppTheme.softOf(context),
        borderRadius: BorderRadius.circular(widget.radius),
      ),
    ),
  );
}

/// Placeholder rows: tile, two lines and a short value.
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
  Widget build(BuildContext context) => Semantics(
    container: true,
    label: 'Loading',
    // Clips instead of overflowing in a short space.
    child: SingleChildScrollView(
      physics: const NeverScrollableScrollPhysics(),
      padding: padding,
      child: Column(
        children: [
          for (var i = 0; i < rows; i++)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: s8),
              child: Row(
                children: [
                  if (leading) ...[
                    const NrSkeleton(width: 40, height: 40),
                    const SizedBox(width: s16),
                  ],
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        FractionallySizedBox(
                          widthFactor: i.isEven ? .8 : .62,
                          child: const NrSkeleton(),
                        ),
                        const SizedBox(height: s8),
                        FractionallySizedBox(
                          widthFactor: i.isEven ? .5 : .68,
                          child: const NrSkeleton(height: 12),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: s24),
                  const NrSkeleton(width: s32),
                ],
              ),
            ),
        ],
      ),
    ),
  );
}

enum NrIllustrationKind { disconnected, jobs, search, done, quiet }

/// Friendly empty state: picture, what is going on, what to do next.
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
  final NrIllustrationKind kind;
  final String? actionLabel;
  final VoidCallback? onAction;
  final Key? actionKey;
  final Widget? secondary;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: s32),
    child: Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 380),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            NrIllustration(kind, width: 120),
            const SizedBox(height: s24),
            Text(
              title,
              textAlign: TextAlign.center,
              style: nrType(context, NrType.title),
            ),
            const SizedBox(height: s8),
            Text(
              message,
              textAlign: TextAlign.center,
              style: nrType(
                context,
                NrType.text,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
            if (actionLabel != null) ...[
              const SizedBox(height: s24),
              NrButton(
                key: actionKey,
                label: actionLabel!,
                onPressed: onAction,
                expand: false,
              ),
            ],
            if (secondary != null) ...[const SizedBox(height: s8), secondary!],
          ],
        ),
      ),
    ),
  );
}

/// Pictures painted in code from a few flat shapes. Height is 0.66 of [width].
class NrIllustration extends StatelessWidget {
  const NrIllustration(this.kind, {super.key, this.width = 120});
  final NrIllustrationKind kind;
  final double width;

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: CustomPaint(
      size: Size(width, width * .66),
      painter: _IllustrationPainter(kind, NrColors.of(context)),
    ),
  );
}

class _IllustrationPainter extends CustomPainter {
  const _IllustrationPainter(this.kind, this.colors);

  final NrIllustrationKind kind;
  final NrColors colors;

  Color get tint => colors.selected;
  Color get ink => colors.text;
  Color get paper => colors.card;
  Color get line => colors.barOther;
  Color get accent => colors.button;

  @override
  void paint(Canvas canvas, Size size) {
    // Drawn on a 240 x 158 board.
    canvas.scale(size.width / 240, size.height / 158.4);
    switch (kind) {
      case NrIllustrationKind.disconnected:
        _disconnected(canvas);
      case NrIllustrationKind.jobs:
        _dome(canvas);
        _card(canvas, const Rect.fromLTWH(70, 26, 112, 44), line, .06);
        _card(canvas, const Rect.fromLTWH(52, 60, 132, 52), accent, -.05);
        _card(canvas, const Rect.fromLTWH(62, 102, 124, 46), ink, 0);
      case NrIllustrationKind.search:
        _dome(canvas);
        _card(canvas, const Rect.fromLTWH(44, 40, 124, 46), line, 0);
        _card(canvas, const Rect.fromLTWH(44, 94, 124, 46), line, 0);
        canvas
          ..drawLine(
            const Offset(172, 108),
            const Offset(202, 138),
            _stroke(ink, 15),
          )
          ..drawCircle(const Offset(148, 82), 41, _fill(accent))
          ..drawCircle(const Offset(148, 82), 27, _fill(paper))
          ..drawArc(
            Rect.fromCircle(center: const Offset(148, 82), radius: 17),
            math.pi * 1.02,
            math.pi * .42,
            false,
            _stroke(line, 6),
          );
      case NrIllustrationKind.done:
        _dome(canvas);
        _card(canvas, const Rect.fromLTWH(24, 92, 96, 44), line, -.08);
        _card(canvas, const Rect.fromLTWH(122, 96, 96, 44), line, .08);
        canvas
          ..drawCircle(const Offset(120, 78), 50, _fill(accent))
          ..drawPath(
            Path()
              ..moveTo(97, 79)
              ..lineTo(113, 95)
              ..lineTo(144, 62),
            _stroke(colors.onButton, 11),
          );
      case NrIllustrationKind.quiet:
        _dome(canvas);
        canvas
          ..drawCircle(const Offset(120, 84), 54, _fill(accent))
          ..drawCircle(const Offset(120, 84), 40, _fill(paper))
          ..drawPath(
            Path()
              ..moveTo(120, 60)
              ..lineTo(120, 84)
              ..lineTo(137, 94),
            _stroke(ink, 8),
          );
    }
  }

  Paint _fill(Color c) => Paint()..color = c;

  Paint _stroke(Color c, double w) => Paint()
    ..color = c
    ..style = PaintingStyle.stroke
    ..strokeWidth = w
    ..strokeCap = StrokeCap.round
    ..strokeJoin = StrokeJoin.round;

  void _dome(Canvas canvas) => canvas.drawPath(
    Path()
      ..moveTo(8, 158)
      ..arcToPoint(const Offset(232, 158), radius: const Radius.circular(112))
      ..close(),
    _fill(tint),
  );

  /// A job card: monogram block and two lines.
  void _card(Canvas canvas, Rect r, Color block, double turn) {
    canvas
      ..save()
      ..translate(r.center.dx, r.center.dy)
      ..rotate(turn)
      ..translate(-r.center.dx, -r.center.dy)
      ..drawRRect(
        RRect.fromRectAndRadius(r, const Radius.circular(13)),
        _fill(paper),
      )
      ..drawRRect(
        RRect.fromRectAndRadius(r, const Radius.circular(13)),
        _stroke(line, 1.5),
      );
    final side = r.height - 22;
    canvas
      ..drawRRect(
        RRect.fromRectAndRadius(
          Rect.fromLTWH(r.left + 11, r.top + 11, side, side),
          const Radius.circular(7),
        ),
        _fill(block),
      )
      ..drawLine(
        Offset(r.left + side + 26, r.center.dy - 6),
        Offset(r.right - 18, r.center.dy - 6),
        _stroke(line, 6),
      )
      ..drawLine(
        Offset(r.left + side + 26, r.center.dy + 7),
        Offset(r.right - 42, r.center.dy + 7),
        _stroke(line, 6),
      )
      ..restore();
  }

  /// A phone and a server with the cable between them pulled apart.
  void _disconnected(Canvas canvas) {
    _dome(canvas);
    RRect box(double x, double y, double w, double h, double r) =>
        RRect.fromRectAndRadius(Rect.fromLTWH(x, y, w, h), Radius.circular(r));
    // Cable behind both objects.
    canvas
      ..drawPath(
        Path()
          ..moveTo(82, 104)
          ..cubicTo(96, 104, 92, 78, 105, 78),
        _stroke(ink, 5),
      )
      ..drawPath(
        Path()
          ..moveTo(168, 104)
          ..cubicTo(150, 104, 156, 78, 143, 78),
        _stroke(ink, 5),
      );
    // Phone.
    canvas
      ..drawRRect(box(32, 34, 60, 112, 14), _fill(accent))
      ..drawRRect(box(39, 43, 46, 94, 8), _fill(paper))
      ..drawRRect(box(46, 54, 14, 14, 4), _fill(accent))
      ..drawLine(const Offset(68, 58), const Offset(77, 58), _stroke(line, 5))
      ..drawLine(const Offset(48, 84), const Offset(76, 84), _stroke(line, 5))
      ..drawLine(const Offset(48, 97), const Offset(68, 97), _stroke(line, 5))
      ..drawRRect(box(46, 116, 32, 12, 6), _fill(accent));
    // Server: three slabs.
    for (var i = 0; i < 3; i++) {
      final y = 52.0 + i * 32;
      canvas
        ..drawRRect(box(156, y, 60, 27, 8), _fill(i == 1 ? accent : ink))
        ..drawCircle(Offset(168, y + 13.5), 3.6, _fill(paper))
        ..drawLine(
          Offset(182, y + 13.5),
          Offset(204, y + 13.5),
          _stroke(i == 1 ? colors.onButton : line, 4),
        );
    }
    // Plug and socket, apart.
    canvas
      ..drawRRect(box(101, 68, 13, 20, 4), _fill(ink))
      ..drawLine(const Offset(114, 73), const Offset(119, 73), _stroke(ink, 3))
      ..drawLine(const Offset(114, 83), const Offset(119, 83), _stroke(ink, 3))
      ..drawRRect(box(131, 66, 14, 24, 5), _fill(ink))
      ..drawLine(
        const Offset(117, 54),
        const Offset(114, 45),
        _stroke(accent, 4),
      )
      ..drawLine(
        const Offset(125, 53),
        const Offset(125, 42),
        _stroke(accent, 4),
      )
      ..drawLine(
        const Offset(133, 54),
        const Offset(136, 45),
        _stroke(accent, 4),
      );
  }

  @override
  bool shouldRepaint(_IllustrationPainter old) =>
      old.kind != kind || old.colors != colors;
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

/// Glass bar at the bottom of a screen for its main or selection actions. Give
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
        s16,
        s16,
        s8 + MediaQuery.paddingOf(context).bottom,
      ),
      child: widget.child,
    ),
  );
}

/// Bottom sheet: title and Close on glass, then a solid card that scrolls and
/// an optional pinned [footer] on the same glass. Moves above the keyboard.
/// Open it with [showNrSheet].
class NrSheet extends StatelessWidget {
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
  });

  final String title;

  /// One short line. Moves into the scrolling part with very large text.
  final String? subtitle;
  final Widget child;

  /// Only the main button, and under it the second one with normal text.
  final Widget? footer;

  /// Lines above [footer], such as where an answer is saved. Moves into the
  /// scrolling part with very large text, or a small phone has no room left.
  final Widget? footerNote;

  /// Defaults to popping the sheet.
  final VoidCallback? onClose;

  /// Puts [child] on one solid card. Set it to false when the child brings its
  /// own [NrCard] or [NrGroup]: a card never stands in a card.
  final bool card;

  /// Inside the card; around the child when there is no [card].
  final EdgeInsets? bodyPadding;

  @override
  Widget build(BuildContext context) {
    final keyboard = MediaQuery.viewInsetsOf(context).bottom;
    final inset = MediaQuery.paddingOf(context).bottom;
    final small = nrType(context, NrType.small);
    final veryLarge = nrVeryLargeText(context);
    final note = footerNote;
    final edge =
        bodyPadding ?? (card ? const EdgeInsets.all(s16) : EdgeInsets.zero);
    final body = SingleChildScrollView(
      padding: edge,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (veryLarge && subtitle != null) ...[
            Padding(
              padding: EdgeInsets.fromLTRB(
                math.max(0, s16 - edge.left),
                math.max(0, s16 - edge.top),
                math.max(0, s16 - edge.right),
                s16,
              ),
              child: Text(subtitle!, style: small),
            ),
          ],
          child,
          if (veryLarge && note != null) ...[const SizedBox(height: s16), note],
        ],
      ),
    );
    final words = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Semantics(
          header: true,
          child: Text(title, style: nrType(context, NrType.text, strong: true)),
        ),
        if (subtitle != null && !veryLarge) Text(subtitle!, style: small),
      ],
    );
    // A very long title must leave room for the rest: it scrolls by itself.
    final longTitle = title.length + (subtitle?.length ?? 0) > 100;
    return ConstrainedBox(
      constraints: BoxConstraints(
        maxHeight: MediaQuery.sizeOf(context).height - s56,
      ),
      child: NrGlass(
        edge: NrGlassEdge.top,
        tint: NrColors.of(context).glassSheet,
        // The glass also fills the space behind the keyboard.
        child: Padding(
          padding: EdgeInsets.only(bottom: keyboard),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const SizedBox(height: s8),
              Center(
                child: Container(
                  width: s32,
                  height: s4,
                  decoration: BoxDecoration(
                    color: AppTheme.textSecondaryOf(context),
                    borderRadius: BorderRadius.circular(s4),
                  ),
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(s24, s4, s8, s8),
                child: Row(
                  children: [
                    Expanded(
                      child: longTitle
                          ? ConstrainedBox(
                              constraints: BoxConstraints(
                                maxHeight:
                                    MediaQuery.sizeOf(context).height * .25,
                              ),
                              child: SingleChildScrollView(child: words),
                            )
                          : words,
                    ),
                    NrIconButton(
                      icon: 'x',
                      tooltip: 'Close',
                      onPressed:
                          onClose ?? () => Navigator.of(context).maybePop(),
                    ),
                  ],
                ),
              ),
              Flexible(
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: s8),
                  child: card
                      ? NrCard(padding: EdgeInsets.zero, child: body)
                      : ClipRRect(
                          borderRadius: BorderRadius.circular(
                            AppTheme.radiusObject,
                          ),
                          child: body,
                        ),
                ),
              ),
              if (footer == null)
                SizedBox(height: s8 + inset)
              else
                Padding(
                  padding: EdgeInsets.fromLTRB(s16, s16, s16, s8 + inset),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      if (note != null && !veryLarge) ...[
                        note,
                        const SizedBox(height: s16),
                      ],
                      // Whatever stands here, the text above it keeps its room.
                      if (veryLarge)
                        ConstrainedBox(
                          constraints: BoxConstraints(
                            maxHeight: MediaQuery.sizeOf(context).height * .4,
                          ),
                          child: SingleChildScrollView(child: footer),
                        )
                      else
                        footer!,
                    ],
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Opens [builder], normally an [NrSheet], over the whole app, so that the
/// navigation bar gives way.
Future<T?> showNrSheet<T>(
  BuildContext context, {
  required WidgetBuilder builder,
  bool isDismissible = true,
}) => showModalBottomSheet<T>(
  context: context,
  useRootNavigator: true,
  isScrollControlled: true,
  useSafeArea: true,
  // `NrSheet` draws the glass and the handle.
  showDragHandle: false,
  backgroundColor: Colors.transparent,
  elevation: 0,
  barrierColor: NrColors.of(context).scrim,
  isDismissible: isDismissible,
  enableDrag: isDismissible,
  sheetAnimationStyle: MediaQuery.disableAnimationsOf(context)
      ? AnimationStyle.noAnimation
      : const AnimationStyle(
          duration: Duration(milliseconds: 240),
          reverseDuration: Duration(milliseconds: 180),
        ),
  builder: builder,
);
