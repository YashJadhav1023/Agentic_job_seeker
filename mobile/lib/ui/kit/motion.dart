import 'package:flutter/physics.dart';
import 'package:flutter/widgets.dart';

/// Whether the phone asks for less motion.
bool nrStill(BuildContext context) => MediaQuery.disableAnimationsOf(context);

/// One movement of the app: how long and along which curve. Ask [of] for the
/// length, so that reduced motion is never forgotten.
class NrTiming {
  const NrTiming(this.milliseconds, this.curve);
  final int milliseconds;
  final Curve curve;

  Duration get full => Duration(milliseconds: milliseconds);

  /// Zero with reduced motion: the change happens at once.
  Duration of(BuildContext context) => nrStill(context) ? Duration.zero : full;

  /// For a fade that replaces the movement: at most 100 ms with reduced motion.
  Duration fade(BuildContext context) => nrStill(context) && milliseconds > 100
      ? const Duration(milliseconds: 100)
      : full;
}

/// Every length and curve of the app.
abstract final class NrMotion {
  static const _out = Cubic(.23, 1, .32, 1);
  static const _standard = Cubic(.2, 0, 0, 1);

  static const press = NrTiming(120, _out);
  static const pressScale = .97;
  static const toggle = NrTiming(150, _standard);
  static const menu = NrTiming(160, _out);
  static const page = NrTiming(200, _out);

  /// How far a page moves while it fades in.
  static const pageTravel = 8.0;
  static const nextQuestion = NrTiming(200, _out);
  static const nextQuestionLeave = NrTiming(140, _out);
  static const nextQuestionTravel = 22.0;

  /// The line of the N, when one more is really finished.
  static const line = NrTiming(240, _out);

  /// Once, the first time a proven result is opened.
  static const lineConfirmed = NrTiming(480, _out);

  /// A skeleton appears only after this, and then stays at least [boneHold].
  static const boneDelay = Duration(milliseconds: 120);
  static const boneHold = Duration(milliseconds: 380);

  /// One turn of the ring of a task that really runs.
  static const ring = Duration(milliseconds: 1100);

  /// How long an undo bar stays.
  static const undo = Duration(seconds: 6);

  /// How long a submenu waits for a pointer on its way to it.
  static const menuPatience = Duration(milliseconds: 320);
}

/// Springs start from the present value and speed, so a movement can be
/// stopped, held and turned round. None of them bounces past its end, except
/// [snap], a little.
abstract final class NrSpring {
  static final sheetIn = SpringDescription.withDampingRatio(
    mass: 1,
    stiffness: 560,
  );
  static final sheetOut = SpringDescription.withDampingRatio(
    mass: 1,
    stiffness: 900,
  );

  /// Back to where it was, after a finger let go too early.
  static final snap = SpringDescription.withDampingRatio(
    mass: 1,
    stiffness: 520,
    ratio: .86,
  );

  /// Takes [controller] to [target] from where it is now, as fast as it moves
  /// now ([velocity] in its own units per second). At once with reduced motion.
  static TickerFuture run(
    AnimationController controller,
    double target, {
    required SpringDescription spring,
    double? velocity,
    bool still = false,
  }) {
    if (still) {
      controller.value = target;
      return TickerFuture.complete();
    }
    return controller.animateWith(
      simulation(
        spring,
        controller.value,
        target,
        velocity ?? controller.velocity,
      ),
    );
  }

  static Simulation simulation(
    SpringDescription spring,
    double from,
    double to,
    double velocity,
  ) => SpringSimulation(spring, from, to, velocity, snapToEnd: true);
}
