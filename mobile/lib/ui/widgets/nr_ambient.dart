import 'package:flutter/material.dart';

/// Kept for old calls and without effect: a page has its flat ground, and the
/// light behind Home became `NrPanel`. To be deleted with [NrAmbient].
enum NrLight { none, page, home, running }

class NrAmbient extends StatelessWidget {
  const NrAmbient({super.key, required this.light});
  final NrLight light;

  @override
  Widget build(BuildContext context) => const SizedBox.expand();
}
