import 'package:flutter/material.dart';

import '../theme.dart';
import 'lucide_icon.dart';
import 'nextrole.dart';

/// Renders an input form from a tool's JSON-schema properties and collects typed arguments.
///
/// Supports string, integer, number, boolean, string enums and arrays of strings / enums - everything the hub
/// tool catalogue uses. Values left empty are omitted so the server applies its own (safe) defaults.
class SchemaForm extends StatefulWidget {
  const SchemaForm({
    super.key,
    required this.properties,
    required this.required,
    required this.onChanged,
    this.initial = const {},
    this.optionLabel,
    this.onUserChanged,
    this.grouped = true,
  });

  final Map<String, Map<String, dynamic>> properties;
  final List<String> required;
  final Map<String, dynamic> initial;
  final ValueChanged<Map<String, dynamic>> onChanged;
  final String Function(String field, String value)? optionLabel;
  final ValueChanged<String>? onUserChanged;

  /// Switches on a card of their own. False when the form already stands on
  /// one, such as under "Advanced".
  final bool grouped;

  @override
  State<SchemaForm> createState() => SchemaFormState();
}

class SchemaFormState extends State<SchemaForm> {
  final _formKey = GlobalKey<FormState>();
  final Map<String, dynamic> _values = {};
  final Map<String, TextEditingController> _text = {};

  @override
  void initState() {
    super.initState();
    widget.properties.forEach((name, p) {
      // An omitted dry_run must never look like a live request in the UI.
      final init =
          widget.initial[name] ??
          p['default'] ??
          (name == 'dry_run' && p['type'] == 'boolean' ? true : null);
      if (init != null) {
        if (_isFreeArray(p) && init is String) {
          _values[name] = init
              .split(',')
              .map((e) => e.trim())
              .where((e) => e.isNotEmpty)
              .toList();
        } else {
          _values[name] = init;
        }
      }
      final t = p['type'];
      if ((t == 'string' && p['enum'] == null) ||
          t == 'integer' ||
          t == 'number' ||
          _isFreeArray(p)) {
        final txt = init == null
            ? ''
            : (init is List ? init.join(', ') : '$init');
        _text[name] = TextEditingController(text: txt);
      }
    });
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) widget.onChanged(values);
    });
  }

  @override
  void dispose() {
    for (final c in _text.values) {
      c.dispose();
    }
    super.dispose();
  }

  static bool _isFreeArray(Map<String, dynamic> p) =>
      p['type'] == 'array' && ((p['items'] as Map?)?['enum'] == null);

  /// Current arguments, without empty values.
  Map<String, dynamic> get values => Map.fromEntries(
    _values.entries.where(
      (e) =>
          e.value != null &&
          !(e.value is String && (e.value as String).isEmpty) &&
          !(e.value is List && (e.value as List).isEmpty),
    ),
  );

  bool validate() =>
      widget.properties.isEmpty || (_formKey.currentState?.validate() ?? false);

  List<dynamic> _arrayValues(String text, Map<String, dynamic> property) {
    final type = (property['items'] as Map?)?['type'];
    return text
        .split(',')
        .map((item) => item.trim())
        .where((item) => item.isNotEmpty)
        .map((item) {
          if (type == 'integer') return int.tryParse(item) ?? item;
          if (type == 'number') return num.tryParse(item) ?? item;
          return item;
        })
        .toList();
  }

  void _set(String name, dynamic v) {
    setState(() => _values[name] = v);
    widget.onUserChanged?.call(name);
    widget.onChanged(values);
  }

  /// Sets a field programmatically (e.g. async defaults) without marking it edited by the user.
  void setDefaultValue(String name, dynamic v) {
    if (!mounted) return;
    setState(() => _values[name] = v);
    widget.onChanged(values);
  }

  String _label(String name) {
    final words = name.replaceAll('_', ' ');
    final label = words.isEmpty
        ? words
        : words[0].toUpperCase() + words.substring(1);
    return label + (widget.required.contains(name) ? ' *' : '');
  }

  /// Server help text, unless it only repeats the label.
  String? _help(String name, Map<String, dynamic> p) {
    final help = (p['description'] as String?)?.trim();
    String plain(String s) => s.toLowerCase().replaceAll(RegExp('[^a-z]'), '');
    // "Email address" under Email, "Job boards" under Platforms.
    const repeats = {
      'email': {'emailaddress'},
      'platforms': {'jobboards'},
    };
    return help == null ||
            help.isEmpty ||
            plain(help) == plain(name) ||
            (repeats[name]?.contains(plain(help)) ?? false)
        ? null
        : help;
  }

  /// Readable form of a server value; the value itself is what is sent.
  String _option(String name, String value) {
    final custom = widget.optionLabel?.call(name, value);
    if (custom != null) return custom;
    const known = {'linkedin': 'LinkedIn'};
    if (known[value] case final label?) return label;
    if (value.isEmpty || value != value.toLowerCase()) return value;
    final words = value.replaceAll('_', ' ');
    return words[0].toUpperCase() + words.substring(1);
  }

  Widget _switch(String name, Map<String, dynamic> p) {
    final on = _values[name] == true;
    return NrSwitchRow(
      key: ValueKey('field:$name'),
      icon: name == 'dry_run' ? 'shield-check' : null,
      title: name == 'dry_run' ? 'Practice mode' : _label(name),
      subtitle: name == 'dry_run'
          ? on
                ? 'Nothing is sent or submitted.'
                : 'Off: this runs for real and needs your confirmed profile.'
          : _help(name, p),
      value: on,
      onChanged: (v) => _set(name, v),
    );
  }

  Widget _field(String name, Map<String, dynamic> p) {
    final type = p['type'];
    final help = _help(name, p);
    final req = widget.required.contains(name);
    final enumVals = (p['enum'] as List?)?.map((e) => '$e').toList();

    if (enumVals != null && (type == 'string' || type == 'integer')) {
      return NrLabelled(
        _label(name),
        child: DropdownButtonFormField<String>(
          initialValue: _values[name]?.toString(),
          decoration: InputDecoration(helperText: help, helperMaxLines: 3),
          items: [
            if (!req)
              const DropdownMenuItem(
                value: null,
                child: Text('Let the app choose'),
              ),
            ...enumVals.map(
              (e) => DropdownMenuItem(value: e, child: Text(_option(name, e))),
            ),
          ],
          validator: (v) => req && v == null ? 'Choose one' : null,
          onChanged: (v) => _set(
            name,
            v == null ? null : (type == 'integer' ? int.parse(v) : v),
          ),
        ),
      );
    }

    if (type == 'array' && !_isFreeArray(p)) {
      final options = ((p['items'] as Map)['enum'] as List)
          .map((e) => '$e')
          .toList();
      final selected = ((_values[name] as List?) ?? const [])
          .map((e) => '$e')
          .toSet();
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            _label(name),
            style: nrType(
              context,
              NrType.text,
              strong: true,
              color: AppTheme.textSecondaryOf(context),
            ),
          ),
          const SizedBox(height: s8),
          NrChoiceGrid<String>(
            multi: true,
            choices: [for (final o in options) NrChoice(o, _option(name, o))],
            selected: selected,
            onSelected: (o) {
              final next = ((_values[name] as List?) ?? const [])
                  .map((e) => '$e')
                  .toSet();
              if (!next.remove(o)) next.add(o);
              _set(name, next.toList());
            },
          ),
          if (help != null) ...[
            const SizedBox(height: s8),
            Text(
              help,
              style: nrType(
                context,
                NrType.small,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
          ],
        ],
      );
    }

    final isNum = type == 'integer' || type == 'number';
    final isArray = type == 'array';
    final long =
        !isNum &&
        !isArray &&
        RegExp(r'jd_text|body|description').hasMatch(name);
    final chips = isArray && (_values[name] is List)
        ? (_values[name] as List).map((e) => '$e').toList()
        : const <String>[];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        NrLabelled(
          _label(name),
          child: TextFormField(
            controller: _text[name],
            keyboardType: isNum
                ? TextInputType.numberWithOptions(decimal: type == 'number')
                : (long ? TextInputType.multiline : null),
            minLines: long ? 4 : 1,
            maxLines: long ? 12 : 1,
            decoration: InputDecoration(
              helperText: isArray
                  ? '${help == null ? '' : '$help. '}Separate with commas.'
                        .replaceAll('..', '.')
                  : help,
              helperMaxLines: 3,
              hintText: isArray
                  ? 'e.g. devops, remote, any city'
                  : [
                      if (p['minimum'] != null) 'at least ${p['minimum']}',
                      if (p['maximum'] != null) 'at most ${p['maximum']}',
                    ].join(', '),
            ),
            validator: (v) {
              final s = (v ?? '').trim();
              if (s.isEmpty) return req ? 'Fill this in' : null;
              if (isNum) {
                final n = num.tryParse(s);
                if (n == null ||
                    !n.isFinite ||
                    (type == 'integer' && n is! int)) {
                  return type == 'integer'
                      ? 'Use a whole number'
                      : 'Use a number';
                }
                if (p['minimum'] is num && n < p['minimum']) {
                  return 'At least ${p['minimum']}';
                }
                if (p['maximum'] is num && n > p['maximum']) {
                  return 'At most ${p['maximum']}';
                }
              }
              if (isArray) {
                final item = (p['items'] as Map?) ?? const {};
                final values = _arrayValues(s, p);
                if (values.isEmpty) return req ? 'Fill this in' : null;
                if (item['type'] == 'integer' &&
                    values.any((value) => value is! int)) {
                  return 'Use whole numbers separated by commas';
                }
                if (item['type'] == 'number' &&
                    values.any((value) => value is! num || !value.isFinite)) {
                  return 'Use numbers separated by commas';
                }
                if (p['minItems'] is num && values.length < p['minItems']) {
                  return 'Add at least ${p['minItems']} items';
                }
                if (p['maxItems'] is num && values.length > p['maxItems']) {
                  return 'Use at most ${p['maxItems']} items';
                }
              }
              return null;
            },
            onChanged: (v) {
              final s = v.trim();
              if (isArray) {
                _set(name, _arrayValues(s, p));
              } else if (isNum) {
                _set(name, s.isEmpty ? null : num.tryParse(s));
              } else {
                _set(name, s);
              }
            },
          ),
        ),
        if (isArray && chips.isNotEmpty) ...[
          const SizedBox(height: s8),
          Wrap(
            spacing: s8,
            children: chips
                .map(
                  (val) => InputChip(
                    label: Text(val, style: nrType(context, NrType.small)),
                    deleteIcon: const LucideIcon('x', size: s16),
                    onDeleted: () {
                      final current = List<String>.from(chips);
                      current.remove(val);
                      _text[name]?.text = current.join(', ');
                      _set(name, _arrayValues(current.join(', '), p));
                    },
                  ),
                )
                .toList(),
          ),
        ],
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final names = widget.properties.keys.toList()
      ..sort(
        (a, b) =>
            (widget.required.contains(b) ? 1 : 0) -
            (widget.required.contains(a) ? 1 : 0),
      );
    if (names.isEmpty) {
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: s8),
        child: Text(
          'Nothing to fill in.',
          style: nrType(
            context,
            NrType.small,
            color: AppTheme.textSecondaryOf(context),
          ),
        ),
      );
    }
    // Switches go last, and practice mode last of all: right above Start.
    bool isSwitch(String n) => widget.properties[n]!['type'] == 'boolean';
    final switches = [
      ...names.where((n) => isSwitch(n) && n != 'dry_run'),
      ...names.where((n) => isSwitch(n) && n == 'dry_run'),
    ];
    final fields = [
      for (final n in names)
        if (!isSwitch(n))
          Padding(
            padding: EdgeInsets.fromLTRB(
              widget.grouped ? 0 : s16,
              s8,
              widget.grouped ? 0 : s16,
              s8,
            ),
            child: _field(n, widget.properties[n]!),
          ),
    ];
    final rows = [for (final n in switches) _switch(n, widget.properties[n]!)];
    return Form(
      key: _formKey,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          ...fields,
          if (fields.isNotEmpty) const SizedBox(height: s8),
          if (rows.isNotEmpty)
            if (widget.grouped)
              Padding(
                padding: const EdgeInsets.only(bottom: s16),
                child: NrGroup(children: rows),
              )
            else
              for (final row in rows) ...[
                const Divider(indent: s16, endIndent: s16),
                row,
              ],
        ],
      ),
    );
  }
}
