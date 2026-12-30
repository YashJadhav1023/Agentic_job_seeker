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
  const CopilotPanel({
    super.key,
    required this.session,
    this.maxHeight,
  });
  final CopilotSession session;

  /// Room for the whole panel, half the screen unless given. It scrolls when
  /// the words need more.
  final double? maxHeight;

  @override
  State<CopilotPanel> createState() => _CopilotPanelState();
}

class _CopilotPanelState extends State<CopilotPanel> {
  /// What the owner chose for this page. Until then the list opens by itself
  /// only when something in it needs him.
  bool? _choice;
  int? _visit;

  CopilotSession get _session => widget.session;

  Future<void> _show(String id, String label) async {
    setState(() => _choice = false); // The page needs the room now.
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
      final needed = page.questions.where((q) => q.required).length;
      final more = page.missing - needed;
      final open = [
        if (needed > 0)
          needed == 1 ? '1 answer needed' : '$needed answers needed',
        if (more > 0)
          more == 1 ? '1 more required field' : '$more more required fields',
        if (page.resume?.failed == true) 'resume not attached',
      ];
      return open.isEmpty
          ? 'Everything we can fill is filled.'
          : ['${page.filled} filled', ...open].join(', ');
    }
    return page.guidance;
  }

  /// Something on the page that only the owner can do.
  static bool _needsOwner(CopilotPage page) =>
      page.missing > 0 ||
      page.manual.isNotEmpty ||
      page.resume?.failed == true ||
      page.questions.any((q) => q.required);

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: _session,
    builder: (context, _) {
      final page = _session.page;
      if (page == null) return const SizedBox.shrink();
      if (_visit != _session.visit) {
        _visit = _session.visit;
        _choice = null;
      }
      final rows = _rows(context, page);
      final needsOwner = _needsOwner(page);
      final open = _choice ?? needsOwner;
      final c = NrColors.of(context);
      final working = _session.work != CopilotWork.none;
      final first = page.questions.where((q) => q.required).firstOrNull;
      final head = Padding(
        padding: const EdgeInsets.symmetric(horizontal: s16, vertical: s8),
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: s32),
          child: Row(
            children: [
              if (working)
                const SizedBox.square(
                  dimension: s24,
                  child: CircularProgressIndicator(strokeWidth: 2),
                )
              else
                LucideIcon(
                  needsOwner ? 'circle-alert' : 'info',
                  size: s24,
                  color: needsOwner ? c.needsYouText : c.link,
                ),
              const SizedBox(width: s16),
              Expanded(
                child: Semantics(
                  liveRegion: true,
                  child: Text(
                    _headline(page),
                    style: nrType(context, NrType.text, strong: true),
                  ),
                ),
              ),
              if (rows.isNotEmpty) ...[
                const SizedBox(width: s8),
                LucideIcon(
                  open ? 'chevron-up' : 'chevron-down',
                  size: s16,
                  color: c.text,
                ),
              ],
            ],
          ),
        ),
      );
      final folded = [
        if (rows.isEmpty)
          head
        else
          Semantics(
            button: true,
            expanded: open,
            child: InkWell(
              key: const ValueKey('copilot-panel-toggle'),
              onTap: () => setState(() => _choice = !open),
              child: head,
            ),
          ),
        if (_session.notice.isNotEmpty)
          Padding(
            padding: const EdgeInsets.fromLTRB(s16, 0, s16, s8),
            child: Semantics(
              liveRegion: true,
              child: Text(
                _session.notice,
                style: nrType(context, NrType.small),
              ),
            ),
          ),
        // With the list open each question has its own button.
        if (!open && first != null && !working)
          Padding(
            // The words of the button line up with the headline.
            padding: const EdgeInsets.fromLTRB(s48, 0, s16, s8),
            child: Align(
              alignment: Alignment.centerLeft,
              child: NrButton(
                key: const ValueKey('copilot-answer-first'),
                label: 'Answer',
                kind: NrButtonKind.needsYouPlain,
                expand: false,
                onPressed: _session.busy ? null : () => _answer(first),
              ),
            ),
          ),
      ];
      const inset = EdgeInsets.fromLTRB(s16, 0, s16, s16);
      final list = NrGroup(dividerIndent: s56, children: rows);
      final showList = rows.isNotEmpty && open;
      // Very large words fill the panel by themselves, so it scrolls as one.
      final whole = nrVeryLargeText(context);
      return Material(
        color: c.card,
        shape: Border(bottom: BorderSide(color: c.hairline)),
        child: ConstrainedBox(
          constraints: BoxConstraints(
            maxHeight:
                widget.maxHeight ?? MediaQuery.sizeOf(context).height * .5,
          ),
          child: whole
              ? SingleChildScrollView(
                  key: showList ? const ValueKey('copilot-checklist') : null,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      ...folded,
                      if (showList) Padding(padding: inset, child: list),
                    ],
                  ),
                )
              : Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    ...folded,
                    if (showList)
                      Flexible(
                        child: SingleChildScrollView(
                          key: const ValueKey('copilot-checklist'),
                          padding: inset,
                          child: list,
                        ),
                      ),
                  ],
                ),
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
          title:
              'Only you can do ${page.manual.length == 1 ? 'this' : 'these'}',
          detail: 'Consent boxes and private details are never filled for you.',
        ),
      for (final m in page.manual)
        NrListRow(
          title: m.label,
          padding: const EdgeInsets.fromLTRB(s56, s8, s16, s8),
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
    padding: const EdgeInsets.fromLTRB(s56, s8, s8, s8),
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
    minHeight: s56,
    onTap: onTap,
    trailing: trailing,
    leading: LucideIcon(
      icon ?? (done ? 'circle-check' : 'circle-alert'),
      size: s24,
      color: done
          ? AppTheme.successOf(context)
          : problem
          ? AppTheme.errorOf(context)
          : icon != null
          ? AppTheme.textSecondaryOf(context)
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
    bodyPadding: const EdgeInsets.only(top: s16),
    footer: Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        NrButton(
          key: const ValueKey('copilot-answer-submit'),
          label: _tickBox ? 'Tick it on the page' : 'Fill it in',
          busy: _busy,
          onPressed: _submit,
        ),
        // With very large text only the main button stays in place.
        if (!nrVeryLargeText(context)) _showOnPage(),
      ],
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: s16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(_q.label, style: nrType(context, NrType.title)),
              const SizedBox(height: s16),
              if (_offer case final offer?) ...[
                Material(
                  color: AppTheme.softOf(context),
                  borderRadius: BorderRadius.circular(AppTheme.radiusTile),
                  clipBehavior: Clip.antiAlias,
                  child: NrListRow(
                    key: const ValueKey('copilot-answer-suggestion'),
                    leading: const NrIconTile('history', bare: true),
                    title: offer.answer,
                    titleMaxLines: 4,
                    subtitle:
                        'Your answer to “${offer.question}”. Tap to use it.',
                    onTap: _busy ? null : () => _use(offer.answer),
                  ),
                ),
                const SizedBox(height: s16),
              ],
              if (_choices) ..._optionList() else if (!_tickBox) _field(),
              if (_error != null) ...[
                const SizedBox(height: s8),
                Semantics(
                  liveRegion: true,
                  child: Text(
                    _error!,
                    style: nrType(
                      context,
                      NrType.text,
                      color: AppTheme.errorOf(context),
                    ),
                  ),
                ),
              ],
            ],
          ),
        ),
        const SizedBox(height: s8),
        NrSwitchRow(
          switchKey: const ValueKey('copilot-answer-save'),
          title: 'Save for next time',
          subtitle: 'Used when a form asks the same question.',
          value: _save,
          onChanged: _busy ? null : (v) => setState(() => _save = v),
        ),
        if (nrVeryLargeText(context)) _showOnPage(),
      ],
    ),
  );

  Widget _showOnPage() => NrButton(
    label: 'Show on page',
    kind: NrButtonKind.plain,
    onPressed: _busy ? null : widget.onShow,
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
                  style: nrType(
                    context,
                    NrType.small,
                    color: AppTheme.textSecondaryOf(context),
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
        const SizedBox(height: s16),
      ],
      if (shown.isEmpty)
        Text(
          'No choice matches “$_filter”.',
          style: nrType(
            context,
            NrType.text,
            color: AppTheme.textSecondaryOf(context),
          ),
        )
      else
        NrChoiceGrid<String>(
          multi: _q.multi,
          choices: [for (final o in shown) NrChoice(o, o)],
          selected: _picked,
          onSelected: _busy
              ? null
              : (o) => setState(() {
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
    card: false,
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
