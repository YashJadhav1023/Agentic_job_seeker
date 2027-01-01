import 'package:flutter/material.dart';

import '../theme.dart';
import '../widgets/nr_kit.dart'
    show NrButton, NrButtonKind, NrIconButton, nrLargeText;

/// One line above the five tabs with the thing to act on: "3 jobs chosen" and
/// Review, or the running task and Stop. Show it only then.
class NrDock extends StatelessWidget {
  const NrDock({
    super.key,
    required this.title,
    required this.actionLabel,
    required this.onAction,
    this.detail,
    this.actionKind = NrButtonKind.primary,
    this.actionKey,
    this.onClose,
    this.closeTooltip = 'Clear the choice',
    this.onOpen,
  });
  final String title;
  final String? detail;
  final String actionLabel;
  final VoidCallback? onAction;
  final NrButtonKind actionKind;
  final Key? actionKey;

  /// The cross in front, which takes the choice back.
  final VoidCallback? onClose;
  final String closeTooltip;

  /// A tap on the words, such as to open the running task.
  final VoidCallback? onOpen;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final large = nrLargeText(context);
    final words = Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          title,
          maxLines: large ? null : 1,
          overflow: large ? null : TextOverflow.ellipsis,
          style: NrType.text.style(strong: true, color: c.text),
        ),
        if (detail != null)
          Text(
            detail!,
            maxLines: large ? null : 1,
            overflow: large ? null : TextOverflow.ellipsis,
            style: NrType.small.style(color: c.text2),
          ),
      ],
    );
    final close = onClose == null
        ? null
        : NrIconButton(icon: 'x', tooltip: closeTooltip, onPressed: onClose);
    final tappable = onOpen == null
        ? MergeSemantics(child: words)
        : Semantics(
            button: true,
            child: InkWell(
              customBorder: nrShape(NrRadius.tile),
              onTap: onOpen,
              child: ConstrainedBox(
                constraints: const BoxConstraints(minHeight: s48),
                child: Align(
                  alignment: AlignmentDirectional.centerStart,
                  heightFactor: 1,
                  child: words,
                ),
              ),
            ),
          );
    Widget action(bool wide) => NrButton(
      key: actionKey,
      label: actionLabel,
      onPressed: onAction,
      kind: actionKind,
      expand: wide,
    );
    return Semantics(
      container: true,
      explicitChildNodes: true,
      child: Material(
        color: c.card,
        shape: Border(top: BorderSide(color: c.hairline)),
        child: Padding(
          padding: EdgeInsetsDirectional.fromSTEB(
            onClose == null ? s16 : s4,
            s8,
            s16,
            s8,
          ),
          child: large
              ? Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Row(
                      children: [
                        ?close,
                        Expanded(child: tappable),
                      ],
                    ),
                    Padding(
                      padding: EdgeInsetsDirectional.only(
                        start: onClose == null ? 0 : s12,
                      ),
                      child: action(true),
                    ),
                  ],
                )
              : Row(
                  children: [
                    ?close,
                    Expanded(child: tappable),
                    const SizedBox(width: s12),
                    action(false),
                  ],
                ),
        ),
      ),
    );
  }
}

/// Carries the dock of the page in front to the shell, which draws it above the
/// tabs. The shell owns one.
class NrDockHost extends ChangeNotifier {
  final _docks = <Object, Widget>{};
  bool _gone = false;

  /// The newest dock, or null: then nothing takes room.
  Widget? get dock => _docks.values.lastOrNull;

  /// After the frame: a page says so while the tree builds.
  void _set(Object owner, Widget? dock) =>
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (_gone) return;
        if (dock == null) {
          if (_docks.remove(owner) == null) return;
        } else {
          _docks[owner] = dock;
        }
        notifyListeners();
      });

  @override
  void dispose() {
    _gone = true;
    super.dispose();
  }
}

/// Supplied by the shell round its pages.
class NrDockScope extends InheritedWidget {
  const NrDockScope({super.key, required this.host, required super.child});
  final NrDockHost host;

  @override
  bool updateShouldNotify(NrDockScope old) => old.host != host;
}

/// Put it anywhere in a tab: [dock] appears above the five tabs while this tab
/// is the open one. Null takes it away.
class NrDockPort extends StatefulWidget {
  const NrDockPort({super.key, required this.dock, required this.child});
  final NrDock? dock;
  final Widget child;

  @override
  State<NrDockPort> createState() => _NrDockPortState();
}

class _NrDockPortState extends State<NrDockPort> {
  NrDockHost? _host;

  void _tell() => _host?._set(this, widget.dock);

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final scope = context.dependOnInheritedWidgetOfExactType<NrDockScope>();
    final host = TickerMode.valuesOf(context).enabled ? scope?.host : null;
    if (host != _host) _host?._set(this, null);
    _host = host;
    _tell();
  }

  @override
  void didUpdateWidget(NrDockPort old) {
    super.didUpdateWidget(old);
    _tell();
  }

  @override
  void dispose() {
    _host?._set(this, null);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}

/// The place of the dock, right above the navigation bar in the shell.
class NrDockSlot extends StatelessWidget {
  const NrDockSlot({super.key, required this.host});
  final NrDockHost host;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: host,
    builder: (context, _) => AnimatedSize(
      duration: NrMotion.page.of(context),
      curve: NrMotion.page.curve,
      alignment: Alignment.topCenter,
      child: host.dock ?? const SizedBox(width: double.infinity),
    ),
  );
}
