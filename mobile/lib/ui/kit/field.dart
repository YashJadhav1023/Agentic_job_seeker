import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../theme.dart';
import '../widgets/lucide_icon.dart';

/// A field with its name above it, always in sight, 56 high.
class NrField extends StatelessWidget {
  const NrField({
    super.key,
    required this.label,
    required this.controller,
    this.fieldKey,
    this.hint,
    this.helper,
    this.error,
    this.enabled = true,
    this.obscure = false,
    this.autofocus = false,
    this.maxLines = 1,
    this.minLines,
    this.keyboardType,
    this.textInputAction,
    this.autofillHints,
    this.inputFormatters,
    this.focusNode,
    this.onChanged,
    this.onSubmitted,
    this.trailing,
    this.style,
  });

  final String label;
  final TextEditingController controller;
  final Key? fieldKey;

  /// An example, never the name of the field.
  final String? hint;

  /// Under the field: what it is used for.
  final String? helper;

  /// Under the field: what is wrong and how to put it right.
  final String? error;
  final bool enabled;
  final bool obscure;
  final bool autofocus;
  final int? maxLines;
  final int? minLines;
  final TextInputType? keyboardType;
  final TextInputAction? textInputAction;
  final Iterable<String>? autofillHints;
  final List<TextInputFormatter>? inputFormatters;
  final FocusNode? focusNode;
  final ValueChanged<String>? onChanged;
  final ValueChanged<String>? onSubmitted;

  /// 48 wide: show the code, paste.
  final Widget? trailing;
  final TextStyle? style;

  @override
  Widget build(BuildContext context) {
    final c = NrColors.of(context);
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        ExcludeSemantics(
          child: Text(
            label,
            style: NrType.text.style(strong: true, color: c.text),
          ),
        ),
        const SizedBox(height: s8),
        Semantics(
          label: label,
          child: TextField(
            key: fieldKey,
            controller: controller,
            focusNode: focusNode,
            enabled: enabled,
            obscureText: obscure,
            autofocus: autofocus,
            maxLines: obscure ? 1 : maxLines,
            minLines: minLines,
            keyboardType: keyboardType,
            textInputAction: textInputAction,
            autofillHints: autofillHints,
            inputFormatters: inputFormatters,
            onChanged: onChanged,
            onSubmitted: onSubmitted,
            style:
                style ?? NrType.text.style(color: enabled ? c.text : c.text2),
            decoration: InputDecoration(
              hintText: hint,
              fillColor: enabled ? c.card : c.soft,
              // Only the edge: the words stand below with an icon.
              error: error == null ? null : const SizedBox.shrink(),
              suffixIcon: trailing,
              suffixIconConstraints: const BoxConstraints(
                minWidth: s48,
                minHeight: s48,
              ),
            ),
          ),
        ),
        if (error != null)
          Padding(
            padding: const EdgeInsets.only(top: s4),
            child: Semantics(
              liveRegion: true,
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  LucideIcon('circle-alert', size: s16, color: c.failed),
                  const SizedBox(width: s8),
                  Expanded(
                    child: Text(
                      error!,
                      style: NrType.small.style(color: c.failed),
                    ),
                  ),
                ],
              ),
            ),
          )
        else if (helper != null)
          Padding(
            padding: const EdgeInsets.only(top: s8),
            child: Text(helper!, style: NrType.small.style(color: c.text2)),
          ),
      ],
    );
  }
}

/// A one-time code. The phone offers the code from the message, Paste takes it
/// from the clipboard, and it is sent as soon as it is complete.
class NrCodeField extends StatefulWidget {
  const NrCodeField({
    super.key,
    required this.controller,
    required this.onComplete,
    this.length = 6,
    this.label = 'Code',
    this.helper,
    this.error,
    this.enabled = true,
    this.autofocus = true,
    this.fieldKey,
  });
  final TextEditingController controller;

  /// Called once for each complete code.
  final ValueChanged<String> onComplete;

  /// Null when the site does not say how long its code is: then the owner
  /// submits with the keyboard.
  final int? length;
  final String label;
  final String? helper;
  final String? error;
  final bool enabled;
  final bool autofocus;
  final Key? fieldKey;

  @override
  State<NrCodeField> createState() => _NrCodeFieldState();
}

class _NrCodeFieldState extends State<NrCodeField> {
  String _sent = '';

  void _changed(String text) {
    if (text.length != widget.length) {
      _sent = '';
    } else if (text != _sent) {
      _send(text);
    }
  }

  void _send(String text) {
    if (text.isEmpty) return;
    _sent = text;
    widget.onComplete(text);
  }

  Future<void> _paste() async {
    final data = await Clipboard.getData(Clipboard.kTextPlain);
    if (!mounted) return;
    var digits = (data?.text ?? '').replaceAll(RegExp(r'\D'), '');
    final length = widget.length;
    if (length != null && digits.length > length) {
      digits = digits.substring(0, length);
    }
    if (digits.isEmpty) return;
    widget.controller.value = TextEditingValue(
      text: digits,
      selection: TextSelection.collapsed(offset: digits.length),
    );
    _changed(digits);
  }

  @override
  Widget build(BuildContext context) => NrField(
    label: widget.label,
    controller: widget.controller,
    fieldKey: widget.fieldKey,
    helper: widget.helper,
    error: widget.error,
    enabled: widget.enabled,
    autofocus: widget.autofocus,
    keyboardType: TextInputType.number,
    textInputAction: TextInputAction.done,
    autofillHints: const [AutofillHints.oneTimeCode],
    inputFormatters: [
      FilteringTextInputFormatter.digitsOnly,
      if (widget.length != null)
        LengthLimitingTextInputFormatter(widget.length),
    ],
    style: NrType.title.style(
      color: widget.enabled
          ? NrColors.of(context).text
          : NrColors.of(context).text2,
    ),
    onChanged: _changed,
    onSubmitted: _send,
    trailing: Padding(
      padding: const EdgeInsetsDirectional.only(end: s4),
      child: TextButton(
        onPressed: widget.enabled ? _paste : null,
        child: const Text('Paste'),
      ),
    ),
  );
}
