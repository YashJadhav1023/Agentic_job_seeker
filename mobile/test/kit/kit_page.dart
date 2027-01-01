import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:agentic_job_seeker/ui/theme.dart';
import 'package:agentic_job_seeker/ui/widgets/lucide_icon.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole.dart';
import 'package:agentic_job_seeker/ui/widgets/nextrole_nav.dart';
import 'package:agentic_job_seeker/ui/widgets/nr_glass.dart';

/// Every shared part once, with invented names. Used for the pictures and for
/// the tests that run over all parts.
const kitPages = <String, WidgetBuilder>{
  'home': _home,
  'panels': _panels,
  'buttons': _buttons,
  'inputs': _inputs,
  'rows': _rows,
  'skeletons': _skeletons,
  'states': _states,
  'slides': _slides,
  'pictures': _pictures,
};

void _nothing() {}

/// The four colours of a test picture: 2 by 2 pixels.
final kitPicture = MemoryImage(
  Uint8List.fromList(
    base64Decode(
      'iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAFUlEQVR4nGM4ceLEf4YzZ878'
      'BwAkGgaV+GjBYAAAAABJRU5ErkJggg==',
    ),
  ),
);

Widget kitShell({
  required Widget child,
  NrDock? dock,
  NrLivePill? pill,
  bool glass = false,
}) => NrGlassScope(
  glass: glass,
  child: NrLivePillLayer(
    pill: pill,
    child: Scaffold(
      body: child,
      bottomNavigationBar: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          ?dock,
          NextRoleNavBar(
            selectedIndex: 0,
            onSelected: (_) {},
            counts: const {2: 3, 4: 12},
          ),
        ],
      ),
    ),
  ),
);

Widget _page({
  NrPanel? panel,
  required List<Widget> children,
  String title = 'Kit',
}) => NrGlassScope(
  glass: false,
  child: Scaffold(
    body: NrPage(
      header: NrHeader(title: title, back: true),
      panel: panel,
      children: children,
    ),
  ),
);

Widget _home(BuildContext context) => kitShell(
  dock: const NrDock(
    title: '3 jobs chosen',
    detail: 'Two match well',
    actionLabel: 'Review',
    onAction: _nothing,
    onClose: _nothing,
  ),
  child: NrPage(
    header: NrHeader(
      title: 'NextRole',
      mark: true,
      actions: [
        NrIconButton(
          icon: 'bell',
          tooltip: 'Alerts, 2 new',
          count: 2,
          onPressed: () {},
        ),
      ],
    ),
    panel: NrPanel(
      headline: '6 things need you. Applying continues.',
      line: const NrLine(NrLineState.working, done: 8, total: 15),
      children: [
        NrLineWords(
          title: '8 of 15 finished',
          detail: 'LinkedIn, since 9:12',
          link: 'See progress',
          onLink: () {},
          action: NrButton(
            label: 'Stop',
            kind: NrButtonKind.outlined,
            small: true,
            onPressed: () {},
          ),
        ),
      ],
    ),
    children: [
      NrSection(
        title: 'Needs you first',
        actionLabel: 'See all 6',
        onAction: () {},
        child: NrGroup(
          children: [
            NrListRow(
              icon: 'log-in',
              title: 'Sign in to Naukri',
              subtitle: 'Ends in 8 min',
              onTap: () {},
              trailing: NrButton(
                label: 'Sign in',
                small: true,
                kind: NrButtonKind.needsYou,
                onPressed: () {},
              ),
            ),
            NrListRow(
              icon: 'circle-help',
              title: 'Answer 4 questions',
              subtitle: 'Three jobs wait for them',
              onTap: () {},
              trailing: NrButton(
                label: 'Answer',
                small: true,
                kind: NrButtonKind.outlined,
                onPressed: () {},
              ),
            ),
          ],
        ),
      ),
      const SizedBox(height: s12),
      const NrNote(
        title: 'A form can ask for more',
        message: 'You get an alert when something is missing.',
      ),
      NrSection(
        title: 'This week',
        child: NrGroup(
          children: [
            NrListRow(icon: 'send', title: 'Applied', value: '41'),
            NrListRow(icon: 'message-circle', title: 'Replies', value: '3'),
          ],
        ),
      ),
    ],
  ),
);

Widget _panels(BuildContext context) => _page(
  panel: const NrPanel(
    headline: 'Practice run. Nothing goes out to anyone.',
    line: NrLine(NrLineState.practice, done: 4, total: 9),
    children: [NrLineWords(title: '4 of 9 forms tried', detail: 'LinkedIn')],
  ),
  children: const [
    NrPanel(
      headline: 'Applied at 9:41',
      tone: NrPanelTone.confirmed,
      line: NrLine(NrLineState.confirmed),
      text: 'The company site showed its thank-you page.',
    ),
    SizedBox(height: s16),
    NrPanel(
      headline: 'Please check this one',
      tone: NrPanelTone.needsYou,
      line: NrLine(NrLineState.notConfirmed),
      text: 'Not confirmed. The site closed before it answered.',
    ),
    SizedBox(height: s16),
    NrPanel(
      headline: 'Automatic mode is off',
      line: NrLine(NrLineState.off),
      children: [NrButton(label: 'Turn it on', onPressed: _nothing)],
    ),
  ],
);

Widget _buttons(BuildContext context) => _page(
  children: [
    const NrButton(label: 'Review 3 jobs', onPressed: _nothing),
    const SizedBox(height: s12),
    const NrButton(
      label: 'Save',
      busy: true,
      busyLabel: 'Saving',
      onPressed: _nothing,
    ),
    const SizedBox(height: s12),
    const NrButton(label: 'Choose an answer first', onPressed: null),
    const SizedBox(height: s12),
    const NrButton(
      label: 'See progress',
      kind: NrButtonKind.tonal,
      onPressed: _nothing,
    ),
    const SizedBox(height: s12),
    const NrPair(
      NrButton(
        label: 'Practice',
        kind: NrButtonKind.outlined,
        onPressed: _nothing,
      ),
      NrButton(label: 'Delete', kind: NrButtonKind.danger, onPressed: _nothing),
    ),
    const SizedBox(height: s12),
    const NrButton(
      label: 'Sign in',
      kind: NrButtonKind.needsYou,
      onPressed: _nothing,
    ),
    const NrButton(
      label: 'Not now',
      kind: NrButtonKind.plain,
      onPressed: _nothing,
    ),
    Wrap(
      spacing: s8,
      runSpacing: s8,
      children: [
        for (final (label, kind) in const [
          ('Open', NrButtonKind.primary),
          ('Stop', NrButtonKind.outlined),
          ('Apply', NrButtonKind.tonal),
          ('Sign in', NrButtonKind.needsYou),
        ])
          NrButton(label: label, kind: kind, small: true, onPressed: () {}),
      ],
    ),
    const SizedBox(height: s8),
    NrChipRow(
      children: [
        NrChip(label: 'Match 70 and up', onRemove: () {}),
        NrChip(label: 'Remote', selected: true, onTap: () {}),
        NrChip(label: 'Posted today', onTap: () {}),
        NrChip(label: 'Salary shown', onTap: () {}),
      ],
    ),
    const SizedBox(height: s16),
    NrBlock(
      title: 'Naukri stopped at the sign-in',
      message: 'Finish it on your phone.',
      emphasis: '8 min left',
      icon: 'log-in',
      actions: [
        NrButton(
          label: 'Sign in',
          kind: NrButtonKind.needsYou,
          onPressed: () {},
        ),
        NrButton(
          label: 'Skip this site',
          kind: NrButtonKind.needsYouPlain,
          onPressed: () {},
        ),
      ],
    ),
    const SizedBox(height: s12),
    const NrBlock(
      tone: NrTone.danger,
      icon: 'circle-x',
      title: 'The form refused the file',
      message: 'It takes only PDF files under 2 MB. Nothing was sent.',
    ),
  ],
);

class _Inputs extends StatefulWidget {
  const _Inputs();
  @override
  State<_Inputs> createState() => _InputsState();
}

class _InputsState extends State<_Inputs> {
  final _name = TextEditingController(text: 'Anna Example');
  final _code = TextEditingController(text: '402');
  Set<String> _one = {'30'};
  Set<String> _many = {'pune'};
  String _tab = 'forms';
  String _segment = 'apply';
  bool _on = true;

  @override
  void dispose() {
    _name.dispose();
    _code.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => _page(
    children: [
      NrSegments<String>(
        selected: _segment,
        onSelected: (v) => setState(() => _segment = v),
        choices: const [
          NrChoice('apply', 'Apply'),
          NrChoice('practice', 'Practice'),
          NrChoice('off', 'Off'),
        ],
      ),
      const SizedBox(height: s16),
      NrTabs<String>(
        numbers: true,
        selected: _tab,
        onSelected: (v) => setState(() => _tab = v),
        items: const [
          NrChipItem('forms', 'To apply', count: 128),
          NrChipItem('need', 'Need you', count: 6, needsYou: true),
          NrChipItem('done', 'Applied', count: 41),
          NrChipItem('skip', 'Skipped', count: 12),
        ],
      ),
      const SizedBox(height: s16),
      NrField(label: 'Name', controller: _name, helper: 'As on your resume.'),
      const SizedBox(height: s16),
      NrCodeField(
        controller: _code,
        autofocus: false,
        onComplete: (_) {},
        helper: 'Sent to your phone by Naukri.',
      ),
      const SizedBox(height: s16),
      NrHeadline('What is your notice period?', type: NrType.title),
      const SizedBox(height: s12),
      NrAnswers<String>(
        selected: _one,
        onSelected: (v) => setState(() => _one = {v}),
        choices: const [
          NrChoice('0', 'I can start at once'),
          NrChoice('30', '30 days', detail: 'From your profile'),
          NrChoice('60', '60 days'),
        ],
      ),
      const SizedBox(height: s16),
      NrAnswers<String>(
        multi: true,
        selected: _many,
        onSelected: (v) => setState(
          () => _many = _many.contains(v)
              ? ({..._many}..remove(v))
              : {..._many, v},
        ),
        choices: const [NrChoice('pune', 'Pune'), NrChoice('remote', 'Remote')],
      ),
      const SizedBox(height: s16),
      NrGroup(
        children: [
          NrSwitchRow(
            icon: 'bell',
            title: 'Alerts',
            subtitle: 'When something needs you',
            value: _on,
            onChanged: (v) => setState(() => _on = v),
          ),
          NrSwitchRow(
            icon: 'mail',
            title: 'Weekly email',
            value: !_on,
            onChanged: (v) => setState(() => _on = !v),
          ),
        ],
      ),
    ],
  );
}

Widget _inputs(BuildContext context) => const _Inputs();

Widget _rows(BuildContext context) => _page(
  children: [
    NrReceipt(
      lines: [
        NrReceiptLine(
          'Resume',
          'anna-example-2026.pdf',
          note: 'Changed for this job',
          onChange: () {},
        ),
        NrReceiptLine('Notice period', '30 days', onChange: () {}),
        NrReceiptLine(
          'Expected pay',
          'Not in your profile',
          missing: true,
          onChange: () {},
        ),
        const NrReceiptLine('Phone', 'Ends in 210'),
      ],
    ),
    const SizedBox(height: s16),
    const NrWarning(
      'This sends a real application.',
      strong: 'You cannot take it back.',
    ),
    const SizedBox(height: s16),
    NrCard(
      onTap: () {},
      child: Row(
        children: [
          const NrMonogram('Example Works'),
          const SizedBox(width: s12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Flutter developer',
                  style: nrType(context, NrType.text, strong: true),
                ),
                Text(
                  'Example Works, Pune',
                  style: nrType(context, NrType.small),
                ),
              ],
            ),
          ),
          const NrStatusPill('Not confirmed', tone: NrTone.needsYou),
        ],
      ),
    ),
    const SizedBox(height: s16),
    const NrProgressBar(value: .4),
    const SizedBox(height: s16),
    const Row(
      children: [
        NrRunningRing(),
        SizedBox(width: s12),
        Expanded(child: Text('Filling the form')),
      ],
    ),
    const SizedBox(height: s16),
    const NrShortcutHint('Ctrl+K'),
  ],
);

Widget _skeletons(BuildContext context) => _page(
  panel: NrPanel(
    loading: true,
    headline: nrFake(33),
    line: const NrLine(NrLineState.working),
    children: [
      NrLineWords(title: nrFake(16), detail: nrFake(9)),
      const NrButton(label: 'eeeee', onPressed: null),
    ],
  ),
  children: [
    NrSkeletonOf(
      child: NrSection(
        title: nrFake(14),
        child: NrGroup(
          children: [
            for (var i = 0; i < 4; i++)
              NrListRow(
                icon: 'mail',
                title: nrFake(16 + i * 3 % 7),
                subtitle: nrFake(24),
                trailing: i.isEven
                    ? const NrButton(
                        label: 'eeeee',
                        small: true,
                        onPressed: null,
                      )
                    : NrSwitch(value: false, onChanged: (_) {}),
              ),
          ],
        ),
      ),
    ),
    const SizedBox(height: s12),
    const NrSkeleton(height: s32, width: 160),
  ],
);

Widget _states(BuildContext context) => _page(
  children: [
    NrAsOf(DateTime(2027, 1, 1, 9, 5)),
    NrAsOf(DateTime(2027, 1, 1, 9, 5), failed: true, onRetry: () {}),
    NrNothing(
      title: 'No jobs to apply to',
      message: 'The next search starts at 6:30 PM.',
      actionLabel: 'Search now',
      onAction: () {},
    ),
    const Divider(),
    NrFailed(
      title: 'Could not load your jobs',
      message: 'Your server did not answer in time.',
      sent: 'Nothing was sent.',
      onRetry: () {},
    ),
  ],
);

Widget _slides(BuildContext context) => _page(
  children: [
    for (final form in [NrSlideForm.slide, NrSlideForm.button]) ...[
      NrSlideToConfirm(
        form: form,
        label: 'Slide to apply',
        buttonLabel: 'Apply now',
        workingLabel: 'Sending to the queue',
        onConfirm: () async => const NrSlideResult.queued('Sent to the queue'),
      ),
      const SizedBox(height: s12),
    ],
    for (final result in const [
      NrSlideResult.queued('Sent to the queue'),
      NrSlideResult.confirmed('Applied at 9:41'),
      NrSlideResult.notConfirmed(),
      NrSlideResult.refused('The job is closed. Nothing was sent.'),
    ]) ...[
      NrSlideToConfirm(
        key: ValueKey(result.words),
        label: 'Slide to apply',
        buttonLabel: 'Apply now',
        workingLabel: 'Sending to the queue',
        onConfirm: () async => result,
      ),
      const SizedBox(height: s12),
    ],
    NrSlideToConfirm(
      label: 'Slide to apply',
      buttonLabel: 'Apply now',
      workingLabel: 'Sending to the queue',
      blocked: 'Add your resume first',
      onConfirm: () async => const NrSlideResult.queued(''),
    ),
  ],
);

Widget _pictures(BuildContext context) => _page(
  children: [
    NrPicture(
      image: kitPicture,
      aspectRatio: 16 / 9,
      semanticLabel: 'The sign-in page',
    ),
    const SizedBox(height: s12),
    NrVeil(
      on: true,
      label: 'Reconnecting',
      child: NrCard(
        child: Row(
          children: [
            const LucideIcon('globe', size: s48),
            const SizedBox(width: s12),
            Expanded(
              child: Text(
                'The last frame of the page',
                style: nrType(context, NrType.title),
              ),
            ),
          ],
        ),
      ),
    ),
  ],
);

Widget kitSheet(
  BuildContext context, {
  NrDraft? draft,
  VoidCallback? onApply,
}) => NrSheet(
  title: 'Check, then apply',
  subtitle: 'Flutter developer, Example Works',
  draft: draft,
  footerNote: const NrWarning(
    'This sends a real application.',
    strong: 'You cannot take it back.',
  ),
  footer: Column(
    mainAxisSize: MainAxisSize.min,
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      NrSlideToConfirm(
        label: 'Slide to apply',
        buttonLabel: 'Apply now',
        workingLabel: 'Sending to the queue',
        onConfirm: () async {
          onApply?.call();
          return const NrSlideResult.queued('Sent to the queue');
        },
      ),
      const SizedBox(height: s4),
      NrButton(
        label: 'Practice, sends nothing',
        kind: NrButtonKind.plain,
        onPressed: () {},
      ),
    ],
  ),
  child: Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      if (draft != null)
        NrField(
          label: 'A note to them',
          controller: draft.controller,
          fieldKey: const ValueKey('note'),
        ),
      NrReceipt(
        lines: [
          NrReceiptLine(
            'Resume',
            'anna-example-2026.pdf',
            note: 'Changed for this job',
            onChange: () {},
          ),
          NrReceiptLine('Notice period', '30 days', onChange: () {}),
          NrReceiptLine('Expected pay', '18 lakh a year', onChange: () {}),
          NrReceiptLine('Work place', 'Pune or remote', onChange: () {}),
          const NrReceiptLine('Phone', 'Ends in 210'),
        ],
      ),
    ],
  ),
);

const kitMenu = [
  NrMenuItem('Open', icon: 'eye', onTap: _nothing, shortcut: 'Ctrl+O'),
  NrMenuItem(
    'Move to',
    icon: 'inbox',
    items: [
      NrMenuItem('To apply', onTap: _nothing, selected: true),
      NrMenuItem('Skipped', onTap: _nothing),
      NrMenuItem('Applied elsewhere', onTap: _nothing),
    ],
  ),
  NrMenuItem('Share', icon: 'external-link', onTap: _nothing),
  NrMenuItem('Delete', icon: 'trash-2', onTap: _nothing, danger: true),
];
