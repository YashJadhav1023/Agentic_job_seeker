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
          scrollable: true,
          icon: const LucideIcon('octagon-alert', size: s24),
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

  Future<void> _unlink(String name) async {
    final sure = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        scrollable: true,
        title: const Text('Are you sure?'),
        content: Text(
          'This unlinks WhatsApp${name.isEmpty ? '' : ' from $name'}. No message can be sent until you link a number again. Your list and your message stay.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(c, false),
            child: const Text('Keep it linked'),
          ),
          FilledButton(
            key: const ValueKey('wa-unlink-confirm'),
            onPressed: () => Navigator.pop(c, true),
            child: const Text('Unlink'),
          ),
        ],
      ),
    );
    if (sure != true || !mounted) return;
    setState(() => _busy = true);
    try {
      final r = await _tool('whatsapp_unlink');
      if (r['error'] != null) throw ApiException('${r['error']}');
      if (mounted) setState(() => _linkNote = '');
    } catch (e) {
      _snack('WhatsApp was not unlinked. $e');
    } finally {
      if (mounted) {
        setState(() => _busy = false);
        ref.invalidate(whatsappProvider);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final st = ref.watch(whatsappProvider);
    final linked = st.value?['linked'] == true;
    final preview = NrButton(
      label: 'Preview',
      kind: NrButtonKind.tonal,
      onPressed: _busy ? null : () => _send(live: false),
    );
    final send = NrButton(
      label: 'Send',
      icon: 'send',
      height: s48,
      busy: _busy,
      onPressed: () => _send(live: true),
    );
    final veryLarge = nrVeryLargeText(context);
    return Scaffold(
      extendBody: true,
      bottomNavigationBar: !linked
          ? null
          : NrActionBar(child: veryLarge ? send : NrPair(preview, send)),
      body: NrPage(
        controller: _scroll,
        header: NrHeader(
          title: 'WhatsApp',
          actions: [
            NrIconButton(
              icon: 'refresh-cw',
              tooltip: 'Refresh WhatsApp outreach',
              onPressed: () => ref.invalidate(whatsappProvider),
            ),
          ],
        ),
        children: st.when(
          skipLoadingOnRefresh: true,
          loading: () => const [
            NrSkeletonList(rows: 4, padding: EdgeInsets.zero),
          ],
          error: (error, _) => [
            ErrorPanel(
              error: error,
              onRetry: () => ref.invalidate(whatsappProvider),
            ),
          ],
          data: (s) {
            final settings = ((s['settings'] as Map?) ?? const {})
                .cast<String, dynamic>();
            if (!_templateLoaded) {
              _template.text = '${settings['template'] ?? ''}';
              _templateLoaded = true;
            }
            // One block, so a message being written is never thrown away
            // while it is scrolled out of sight.
            return [
              Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  _connection(s),
                  if (linked) ...[
                    _numbers(s),
                    _message(),
                    _sending(s, settings),
                    if (veryLarge) ...[
                      const SizedBox(height: nrBlockGap),
                      preview,
                    ],
                    if (_preview != null) _previewResult(_preview!),
                  ],
                ],
              ),
            ];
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
            padding: const EdgeInsets.only(top: nrBlockGap),
            child: InfoNotice(
              message: whatsappGatewayMessage(gatewayError),
              attention: true,
            ),
          );
    final note = _linkNote.isEmpty
        ? null
        : Padding(
            padding: const EdgeInsets.only(top: s8),
            child: Text(
              _linkNote,
              style: nrType(
                context,
                NrType.small,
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
                icon: linked ? 'message-circle' : 'wifi-off',
                title: linked
                    ? 'Linked${name.isEmpty ? '' : ' as $name'}'
                    : 'WhatsApp is not running on your server',
                subtitle: linked ? null : '${s['hint'] ?? ''}',
                trailing: !linked
                    ? null
                    : NrLink(
                        'Unlink',
                        key: const ValueKey('wa-unlink'),
                        onPressed: _busy ? null : () => _unlink(name),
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
        const SizedBox(height: s8),
        NrButton(
          label: 'Link with a QR code',
          kind: NrButtonKind.plain,
          onPressed: _linking ? null : _link,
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
          style: nrType(context, NrType.title).copyWith(letterSpacing: s4),
        ),
      ),
      NrLink(
        'Copy code',
        onPressed: () {
          Clipboard.setData(ClipboardData(text: code.replaceAll('-', '')));
          _snack('Code copied');
        },
      ),
    ],
  );

  Widget _qrCode(String qr) => Center(
    child: Semantics(
      label: 'WhatsApp QR code. Scan it with WhatsApp on another phone.',
      image: true,
      child: Container(
        padding: const EdgeInsets.all(s16),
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
      child: NrCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (counts.isEmpty)
              Text(
                'No numbers yet. Add a list to start.',
                style: nrType(context, NrType.text),
              )
            else
              Wrap(
                spacing: s32,
                runSpacing: s16,
                children: [
                  for (final e in counts.entries) _count(e.key, e.value),
                ],
              ),
            const SizedBox(height: nrBlockGap),
            NrButton(
              label: 'Add numbers from a file',
              icon: 'upload',
              kind: NrButtonKind.tonal,
              onPressed: _busy ? null : _upload,
            ),
            const SizedBox(height: s8),
            Text(
              'PDF, Word, Excel, CSV or text',
              textAlign: TextAlign.center,
              style: nrType(
                context,
                NrType.small,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _count(String key, Object? raw) {
    final value = raw is num ? raw.toInt() : int.tryParse('$raw');
    final red = key.toLowerCase() == 'failed' && (value ?? 0) > 0
        ? AppTheme.errorOf(context)
        : null;
    return NrStatFigure(
      value: value,
      label: _countLabel(key),
      color: red,
      labelColor: red,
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

  /// The words that are replaced for each person, put in at the cursor.
  Future<void> _insertMenu(BuildContext button) async {
    final box = button.findRenderObject()! as RenderBox;
    final overlay =
        Navigator.of(button).overlay!.context.findRenderObject()! as RenderBox;
    final corner = box.localToGlobal(
      Offset(0, box.size.height),
      ancestor: overlay,
    );
    final token = await showMenu<String>(
      context: button,
      position: RelativeRect.fromLTRB(
        corner.dx,
        corner.dy,
        overlay.size.width - corner.dx - box.size.width,
        0,
      ),
      items: [
        for (final (token, label) in const [
          ('{name}', 'Their name'),
          ('{candidate}', 'Your name'),
          ('{role}', 'Role'),
          ('{company}', 'Company'),
        ])
          PopupMenuItem(
            key: ValueKey('wa-token:$token'),
            value: token,
            child: Text(label, style: nrType(context, NrType.text)),
          ),
      ],
    );
    if (token != null && mounted) _insertToken(token);
  }

  Widget _message() => NrSection(
    title: 'Your message',
    trailing: Semantics(
      label: 'Save message',
      excludeSemantics: true,
      button: true,
      onTap: () => _saveSettings({'template': _template.text}),
      child: NrLink(
        'Save',
        onPressed: () => _saveSettings({'template': _template.text}),
      ),
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        TextField(
          controller: _template,
          minLines: 3,
          maxLines: 8,
          style: nrType(context, NrType.text),
          decoration: const InputDecoration(hintText: 'Write your message'),
        ),
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: Builder(
            builder: (button) => NrLink(
              'Insert',
              key: const ValueKey('wa-insert'),
              icon: 'chevron-down',
              onPressed: () => _insertMenu(button),
            ),
          ),
        ),
        Text(
          'Your resume is attached and a "reply STOP" line is added.',
          style: nrType(
            context,
            NrType.small,
            color: AppTheme.textSecondaryOf(context),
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
        dividerIndent: s16,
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
            trailing: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                NrIconButton(
                  icon: 'minus',
                  tooltip: 'Decrease daily cap',
                  onPressed: () =>
                      _saveSettings({'daily_cap': cap - 5 < 1 ? 1 : cap - 5}),
                ),
                NrIconButton(
                  icon: 'plus',
                  tooltip: 'Increase daily cap',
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
          style: nrType(context, NrType.text),
        ),
        for (final d
            in ((preview['drafts'] as List?) ?? const [])
                .cast<Map<String, dynamic>>())
          Padding(
            padding: const EdgeInsets.only(top: nrBlockGap),
            child: NrCard(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    'To +${d['to']}${(d['name'] ?? '').toString().isEmpty ? '' : '  (${d['name']})'}',
                    style: nrType(
                      context,
                      NrType.small,
                      strong: true,
                      color: AppTheme.textSecondaryOf(context),
                    ),
                  ),
                  const SizedBox(height: s4),
                  Text('${d['message']}', style: nrType(context, NrType.text)),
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
            ),
            const SizedBox(height: s16),
            NrLabelled(
              'WhatsApp number',
              child: TextField(
                controller: _ctl,
                autofocus: true,
                keyboardType: TextInputType.phone,
                onChanged: (_) {
                  if (_phoneError != null) setState(() => _phoneError = null);
                },
                decoration: InputDecoration(
                  hintText: '+91 98765 43210',
                  errorText: _phoneError,
                ),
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
