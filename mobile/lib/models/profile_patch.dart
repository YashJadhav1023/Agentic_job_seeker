import 'dart:convert';

/// Blank optional values stay unknown; malformed input never becomes zero.
int? optionalProfileInteger(String text, String label) {
  final value = text.trim().replaceAll(',', '').replaceAll('₹', '').trim();
  if (value.isEmpty) return null;
  final number = int.tryParse(value);
  if (number == null || number < 0) {
    throw FormatException('$label must be a whole number of zero or greater.');
  }
  return number;
}

num? optionalProfileNumber(String text, String label) {
  final value = text.trim();
  if (value.isEmpty) return null;
  final number = num.tryParse(value);
  if (number == null || !number.isFinite || number < 0) {
    throw FormatException('$label must be a number of zero or greater.');
  }
  return number;
}

/// Compares the initial form to its edited values, preserving unrelated server fields.
Map<String, dynamic> changedProfileFields(
  Map<String, dynamic> before,
  Map<String, dynamic> after,
) {
  final changes = <String, dynamic>{};
  for (final entry in after.entries) {
    final old = before[entry.key];
    final value = entry.value;
    if (entry.key == 'skill_years' && old is Map && value is Map) {
      if (jsonEncode(old) != jsonEncode(value)) changes[entry.key] = value;
    } else if (old is Map && value is Map) {
      final nested = changedProfileFields(
        old.cast<String, dynamic>(),
        value.cast<String, dynamic>(),
      );
      if (nested.isNotEmpty) changes[entry.key] = nested;
    } else if (jsonEncode(old) != jsonEncode(value)) {
      changes[entry.key] = value;
    }
  }
  return changes;
}
