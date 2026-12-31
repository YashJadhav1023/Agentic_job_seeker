import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

/// The text field under the label [label]. Labels stand above their fields.
Finder fieldLabelled(String label) => find.descendant(
  of: find.byWidgetPredicate((w) => w is NrLabelled && w.label == label),
  matching: find.byType(TextField),
);
