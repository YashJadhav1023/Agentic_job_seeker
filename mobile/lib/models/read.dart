/// Reading answers of the server. A field that is missing or has another form
/// is never an error: older servers do not send the new ones.
library;

String readText(Object? raw) => raw == null ? '' : '$raw'.trim();

int? readInt(Object? raw) => switch (raw) {
  final int n => n,
  final num n when n.isFinite && n == n.roundToDouble() => n.toInt(),
  final String s => int.tryParse(s.trim()),
  _ => null,
};

Map<String, dynamic>? readMap(Object? raw) {
  if (raw is! Map) return null;
  return {for (final e in raw.entries) '${e.key}': e.value};
}

/// The rows of a list that are objects. The others are left out.
List<Map<String, dynamic>> readRows(Object? raw) =>
    raw is List ? [for (final row in raw) ?readMap(row)] : const [];

List<String> readTexts(Object? raw) => raw is List
    ? [
        for (final item in raw)
          if (readText(item) case final text when text.isNotEmpty) text,
      ]
    : const [];
