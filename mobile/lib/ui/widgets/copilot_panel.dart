import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../../copilot/copilot_session.dart';
import '../screens/copilot_page.dart';
import '../theme.dart';
import 'lucide_icon.dart';
import 'nextrole.dart';

/// What the page is, what autofill did, and what is still open. Sits above the
/// web page and stays short: the details fold away.
class CopilotPanel extends StatefulWidget {
  const CopilotPanel({super.key, required this.session});
  final CopilotSession session;

  @override
  State<CopilotPanel> createState() => _CopilotPanelState();
}

class _CopilotPanelState extends State<CopilotPanel> {
  bool _open = true;

  CopilotSession get _session => widget.session;

  Future<void> _show(String id, String label) async {
    setState(() => _open = false); // The page needs the room now.
    final found = await _session.show(id);
    if (!mounted || found) return;
    _session.say('“$label” is not on the page any more. Check the page again.');
  }

  Future<void> _answer(CopilotQuestion question) => showNrSheet<void>(
    context,
    builder: (sheet) => CopilotAnswerSheet(
      question: question,
      suggestion: _session.suggestions[question.id],
      onSubmit: (value, save) => _session.answer(question, value, save: save),
      onShow: () {
        Navigator.of(sheet).pop();
        _show(question.id, question.label);
      },
    ),
  );

  String _headline(CopilotPage page) {
    switch (_session.work) {
      case CopilotWork.filling:
        return 'Filling in your details…';
      case CopilotWork.attaching:
        return 'Attaching your resume…';
      case CopilotWork.drafting:
        return 'Looking up the remaining answers…';
      case CopilotWork.checking:
      case CopilotWork.none:
        break;
    }
    final fresh = _session.freshFields;
    if (fresh > 0) {
      return _session.newStep
          ? 'Next step: $fresh new fields. Autofill can continue here.'
          : fresh == 1
          ? '1 new field appeared.'
          : '$fresh new fields appeared.';
    }
    if (_session.canAttachHere) {
      return 'This page asks for your resume. Tap Attach resume to add the saved one.';
    }
    if (page.state == 'upload' && page.resume?.attached == true) {
      return 'Resume attached. Continue on the company site.';
    }
    if (page.canFill && page.filled != null && page.detailed) {
      final open = page.questions.where((q) => q.required).length;
      return open == 0 && page.missing == 0 && page.resume?.failed != true
          ? 'Everything we can fill is filled.'
          : 'Almost there. A few things need you.';
    }
    return page.guidance;
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: _session,
    builder: (context, _) {
      final page = _session.page;
      if (page == null) return const SizedBox.shrink();
      final rows = _rows(context, page);
      final (fill, ink) = nrToneColors(context, NrTone.info);
      final working = _session.work != CopilotWork.none;
      final head = Padding(
        padding: const EdgeInsets.symmetric(
          horizontal: nrGutter,
          vertical: 12,
        ),
        child: Row(
          children: [
            if (working)
              SizedBox(
                width: 19,
                height: 19,
                child: CircularProgressIndicator(strokeWidth: 2.2, color: ink),
              )
            else
              LucideIcon('info', size: 19, color: ink),
            const SizedBox(width: 12),
            Expanded(
              child: Semantics(
                liveRegion: true,
                child: Text(
                  _headline(page),
                  style: nrText(
                    context,
                    size: 14,
                    weight: FontWeight.w600,
                    height: 1.4,
                  ),
                ),
              ),
            ),
            if (rows.isNotEmpty) ...[
              const SizedBox(width: 8),
              LucideIcon(
                _open ? 'chevron-up' : 'chevron-down',
                size: 20,
                color: ink,
              ),
            ],
          ],
        ),
      );
      return Material(
        color: fill,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (rows.isEmpty)
              head
            else
              Semantics(
                button: true,
                expanded: _open,
                child: InkWell(
                  key: const ValueKey('copilot-panel-toggle'),
                  onTap: () => setState(() => _open = !_open),
                  child: head,
                ),
              ),
            if (_session.notice.isNotEmpty)
              Padding(
                padding: const EdgeInsets.fromLTRB(nrGutter, 0, nrGutter, 12),
                child: Semantics(
                  liveRegion: true,
                  child: Text(
                    _session.notice,
                    style: nrText(
                      context,
                      size: 13,
                      color: AppTheme.textSecondaryOf(context),
                    ),
                  ),
                ),
              ),
            if (rows.isNotEmpty && _open)
              ConstrainedBox(
                constraints: BoxConstraints(
                  maxHeight: math.max(
                    120,
                    MediaQuery.sizeOf(context).height * .34,
                  ),
                ),
                child: SingleChildScrollView(
                  key: const ValueKey('copilot-checklist'),
                  padding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
                  child: NrGroup(dividerIndent: 48, children: rows),
                ),
              ),
          ],
        ),
      );
    },
  );

  List<Widget> _rows(BuildContext context, CopilotPage page) {
    final resume = page.resume;
    final filled = page.filled;
    final showResume =
        resume != null && (resume.attached || resume.busy || resume.failed);
    if (!page.detailed || filled == null) {
      return [if (showResume) _resumeRow(context, resume)];
    }
    final needed = page.questions.where((q) => q.required).toList();
    final optional = page.questions.where((q) => !q.required).toList();
    final unlisted = page.missing - needed.length;
    return [
      _Line(
        done: filled > 0,
        title: switch (filled) {
          0 => 'No new fields filled',
          1 => 'Filled 1 field',
          _ => 'Filled $filled fields',
        },
        detail: page.drafted > 0
            ? '${page.drafted == 1 ? '1 answer was' : '${page.drafted} answers were'} written from your profile and outlined in blue. Check ${page.drafted == 1 ? 'it' : 'them'}.'
            : null,
      ),
      if (showResume) _resumeRow(context, resume),
      if (needed.isNotEmpty)
        _Line(
          title: needed.length == 1
              ? '1 answer needed'
              : '${needed.length} answers needed',
          detail: 'Tap a question to see it on the page.',
        ),
      for (final q in needed) _questionRow(context, q),
      if (unlisted > 0)
        _Line(
          title: unlisted == 1
              ? '1 more required field'
              : '$unlisted more required fields',
          detail: 'Outlined in orange on the page.',
        ),
      if (page.manual.isNotEmpty)
        _Line(
          icon: 'shield',
          title: 'Only you can do ${page.manual.length == 1 ? 'this' : 'these'}',
          detail: 'Consent boxes and private details are never filled for you.',
        ),
      for (final m in page.manual)
        NrListRow(
          title: m.label,
          padding: const EdgeInsets.fromLTRB(48, 8, 12, 8),
          onTap: CopilotQuestion.validId(m.id)
              ? () => _show(m.id, m.label)
              : null,
        ),
      if (optional.isNotEmpty)
        NrDisclosure(
          key: const ValueKey('copilot-optional'),
          title: optional.length == 1
              ? '1 optional question'
              : '${optional.length} optional questions',
          children: [for (final q in optional) _questionRow(context, q)],
        ),
      const _Line(
        icon: 'send',
        title: 'You submit',
        detail: 'Check everything, then submit on the company site yourself.',
      ),
    ];
  }

  Widget _questionRow(BuildContext context, CopilotQuestion q) => NrListRow(
    key: ValueKey('copilot-question-${q.id}'),
    title: q.label.length > 140 ? '${q.label.substring(0, 140)}…' : q.label,
    padding: const EdgeInsets.fromLTRB(48, 8, 8, 8),
    onTap: () => _show(q.id, q.label),
    trailing: TextButton(
      key: ValueKey('copilot-answer-${q.id}'),
      onPressed: _session.busy ? null : () => _answer(q),
      child: const Text('Answer'),
    ),
  );

  Widget _resumeRow(BuildContext context, CopilotResumeState resume) => _Line(
    done: resume.attached,
    problem: resume.failed,
    title: resume.attached
        ? 'Resume attached'
        : resume.busy
        ? 'Attaching your resume…'
        : resume.status == 'unconfirmed'
        ? 'Resume still uploading'
        : 'Resume not attached',
    detail: resume.failed ? resume.explanation : null,
    onTap: resume.failed && _session.page?.state == 'form'
        ? () => _show('resume', 'Resume field')
        : null,
    trailing: resume.canRetry
        ? TextButton(
            key: const ValueKey('copilot-resume-retry'),
            onPressed: _session.busy ? null : _session.retryResume,
            child: const Text('Try again'),
          )
        : null,
  );
}

/// One result of the checklist. The state is in the words and the icon shape,
/// not only in the colour.
class _Line extends StatelessWidget {
  const _Line({
    required this.title,
    this.detail,
    this.done = false,
    this.problem = false,
    this.icon,
    this.onTap,
    this.trailing,
  });

  final String title;
  final String? detail;
  final bool done;
  final bool problem;
  final String? icon;
  final VoidCallback? onTap;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) => NrListRow(
    title: title,
    subtitle: detail,
    subtitleMaxLines: 5,
    padding: const EdgeInsets.fromLTRB(14, 10, 12, 10),
    onTap: onTap,
    trailing: trailing,
    leading: LucideIcon(
      icon ?? (done ? 'circle-check' : 'circle-alert'),
      size: 20,
      color: done
          ? AppTheme.successOf(context)
          : problem
          ? AppTheme.errorOf(context)
          : icon != null
          ? AppTheme.textMutedOf(context)
          : AppTheme.warnOf(context),
    ),
  );
}

/// One open question, answered without leaving the app.
class CopilotAnswerSheet extends StatefulWidget {
  const CopilotAnswerSheet({
    super.key,
    required this.question,
    required this.onSubmit,
    required this.onShow,
    this.suggestion,
  });

  final CopilotQuestion question;

  /// An earlier answer to a similar question. Used only when tapped.
  final ({String question, String answer})? suggestion;

  /// Returns what went wrong in plain words, or null when the page took it.
  final Future<String?> Function(Object value, bool save) onSubmit;
  final VoidCallback onShow;

  @override
  State<CopilotAnswerSheet> createState() => _CopilotAnswerSheetState();
}

class _CopilotAnswerSheetState extends State<CopilotAnswerSheet> {
  final _text = TextEditingController();
  final _picked = <String>{};
  String _filter = '';
  bool _save = true;
  bool _busy = false;
  String? _error;

  CopilotQuestion get _q => widget.question;
  bool get _choices => _q.options.isNotEmpty;

  ({String question, String answer})? get _offer {
    final offer = widget.suggestion;
    if (offer == null || _tickBox || _q.multi || _q.kind == 'date') return null;
    return !_choices || _q.options.contains(offer.answer) ? offer : null;
  }

  void _use(String answer) => setState(() {
    _error = null;
    if (_choices) {
      _picked
        ..clear()
        ..add(answer);
    } else {
      _text.text = answer;
    }
  });

  bool get _tickBox => _q.kind == 'checkbox' && !_choices;

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final Object value;
    if (_tickBox) {
      value = 'Yes';
    } else if (_choices) {
      if (_picked.isEmpty) {
        setState(() => _error = 'Choose an answer first.');
        return;
      }
      value = _q.multi
          ? [
              for (final o in _q.options)
                if (_picked.contains(o)) o,
            ]
          : _picked.first;
    } else {
      value = _text.text.trim();
      if ((value as String).isEmpty) {
        setState(() => _error = 'Enter an answer first.');
        return;
      }
      if (_q.kind == 'number' && num.tryParse(value) == null) {
        setState(() => _error = 'This field takes a number only.');
        return;
      }
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    final problem = await widget.onSubmit(value, _save);
    if (!mounted) return;
    if (problem == null) {
      Navigator.of(context).pop();
    } else {
      setState(() {
        _busy = false;
        _error = problem;
      });
    }
  }

  Future<void> _pickDate() async {
    final now = DateTime.now();
    final day = await showDatePicker(
      context: context,
      initialDate: DateTime.tryParse(_text.text) ?? now,
      firstDate: DateTime(1950),
      lastDate: DateTime(now.year + 10, 12, 31),
    );
    if (day == null || !mounted) return;
    setState(() {
      _text.text =
          '${day.year}-${'${day.month}'.padLeft(2, '0')}-${'${day.day}'.padLeft(2, '0')}';
      _error = null;
    });
  }

  @override
  Widget build(BuildContext context) => NrSheet(
    title: _tickBox
        ? 'Tick this box?'
        : _q.multi
        ? 'Choose all that apply'
        : 'Your answer',
    footer: Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        NrButton(
          key: const ValueKey('copilot-answer-submit'),
          label: _tickBox ? 'Tick it on the page' : 'Fill it in',
          busy: _busy,
          onPressed: _submit,
        ),
        const SizedBox(height: 4),
        NrButton(
          label: 'Show on page',
          kind: NrButtonKind.plain,
          onPressed: _busy ? null : widget.onShow,
        ),
      ],
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          _q.label,
          style: nrText(context, size: 16, weight: FontWeight.w600),
        ),
        const SizedBox(height: 16),
        if (_offer case final offer?) ...[
          NrGroup(
            children: [
              NrListRow(
                key: const ValueKey('copilot-answer-suggestion'),
                icon: 'history',
                title: offer.answer,
                subtitle: 'Your answer to “${offer.question}”. Tap to use it.',
                onTap: _busy ? null : () => _use(offer.answer),
              ),
            ],
          ),
          const SizedBox(height: 16),
        ],
        if (_choices) ..._optionList() else if (!_tickBox) _field(),
        if (_error != null) ...[
          const SizedBox(height: 10),
          Semantics(
            liveRegion: true,
            child: Text(
              _error!,
              style: nrText(
                context,
                size: 14,
                color: AppTheme.errorOf(context),
              ),
            ),
          ),
        ],
        const SizedBox(height: 16),
        NrGroup(
          children: [
            NrSwitchRow(
              switchKey: const ValueKey('copilot-answer-save'),
              title: 'Save for next time',
              subtitle: 'Used when a form asks the same question.',
              value: _save,
              onChanged: _busy ? null : (v) => setState(() => _save = v),
            ),
          ],
        ),
      ],
    ),
  );

  Widget _field() {
    final date = _q.kind == 'date';
    final long = _q.kind == 'textarea';
    return TextField(
      key: const ValueKey('copilot-answer-field'),
      controller: _text,
      readOnly: date || _busy,
      onTap: date && !_busy ? _pickDate : null,
      autofocus: !date,
      minLines: long ? 4 : 1,
      maxLines: long ? 8 : 1,
      maxLength: math.min(_q.maxChars ?? 5000, 5000),
      buildCounter:
          (_, {required currentLength, required isFocused, maxLength}) =>
              _q.maxChars == null
              ? null
              : Text(
                  '$currentLength of $maxLength',
                  style: nrText(
                    context,
                    size: 12,
                    color: AppTheme.textMutedOf(context),
                  ),
                ),
      textCapitalization: long
          ? TextCapitalization.sentences
          : TextCapitalization.none,
      keyboardType: switch (_q.kind) {
        'number' => const TextInputType.numberWithOptions(decimal: true),
        'email' => TextInputType.emailAddress,
        'url' => TextInputType.url,
        'tel' => TextInputType.phone,
        'textarea' => TextInputType.multiline,
        _ => TextInputType.text,
      },
      onSubmitted: long ? null : (_) => _busy ? null : _submit(),
      decoration: InputDecoration(
        hintText: date ? 'Choose a date' : 'Type your answer',
      ),
    );
  }

  List<Widget> _optionList() {
    final want = _filter.toLowerCase();
    final shown = [
      for (final o in _q.options)
        if (want.isEmpty || o.toLowerCase().contains(want)) o,
    ];
    return [
      if (_q.options.length > 12) ...[
        TextField(
          key: const ValueKey('copilot-answer-filter'),
          onChanged: (v) => setState(() => _filter = v.trim()),
          decoration: const InputDecoration(hintText: 'Search the choices'),
        ),
        const SizedBox(height: 12),
      ],
      if (shown.isEmpty)
        Text(
          'No choice matches “$_filter”.',
          style: nrText(
            context,
            size: 14,
            color: AppTheme.textMutedOf(context),
          ),
        )
      else
        NrGroup(
          children: [
            for (final o in shown)
              Semantics(
                selected: _picked.contains(o),
                inMutuallyExclusiveGroup: !_q.multi,
                child: NrListRow(
                  title: o,
                  trailing: _picked.contains(o)
                      ? LucideIcon(
                          'check',
                          size: 20,
                          color: AppTheme.primaryTextOf(context),
                        )
                      : const SizedBox(width: 20),
                  onTap: _busy
                      ? null
                      : () => setState(() {
                          _error = null;
                          if (!_q.multi) {
                            _picked
                              ..clear()
                              ..add(o);
                          } else if (!_picked.remove(o)) {
                            _picked.add(o);
                          }
                        }),
                ),
              ),
          ],
        ),
    ];
  }
}

enum CopilotFileChoice { saved, other }

/// Asked when the site opens its own file chooser. Null when closed.
Future<CopilotFileChoice?> chooseCopilotFile(
  BuildContext context, {
  String resumeName = '',
}) => showNrSheet<CopilotFileChoice>(
  context,
  builder: (sheet) => NrSheet(
    title: 'Add a file',
    subtitle: 'The site is asking for a file.',
    child: NrGroup(
      children: [
        NrListRow(
          key: const ValueKey('copilot-file-saved'),
          icon: 'file-text',
          title: 'Use my saved resume',
          subtitle: resumeName.isEmpty ? null : resumeName,
          onTap: () => Navigator.of(sheet).pop(CopilotFileChoice.saved),
        ),
        NrListRow(
          key: const ValueKey('copilot-file-other'),
          icon: 'smartphone',
          title: 'Choose another file',
          subtitle: 'For example a cover letter from this phone',
          onTap: () => Navigator.of(sheet).pop(CopilotFileChoice.other),
        ),
      ],
    ),
  ),
);
