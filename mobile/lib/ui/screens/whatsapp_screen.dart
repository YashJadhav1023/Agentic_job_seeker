import 'dart:async';
import 'dart:convert';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../api/client.dart';
import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';
import 'tool_run_screen.dart' show requireClientFrom;

final whatsappProvider = FutureProvider.autoDispose<Map<String, dynamic>>((
  ref,
) async {
  final r = await requireClient(ref).call('whatsapp_status');
  if (r.isError || r.result is! Map) {
    throw ApiException(r.error ?? 'whatsapp_status failed');
  }
  return (r.result as Map).cast<String, dynamic>();
});

/// Friendly WhatsApp gateway copy, shared with the Search screen.
String whatsappGatewayMessage(String gatewayError) {
  final err = gatewayError.toLowerCase();
  return err.contains('not activated') ||
          err.contains('503') ||
          err.contains('license')
      ? "WhatsApp messaging isn't activated yet. Finish the one-time license registration on your server, then link your number."
      : 'WhatsApp is temporarily unavailable. Check your server connection and try again.';
}

/// WhatsApp: link the number (QR), upload a list of numbers (PDF / Word / Excel / CSV), set the message, preview, send.
class WhatsAppScreen extends ConsumerStatefulWidget {
  const WhatsAppScreen({super.key});

  @override
  ConsumerState<WhatsAppScreen> createState() => _WhatsAppScreenState();
}

class _WhatsAppScreenState extends ConsumerState<WhatsAppScreen> {
  String? _qr;
  String? _code;
  String _phone = '';
  String _linkNote = '';
  bool _linking = false;
  Timer? _poll;
  bool _busy = false;
  Map<String, dynamic>? _preview;
  final _template = TextEditingController();
  final _scroll = ScrollController();
  final _previewKey = GlobalKey();

  void _insertToken(String token) {
    final value = _template.value;
    final sel = value.selection;
    final start = sel.isValid ? sel.start : value.text.length;
    final end = sel.isValid ? sel.end : value.text.length;
    final text = value.text.replaceRange(start, end, token);
    _template.value = TextEditingValue(
      text: text,
      selection: TextSelection.collapsed(offset: start + token.length),
    );
  }

  bool _templateLoaded = false;

  @override
  void dispose() {
    _poll?.cancel();
    _template.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _snack(String m) {
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(m)));
    }
  }

  Future<Map<String, dynamic>> _tool(
    String name, [
    Map<String, dynamic> args = const {},
  ]) async {
    final r = await requireClientFrom(ref).call(name, args);
    final res = r.result is Map
        ? (r.result as Map).cast<String, dynamic>()
        : <String, dynamic>{};
    if (r.isError) throw ApiException(r.error ?? '$name failed');
    return res;
  }

  Future<void> _link() async {
    setState(() {
      _linking = true;
      _linkNote = 'Starting…';
    });
    _poll?.cancel();
    Future<void> step() async {
      try {
        final r = await _tool('whatsapp_link');
        if (!mounted) return;
        if (r['state'] == 'linked') {
          _poll?.cancel();
          ref.invalidate(whatsappProvider);
          setState(() {
            _linking = false;
            _qr = null;
            _linkNote = 'Linked as ${r['name'] ?? 'your number'}.';
          });
          return;
        }
        setState(() {
          _qr = (r['qr'] as String?)?.isNotEmpty == true
              ? r['qr'] as String
              : _qr;
          _linkNote = '${r['note'] ?? ''}';
        });
      } catch (e) {
        _poll?.cancel();
        if (mounted) {
          setState(() {
            _linking = false;
            _linkNote = '$e';
          });
        }
      }
    }

    await step();
    if (_linking) {
      _poll = Timer.periodic(const Duration(seconds: 4), (_) => step());
    }
  }

  /// Same-phone linking: WhatsApp cannot scan a QR shown on its own screen, so ask for a pairing code instead.
  Future<void> _linkWithCode() async {
    final phone = await showDialog<String>(
      context: context,
      builder: (_) => _WhatsAppPhoneDialog(initialPhone: _phone),
    );
    if (phone == null || phone.isEmpty || !mounted) return;
    _poll?.cancel();
    setState(() {
      _phone = phone;
      _linking = true;
      _qr = null;
      _code = null;
      _linkNote = 'Asking WhatsApp for a code…';
    });
    try {
      final r = await _tool('whatsapp_link', {'phone': phone});
      if (!mounted) return;
      if (r['state'] == 'linked') {
        ref.invalidate(whatsappProvider);
        setState(() {
          _linking = false;
          _linkNote = 'Linked as ${r['name'] ?? 'your number'}.';
        });
        return;
      }
      if (r['error'] != null) throw ApiException('${r['error']}');
      setState(() {
        _code = '${r['code']}';
        _linkNote = '${r['note'] ?? ''}';
      });
      // wait for the user to type the code in WhatsApp
      var waited = 0;
      _poll = Timer.periodic(const Duration(seconds: 4), (t) async {
        waited += 4;
        try {
          final s = await _tool('whatsapp_status');
          if (!mounted) return;
          if (s['linked'] == true) {
            t.cancel();
            ref.invalidate(whatsappProvider);
            setState(() {
              _linking = false;
              _code = null;
              _linkNote = 'Linked as ${s['name'] ?? 'your number'}.';
            });
          } else if (waited >= 180) {
            t.cancel();
            setState(() {
              _linking = false;
              _code = null;
              _linkNote = 'The code expired. Tap "Link with phone number" for a new one.';
            });
          }
        } catch (_) {}
      });
    } catch (e) {
      if (mounted) {
        setState(() {
          _linking = false;
          _linkNote = '$e';
        });
      }
    }
  }

  Future<void> _upload() async {
    final picked = await FilePicker.pickFiles(
      type: FileType.custom,
      allowedExtensions: ['pdf', 'docx', 'xlsx', 'csv', 'txt'],
    );
    final file = picked.singleOrNull;
    if (file == null || !mounted) return;
    setState(() => _busy = true);
    try {
      final r = await requireClientFrom(ref)
          .uploadWhatsappNumbers(await file.readAsBytes(), file.name);
      if (!mounted) return;
      _snack(
        '${r['found']} numbers found: ${r['new']} new, ${r['already_known']} already in the list',
      );
      ref.invalidate(whatsappProvider);
    } catch (e) {
      _snack('$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _saveSettings(Map<String, dynamic> patch) async {
    try {
      await _tool('whatsapp_settings', patch);
      if (mounted) ref.invalidate(whatsappProvider);
    } catch (e) {
      _snack('$e');
    }
  }

  /// The preview lands below the fold, so bring it into view.
  void _showPreview() => WidgetsBinding.instance.addPostFrameCallback((_) {
    final target = _previewKey.currentContext;
    if (target != null) {
      Scrollable.ensureVisible(
        target,
        duration: nrMotion(target, 250),
        curve: Curves.easeOutCubic,
      );
    }
  });

  Future<void> _send({required bool live}) async {
    if (live) {
      final ok = await showDialog<bool>(
        context: context,
        builder: (c) => AlertDialog(
          icon: const Icon(Icons.warning_amber_rounded),
          title: const Text('Send real WhatsApp messages?'),
          content: const Text(
            'Each new number gets your message with your resume attached, with pauses between messages and your daily cap. '
            'Unwanted messages can get a WhatsApp number restricted, so only send to people who expect to hear from you.',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(c, false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(c, true),
              child: const Text('Send'),
            ),
          ],
        ),
      );
      if (ok != true) return;
    }
    setState(() => _busy = true);
    try {
      final r = await _tool('whatsapp_send', {'dry_run': !live, 'limit': 10});
      if (!mounted) return;
      if (!live) {
        setState(() => _preview = r);
        _showPreview();
      } else {
        _snack('${r['note'] ?? 'Started'}');
        ref.invalidate(runsProvider);
        ref.invalidate(queueProvider);
      }
      ref.invalidate(whatsappProvider);
    } catch (e) {
      _snack('$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final st = ref.watch(whatsappProvider);
    final linked = st.value?['linked'] == true;
    return Scaffold(
      appBar: AppBar(
        title: const Text('WhatsApp'),
        actions: [
          IconButton(
            tooltip: 'Refresh WhatsApp outreach',
            icon: const LucideIcon('refresh-cw', size: 20),
            onPressed: () => ref.invalidate(whatsappProvider),
          ),
          const SizedBox(width: 8),
        ],
      ),
      bottomNavigationBar: !st.hasValue
          ? null
          : NrActionBar(
              child: Row(
                children: [
                  Expanded(
                    child: NrButton(
                      label: 'Preview',
                      kind: NrButtonKind.tonal,
                      onPressed: _busy ? null : () => _send(live: false),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: NrButton(
                      label: 'Send',
                      icon: 'send',
                      busy: _busy,
                      onPressed: !linked ? null : () => _send(live: true),
                    ),
                  ),
                ],
              ),
            ),
      body: ContentFrame(
        maxWidth: 720,
        child: AsyncBody<Map<String, dynamic>>(
          value: st,
          onRetry: () => ref.invalidate(whatsappProvider),
          data: (s) {
            final settings = ((s['settings'] as Map?) ?? const {})
                .cast<String, dynamic>();
            if (!_templateLoaded) {
              _template.text = '${settings['template'] ?? ''}';
              _templateLoaded = true;
            }
            return SingleChildScrollView(
              controller: _scroll,
              padding: const EdgeInsets.fromLTRB(nrGutter, 4, nrGutter, 28),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  _connection(s),
                  _numbers(s),
                  _message(),
                  _sending(s, settings),
                  if (_preview != null) _previewResult(_preview!),
                ],
              ),
            );
          },
        ),
      ),
    );
  }

  /// The linked number, or the one thing to do to link it.
  Widget _connection(Map<String, dynamic> s) {
    final linked = s['linked'] == true;
    final configured = s['configured'] == true;
    final name = '${s['name'] ?? ''}'.trim();
    final gatewayError = '${s['gateway_error'] ?? ''}'.trim();
    final problem = gatewayError.isEmpty
        ? null
        : Padding(
            padding: const EdgeInsets.only(top: 12),
            child: InfoNotice(
              message: whatsappGatewayMessage(gatewayError),
              attention: true,
            ),
          );
    final note = _linkNote.isEmpty
        ? null
        : Padding(
            padding: const EdgeInsets.only(top: 12),
            child: Text(
              _linkNote,
              style: nrText(
                context,
                size: 13,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
          );

    if (!configured || linked) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          NrGroup(
            children: [
              NrListRow(
                leading: LucideIcon(
                  linked ? 'circle-check' : 'wifi-off',
                  size: 22,
                  color: linked
                      ? AppTheme.successOf(context)
                      : AppTheme.textMutedOf(context),
                ),
                title: linked
                    ? 'Linked${name.isEmpty ? '' : ' as $name'}'
                    : 'WhatsApp is not running on your server',
                subtitle: linked ? null : '${s['hint'] ?? ''}',
                subtitleMaxLines: 8,
                trailing: !linked
                    ? null
                    : TextButton(
                        onPressed: () async {
                          await _tool('whatsapp_unlink');
                          ref.invalidate(whatsappProvider);
                        },
                        child: const Text('Unlink'),
                      ),
              ),
            ],
          ),
          ?problem,
          ?note,
        ],
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        NrNeedsYou(
          title: 'Link your number',
          message: 'WhatsApp on this phone gives you a code to type in. A QR code works when WhatsApp is on another phone.',
          actionLabel: 'Link with phone number',
          onAction: _linking && _code != null ? null : _linkWithCode,
          child: _code == null && _qr == null && note == null
              ? null
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    if (_code != null) _pairingCode(_code!),
                    if (_qr != null) _qrCode(_qr!),
                    ?note,
                  ],
                ),
        ),
        const SizedBox(height: 4),
        Center(
          child: NrButton(
            label: 'Link with a QR code',
            kind: NrButtonKind.plain,
            expand: false,
            onPressed: _linking ? null : _link,
          ),
        ),
        ?problem,
      ],
    );
  }

  Widget _pairingCode(String code) => Column(
    children: [
      FittedBox(
        fit: BoxFit.scaleDown,
        child: SelectableText(
          code,
          style: nrText(
            context,
            size: 38,
            weight: FontWeight.w800,
            letterSpacing: 4,
          ),
        ),
      ),
      TextButton.icon(
        onPressed: () {
          Clipboard.setData(ClipboardData(text: code.replaceAll('-', '')));
          _snack('Code copied');
        },
        icon: const LucideIcon('copy', size: 18),
        label: const Text('Copy code'),
      ),
    ],
  );

  Widget _qrCode(String qr) => Center(
    child: Semantics(
      label: 'WhatsApp QR code. Scan it with WhatsApp on another phone.',
      image: true,
      child: Container(
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          // Scanners need dark modules on white in both themes.
          color: Colors.white,
          borderRadius: BorderRadius.circular(AppTheme.radiusObject),
        ),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 240, maxHeight: 240),
          child: Image.memory(
            base64Decode(qr.split(',').last),
            fit: BoxFit.contain,
            gaplessPlayback: true,
          ),
        ),
      ),
    ),
  );

  Widget _numbers(Map<String, dynamic> s) {
    final counts = ((s['contacts'] as Map?) ?? const {})
        .cast<String, dynamic>();
    return NrSection(
      title: 'Who to message',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (counts.isEmpty)
            Text(
              'No numbers yet. Add a list to start.',
              style: nrText(
                context,
                size: 15,
                color: AppTheme.textSecondaryOf(context),
              ),
            )
          else
            Wrap(
              spacing: 32,
              runSpacing: 12,
              children: [
                for (final e in counts.entries)
                  NrStatFigure(
                    value: e.value is num
                        ? (e.value as num).toInt()
                        : int.tryParse('${e.value}'),
                    label: _countLabel(e.key),
                    size: 36,
                  ),
              ],
            ),
          const SizedBox(height: 14),
          NrButton(
            label: 'Add numbers from a file',
            icon: 'upload',
            kind: NrButtonKind.tonal,
            onPressed: _busy ? null : _upload,
          ),
          const SizedBox(height: 6),
          Text(
            'PDF, Word, Excel, CSV or text',
            textAlign: TextAlign.center,
            style: nrText(
              context,
              size: 13,
              color: AppTheme.textMutedOf(context),
            ),
          ),
        ],
      ),
    );
  }

  static String _countLabel(String key) => switch (key.toLowerCase()) {
    'new' => 'Not messaged',
    'sent' => 'Sent',
    'failed' => 'Failed',
    'optout' => 'Asked to stop',
    'no_whatsapp' => 'Not on WhatsApp',
    _ when key.isEmpty => 'Other',
    _ => '${key[0].toUpperCase()}${key.substring(1).replaceAll('_', ' ')}',
  };

  Widget _message() => NrSection(
    title: 'Your message',
    trailing: TextButton(
      onPressed: () => _saveSettings({'template': _template.text}),
      child: const Text('Save', semanticsLabel: 'Save message'),
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        TextField(
          controller: _template,
          minLines: 3,
          maxLines: 8,
          style: nrText(context, size: 15),
          decoration: nrInputDecoration(
            context,
            hintText: 'Write your message',
          ),
        ),
        const SizedBox(height: 8),
        // Tap a placeholder to insert it at the cursor.
        Wrap(
          spacing: 8,
          children: [
            for (final (token, label) in const [
              ('{name}', 'Their name'),
              ('{candidate}', 'Your name'),
              ('{role}', 'Role'),
              ('{company}', 'Company'),
            ])
              NrChip(
                key: ValueKey('wa-token:$token'),
                label: label,
                icon: 'plus',
                onTap: () => _insertToken(token),
              ),
          ],
        ),
        const SizedBox(height: 6),
        Text(
          'Your resume is attached and a "reply STOP" line is added.',
          style: nrText(
            context,
            size: 13,
            color: AppTheme.textMutedOf(context),
          ),
        ),
      ],
    ),
  );

  Widget _sending(Map<String, dynamic> s, Map<String, dynamic> settings) {
    final rawCap = s['daily_cap'];
    final cap = (rawCap is num ? rawCap : 20).toInt();
    return NrSection(
      title: 'Before you send',
      child: NrGroup(
        children: [
          NrSwitchRow(
            title: 'These people expect to hear from me',
            subtitle: 'Required before any real send. Do not message people who never shared their number for this.',
            value: settings['recipients_expect_my_message'] == true,
            onChanged: (v) =>
                _saveSettings({'recipients_expect_my_message': v}),
          ),
          NrListRow(
            title: 'Up to $cap a day',
            subtitle: '${s['sent_today'] ?? 0} sent today. The most is 50.',
            padding: const EdgeInsets.fromLTRB(16, 10, 8, 10),
            trailing: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                IconButton(
                  tooltip: 'Decrease daily cap',
                  icon: const LucideIcon('minus', size: 20),
                  onPressed: () =>
                      _saveSettings({'daily_cap': cap - 5 < 1 ? 1 : cap - 5}),
                ),
                IconButton(
                  tooltip: 'Increase daily cap',
                  icon: const LucideIcon('plus', size: 20),
                  onPressed: () => _saveSettings({'daily_cap': cap + 5}),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _previewResult(Map<String, dynamic> preview) => NrSection(
    key: _previewKey,
    title: 'Preview: nothing was sent',
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          '${preview['would_send']} would be sent (${preview['remaining_today']} left today)',
          style: nrText(
            context,
            size: 15,
            color: AppTheme.textSecondaryOf(context),
          ),
        ),
        for (final d
            in ((preview['drafts'] as List?) ?? const [])
                .cast<Map<String, dynamic>>())
          Padding(
            padding: const EdgeInsets.only(top: 12),
            child: Container(
              padding: const EdgeInsets.all(16),
              decoration: BoxDecoration(
                color: AppTheme.softOf(context),
                borderRadius: BorderRadius.circular(AppTheme.radiusObject),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'To +${d['to']}${(d['name'] ?? '').toString().isEmpty ? '' : '  (${d['name']})'}',
                    style: nrText(
                      context,
                      size: 13,
                      weight: FontWeight.w600,
                      color: AppTheme.textMutedOf(context),
                    ),
                  ),
                  const SizedBox(height: 4),
                  Text('${d['message']}', style: nrText(context, size: 15)),
                ],
              ),
            ),
          ),
      ],
    ),
  );
}

class _WhatsAppPhoneDialog extends StatefulWidget {
  const _WhatsAppPhoneDialog({required this.initialPhone});
  final String initialPhone;

  @override
  State<_WhatsAppPhoneDialog> createState() => _WhatsAppPhoneDialogState();
}

class _WhatsAppPhoneDialogState extends State<_WhatsAppPhoneDialog> {
  late final TextEditingController _ctl = TextEditingController(
    text: widget.initialPhone,
  );
  String? _phoneError;

  @override
  void dispose() {
    _ctl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Link with phone number'),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Use this when WhatsApp is on this same phone. Enter the WhatsApp number to link, with country code.',
              style: TextStyle(fontSize: 15),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _ctl,
              autofocus: true,
              keyboardType: TextInputType.phone,
              onChanged: (_) {
                if (_phoneError != null) setState(() => _phoneError = null);
              },
              decoration: InputDecoration(
                labelText: 'WhatsApp number',
                hintText: '+91 98765 43210',
                errorText: _phoneError,
              ),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Cancel'),
        ),
        FilledButton(
          onPressed: () {
            final val = _ctl.text.trim();
            if (val.isEmpty) {
              setState(
                () => _phoneError =
                    'Enter your WhatsApp number with country code.',
              );
              return;
            }
            Navigator.pop(context, val);
          },
          child: const Text('Get code'),
        ),
      ],
    );
  }
}
