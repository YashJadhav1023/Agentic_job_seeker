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
import 'nextrole.dart' show nrGutter, nrText, NrSwitch;

// ---------------------------------------------------------------------------
// Layout, motion and dates

/// Animation length, zero when the phone asks for reduced motion.
/// Large system text: lines that are normally cut to one may then wrap.
bool nrLargeText(BuildContext context) =>
    MediaQuery.textScalerOf(context).scale(10) > 12;

/// A page title that shrinks to fit rather than losing its last word.
class NrPageTitle extends StatelessWidget {
  const NrPageTitle(this.text, {super.key});
  final String text;

  @override
  Widget build(BuildContext context) => FittedBox(
    fit: BoxFit.scaleDown,
    alignment: AlignmentDirectional.centerStart,
    child: Text(text, maxLines: 1),
  );
}

Duration nrMotion(BuildContext context, [int milliseconds = 200]) =>
    MediaQuery.disableAnimationsOf(context)
    ? Duration.zero
    : Duration(milliseconds: milliseconds);

/// Light tap for a primary action.
void nrHaptic() => HapticFeedback.lightImpact();

/// Space to leave under scroll content: the floating navigation (or the system
/// inset on a screen without it) plus [extra].
double nrBottomInset(BuildContext context, {double extra = 24}) =>
    MediaQuery.paddingOf(context).bottom + extra;

/// Padding for a scrolling page body.
EdgeInsets nrPagePadding(
  BuildContext context, {
  double top = 12,
  double extraBottom = 24,
}) => EdgeInsets.fromLTRB(
  nrGutter,
  top,
  nrGutter,
  nrBottomInset(context, extra: extraBottom),
);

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
// Buttons

enum NrButtonKind {
  /// Cobalt. One per screen.
  primary,

  /// Cobalt tint, for a second action beside the primary.
  tonal,

  /// White on a cobalt field: that field's primary action.
  onColor,

  /// Darker cobalt on a cobalt field: that field's second action.
  onColorTonal,

  /// Solid apricot, only inside a needs-you block.
  needsYou,

  /// Red tint, for delete and stop.
  danger,

  /// Text only.
  plain,
}

/// Pill button. Grows with large text instead of clipping, and gives a light
/// haptic on the primary kinds.
class NrButton extends StatelessWidget {
  const NrButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.icon,
    this.kind = NrButtonKind.primary,
    this.busy = false,
    this.height = 52,
    this.expand = true,
  });

  final String label;
  final VoidCallback? onPressed;
  final String? icon;
  final NrButtonKind kind;

  /// Shows a spinner and blocks taps.
  final bool busy;
  final double height;

  /// Fill the available width. Use false inside a Row or Wrap.
  final bool expand;

  @override
  Widget build(BuildContext context) {
    final enabled = onPressed != null && !busy;
    final onField =
        kind == NrButtonKind.onColor || kind == NrButtonKind.onColorTonal;
    var (Color fill, Color ink) = switch (kind) {
      NrButtonKind.primary => (AppTheme.primary, Colors.white),
      NrButtonKind.tonal => (
        AppTheme.primarySoftOf(context),
        AppTheme.primaryTextOf(context),
      ),
      NrButtonKind.onColor => (Colors.white, AppTheme.lightPrimaryText),
      NrButtonKind.onColorTonal => (AppTheme.primaryPressed, Colors.white),
      NrButtonKind.needsYou => (AppTheme.needsYou, AppTheme.onNeedsYou),
      NrButtonKind.danger => (
        AppTheme.errorSoftOf(context),
        AppTheme.errorOf(context),
      ),
      NrButtonKind.plain => (
        Colors.transparent,
        AppTheme.primaryTextOf(context),
      ),
    };
    if (onPressed == null && !busy && !onField) {
      ink = AppTheme.textMutedOf(context);
      if (kind != NrButtonKind.plain) fill = AppTheme.softOf(context);
    }
    void press() {
      if (kind != NrButtonKind.plain && kind != NrButtonKind.tonal) nrHaptic();
      onPressed!();
    }

    return Semantics(
      container: true,
      button: true,
      enabled: enabled,
      label: label,
      onTap: enabled ? press : null,
      child: ExcludeSemantics(
        child: Opacity(
          opacity: onField && !enabled && !busy ? .6 : 1,
          child: Material(
            color: fill,
            shape: const StadiumBorder(),
            child: InkWell(
              customBorder: const StadiumBorder(),
              onTap: enabled ? press : null,
              child: ConstrainedBox(
                constraints: BoxConstraints(
                  minHeight: math.max(48, height),
                  minWidth: 48,
                ),
                child: Padding(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 20,
                    vertical: 8,
                  ),
                  child: Center(
                    widthFactor: expand ? null : 1,
                    heightFactor: 1,
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        if (busy)
                          SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(
                              strokeWidth: 2.2,
                              color: ink,
                            ),
                          )
                        else if (icon != null)
                          LucideIcon(icon!, size: 19, color: ink),
                        if (busy || icon != null) const SizedBox(width: 8),
                        Flexible(
                          child: Text(
                            label,
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                            textAlign: TextAlign.center,
                            // Keeps the icon beside the words when they wrap.
                            textWidthBasis: TextWidthBasis.longestLine,
                            style: nrText(
                              context,
                              size: 15,
                              weight: FontWeight.w700,
                              height: 1.25,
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

/// Round 48 icon button on a tonal fill. [tooltip] is the accessible name.
class NrIconButton extends StatelessWidget {
  const NrIconButton({
    super.key,
    required this.icon,
    required this.tooltip,
    required this.onPressed,
    this.onColor = false,
    this.badge = false,
  });

  final String icon;
  final String tooltip;
  final VoidCallback? onPressed;

  /// Set when it sits on a cobalt field.
  final bool onColor;

  /// Apricot "needs you" dot.
  final bool badge;

  @override
  Widget build(BuildContext context) {
    final fill = onColor ? AppTheme.primaryPressed : AppTheme.softOf(context);
    return Stack(
      children: [
        IconButton(
          tooltip: tooltip,
          onPressed: onPressed,
          style: IconButton.styleFrom(
            backgroundColor: fill,
            disabledBackgroundColor: fill,
            fixedSize: const Size.square(48),
          ),
          icon: LucideIcon(
            icon,
            size: 21,
            color: onColor ? Colors.white : AppTheme.textOf(context),
          ),
        ),
        if (badge)
          Positioned(
            top: 10,
            right: 10,
            child: IgnorePointer(
              child: Container(
                width: 11,
                height: 11,
                decoration: BoxDecoration(
                  color: AppTheme.needsYou,
                  shape: BoxShape.circle,
                  border: Border.all(color: fill, width: 2),
                ),
              ),
            ),
          ),
      ],
    );
  }
}

// ---------------------------------------------------------------------------
// Headers and sections

/// Cobalt field that runs edge to edge behind the status bar with rounded
/// bottom corners. Must touch the top of the screen: no SafeArea above it.
/// Text inside is white by default. See [NrColorHeaderPage].
class NrColorHeader extends StatelessWidget {
  const NrColorHeader({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.fromLTRB(nrGutter, 12, nrGutter, 24),
  });

  final Widget child;
  final EdgeInsets padding;

  @override
  Widget build(BuildContext context) => AnnotatedRegion<SystemUiOverlayStyle>(
    value: nrOverlayStyle(Brightness.dark),
    child: Container(
      width: double.infinity,
      decoration: const BoxDecoration(
        color: AppTheme.primary,
        borderRadius: BorderRadius.vertical(bottom: Radius.circular(28)),
      ),
      padding: padding.copyWith(
        top: padding.top + MediaQuery.paddingOf(context).top,
      ),
      child: DefaultTextStyle.merge(
        style: const TextStyle(color: Colors.white),
        child: IconTheme.merge(
          data: const IconThemeData(color: Colors.white),
          child: child,
        ),
      ),
    ),
  );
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

/// Scrolling page that starts with an [NrColorHeader]. Handles the page
/// padding, pull to refresh, and a strip that keeps content from running
/// through the status bar once the header has scrolled away.
class NrColorHeaderPage extends StatefulWidget {
  const NrColorHeaderPage({
    super.key,
    required this.header,
    required this.children,
    this.onRefresh,
    this.maxWidth = 720,
  });

  /// Content of the cobalt field.
  final Widget header;
  final List<Widget> children;
  final Future<void> Function()? onRefresh;
  final double maxWidth;

  @override
  State<NrColorHeaderPage> createState() => _NrColorHeaderPageState();
}

class _NrColorHeaderPageState extends State<NrColorHeaderPage> {
  final _headerKey = GlobalKey();
  bool _past = false;

  bool _onScroll(ScrollNotification n) {
    if (n.depth != 0 || n.metrics.axis != Axis.vertical) return false;
    final box = _headerKey.currentContext?.findRenderObject();
    final height = box is RenderBox && box.hasSize ? box.size.height : 0.0;
    // Off-screen rows are dropped, so a missing header also counts as past.
    final past =
        n.metrics.pixels >
        (height == 0 ? 0 : height - MediaQuery.paddingOf(context).top);
    if (past != _past) setState(() => _past = past);
    return false;
  }

  @override
  Widget build(BuildContext context) {
    final top = MediaQuery.paddingOf(context).top;
    Widget centred(Widget child) => Align(
      alignment: Alignment.topCenter,
      heightFactor: 1,
      child: ConstrainedBox(
        constraints: BoxConstraints(maxWidth: widget.maxWidth),
        child: SizedBox(width: double.infinity, child: child),
      ),
    );
    Widget list = ListView(
      padding: EdgeInsets.only(bottom: nrBottomInset(context)),
      physics: const AlwaysScrollableScrollPhysics(),
      children: [
        NrColorHeader(key: _headerKey, child: centred(widget.header)),
        for (final child in widget.children)
          centred(
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: nrGutter),
              child: child,
            ),
          ),
      ],
    );
    if (widget.onRefresh != null) {
      list = RefreshIndicator(
        edgeOffset: top,
        onRefresh: widget.onRefresh!,
        child: list,
      );
    }
    return Stack(
      children: [
        NotificationListener<ScrollNotification>(
          onNotification: _onScroll,
          child: list,
        ),
        if (_past)
          Positioned(
            top: 0,
            left: 0,
            right: 0,
            height: top,
            child: AnnotatedRegion<SystemUiOverlayStyle>(
              value: nrOverlayStyle(Theme.of(context).brightness),
              child: ColoredBox(color: AppTheme.bgOf(context)),
            ),
          ),
      ],
    );
  }
}

/// Titled block separated by space, not by a box.
class NrSection extends StatelessWidget {
  const NrSection({
    super.key,
    required this.title,
    required this.child,
    this.actionLabel,
    this.onAction,
    this.trailing,
    this.top = 28,
  });

  final String title;
  final Widget child;

  /// Short text link on the right, such as "See all".
  final String? actionLabel;
  final VoidCallback? onAction;

  /// Used instead of the text link when set.
  final Widget? trailing;
  final double top;

  @override
  Widget build(BuildContext context) => Padding(
    padding: EdgeInsets.only(top: top),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 36),
          child: Row(
            children: [
              Expanded(
                child: Semantics(
                  header: true,
                  child: Text(
                    title,
                    style: nrText(
                      context,
                      size: 18,
                      weight: FontWeight.w700,
                      height: 1.3,
                      letterSpacing: -.2,
                    ),
                  ),
                ),
              ),
              if (trailing != null)
                trailing!
              else if (actionLabel != null)
                TextButton(onPressed: onAction, child: Text(actionLabel!)),
            ],
          ),
        ),
        const SizedBox(height: 8),
        child,
      ],
    ),
  );
}

// ---------------------------------------------------------------------------
// Rows

/// Stack of rows on one tonal fill with hairlines between them. The rows are
/// usually [NrListRow], [NrSwitchRow] or [NrDisclosure].
class NrGroup extends StatelessWidget {
  const NrGroup({super.key, required this.children, this.dividerIndent = 16});
  final List<Widget> children;
  final double dividerIndent;

  @override
  Widget build(BuildContext context) => Material(
    color: AppTheme.softOf(context),
    borderRadius: BorderRadius.circular(AppTheme.radiusObject),
    clipBehavior: Clip.antiAlias,
    child: Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (var i = 0; i < children.length; i++) ...[
          if (i > 0)
            Divider(
              indent: dividerIndent,
              endIndent: 16,
              color: AppTheme.isDark(context)
                  ? const Color(0xFF30343C)
                  : AppTheme.borderOf(context),
            ),
          children[i],
        ],
      ],
    ),
  );
}

/// One row: icon, title, optional second line, then a value, widget or
/// chevron. Works inside [NrGroup] or straight on the page.
class NrListRow extends StatelessWidget {
  const NrListRow({
    super.key,
    required this.title,
    this.subtitle,
    this.icon,
    this.leading,
    this.value,
    this.trailing,
    this.onTap,
    this.danger = false,
    this.subtitleMaxLines = 3,
    this.padding = const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
    this.textInset = 0,
  });

  final String title;
  final String? subtitle;

  /// Lucide icon name; [leading] wins when both are set.
  final String? icon;
  final Widget? leading;

  /// Short current setting shown on the right.
  final String? value;

  /// Replaces the chevron. A chevron shows by itself when [onTap] is set.
  final Widget? trailing;
  final VoidCallback? onTap;
  final bool danger;
  final int subtitleMaxLines;
  final EdgeInsets padding;

  /// Extra space above and below the text only, for rows whose control is
  /// taller than one line but shorter than a wrapped explanation.
  final double textInset;

  @override
  Widget build(BuildContext context) {
    final ink = danger ? AppTheme.errorOf(context) : AppTheme.textOf(context);
    final muted = AppTheme.textMutedOf(context);
    return Material(
      type: MaterialType.transparency,
      child: InkWell(
        onTap: onTap,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 56),
          child: Padding(
            padding: padding,
            child: Row(
              children: [
                if (leading != null) ...[
                  leading!,
                  const SizedBox(width: 14),
                ] else if (icon != null) ...[
                  LucideIcon(icon!, size: 21, color: danger ? ink : muted),
                  const SizedBox(width: 14),
                ],
                Expanded(
                  flex: 3,
                  child: Padding(
                    padding: EdgeInsets.symmetric(vertical: textInset),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(
                          title,
                          style: nrText(
                            context,
                            size: 15,
                            weight: FontWeight.w600,
                            height: 1.35,
                            color: ink,
                          ),
                        ),
                        if (subtitle != null && subtitle!.isNotEmpty) ...[
                          const SizedBox(height: 2),
                          Text(
                            subtitle!,
                            maxLines: nrLargeText(context)
                                ? subtitleMaxLines * 2
                                : subtitleMaxLines,
                            overflow: TextOverflow.ellipsis,
                            style: nrText(context, size: 13, color: muted),
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
                if (value != null) ...[
                  const SizedBox(width: 12),
                  Flexible(
                    flex: 2,
                    child: Text(
                      value!,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      textAlign: TextAlign.end,
                      style: nrText(context, size: 14, color: muted),
                    ),
                  ),
                ],
                if (trailing != null) ...[
                  const SizedBox(width: 12),
                  trailing!,
                ] else if (onTap != null) ...[
                  const SizedBox(width: 6),
                  LucideIcon('chevron-right', size: 18, color: muted),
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
    this.switchKey,
  });

  final String title;
  final String? subtitle;
  final String? icon;
  final bool value;
  final ValueChanged<bool>? onChanged;
  final Key? switchKey;

  @override
  Widget build(BuildContext context) => MergeSemantics(
    child: NrListRow(
      title: title,
      subtitle: subtitle,
      icon: icon,
      onTap: onChanged == null ? null : () => onChanged!(!value),
      padding: const EdgeInsets.fromLTRB(16, 6, 16, 6),
      textInset: 6,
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
    this.initiallyOpen = false,
    this.childrenPadding = EdgeInsets.zero,
  });

  final String title;
  final String? subtitle;
  final String? icon;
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
            onTap: () => setState(() => _open = !_open),
            trailing: AnimatedRotation(
              turns: _open ? .5 : 0,
              duration: motion,
              child: LucideIcon(
                'chevron-down',
                size: 20,
                color: AppTheme.textMutedOf(context),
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

// ---------------------------------------------------------------------------
// Chips and pills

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

  /// Apricot count while there is something for the owner to do.
  final bool needsYou;
  final Key? key;
}

/// Single-choice chips in one horizontally scrolling line. Place it full
/// width: it brings its own side margin so chips can run off the edge.
class NrChipBar<T> extends StatefulWidget {
  const NrChipBar({
    super.key,
    required this.items,
    required this.selected,
    required this.onSelected,
    this.padding = const EdgeInsets.symmetric(horizontal: nrGutter),
  });

  final List<NrChipItem<T>> items;
  final T? selected;
  final ValueChanged<T> onSelected;
  final EdgeInsets padding;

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
    child: Row(
      children: [
        for (var i = 0; i < widget.items.length; i++) ...[
          if (i > 0) const SizedBox(width: 8),
          KeyedSubtree(
            key: widget.items[i].value == widget.selected ? _selectedKey : null,
            child: NrChip(
              key: widget.items[i].key,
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

/// One pill: 40 high inside a 48 touch target.
class NrChip extends StatelessWidget {
  const NrChip({
    super.key,
    required this.label,
    required this.onTap,
    this.selected = false,
    this.count,
    this.needsYou = false,
    this.icon,
  });

  final String label;
  final VoidCallback? onTap;
  final bool selected;
  final int? count;
  final bool needsYou;
  final String? icon;

  @override
  Widget build(BuildContext context) {
    final ink = selected ? Colors.white : AppTheme.textSecondaryOf(context);
    final attention = needsYou && (count ?? 0) > 0;
    void tap() {
      HapticFeedback.selectionClick();
      onTap!();
    }

    return Semantics(
      container: true,
      button: true,
      selected: selected,
      label: count == null ? label : '$label, $count',
      onTap: onTap == null ? null : tap,
      excludeSemantics: true,
      child: InkWell(
        customBorder: const StadiumBorder(),
        onTap: onTap == null ? null : tap,
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 4),
          child: AnimatedContainer(
            duration: nrMotion(context, 160),
            constraints: const BoxConstraints(minHeight: 40),
            padding: EdgeInsets.fromLTRB(16, 8, count == null ? 16 : 9, 8),
            decoration: ShapeDecoration(
              color: selected ? AppTheme.primary : AppTheme.softOf(context),
              shape: const StadiumBorder(),
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (icon != null) ...[
                  LucideIcon(icon!, size: 16, color: ink),
                  const SizedBox(width: 7),
                ],
                Text(
                  label,
                  maxLines: 1,
                  style: nrText(
                    context,
                    size: 14,
                    weight: FontWeight.w600,
                    height: 1.3,
                    color: ink,
                  ),
                ),
                if (count != null) ...[
                  const SizedBox(width: 8),
                  Container(
                    constraints: const BoxConstraints(minWidth: 24),
                    padding: const EdgeInsets.symmetric(
                      horizontal: 7,
                      vertical: 3,
                    ),
                    alignment: Alignment.center,
                    decoration: ShapeDecoration(
                      color: attention
                          ? AppTheme.needsYou
                          : selected
                          ? AppTheme.primaryPressed
                          : AppTheme.bgOf(context),
                      shape: const StadiumBorder(),
                    ),
                    child: Text(
                      '$count',
                      style: nrText(
                        context,
                        size: 12.5,
                        weight: FontWeight.w700,
                        height: 1.25,
                        color: attention ? AppTheme.onNeedsYou : ink,
                      ),
                    ),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// What a colour says. [needsYou] is the only apricot, [success] only for a
/// confirmed result, [danger] only for a failure.
enum NrTone { neutral, info, success, needsYou, danger }

(Color fill, Color ink) nrToneColors(
  BuildContext context,
  NrTone tone,
) => switch (tone) {
  NrTone.neutral => (
    AppTheme.softOf(context),
    AppTheme.textSecondaryOf(context),
  ),
  NrTone.info => (
    AppTheme.primarySoftOf(context),
    AppTheme.primaryTextOf(context),
  ),
  NrTone.success => (
    AppTheme.successSoftOf(context),
    AppTheme.successOf(context),
  ),
  NrTone.needsYou => (AppTheme.warnSoftOf(context), AppTheme.warnOf(context)),
  NrTone.danger => (AppTheme.errorSoftOf(context), AppTheme.errorOf(context)),
};

/// Small status label.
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
    final (fill, ink) = nrToneColors(context, tone);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: ShapeDecoration(color: fill, shape: const StadiumBorder()),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (icon != null) ...[
            LucideIcon(icon!, size: 13, color: ink, strokeWidth: 2.4),
            const SizedBox(width: 5),
          ],
          Flexible(
            child: Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: nrText(
                context,
                size: 12.5,
                weight: FontWeight.w700,
                height: 1.3,
                color: ink,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Prominent apricot block for the thing only the owner can do.
class NrNeedsYou extends StatelessWidget {
  const NrNeedsYou({
    super.key,
    required this.title,
    required this.actionLabel,
    required this.onAction,
    this.message,
    this.busy = false,
    this.actionKey,
    this.child,
  });

  final String title;
  final String? message;
  final String actionLabel;
  final VoidCallback? onAction;
  final bool busy;
  final Key? actionKey;

  /// Optional content between the message and the button.
  final Widget? child;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(20),
    decoration: BoxDecoration(
      color: AppTheme.warnSoftOf(context),
      borderRadius: BorderRadius.circular(AppTheme.radiusField),
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          title,
          style: nrText(
            context,
            size: 20,
            weight: FontWeight.w800,
            height: 1.25,
          ),
        ),
        if (message != null) ...[
          const SizedBox(height: 4),
          Text(
            message!,
            style: nrText(
              context,
              size: 15,
              color: AppTheme.textSecondaryOf(context),
            ),
          ),
        ],
        if (child != null) ...[const SizedBox(height: 12), child!],
        const SizedBox(height: 16),
        NrButton(
          key: actionKey,
          label: actionLabel,
          onPressed: onAction,
          busy: busy,
          kind: NrButtonKind.needsYou,
        ),
      ],
    ),
  );
}

// ---------------------------------------------------------------------------
// Figures

/// Big number with what it counts underneath. Pass null for [value] when it is
/// not known; a dash is shown.
class NrStatFigure extends StatelessWidget {
  const NrStatFigure({
    super.key,
    required this.value,
    required this.label,
    this.detail,
    this.size = 44,
    this.color,
    this.labelColor,
    this.onTap,
    this.opens = false,
  });

  final int? value;
  final String label;

  /// Quiet text beside the number, such as "of 100".
  final String? detail;
  final double size;

  /// Number colour; label and detail follow the surrounding text colour when
  /// [labelColor] is not set. On a cobalt field pass white for both.
  final Color? color;
  final Color? labelColor;
  final VoidCallback? onTap;

  /// Draws a small chevron after the label, for a figure that opens its list.
  final bool opens;

  @override
  Widget build(BuildContext context) {
    final ink = color ?? AppTheme.textOf(context);
    final quiet = labelColor ?? AppTheme.textMutedOf(context);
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
                  style:
                      nrText(
                        context,
                        size: size,
                        weight: FontWeight.w800,
                        height: 1.05,
                        color: ink,
                      ).copyWith(
                        fontFeatures: const [FontFeature.tabularFigures()],
                      ),
                ),
              ),
              if (detail != null) ...[
                const SizedBox(width: 6),
                Text(
                  detail!,
                  style: nrText(
                    context,
                    size: 14,
                    weight: FontWeight.w500,
                    color: quiet,
                  ),
                ),
              ],
            ],
          ),
        ),
        const SizedBox(height: 4),
        Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Flexible(
              child: Text(
                label,
                textWidthBasis: TextWidthBasis.longestLine,
                style: nrText(
                  context,
                  size: 14,
                  weight: FontWeight.w500,
                  color: quiet,
                ),
              ),
            ),
            if (opens) ...[
              const SizedBox(width: 2),
              LucideIcon('chevron-right', size: 16, color: quiet),
            ],
          ],
        ),
      ],
    );
    final merged = MergeSemantics(child: figure);
    if (onTap == null) return merged;
    return InkWell(
      borderRadius: BorderRadius.circular(12),
      onTap: onTap,
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 48),
        child: merged,
      ),
    );
  }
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
    this.onColor = false,
  });

  final List<NrBar> bars;

  /// Leads the spoken summary, such as "Applications in the last 7 days".
  final String? semanticLabel;

  /// Height of the plot, without the day labels.
  final double height;

  /// Set when it sits on a cobalt field.
  final bool onColor;

  @override
  Widget build(BuildContext context) {
    final top = bars.fold<int>(0, (m, b) => math.max(m, b.value));
    final strong = onColor ? Colors.white : AppTheme.primaryOf(context);
    final rest = onColor
        ? const Color(0xFF8397FF)
        : Color.alphaBlend(
            AppTheme.primaryOf(context).withValues(alpha: .35),
            AppTheme.bgOf(context),
          );
    final stub = onColor ? AppTheme.primaryPressed : AppTheme.borderOf(context);
    final quiet = onColor ? Colors.white : AppTheme.textMutedOf(context);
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
                    if (bar.value > 0 && (bar.highlight || bar.value == top))
                      Text(
                        '${bar.value}',
                        maxLines: 1,
                        style: nrText(
                          context,
                          size: 12.5,
                          weight: FontWeight.w700,
                          color: onColor
                              ? Colors.white
                              : AppTheme.textOf(context),
                        ),
                      ),
                    const SizedBox(height: 4),
                    Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 4),
                      child: AnimatedContainer(
                        duration: nrMotion(context, 250),
                        curve: Curves.easeOutCubic,
                        constraints: const BoxConstraints(maxWidth: 32),
                        height: bar.value <= 0
                            ? 5
                            : math.max(8, (height - 24) * bar.value / top),
                        decoration: BoxDecoration(
                          color: bar.value <= 0
                              ? stub
                              : bar.highlight
                              ? strong
                              : rest,
                          borderRadius: BorderRadius.circular(
                            bar.value <= 0 ? 3 : 7,
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(height: 6),
                    FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Text(
                        bar.label,
                        maxLines: 1,
                        style: nrText(
                          context,
                          size: 12,
                          weight: bar.highlight
                              ? FontWeight.w700
                              : FontWeight.w500,
                          color: quiet,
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

/// Company tile with one or two initials in a tone that is always the same for
/// the same name. Decorative: the name itself must be on screen as text.
class NrMonogram extends StatelessWidget {
  const NrMonogram(this.name, {super.key, this.size = 44});
  final String name;
  final double size;

  static const _light = [
    (Color(0xFFE3E8FF), Color(0xFF2036B4)),
    (Color(0xFFD9EFFB), Color(0xFF0A4F72)),
    (Color(0xFFD6EFF0), Color(0xFF0B5054)),
    (Color(0xFFE5E7EB), Color(0xFF353A45)),
    (Color(0xFFEEE5F3), Color(0xFF5A3373)),
    (Color(0xFFC9D3FF), Color(0xFF1C2F9C)),
    (Color(0xFFD3D9E2), Color(0xFF252B36)),
  ];
  static const _dark = [
    (Color(0xFF232D57), Color(0xFFB9C5FF)),
    (Color(0xFF12374B), Color(0xFFA5DCF7)),
    (Color(0xFF123B3E), Color(0xFFA0E0E3)),
    (Color(0xFF30343D), Color(0xFFDADDE3)),
    (Color(0xFF3B2A47), Color(0xFFDFC3EF)),
    (Color(0xFF2E3E85), Color(0xFFD5DCFF)),
    (Color(0xFF434955), Color(0xFFECEEF2)),
  ];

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
    var hash = 0;
    for (final unit in name.trim().toLowerCase().codeUnits) {
      hash = (hash * 31 + unit) & 0x3fffffff;
    }
    final tones = AppTheme.isDark(context) ? _dark : _light;
    final (fill, ink) = tones[hash % tones.length];
    return ExcludeSemantics(
      child: Container(
        width: size,
        height: size,
        alignment: Alignment.center,
        decoration: BoxDecoration(
          color: fill,
          borderRadius: BorderRadius.circular(size * .3),
        ),
        child: Text(
          initials(name),
          textScaler: TextScaler.noScaling,
          style: nrText(
            context,
            size: size * .36,
            weight: FontWeight.w800,
            height: 1,
            letterSpacing: 0,
            color: ink,
          ),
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
    this.height = 14,
    this.radius = 8,
    this.onColor = false,
  });
  final double? width;
  final double height;
  final double radius;
  final bool onColor;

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
        color: widget.onColor
            ? AppTheme.primaryPressed
            : AppTheme.isDark(context)
            ? const Color(0xFF262A31)
            : const Color(0xFFEBEDF0),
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
      vertical: 12,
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
              padding: const EdgeInsets.symmetric(vertical: 12),
              child: Row(
                children: [
                  if (leading) ...[
                    const NrSkeleton(width: 44, height: 44, radius: 13),
                    const SizedBox(width: 14),
                  ],
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        FractionallySizedBox(
                          widthFactor: i.isEven ? .8 : .62,
                          child: const NrSkeleton(height: 14),
                        ),
                        const SizedBox(height: 9),
                        FractionallySizedBox(
                          widthFactor: i.isEven ? .5 : .68,
                          child: const NrSkeleton(height: 11),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 20),
                  const NrSkeleton(width: 36, height: 18),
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
    padding: const EdgeInsets.symmetric(vertical: 32),
    child: Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 380),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            NrIllustration(kind, width: 180),
            const SizedBox(height: 20),
            Text(
              title,
              textAlign: TextAlign.center,
              style: nrText(context, size: 20, weight: FontWeight.w800),
            ),
            const SizedBox(height: 6),
            Text(
              message,
              textAlign: TextAlign.center,
              style: nrText(
                context,
                size: 15,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
            if (actionLabel != null) ...[
              const SizedBox(height: 20),
              NrButton(
                key: actionKey,
                label: actionLabel!,
                onPressed: onAction,
                expand: false,
              ),
            ],
            if (secondary != null) ...[const SizedBox(height: 8), secondary!],
          ],
        ),
      ),
    ),
  );
}

/// Pictures painted in code from a few flat shapes. Height is 0.66 of [width].
class NrIllustration extends StatelessWidget {
  const NrIllustration(this.kind, {super.key, this.width = 240});
  final NrIllustrationKind kind;
  final double width;

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: CustomPaint(
      size: Size(width, width * .66),
      painter: _IllustrationPainter(
        kind,
        tint: AppTheme.primarySoftOf(context),
        ink: AppTheme.isDark(context)
            ? const Color(0xFFDADDE3)
            : const Color(0xFF1B1F2A),
        paper: AppTheme.isDark(context)
            ? const Color(0xFF343944)
            : const Color(0xFFFFFFFF),
        line: AppTheme.isDark(context)
            ? const Color(0xFF6B7280)
            : const Color(0xFFC3CCF5),
      ),
    ),
  );
}

class _IllustrationPainter extends CustomPainter {
  const _IllustrationPainter(
    this.kind, {
    required this.tint,
    required this.ink,
    required this.paper,
    required this.line,
  });

  final NrIllustrationKind kind;
  final Color tint, ink, paper, line;

  static const _cobalt = AppTheme.primary;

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
        _card(canvas, const Rect.fromLTWH(52, 60, 132, 52), _cobalt, -.05);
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
          ..drawCircle(const Offset(148, 82), 41, _fill(_cobalt))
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
          ..drawCircle(const Offset(120, 78), 50, _fill(_cobalt))
          ..drawPath(
            Path()
              ..moveTo(97, 79)
              ..lineTo(113, 95)
              ..lineTo(144, 62),
            _stroke(Colors.white, 11),
          );
      case NrIllustrationKind.quiet:
        _dome(canvas);
        canvas
          ..drawCircle(const Offset(120, 84), 54, _fill(_cobalt))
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
  void _card(Canvas canvas, Rect r, Color accent, double turn) {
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
        _fill(accent),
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
      ..drawRRect(box(32, 34, 60, 112, 14), _fill(_cobalt))
      ..drawRRect(box(39, 43, 46, 94, 8), _fill(paper))
      ..drawRRect(box(46, 54, 14, 14, 4), _fill(_cobalt))
      ..drawLine(const Offset(68, 58), const Offset(77, 58), _stroke(line, 5))
      ..drawLine(const Offset(48, 84), const Offset(76, 84), _stroke(line, 5))
      ..drawLine(const Offset(48, 97), const Offset(68, 97), _stroke(line, 5))
      ..drawRRect(box(46, 116, 32, 12, 6), _fill(_cobalt));
    // Server: three slabs.
    for (var i = 0; i < 3; i++) {
      final y = 52.0 + i * 32;
      canvas
        ..drawRRect(box(156, y, 60, 27, 8), _fill(i == 1 ? _cobalt : ink))
        ..drawCircle(Offset(168, y + 13.5), 3.6, _fill(paper))
        ..drawLine(
          Offset(182, y + 13.5),
          Offset(204, y + 13.5),
          _stroke(i == 1 ? const Color(0xFF8397FF) : line, 4),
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
        _stroke(_cobalt, 4),
      )
      ..drawLine(
        const Offset(125, 53),
        const Offset(125, 42),
        _stroke(_cobalt, 4),
      )
      ..drawLine(
        const Offset(133, 54),
        const Offset(136, 45),
        _stroke(_cobalt, 4),
      );
  }

  @override
  bool shouldRepaint(_IllustrationPainter old) =>
      old.kind != kind ||
      old.tint != tint ||
      old.ink != ink ||
      old.paper != paper;
}

// ---------------------------------------------------------------------------
// Inputs, bars and sheets

/// Prominent pill search field.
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
    final muted = AppTheme.textMutedOf(context);
    OutlineInputBorder edge(BorderSide side) => OutlineInputBorder(
      borderRadius: BorderRadius.circular(28),
      borderSide: side,
    );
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
        style: nrText(context, size: 16, weight: FontWeight.w500),
        decoration: InputDecoration(
          hintText: hint,
          hintStyle: nrText(context, size: 16, color: muted),
          filled: true,
          fillColor: AppTheme.softOf(context),
          contentPadding: const EdgeInsets.symmetric(vertical: 17),
          prefixIcon: Padding(
            padding: const EdgeInsets.only(left: 18, right: 12),
            child: Center(
              widthFactor: 1,
              heightFactor: 1,
              child: LucideIcon(icon, size: 21, color: muted),
            ),
          ),
          prefixIconConstraints: const BoxConstraints(minHeight: 48),
          suffixIcon: text.text.isEmpty && trailing == null
              ? null
              : Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    if (text.text.isNotEmpty)
                      IconButton(
                        tooltip: clearTooltip,
                        icon: LucideIcon('x', size: 18, color: muted),
                        onPressed: () {
                          controller.clear();
                          onChanged?.call('');
                          onCleared?.call();
                        },
                      ),
                    if (trailing != null)
                      Padding(
                        padding: const EdgeInsets.only(right: 4),
                        child: trailing,
                      ),
                  ],
                ),
          border: edge(BorderSide.none),
          enabledBorder: edge(BorderSide.none),
          disabledBorder: edge(BorderSide.none),
          focusedBorder: edge(
            BorderSide(color: AppTheme.primaryOf(context), width: 2),
          ),
        ),
      ),
    );
  }
}

/// Bar pinned to the bottom of a screen for its primary or selection actions.
/// Give it to `Scaffold.bottomNavigationBar`. In a tab it sits above the
/// floating navigation.
class NrActionBar extends StatelessWidget {
  const NrActionBar({super.key, required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) => Container(
    decoration: BoxDecoration(
      color: AppTheme.bgOf(context),
      border: Border(top: BorderSide(color: AppTheme.borderOf(context))),
    ),
    padding: EdgeInsets.fromLTRB(
      nrGutter,
      12,
      nrGutter,
      12 + MediaQuery.paddingOf(context).bottom,
    ),
    child: Material(type: MaterialType.transparency, child: child),
  );
}

/// Contents of a bottom sheet: title with Close, a scrolling body and an
/// optional pinned [footer]. Moves above the keyboard.
class NrSheet extends StatelessWidget {
  const NrSheet({
    super.key,
    required this.title,
    required this.child,
    this.subtitle,
    this.footer,
    this.onClose,
    this.bodyPadding = const EdgeInsets.fromLTRB(nrGutter, 8, nrGutter, 20),
  });

  final String title;
  final String? subtitle;
  final Widget child;
  final Widget? footer;

  /// Defaults to popping the sheet.
  final VoidCallback? onClose;
  final EdgeInsets bodyPadding;

  @override
  Widget build(BuildContext context) {
    final keyboard = MediaQuery.viewInsetsOf(context).bottom;
    final bottom = math.max(MediaQuery.paddingOf(context).bottom, 8.0);
    return Padding(
      padding: EdgeInsets.only(bottom: keyboard),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(nrGutter, 0, 10, 4),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.only(top: 9),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Semantics(
                          header: true,
                          child: Text(
                            title,
                            style: nrText(
                              context,
                              size: 22,
                              weight: FontWeight.w800,
                              height: 1.25,
                            ),
                          ),
                        ),
                        if (subtitle != null) ...[
                          const SizedBox(height: 2),
                          Text(
                            subtitle!,
                            style: nrText(
                              context,
                              size: 14,
                              color: AppTheme.textMutedOf(context),
                            ),
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
                IconButton(
                  tooltip: 'Close',
                  onPressed: onClose ?? () => Navigator.of(context).maybePop(),
                  icon: LucideIcon(
                    'x',
                    size: 22,
                    color: AppTheme.textMutedOf(context),
                  ),
                ),
              ],
            ),
          ),
          Flexible(
            child: SingleChildScrollView(
              padding: bodyPadding.copyWith(
                bottom: bodyPadding.bottom + (footer == null ? bottom : 0),
              ),
              child: child,
            ),
          ),
          if (footer != null)
            DecoratedBox(
              decoration: BoxDecoration(
                border: Border(
                  top: BorderSide(color: AppTheme.borderOf(context)),
                ),
              ),
              child: Padding(
                padding: EdgeInsets.fromLTRB(
                  nrGutter,
                  12,
                  nrGutter,
                  8 + bottom,
                ),
                child: footer,
              ),
            ),
        ],
      ),
    );
  }
}

/// Opens [builder], normally an [NrSheet], with the shared sheet settings.
Future<T?> showNrSheet<T>(
  BuildContext context, {
  required WidgetBuilder builder,
  bool isDismissible = true,
}) => showModalBottomSheet<T>(
  context: context,
  isScrollControlled: true,
  useSafeArea: true,
  showDragHandle: true,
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
