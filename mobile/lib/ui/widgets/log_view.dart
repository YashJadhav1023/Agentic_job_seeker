import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../theme.dart';
import 'lucide_icon.dart';
import 'nextrole.dart';

enum LogLevel { error, warning, success, info }

/// Classifies one log line so the viewer can colour it. Pure function, unit tested.
LogLevel classifyLogLine(String line) {
  final l = line.toLowerCase();
  if (RegExp(
    r'\b(error|exception|traceback|failed|fatal|denied|refused|timed? ?out)\b',
  ).hasMatch(l)) {
    return LogLevel.error;
  }
  if (RegExp(
    r'\b(warn|warning|captcha|cooldown|restricted|skipp|retry|blocked)',
  ).hasMatch(l)) {
    return LogLevel.warning;
  }
  if (RegExp(r'\b(done|success|applied|sent|saved|ok|logged in|complete)')
      .hasMatch(l)) {
    return LogLevel.success;
  }
  return LogLevel.info;
}

/// Log viewer: colour by severity, search filter, copy-all and follow-the-tail toggle.
class LogView extends StatefulWidget {
  const LogView({super.key, required this.lines, this.follow = true});
  final List<String> lines;
  final bool follow;

  @override
  State<LogView> createState() => _LogViewState();
}

class _LogViewState extends State<LogView> {
  final _scroll = ScrollController();
  final _query = TextEditingController();
  bool _follow = true;
  bool _onlyProblems = false;

  @override
  void initState() {
    super.initState();
    _follow = widget.follow;
  }

  @override
  void didUpdateWidget(covariant LogView old) {
    super.didUpdateWidget(old);
    if (_follow && old.lines.length != widget.lines.length) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (_scroll.hasClients) {
          _scroll.jumpTo(_scroll.position.maxScrollExtent);
        }
      });
    }
  }

  @override
  void dispose() {
    _scroll.dispose();
    _query.dispose();
    super.dispose();
  }

  static Color _colour(BuildContext context, LogLevel level) => switch (level) {
    LogLevel.error => AppTheme.errorOf(context),
    LogLevel.warning => AppTheme.warnOf(context),
    LogLevel.success => AppTheme.successOf(context),
    LogLevel.info => AppTheme.textSecondaryOf(context),
  };

  @override
  Widget build(BuildContext context) {
    final q = _query.text.trim().toLowerCase();
    final shown = <String>[
      for (final line in widget.lines)
        if ((q.isEmpty || line.toLowerCase().contains(q)) &&
            (!_onlyProblems ||
                classifyLogLine(line) == LogLevel.error ||
                classifyLogLine(line) == LogLevel.warning))
          line,
    ];
    final problems = widget.lines.where((l) {
      final c = classifyLogLine(l);
      return c == LogLevel.error || c == LogLevel.warning;
    }).length;
    final muted = nrText(
      context,
      size: 13,
      color: AppTheme.textMutedOf(context),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Expanded(
              child: TextField(
                controller: _query,
                onChanged: (_) => setState(() {}),
                style: nrText(context, size: 14.5),
                decoration: nrInputDecoration(
                  context,
                  hintText: 'Search log',
                  suffixIcon: q.isEmpty
                      ? null
                      : IconButton(
                          tooltip: 'Clear log search',
                          icon: const LucideIcon('x', size: 18),
                          onPressed: () => setState(_query.clear),
                        ),
                ),
              ),
            ),
            IconButton(
              tooltip: 'Copy log',
              icon: LucideIcon(
                'copy',
                size: 20,
                color: AppTheme.textSecondaryOf(context),
              ),
              onPressed: () {
                Clipboard.setData(ClipboardData(text: shown.join('\n')));
                ScaffoldMessenger.of(context).showSnackBar(
                  SnackBar(content: Text('Copied ${shown.length} lines')),
                );
              },
            ),
          ],
        ),
        Wrap(
          spacing: 8,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            FilterChip(
              label: Text('Problems ($problems)'),
              selected: _onlyProblems,
              onSelected: (v) => setState(() => _onlyProblems = v),
            ),
            FilterChip(
              label: const Text('Follow'),
              selected: _follow,
              onSelected: (v) => setState(() => _follow = v),
            ),
            Text(
              '${shown.length} of ${widget.lines.length} lines',
              style: muted,
            ),
          ],
        ),
        const SizedBox(height: 6),
        Expanded(
          child: DecoratedBox(
            decoration: BoxDecoration(
              color: AppTheme.bgOf(context),
              borderRadius: BorderRadius.circular(12),
            ),
            child: shown.isEmpty
                ? Center(child: Text('No log lines', style: muted))
                : ListView.builder(
                    controller: _scroll,
                    padding: const EdgeInsets.all(12),
                    itemCount: shown.length,
                    itemBuilder: (_, i) => SelectableText(
                      shown[i],
                      style: TextStyle(
                        color: _colour(context, classifyLogLine(shown[i])),
                        fontFamily: 'monospace',
                        fontSize: 12,
                        height: 1.5,
                      ),
                    ),
                  ),
          ),
        ),
      ],
    );
  }
}
