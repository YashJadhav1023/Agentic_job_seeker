import 'package:flutter/material.dart';

import '../theme.dart';
import '../widgets/nr_kit.dart' show NrLink, nrLargeText;

/// One fact that goes out.
class NrReceiptLine {
  const NrReceiptLine(
    this.label,
    this.value, {
    this.note,
    this.onChange,
    this.changeKey,
    this.missing = false,
  });

  /// "Notice period".
  final String label;

  /// "30 days".
  final String value;

  /// "Your saved resume".
  final String? note;

  /// Opens the place where the fact is kept. Nothing is typed in the receipt.
  final VoidCallback? onChange;
  final Key? changeKey;

  /// The profile has no value: [value] says so, in the needs-you colour.
  final bool missing;
}

/// What an application takes from the profile, on thin lines. Nothing to type.
class NrReceipt extends StatelessWidget {
  const NrReceipt({
    super.key,
    required this.lines,
    this.changeLabel = 'Change',
  });
  final List<NrReceiptLine> lines;
  final String changeLabel;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    final width = MediaQuery.sizeOf(context).width;
    final below = nrLargeText(context) || width < 340;
    final small = NrType.small.style(color: c.text2);
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final (i, line) in lines.indexed) ...[
          if (i > 0) const Divider(),
          Builder(
            builder: (context) {
              final fact = MergeSemantics(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(line.label, style: small),
                    Text(
                      line.value,
                      style: NrType.text.style(
                        strong: true,
                        color: line.missing ? c.needsYouText : c.text,
                      ),
                    ),
                    if (line.note != null) Text(line.note!, style: small),
                  ],
                ),
              );
              final change = line.onChange == null
                  ? null
                  : Semantics(
                      label: '$changeLabel ${line.label.toLowerCase()}',
                      button: true,
                      onTap: line.onChange,
                      excludeSemantics: true,
                      child: NrLink(
                        changeLabel,
                        key: line.changeKey,
                        onPressed: line.onChange,
                      ),
                    );
              return ConstrainedBox(
                constraints: const BoxConstraints(minHeight: s64),
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: s8),
                  child: below
                      ? Column(
                          mainAxisSize: MainAxisSize.min,
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [fact, ?change],
                        )
                      : Row(
                          children: [
                            Expanded(child: fact),
                            if (change != null) ...[
                              const SizedBox(width: s12),
                              change,
                            ],
                          ],
                        ),
                ),
              );
            },
          ),
        ],
      ],
    );
  }
}
