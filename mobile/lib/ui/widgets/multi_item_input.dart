import 'dart:convert';

import 'package:flutter/material.dart';

final _addItemLabel = RegExp(
  r'\badd (?:a |new )?(?:skill|tag|keyword)\b',
  caseSensitive: false,
);
final _skillsLabel = RegExp(r'^skills?\s*\*?\s*\|', caseSensitive: false);
final _separators = RegExp(r'[,;\n]');

bool isChipListQuestion(Map<String, dynamic> q) {
  final qtype = (q['qtype'] ?? '').toString().trim();
  if (qtype == 'chip_list') return true;
  if (qtype.isNotEmpty) return false;
  if (q.containsKey('multi')) {
    return q['multi'] == true && (q['options'] as List? ?? const []).isEmpty;
  }
  final label = (q['question'] ?? '').toString().trim();
  return _addItemLabel.hasMatch(label) || _skillsLabel.hasMatch(label);
}

List<String> _uniqueItems(Iterable<String> values) {
  final seen = <String>{};
  return [
    for (final item in values.map((value) => value.trim()))
      if (item.isNotEmpty && seen.add(item.toLowerCase())) item,
  ];
}

List<String> parseMultiItems(String raw) {
  if (raw.trimLeft().startsWith('[')) {
    try {
      final decoded = jsonDecode(raw);
      if (decoded is List) return _uniqueItems(decoded.whereType<String>());
    } on FormatException {
      // A plain-text answer can also start with a bracket.
    }
  }
  return _uniqueItems(raw.split(_separators));
}

List<String> _withPending(List<String> items, String text) =>
    _uniqueItems([...items, ...text.split(_separators)]);

String encodeMultiItems(List<String> items, {String pendingText = ''}) {
  final result = _withPending(items, pendingText);
  return result.isEmpty ? '' : jsonEncode(result);
}

/// The parent owns both the committed items and the text still being edited.
class MultiItemChipField extends StatelessWidget {
  const MultiItemChipField({
    super.key,
    required this.items,
    required this.controller,
    required this.onChanged,
    this.enabled = true,
  });

  final List<String> items;
  final TextEditingController controller;
  final ValueChanged<List<String>> onChanged;
  final bool enabled;

  void _add() {
    final updated = _withPending(items, controller.text);
    controller.clear();
    if (updated.length != items.length) onChanged(updated);
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (items.isNotEmpty) ...[
          Wrap(
            spacing: 8,
            runSpacing: 4,
            children: [
              for (final item in items)
                InputChip(
                  label: Text(
                    item,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                  tooltip: item,
                  deleteButtonTooltipMessage: 'Remove $item',
                  onDeleted: enabled
                      ? () => onChanged([...items]..remove(item))
                      : null,
                ),
            ],
          ),
          const SizedBox(height: 8),
        ],
        Row(
          children: [
            Expanded(
              child: TextField(
                controller: controller,
                enabled: enabled,
                minLines: 1,
                maxLines: 2,
                decoration: const InputDecoration(
                  hintText: 'Add a skill or item',
                ),
                textInputAction: TextInputAction.done,
                onSubmitted: (_) => _add(),
              ),
            ),
            const SizedBox(width: 8),
            IconButton.filledTonal(
              tooltip: 'Add item',
              icon: const Icon(Icons.add_rounded),
              onPressed: enabled ? _add : null,
            ),
          ],
        ),
      ],
    );
  }
}

/// Reports selected labels in the order they appear on the form.
class MultiSelectChipGroup extends StatelessWidget {
  const MultiSelectChipGroup({
    super.key,
    required this.options,
    required this.selected,
    required this.onChanged,
    this.enabled = true,
  });

  final List<String> options;
  final List<String> selected;
  final ValueChanged<List<String>> onChanged;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    return Wrap(
      spacing: 8,
      runSpacing: 4,
      children: [
        for (final option in options)
          FilterChip(
            label: Text(option, maxLines: 2, overflow: TextOverflow.ellipsis),
            selected: selected.contains(option),
            onSelected: enabled
                ? (on) => onChanged([
                    for (final item in options)
                      if (item == option ? on : selected.contains(item)) item,
                  ])
                : null,
          ),
      ],
    );
  }
}
