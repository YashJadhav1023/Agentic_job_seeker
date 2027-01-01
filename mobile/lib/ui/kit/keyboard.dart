import 'dart:ui' show PointerDeviceKind;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../theme.dart';

/// Whether a real keyboard is in use: after a key that a keyboard on the screen
/// does not have, until the next touch.
class NrKeyboard extends InheritedNotifier<ValueNotifier<bool>> {
  NrKeyboard._({required super.child}) : super(notifier: _inUse);

  static final _inUse = ValueNotifier<bool>(false);

  static bool inUseOf(BuildContext context) =>
      context
          .dependOnInheritedWidgetOfExactType<NrKeyboard>()
          ?.notifier
          ?.value ??
      false;

  static bool _real(KeyEvent event) {
    final key = event.logicalKey;
    return HardwareKeyboard.instance.isControlPressed ||
        HardwareKeyboard.instance.isMetaPressed ||
        HardwareKeyboard.instance.isAltPressed ||
        key == LogicalKeyboardKey.tab ||
        key == LogicalKeyboardKey.escape ||
        key == LogicalKeyboardKey.arrowUp ||
        key == LogicalKeyboardKey.arrowDown ||
        key == LogicalKeyboardKey.arrowLeft ||
        key == LogicalKeyboardKey.arrowRight;
  }
}

/// The few keys of the app. Put it round everything, once, in the shell: Ctrl+K
/// (or Cmd+K) finds, Ctrl+1 to 5 opens a tab, Ctrl+R refreshes. Esc closes a
/// sheet or menu by itself and leaves a page with [onBack].
class NrShortcuts extends StatefulWidget {
  const NrShortcuts({
    super.key,
    required this.child,
    this.onFind,
    this.onTab,
    this.onRefresh,
    this.onBack,
  });
  final Widget child;
  final VoidCallback? onFind;

  /// 0 to 4.
  final ValueChanged<int>? onTab;
  final VoidCallback? onRefresh;
  final VoidCallback? onBack;

  @override
  State<NrShortcuts> createState() => _NrShortcutsState();
}

class _NrShortcutsState extends State<NrShortcuts> {
  static const _digits = [
    LogicalKeyboardKey.digit1,
    LogicalKeyboardKey.digit2,
    LogicalKeyboardKey.digit3,
    LogicalKeyboardKey.digit4,
    LogicalKeyboardKey.digit5,
  ];

  @override
  void initState() {
    super.initState();
    HardwareKeyboard.instance.addHandler(_key);
  }

  @override
  void dispose() {
    HardwareKeyboard.instance.removeHandler(_key);
    super.dispose();
  }

  bool _key(KeyEvent event) {
    if (event is KeyDownEvent && NrKeyboard._real(event)) {
      NrKeyboard._inUse.value = true;
    }
    return false;
  }

  KeyEventResult _onKey(FocusNode node, KeyEvent event) {
    if (event is! KeyDownEvent) return KeyEventResult.ignored;
    final keys = HardwareKeyboard.instance;
    final key = event.logicalKey;
    VoidCallback? run;
    if (keys.isControlPressed || keys.isMetaPressed) {
      final tab = _digits.indexOf(key);
      if (key == LogicalKeyboardKey.keyK) run = widget.onFind;
      if (key == LogicalKeyboardKey.keyR) run = widget.onRefresh;
      if (tab >= 0 && widget.onTab != null) run = () => widget.onTab!(tab);
    } else if (key == LogicalKeyboardKey.escape) {
      run = widget.onBack;
    }
    if (run == null) return KeyEventResult.ignored;
    run();
    return KeyEventResult.handled;
  }

  @override
  Widget build(BuildContext context) => NrKeyboard._(
    child: Listener(
      onPointerDown: (e) {
        if (e.kind != PointerDeviceKind.mouse &&
            e.kind != PointerDeviceKind.trackpad) {
          NrKeyboard._inUse.value = false;
        }
      },
      child: Focus(
        autofocus: true,
        skipTraversal: true,
        includeSemantics: false,
        onKeyEvent: _onKey,
        child: widget.child,
      ),
    ),
  );
}

/// "Ctrl+K" beside what it does. Seen only while a real keyboard is in use.
class NrShortcutHint extends StatelessWidget {
  const NrShortcutHint(this.keys, {super.key});
  final String keys;

  @override
  Widget build(BuildContext context) {
    if (!NrKeyboard.inUseOf(context)) return const SizedBox.shrink();
    final c = NrColors.of(context);
    return ExcludeSemantics(
      child: DecoratedBox(
        decoration: ShapeDecoration(
          color: c.card,
          shape: nrShape(NrRadius.tile, side: BorderSide(color: c.controlEdge)),
        ),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: s8, vertical: s4),
          child: Text(
            keys,
            maxLines: 1,
            style: NrType.small.style(strong: true, color: c.text2),
          ),
        ),
      ),
    );
  }
}
