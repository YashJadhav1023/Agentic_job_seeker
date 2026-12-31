import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../state/providers.dart';
import '../theme.dart';
import '../widgets/common.dart';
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

  /// Hundreds of rows at once make the first frame slow.
  static const _page = 50;
  int _shown = _page;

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

    final large = nrLargeText(context);
    final veryLarge = nrVeryLargeText(context);
    final find = NrButton(
      label: 'Find more',
      kind: NrButtonKind.tonal,
      expand: large,
      onPressed: _find,
    );
    final email = NrButton(
      label: 'Email best contacts',
      height: s48,
      onPressed: () =>
          context.push('/tools/send_hr_emails', extra: {'dry_run': true}),
    );
    return Scaffold(
      extendBody: true,
      bottomNavigationBar: NrActionBar(
        // The longer name needs more than half of the width.
        child: veryLarge
            ? email
            : large
            ? NrPair(email, find)
            : Row(
                spacing: s8,
                children: [
                  find,
                  Expanded(child: email),
                ],
              ),
      ),
      body: NrPage(
        header: NrHeader(
          title: 'HR contacts',
          actions: [
            NrIconButton(
              icon: 'plus',
              tooltip: 'Add contact manually',
              onPressed: () => context.push('/tools/add_hr_contact'),
            ),
            NrIconButton(
              icon: 'refresh-cw',
              tooltip: 'Refresh contacts',
              onPressed: () => ref.invalidate(contactsProvider),
            ),
          ],
        ),
        onRefresh: () async {
          try {
            await ref.refresh(contactsProvider.future).then<void>((_) {});
          } catch (_) {
            // The page shows the failure and a way to try again.
          }
        },
        children: [
          NrSearchField(
            controller: _search,
            hint: nrLargeText(context)
                ? 'Search contacts'
                : 'Email, company, role or place',
            clearTooltip: 'Clear contact search',
            onChanged: (v) => setState(() {
              _query = v.trim().toLowerCase();
              _shown = _page;
            }),
          ),
          const SizedBox(height: s8),
          NrChipBar<String>(
            padding: EdgeInsets.zero,
            items: [
              NrChipItem(_all, 'All', count: count(_all)),
              NrChipItem('high', 'High confidence', count: count('high')),
              NrChipItem('low', 'Low confidence', count: count('low')),
            ],
            selected: _confidence,
            onSelected: (v) => setState(() {
              _confidence = v;
              _shown = _page;
            }),
          ),
          const SizedBox(height: s8),
          if (veryLarge) ...[find, const SizedBox(height: nrBlockGap)],
          if (contacts.hasError && !contacts.hasValue)
            ErrorPanel(
              error: contacts.error!,
              onRetry: () => ref.invalidate(contactsProvider),
            )
          else if (known == null)
            const NrSkeletonList(rows: 6, padding: EdgeInsets.zero)
          else ...[
            if (contacts.hasError)
              NrPartError(
                'This list may be old. It could not be refreshed.',
                onRetry: () => ref.invalidate(contactsProvider),
              ),
            ..._list(known),
          ],
        ],
      ),
    );
  }

  List<Widget> _list(List<Map<String, dynamic>> all) {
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
    if (list.isEmpty) {
      return [
        NrCard(
          child: _query.isNotEmpty || _confidence != _all
              ? NrEmpty(
                  kind: NrIllustrationKind.search,
                  title: 'No contacts match',
                  message: 'Try fewer letters or show all contacts.',
                  actionLabel: 'Show all',
                  onAction: () => setState(() {
                    _search.clear();
                    _query = '';
                    _confidence = _all;
                    _shown = _page;
                  }),
                )
              : NrEmpty(
                  title: 'No HR contacts yet',
                  message: 'We can look for HR and recruiter emails by country, state or city, in one industry or all of them.',
                  actionLabel: 'Find contacts',
                  onAction: _find,
                ),
        ),
      ];
    }
    return [
      NrGroup(
        children: [for (final c in list.take(_shown)) HrContactRow(contact: c)],
      ),
      if (list.length > _shown) ...[
        const SizedBox(height: nrBlockGap),
        NrButton(
          key: const ValueKey('contacts-show-more'),
          label: 'Show more (${list.length - _shown} left)',
          kind: NrButtonKind.outlined,
          onPressed: () => setState(() => _shown += _page),
        ),
      ],
    ];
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
void _draftEmail(BuildContext context, String email) =>
    context.push('/tools/send_email', extra: {'to': email, 'dry_run': true});

/// One HR contact, for an [NrGroup]. The row opens every action; the envelope
/// drafts an email.
class HrContactRow extends StatelessWidget {
  const HrContactRow({super.key, required this.contact});

  final Map<String, dynamic> contact;

  @override
  Widget build(BuildContext context) {
    final email = _text(contact, 'email');
    final company = _text(contact, 'company');
    final person = _text(contact, 'name');
    final name = person.isNotEmpty ? person : company;
    final confidence = _text(contact, 'confidence').toLowerCase();
    final about = [
      if (person.isNotEmpty) company,
      _text(contact, 'role'),
      _text(contact, 'city'),
      // Said only when the match is less than sure.
      if (confidence != 'high') _confidenceLabel(contact),
    ].where((s) => s.isNotEmpty).join(', ');
    return NrListRow(
      leading: NrMonogram(company.isEmpty ? email : company),
      title: name.isEmpty ? email : name,
      subtitle: name.isEmpty ? null : email,
      lines: [
        if (about.isNotEmpty)
          Text(
            about,
            style: nrType(
              context,
              NrType.small,
              color: AppTheme.textSecondaryOf(context),
            ),
          ),
      ],
      trailing: _emailed(contact)
          ? const NrStatusPill('Sent', tone: NrTone.success)
          : NrIconButton(
              icon: 'mail',
              tooltip: 'Draft email',
              onPressed: () => _draftEmail(context, email),
            ),
      onTap: () => _showContact(context, contact),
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
        card: false,
        footer: NrButton(
          label: _emailed(contact) ? 'Draft another email' : 'Draft email',
          icon: 'mail',
          onPressed: () => then(() => _draftEmail(page, email)),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Wrap(
              spacing: s16,
              runSpacing: s4,
              children: [
                if (_emailed(contact))
                  const NrStatusPill('Email sent', tone: NrTone.success),
                if (confidence.isNotEmpty) NrStatusPill(confidence),
              ],
            ),
            if (_emailed(contact) || confidence.isNotEmpty)
              const SizedBox(height: nrBlockGap),
            NrGroup(
              children: [
                NrListRow(
                  icon: 'copy',
                  title: 'Copy email address',
                  trailing: const SizedBox.shrink(),
                  onTap: () => then(() {
                    Clipboard.setData(ClipboardData(text: email));
                    ScaffoldMessenger.of(page)
                        .showSnackBar(SnackBar(content: Text('Copied $email')));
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
