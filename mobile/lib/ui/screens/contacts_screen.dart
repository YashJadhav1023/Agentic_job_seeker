import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/nextrole.dart';

/// HR and recruiter contacts: find, draft an email, copy, check or block.
class ContactsScreen extends ConsumerStatefulWidget {
  const ContactsScreen({super.key});

  @override
  ConsumerState<ContactsScreen> createState() => _ContactsScreenState();
}

class _ContactsScreenState extends ConsumerState<ContactsScreen> {
  final _search = TextEditingController();
  String _query = '';
  String _confidence = _all;

  static const _all = 'all';

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  void _find() => context.push('/tools/find_hr_emails');

  @override
  Widget build(BuildContext context) {
    final contacts = ref.watch(contactsProvider);
    final known = contacts.value;
    int? count(String confidence) => known
        ?.where(
          (c) =>
              confidence == _all ||
              '${c['confidence']}'.toLowerCase() == confidence,
        )
        .length;

    return Scaffold(
      appBar: AppBar(
        title: const FittedBox(
          fit: BoxFit.scaleDown,
          child: Text('HR contacts'),
        ),
        actions: [
          IconButton(
            tooltip: 'Add contact manually',
            icon: const LucideIcon('plus', size: 22),
            onPressed: () => context.push('/tools/add_hr_contact'),
          ),
          IconButton(
            tooltip: 'Refresh contacts',
            icon: const LucideIcon('refresh-cw', size: 20),
            onPressed: () => ref.invalidate(contactsProvider),
          ),
          const SizedBox(width: 8),
        ],
      ),
      bottomNavigationBar: NrActionBar(
        child: LayoutBuilder(
          builder: (context, box) {
            final email = NrButton(
              label: 'Email best contacts',
              onPressed: () => context.push(
                '/tools/send_hr_emails',
                extra: {'dry_run': true},
              ),
            );
            final find = NrButton(
              label: 'Find more',
              kind: NrButtonKind.tonal,
              onPressed: _find,
            );
            final gap = MediaQuery.textScalerOf(context).scale(15) * 21;
            return gap > box.maxWidth
                ? Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [email, const SizedBox(height: 8), find],
                  )
                : Row(
                    children: [
                      Expanded(flex: 3, child: email),
                      const SizedBox(width: 8),
                      Expanded(flex: 2, child: find),
                    ],
                  );
          },
        ),
      ),
      body: ContentFrame(
        maxWidth: 720,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(nrGutter, 4, nrGutter, 8),
              child: NrSearchField(
                controller: _search,
                hint: 'Email, company, role or place',
                clearTooltip: 'Clear contact search',
                onChanged: (v) =>
                    setState(() => _query = v.trim().toLowerCase()),
              ),
            ),
            NrChipBar<String>(
              items: [
                NrChipItem(_all, 'All', count: count(_all)),
                NrChipItem('high', 'High confidence', count: count('high')),
                NrChipItem('low', 'Low confidence', count: count('low')),
              ],
              selected: _confidence,
              onSelected: (v) => setState(() => _confidence = v),
            ),
            Expanded(
              child: AsyncBody<List<Map<String, dynamic>>>(
                value: contacts,
                onRetry: () => ref.invalidate(contactsProvider),
                data: _list,
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _list(List<Map<String, dynamic>> all) {
    final list = all.where((c) {
      if (_confidence != _all &&
          '${c['confidence']}'.toLowerCase() != _confidence) {
        return false;
      }
      return _query.isEmpty ||
          const [
            'email',
            'company',
            'role',
            'city',
          ].any((k) => '${c[k] ?? ''}'.toLowerCase().contains(_query));
    }).toList();
    final filtered = _query.isNotEmpty || _confidence != _all;

    return RefreshIndicator(
      onRefresh: () => ref.refresh(contactsProvider.future),
      child: list.isEmpty
          ? ListView(
              physics: const AlwaysScrollableScrollPhysics(),
              padding: const EdgeInsets.symmetric(horizontal: nrGutter),
              children: [
                filtered
                    ? NrEmpty(
                        kind: NrIllustrationKind.search,
                        title: 'No contacts match',
                        message: 'Try fewer letters or show all contacts.',
                        actionLabel: 'Show all',
                        onAction: () => setState(() {
                          _search.clear();
                          _query = '';
                          _confidence = _all;
                        }),
                      )
                    : NrEmpty(
                        title: 'No HR contacts yet',
                        message: 'We can look for HR and recruiter emails by country, state or city, in one industry or all of them.',
                        actionLabel: 'Find contacts',
                        onAction: _find,
                      ),
              ],
            )
          : ListView.builder(
              physics: const AlwaysScrollableScrollPhysics(),
              padding: const EdgeInsets.only(top: 4, bottom: 24),
              itemCount: list.length,
              itemBuilder: (_, i) => HrContactRow(
                contact: list[i],
                showDivider: i < list.length - 1,
              ),
            ),
    );
  }
}

String _text(Map<String, dynamic> contact, String key) =>
    '${contact[key] ?? ''}'.trim();

bool _emailed(Map<String, dynamic> contact) =>
    _text(contact, 'status').toLowerCase() == 'emailed';

/// "High confidence", or '' when the server gave none.
String _confidenceLabel(Map<String, dynamic> contact) {
  final raw = _text(contact, 'confidence').toLowerCase();
  return raw.isEmpty
      ? ''
      : '${raw[0].toUpperCase()}${raw.substring(1)} confidence';
}

/// Drafts in practice mode first; sending is confirmed in the tool.
void _draftEmail(BuildContext context, String email) => context.push(
  '/tools/send_email',
  extra: {'to': email, 'dry_run': true},
);

/// One HR contact. The row opens every action; the envelope drafts an email.
/// Brings its own side margin.
class HrContactRow extends StatelessWidget {
  const HrContactRow({
    super.key,
    required this.contact,
    this.showDivider = true,
  });

  final Map<String, dynamic> contact;
  final bool showDivider;

  @override
  Widget build(BuildContext context) {
    final email = _text(contact, 'email');
    final company = _text(contact, 'company');
    final sent = _emailed(contact);
    final who = [
      company,
      _text(contact, 'role'),
    ].where((s) => s.isNotEmpty).join(' · ');
    final about = [
      _confidenceLabel(contact),
      _text(contact, 'city'),
    ].where((s) => s.isNotEmpty).join(' · ');
    // Large text needs a second line, or the address is unreadable.
    final maxLines = MediaQuery.textScalerOf(context).scale(10) > 12 ? 2 : 1;
    Text line(String text, Color color) => Text(
      text,
      maxLines: maxLines,
      overflow: TextOverflow.ellipsis,
      style: nrText(context, size: 13, color: color),
    );
    return InkWell(
      onTap: () => _showContact(context, contact),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: nrGutter),
        child: DecoratedBox(
          decoration: BoxDecoration(
            border: !showDivider
                ? null
                : Border(bottom: BorderSide(color: AppTheme.borderOf(context))),
          ),
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 11),
            child: Row(
              children: [
                NrMonogram(company.isEmpty ? email : company),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        email,
                        maxLines: maxLines,
                        overflow: TextOverflow.ellipsis,
                        style: nrText(
                          context,
                          size: 15,
                          weight: FontWeight.w600,
                          height: 1.35,
                        ),
                      ),
                      if (who.isNotEmpty)
                        line(who, AppTheme.textSecondaryOf(context)),
                      if (about.isNotEmpty)
                        line(about, AppTheme.textMutedOf(context)),
                    ],
                  ),
                ),
                const SizedBox(width: 8),
                if (sent)
                  const NrStatusPill('Sent', tone: NrTone.success)
                else
                  IconButton(
                    tooltip: 'Draft email',
                    onPressed: () => _draftEmail(context, email),
                    style: IconButton.styleFrom(
                      backgroundColor: AppTheme.primarySoftOf(context),
                      fixedSize: const Size.square(48),
                    ),
                    icon: LucideIcon(
                      'mail',
                      size: 20,
                      color: AppTheme.primaryTextOf(context),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

Future<void> _showContact(BuildContext page, Map<String, dynamic> contact) {
  final email = _text(contact, 'email');
  final company = _text(contact, 'company');
  final role = _text(contact, 'role');
  final city = _text(contact, 'city');
  final confidence = _confidenceLabel(contact);
  return showNrSheet<void>(
    page,
    builder: (sheet) {
      void then(void Function() action) {
        Navigator.pop(sheet);
        if (page.mounted) action();
      }

      return NrSheet(
        title: company.isEmpty ? email : company,
        subtitle: [
          if (company.isNotEmpty) email,
          if (role.isNotEmpty) role,
          if (city.isNotEmpty) city,
        ].join('\n'),
        footer: NrButton(
          label: _emailed(contact) ? 'Draft another email' : 'Draft email',
          icon: 'mail',
          onPressed: () => then(() => _draftEmail(page, email)),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                if (_emailed(contact))
                  const NrStatusPill('Email sent', tone: NrTone.success),
                if (confidence.isNotEmpty) NrStatusPill(confidence),
              ],
            ),
            const SizedBox(height: 16),
            NrGroup(
              children: [
                NrListRow(
                  icon: 'copy',
                  title: 'Copy email address',
                  trailing: const SizedBox.shrink(),
                  onTap: () => then(() {
                    Clipboard.setData(ClipboardData(text: email));
                    ScaffoldMessenger.of(page).showSnackBar(
                      SnackBar(content: Text('Copied $email')),
                    );
                  }),
                ),
                NrListRow(
                  icon: 'shield-check',
                  title: 'Check the address works',
                  subtitle: 'Confidence is about the match, not the mailbox.',
                  onTap: () => then(
                    () => page.push(
                      '/tools/verify_email',
                      extra: {'email': email},
                    ),
                  ),
                ),
                NrListRow(
                  icon: 'ban',
                  title: 'Never email again',
                  danger: true,
                  onTap: () => then(
                    () => page.push(
                      '/tools/suppress_contact',
                      extra: {'email_or_domain': email},
                    ),
                  ),
                ),
              ],
            ),
          ],
        ),
      );
    },
  );
}
