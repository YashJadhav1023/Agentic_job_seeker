import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../theme.dart';

/// Says in a bar at the bottom what just happened inside the app and offers to
/// take it back, in place of "are you sure". True when the owner tapped Undo;
/// false once the bar is gone. Only for what can really be taken back, never
/// for something that went out to other people.
///
/// ```dart
/// if (await showNrUndo(context, 'Job skipped')) await client.unskip(id);
/// ```
Future<bool> showNrUndo(
  BuildContext context,
  String message, {
  String label = 'Undo',
  ScaffoldMessengerState? messenger,
}) async {
  final target = messenger ?? ScaffoldMessenger.of(context);
  final c = NrColors.of(context);
  // The one before it can no longer be undone here. Two bars never wait in
  // line: the second would speak of something long gone.
  target.removeCurrentSnackBar();
  HapticFeedback.selectionClick();
  final bar = target.showSnackBar(
    SnackBar(
      key: const ValueKey('undo-bar'),
      content: Semantics(
        liveRegion: true,
        child: Text(message, style: NrType.text.style(color: c.ground)),
      ),
      duration: NrMotion.undo,
      // Goes by itself, also with an action. With TalkBack on it waits.
      persist: MediaQuery.accessibleNavigationOf(context),
      dismissDirection: DismissDirection.horizontal,
      action: SnackBarAction(label: label, onPressed: () {}),
    ),
    snackBarAnimationStyle: nrStill(context)
        ? AnimationStyle.noAnimation
        : AnimationStyle(
            duration: NrMotion.menu.full,
            reverseDuration: NrMotion.press.full,
          ),
  );
  return await bar.closed == SnackBarClosedReason.action;
}
