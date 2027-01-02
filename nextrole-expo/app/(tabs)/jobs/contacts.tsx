import { FlashList } from '@shopify/flash-list';
import {
  Ban,
  Mail,
  Plus,
  RefreshCw,
  Search,
  Send,
  Share2,
  ShieldCheck,
  X,
} from 'lucide-react-native';
import React, { memo, useCallback, useDeferredValue, useEffect, useMemo, useState } from 'react';
import {
  Pressable,
  RefreshControl,
  ScrollView,
  Share,
  StyleSheet,
  Switch,
  TextInput,
  View,
} from 'react-native';

import { router } from 'expo-router';
import {
  ActionButton,
  asHref,
  HairlineGroup,
  HairlineRow,
  HeroHeader,
  RecessedBottomSheet,
  StateView,
  StatusBarScrim,
  StatusChip,
  ThemedText,
  useBottomClearance,
  type StatusTone,
} from '@/components';
import { useAppStore } from '@/state';
import {
  BORDER_CURVE,
  layout,
  radius,
  spacing,
  textVariants,
  useTheme,
} from '@/theme';
import type { HrContact } from '@/types';
import { formatRelativeTime, generateIdempotencyKey, hapticSelection } from '@/utils';

import { DataGate, Panel, useGutter, useHasData, useIsLive } from '../home/_layout';
import { TextField } from './_layout';

function goBack() {
  if (router.canGoBack()) router.back();
  else router.replace(asHref('/(tabs)/jobs'));
}

type ConfidenceFilter = 'all' | 'high' | 'medium' | 'low';

const PAGE_SIZE = 50;

const STATUS: Record<HrContact['status'], { label: string; tone: StatusTone }> = {
  verified: { label: 'Address verified', tone: 'verified' },
  new: { label: 'New', tone: 'neutral' },
  emailed: { label: 'Sent', tone: 'verified' },
  replied: { label: 'Replied', tone: 'accent' },
  bounced: { label: 'Bounced', tone: 'danger' },
  suppressed: { label: 'Suppressed', tone: 'neutral' },
};

const CONFIDENCE_OPTIONS: ReadonlyArray<{ value: ConfidenceFilter; label: string }> = [
  { value: 'all', label: 'All' },
  { value: 'high', label: 'High confidence' },
  { value: 'medium', label: 'Medium confidence' },
  { value: 'low', label: 'Low confidence' },
];

const EMAIL_RE = /^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$/i;

function confidenceLabel(confidence: HrContact['confidence']): string {
  return confidence ? `${confidence[0].toUpperCase()}${confidence.slice(1)} confidence` : '';
}

function initialsFor(value: string): string {
  const parts = value.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return 'HR';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'The server did not answer.';
}

function summarizeVerifyReply(reply: Record<string, unknown> | null): string {
  if (!reply) return 'No verification result returned.';
  if (typeof reply.error === 'string' && reply.error.trim()) return reply.error.trim();
  const status = typeof reply.status === 'string' ? reply.status : '';
  const verdict = typeof reply.verdict === 'string' ? reply.verdict : '';
  const reachable = typeof reply.reachable === 'string' ? reply.reachable : '';
  const reason =
    typeof reply.reason === 'string'
      ? reply.reason
      : typeof reply.detail === 'string'
        ? reply.detail
        : typeof reply.note === 'string'
          ? reply.note
          : '';
  const valid =
    reply.valid === true || reply.deliverable === true || reply.ok === true
      ? 'Address looks reachable'
      : reply.valid === false || reply.deliverable === false
        ? 'Address may bounce'
        : '';
  const head = [valid, status || verdict || reachable].filter(Boolean).join(' · ');
  if (head && reason) return `${head}. ${reason}`;
  if (head) return head;
  if (reason) return reason;
  return JSON.stringify(reply);
}

interface ContactRowProps {
  contact: HrContact;
  onOpen: (contact: HrContact) => void;
  onDraft: (contact: HrContact) => void;
}

const ContactRow = memo(function ContactRow({ contact, onOpen, onDraft }: ContactRowProps) {
  const { colors } = useTheme();
  const nameClean = contact.name.trim();
  const emailClean = contact.email.trim();
  const companyClean = contact.company.trim();
  const hasDistinctName = Boolean(
    nameClean && nameClean.toLowerCase() !== emailClean.toLowerCase()
  );
  const title = hasDistinctName ? nameClean : emailClean;
  const secondaryEmail = hasDistinctName ? emailClean : '';
  const metaParts = [
    contact.role.trim(),
    companyClean && companyClean.toLowerCase() !== title.toLowerCase() ? companyClean : '',
    contact.city.trim(),
    contact.confidence !== 'high' ? confidenceLabel(contact.confidence) : '',
  ].filter(Boolean);
  const emailed = contact.status === 'emailed';
  const showStatusChip = contact.status !== 'new';
  const a11yName = hasDistinctName ? `${title}, ${emailClean}` : title;

  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${a11yName}, ${STATUS[contact.status].label}`}
      onPress={() => onOpen(contact)}
      style={({ pressed }) => [
        styles.rowCard,
        {
          backgroundColor: pressed ? colors.surfaceRowPressed : colors.surfacePanel,
          borderTopColor: colors.specularTop,
        },
      ]}
    >
      <View style={[styles.monogram, { backgroundColor: colors.accentSoft }]}>
        <ThemedText variant="caption" strong color={colors.accentInk}>
          {initialsFor(companyClean || title)}
        </ThemedText>
      </View>

      <View style={styles.rowBody}>
        <ThemedText strong numberOfLines={1}>
          {title}
        </ThemedText>
        {secondaryEmail ? (
          <ThemedText variant="caption" tone="secondary" numberOfLines={1}>
            {secondaryEmail}
          </ThemedText>
        ) : null}
        {metaParts.length > 0 ? (
          <ThemedText variant="caption" tone="tertiary" numberOfLines={2}>
            {metaParts.join(' · ')}
          </ThemedText>
        ) : null}
        {contact.last_contacted_at ? (
          <ThemedText variant="caption" tone="tertiary" tnum>
            {`Last contacted ${formatRelativeTime(contact.last_contacted_at)}`}
          </ThemedText>
        ) : null}
        {showStatusChip ? (
          <View style={styles.rowChips}>
            <StatusChip tone={STATUS[contact.status].tone} label={STATUS[contact.status].label} />
            {contact.confidence === 'high' ? null : (
              <StatusChip label={confidenceLabel(contact.confidence)} />
            )}
          </View>
        ) : null}
      </View>

      <View style={styles.rowTrailing}>
        {emailed ? (
          <StatusChip tone="verified" label="Sent" />
        ) : contact.status !== 'suppressed' ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={`Draft email to ${contact.email}`}
            hitSlop={spacing.s1}
            onPress={(e) => {
              e.stopPropagation();
              onDraft(contact);
            }}
            style={({ pressed }) => [
              styles.iconAction,
              {
                backgroundColor: pressed ? colors.surfacePressed : colors.surfaceElevated,
              },
            ]}
          >
            <Mail size={layout.iconSm} strokeWidth={1.75} color={colors.accentInk} />
          </Pressable>
        ) : null}
      </View>
    </Pressable>
  );
});

interface BulkDraftItem {
  to: string;
  company: string;
  confidence: string;
  subject: string;
  body_preview: string;
}

interface BulkPreviewResult {
  drafts: number;
  results: BulkDraftItem[];
  note?: string;
  eligibility?: Record<string, unknown>;
}

export default function ContactsScreen() {
  const { colors, fontsLoaded } = useTheme();
  const {
    hrContacts,
    suppressContact,
    openReceipt,
    liveApi,
    syncNow,
    profile,
    resumeMeta,
  } = useAppStore();
  const hasData = useHasData();
  const isLive = useIsLive();
  const gutter = useGutter();
  const bottom = useBottomClearance();

  const [query, setQuery] = useState('');
  const deferredQuery = useDeferredValue(query);
  const [confidence, setConfidence] = useState<ConfidenceFilter>('all');
  const [shown, setShown] = useState(PAGE_SIZE);
  const [refreshing, setRefreshing] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [localAdded, setLocalAdded] = useState<HrContact[]>([]);

  // Active contact sheet
  const [selected, setSelected] = useState<HrContact | null>(null);
  const [verifying, setVerifying] = useState(false);
  const [verifyNote, setVerifyNote] = useState<string | null>(null);

  // Add contact manually sheet
  const [addOpen, setAddOpen] = useState(false);
  const [addEmail, setAddEmail] = useState('');
  const [addSourceUrl, setAddSourceUrl] = useState('');
  const [addCompany, setAddCompany] = useState('');
  const [addRole, setAddRole] = useState('');
  const [addCity, setAddCity] = useState('');
  const [addPostAsks, setAddPostAsks] = useState(false);
  const [addBusy, setAddBusy] = useState(false);
  const [addError, setAddError] = useState<string | null>(null);

  // Find contacts sheet (city/state/country/industry OR company/domain)
  const [findOpen, setFindOpen] = useState(false);
  const [findMode, setFindMode] = useState<'location' | 'company'>('location');
  const [findCity, setFindCity] = useState('');
  const [findState, setFindState] = useState('');
  const [findCountry, setFindCountry] = useState('');
  const [findIndustry, setFindIndustry] = useState('');
  const [findCompany, setFindCompany] = useState('');
  const [findDomain, setFindDomain] = useState('');
  const [findBusy, setFindBusy] = useState(false);
  const [findError, setFindError] = useState<string | null>(null);

  // Email best contacts preview sheet
  const [bulkOpen, setBulkOpen] = useState(false);
  const [bulkLimit, setBulkLimit] = useState('5');
  const [bulkBusy, setBulkBusy] = useState(false);
  const [bulkError, setBulkError] = useState<string | null>(null);
  const [bulkPreview, setBulkPreview] = useState<BulkPreviewResult | null>(null);

  // Per-row Draft email sheet
  const [draftContact, setDraftContact] = useState<HrContact | null>(null);
  const [draftSubject, setDraftSubject] = useState('');
  const [draftBody, setDraftBody] = useState('');
  const [draftAttach, setDraftAttach] = useState(true);
  const [draftError, setDraftError] = useState<string | null>(null);

  const defaultCity = useMemo(() => {
    const first = profile.preferred_locations.find((place) => !/remote/i.test(place));
    return first ? first.split(',')[0].trim() : '';
  }, [profile.preferred_locations]);

  useEffect(() => {
    if (findOpen && !findCity && !findState && !findCountry && defaultCity) {
      setFindCity(defaultCity);
    }
  }, [findOpen, findCity, findState, findCountry, defaultCity]);

  const allContacts = useMemo(() => {
    if (liveApi) return hrContacts;
    if (localAdded.length === 0) return hrContacts;
    const seen = new Set(hrContacts.map((c) => c.email.toLowerCase()));
    return [...localAdded.filter((c) => !seen.has(c.email.toLowerCase())), ...hrContacts];
  }, [hrContacts, liveApi, localAdded]);

  const counts = useMemo<Record<ConfidenceFilter, number>>(() => {
    const next: Record<ConfidenceFilter, number> = { all: allContacts.length, high: 0, medium: 0, low: 0 };
    for (const c of allContacts) {
      if (c.confidence === 'high') next.high += 1;
      else if (c.confidence === 'medium') next.medium += 1;
      else next.low += 1;
    }
    return next;
  }, [allContacts]);

  const filtered = useMemo(() => {
    const q = deferredQuery.trim().toLowerCase();
    return allContacts.filter((c) => {
      if (confidence !== 'all' && c.confidence !== confidence) return false;
      if (!q) return true;
      return (
        c.email.toLowerCase().includes(q) ||
        c.name.toLowerCase().includes(q) ||
        c.company.toLowerCase().includes(q) ||
        c.role.toLowerCase().includes(q) ||
        c.city.toLowerCase().includes(q)
      );
    });
  }, [allContacts, confidence, deferredQuery]);

  const visible = useMemo(() => filtered.slice(0, shown), [filtered, shown]);
  const remaining = Math.max(0, filtered.length - visible.length);

  const handleRefresh = useCallback(async () => {
    setRefreshing(true);
    setNotice(null);
    try {
      if (liveApi) await syncNow();
      else setNotice('Sample contacts refreshed.');
    } catch (error) {
      setNotice(errorMessage(error));
    } finally {
      setRefreshing(false);
    }
  }, [liveApi, syncNow]);

  const openContact = useCallback((contact: HrContact) => {
    setVerifyNote(null);
    setSelected(contact);
  }, []);

  const openDraftEmail = useCallback(
    (contact: HrContact) => {
      const targetRole = contact.role || profile.target_roles[0] || 'open roles';
      const companyText = contact.company ? ` at ${contact.company}` : '';
      const greeting =
        contact.name.trim() && contact.name.trim().toLowerCase() !== contact.email.trim().toLowerCase()
          ? contact.name.trim()
          : 'Hiring Team';
      setDraftError(null);
      setDraftContact(contact);
      setDraftSubject(`Application regarding ${targetRole}${companyText}`);
      setDraftBody(
        `Hi ${greeting},\n\nI am ${profile.full_name || 'a candidate'} reaching out regarding ${targetRole}${companyText}. I would love to share my profile for consideration.\n\nBest,\n${profile.full_name || ''}`.trim()
      );
      setDraftAttach(true);
    },
    [profile.full_name, profile.target_roles]
  );

  const copyEmail = useCallback(async (email: string) => {
    try {
      await Share.share({ message: email });
      setNotice(`Shared ${email}. Long-press the email above to copy directly.`);
    } catch {
      setNotice(`Select ${email} above to copy it.`);
    }
  }, []);

  const checkAddress = useCallback(
    async (email: string) => {
      setVerifying(true);
      setVerifyNote(null);
      try {
        if (!liveApi) {
          setVerifyNote('Sample build: live MX/SMTP verification runs on your connected server.');
          return;
        }
        const reply = await liveApi.verifyEmail(email);
        setVerifyNote(summarizeVerifyReply(reply));
      } catch (error) {
        setVerifyNote(errorMessage(error));
      } finally {
        setVerifying(false);
      }
    },
    [liveApi]
  );

  const suppress = useCallback(
    (target: string, isDomain: boolean) => {
      setSelected(null);
      openReceipt({
        id: `suppress_contact:${target}`,
        title: isDomain ? 'Suppress domain' : 'Suppress address',
        subtitle: 'The hub will never email this again.',
        slideLabel: 'Slide to suppress',
        fallbackButtonLabel: `Suppress ${target}`,
        verifiedTitle: 'Contact suppressed',
        tone: 'danger',
        details: [{ label: isDomain ? 'Domain' : 'Email', value: target, selectable: true }],
        warningNote: 'This adds a permanent block. It cannot be undone from the app.',
        onConfirm: async () => {
          suppressContact(target);
          return {
            status: 'verified',
            title: 'Contact suppressed',
            message: 'Confirmed by server response.',
            ctaLabel: 'Done',
          };
        },
      });
    },
    [openReceipt, suppressContact]
  );

  const submitAddContact = async () => {
    const email = addEmail.trim().toLowerCase();
    const sourceUrl = addSourceUrl.trim();
    if (!EMAIL_RE.test(email)) {
      setAddError('Enter a valid recruiter email address.');
      return;
    }
    if (!sourceUrl) {
      setAddError('Enter the public page URL where this email appeared.');
      return;
    }
    const domain = email.split('@')[1] ?? '';
    if (/^(gmail|yahoo|outlook|hotmail)\.com$/i.test(domain) && !addPostAsks) {
      setAddError('Personal mailbox addresses require confirming the post asks for resumes.');
      return;
    }
    setAddBusy(true);
    setAddError(null);
    try {
      if (!liveApi) {
        const added: HrContact = {
          id: Date.now() % 1_000_000,
          name: addCompany.trim(),
          email,
          company: addCompany.trim(),
          role: addRole.trim() || 'Hiring post',
          city: addCity.trim(),
          confidence: addPostAsks ? 'high' : 'medium',
          status: 'new',
          source_url: sourceUrl,
        };
        setLocalAdded((prev) => [added, ...prev]);
        setNotice(`Added ${email} (sample data).`);
      } else {
        const reply = await liveApi.addHrContact({
          email,
          source_url: sourceUrl,
          role: addRole.trim() || undefined,
          company: addCompany.trim() || undefined,
          city: addCity.trim() || undefined,
          post_asks_for_resume: addPostAsks,
        });
        if (typeof reply?.error === 'string' && reply.error.trim()) {
          setAddError(reply.error.trim());
          return;
        }
        setNotice(
          reply?.stored === false
            ? `${email} was already in your contact list.`
            : `Saved ${email} (${String(reply?.confidence ?? 'medium')} confidence).`
        );
        await syncNow();
      }
      setAddEmail('');
      setAddSourceUrl('');
      setAddCompany('');
      setAddRole('');
      setAddCity('');
      setAddPostAsks(false);
      setAddOpen(false);
    } catch (error) {
      setAddError(errorMessage(error));
    } finally {
      setAddBusy(false);
    }
  };

  const submitFind = async () => {
    setFindError(null);
    if (findMode === 'location') {
      const city = findCity.trim();
      const state = findState.trim();
      const country = findCountry.trim();
      if (!city && !state && !country) {
        setFindError('Enter at least one location: city, state, or country.');
        return;
      }
      const label = [city, state, country].filter(Boolean).join(', ');
      setFindBusy(true);
      try {
        if (!liveApi) {
          setNotice(`Sample build: HR email search requested for ${label}.`);
        } else {
          const reply = await liveApi.callTool('find_hr_emails', {
            city,
            state,
            country,
            industry: findIndustry.trim(),
          });
          if (typeof reply?.error === 'string' && reply.error.trim()) {
            setFindError(reply.error.trim());
            return;
          }
          setNotice(
            typeof reply?.run_id === 'string'
              ? `HR email search started for ${label}. Track progress in Runs.`
              : `HR email search finished for ${label}.`
          );
          await syncNow();
        }
        setFindOpen(false);
      } catch (error) {
        setFindError(errorMessage(error));
      } finally {
        setFindBusy(false);
      }
      return;
    }

    const company = findCompany.trim();
    const domain = findDomain.trim();
    if (!company && !domain) {
      setFindError('Enter a company name or domain.');
      return;
    }
    setFindBusy(true);
    try {
      if (!liveApi) {
        setNotice(`Sample build: company email lookup requested for ${company || domain}.`);
      } else {
        const reply = await liveApi.callTool('find_company_emails', {
          ...(company ? { company } : {}),
          ...(domain ? { domain } : {}),
        });
        if (typeof reply?.error === 'string' && reply.error.trim()) {
          setFindError(reply.error.trim());
          return;
        }
        setNotice(
          typeof reply?.run_id === 'string'
            ? `Company email search started for ${company || domain}. See Runs.`
            : `Company email search finished for ${company || domain}.`
        );
        await syncNow();
      }
      setFindOpen(false);
    } catch (error) {
      setFindError(errorMessage(error));
    } finally {
      setFindBusy(false);
    }
  };

  const runBulkPreview = async () => {
    const parsedLimit = Number(bulkLimit);
    if (!Number.isInteger(parsedLimit) || parsedLimit < 1 || parsedLimit > 100) {
      setBulkError('Enter a whole number from 1 to 100.');
      return;
    }
    setBulkBusy(true);
    setBulkError(null);
    try {
      if (!liveApi) {
        const candidates = allContacts
          .filter((c) => c.status !== 'suppressed' && c.status !== 'bounced' && c.status !== 'emailed')
          .slice(0, parsedLimit);
        setBulkPreview({
          drafts: candidates.length,
          note: 'Sample preview. Nothing was sent.',
          results: candidates.map((c) => ({
            to: c.email,
            company: c.company,
            confidence: c.confidence,
            subject: `Interest in ${c.role || profile.target_roles[0] || 'engineering roles'} at ${c.company || 'your team'}`,
            body_preview: `Hi ${c.name || 'Hiring Team'}, I am ${profile.full_name || 'a candidate'} reaching out with my resume attached.`,
          })),
        });
        return;
      }
      const reply = await liveApi.sendHrEmails({ dry_run: true, limit: parsedLimit });
      if (typeof reply?.error === 'string' && reply.error.trim()) {
        setBulkError(reply.error.trim());
        return;
      }
      const rawResults = Array.isArray(reply?.results) ? reply.results : [];
      const results: BulkDraftItem[] = rawResults.map((item) => {
        const row = (item ?? {}) as Record<string, unknown>;
        return {
          to: String(row.to ?? ''),
          company: String(row.company ?? ''),
          confidence: String(row.confidence ?? ''),
          subject: String(row.subject ?? ''),
          body_preview: String(row.body_preview ?? ''),
        };
      });
      setBulkPreview({
        drafts: typeof reply?.drafts === 'number' ? reply.drafts : results.length,
        results,
        note: typeof reply?.note === 'string' ? reply.note : undefined,
        eligibility:
          reply?.eligibility && typeof reply.eligibility === 'object'
            ? (reply.eligibility as Record<string, unknown>)
            : undefined,
      });
    } catch (error) {
      setBulkError(errorMessage(error));
    } finally {
      setBulkBusy(false);
    }
  };

  const confirmBulkSend = () => {
    const parsedLimit = Math.min(100, Math.max(1, Number(bulkLimit) || 5));
    setBulkOpen(false);
    openReceipt({
      id: `run-send_hr_emails-${generateIdempotencyKey()}`,
      title: `Email up to ${parsedLimit} best contacts`,
      subtitle: isLive
        ? 'Emails leave your connected Gmail with your resume attached and cannot be recalled.'
        : 'Practice run. No emails are sent.',
      slideLabel: 'Slide to send emails',
      fallbackButtonLabel: `Send up to ${parsedLimit} emails`,
      verifiedTitle: 'HR email run started',
      tone: 'accent',
      payload: {
        tool: 'send_hr_emails',
        args: { dry_run: !isLive, limit: parsedLimit },
      },
      details: [
        { label: 'Limit', value: String(parsedLimit), tnum: true },
        { label: 'Resume attached', value: resumeMeta.filename || 'Active resume' },
        { label: 'Mode', value: isLive ? 'Live send' : 'Practice', tone: isLive ? 'danger' : 'default' },
      ],
      warningNote: 'Daily caps and one email per company are enforced on the server.',
      onConfirm: async () => ({
        status: 'queued',
        title: 'Queued — waiting for proof',
        message: isLive
          ? 'Follow this email batch in Runs.'
          : 'Practice run queued. No emails are sent.',
        ctaLabel: 'Done',
      }),
    });
  };

  const confirmDraftEmail = () => {
    if (!draftContact) return;
    if (!draftSubject.trim()) {
      setDraftError('Add a subject line.');
      return;
    }
    if (!draftBody.trim()) {
      setDraftError('Write your email message.');
      return;
    }
    const target = draftContact;
    setDraftContact(null);
    openReceipt({
      id: `run-send_email-${generateIdempotencyKey()}`,
      title: `Send email to ${target.company || target.email}`,
      subtitle: isLive
        ? 'This email leaves your Gmail and cannot be recalled.'
        : 'Practice run. No email is sent.',
      slideLabel: 'Slide to send email',
      fallbackButtonLabel: `Send email to ${target.email}`,
      verifiedTitle: 'Email sent',
      tone: 'accent',
      payload: {
        tool: 'send_email',
        args: {
          to: target.email,
          subject: draftSubject.trim(),
          body: draftBody.trim(),
          attach_resume: draftAttach,
          dry_run: !isLive,
        },
      },
      details: [
        { label: 'To', value: target.email, selectable: true },
        { label: 'Subject', value: draftSubject.trim() },
        { label: 'Message', value: draftBody.trim() },
        { label: 'Resume attached', value: draftAttach ? resumeMeta.filename || 'Yes' : 'No' },
        { label: 'Mode', value: isLive ? 'Live send' : 'Practice', tone: isLive ? 'danger' : 'default' },
      ],
      warningNote: 'Double-check recipient, role, and message details before sending.',
      onConfirm: async () => ({
        status: 'verified',
        title: isLive ? 'Email sent' : 'Preview recorded',
        message: isLive ? 'Confirmed by server response.' : 'Practice run. No email was sent.',
        ctaLabel: 'Done',
      }),
    });
  };

  const renderItem = useCallback(
    ({ item }: { item: HrContact }) => (
      <View style={gutter}>
        <ContactRow contact={item} onOpen={openContact} onDraft={openDraftEmail} />
      </View>
    ),
    [gutter, openContact, openDraftEmail]
  );

  const listHeader = (
    <View style={[gutter, styles.headerBody]}>
      <DataGate emptyTitle="No contacts yet" emptyMessage="Find recruiter emails to start.">
        <View style={styles.searchWrap}>
          <View
            style={[
              styles.searchBox,
              {
                backgroundColor: colors.canvasSunken,
                borderColor: colors.borderStrong,
              },
            ]}
          >
            <Search size={layout.iconSm} strokeWidth={1.75} color={colors.inkTertiary} />
            <TextInput
              accessibilityLabel="Search contacts"
              placeholder="Email, company, role or city"
              placeholderTextColor={colors.inkTertiary}
              value={query}
              onChangeText={(value) => {
                setQuery(value);
                setShown(PAGE_SIZE);
              }}
              returnKeyType="search"
              style={[
                textVariants.body,
                !fontsLoaded && styles.systemFont,
                styles.searchInput,
                { color: colors.inkPrimary },
              ]}
            />
            {query ? (
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="Clear contact search"
                hitSlop={spacing.s1}
                onPress={() => {
                  setQuery('');
                  setShown(PAGE_SIZE);
                }}
              >
                <X size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
              </Pressable>
            ) : null}
          </View>
        </View>

        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={styles.chipScroll}
          keyboardShouldPersistTaps="handled"
        >
          {CONFIDENCE_OPTIONS.map(({ value, label }) => {
            const active = confidence === value;
            return (
              <Pressable
                key={value}
                accessibilityRole="button"
                accessibilityState={{ selected: active }}
                accessibilityLabel={`${label}, ${counts[value]}`}
                onPress={() => {
                  hapticSelection();
                  setConfidence(value);
                  setShown(PAGE_SIZE);
                }}
                style={({ pressed }) => [
                  styles.filterChip,
                  {
                    borderColor: active ? colors.accent : colors.borderStrong,
                    backgroundColor: active
                      ? colors.accentSoft
                      : pressed
                        ? colors.surfaceRowPressed
                        : 'transparent',
                  },
                ]}
              >
                <ThemedText
                  variant="caption"
                  strong={active}
                  color={active ? colors.accentInk : colors.inkSecondary}
                  tnum
                >
                  {`${label} (${counts[value]})`}
                </ThemedText>
              </Pressable>
            );
          })}
        </ScrollView>

        <View style={styles.actionPair}>
          <ActionButton
            label="Find more"
            variant="secondary"
            icon={Search}
            style={styles.flex}
            onPress={() => {
              setFindError(null);
              setFindOpen(true);
            }}
          />
          <ActionButton
            label="Email best"
            icon={Send}
            style={styles.flex}
            onPress={() => {
              setBulkError(null);
              setBulkPreview(null);
              setBulkOpen(true);
            }}
          />
        </View>

        {notice ? (
          <ThemedText variant="caption" tone="secondary" accessibilityLiveRegion="polite">
            {notice}
          </ThemedText>
        ) : null}
      </DataGate>
    </View>
  );

  const listFooter =
    hasData && remaining > 0 ? (
      <View style={[gutter, styles.footer]}>
        <ActionButton
          label={`Show more (${remaining} left)`}
          variant="secondary"
          onPress={() => setShown((prev) => prev + PAGE_SIZE)}
        />
      </View>
    ) : null;

  return (
    <View style={[styles.fill, { backgroundColor: colors.canvas }]}>
      <HeroHeader
        title="HR contacts"
        onBack={goBack}
        trailing={
          <View style={styles.headerActions}>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Add contact manually"
              hitSlop={spacing.s1}
              onPress={() => {
                setAddError(null);
                setAddOpen(true);
              }}
              style={({ pressed }) => [
                styles.headerIcon,
                { backgroundColor: pressed ? colors.surfacePressed : colors.surfaceElevated },
              ]}
            >
              <Plus size={layout.iconSm} strokeWidth={1.75} color={colors.inkPrimary} />
            </Pressable>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Refresh contacts"
              hitSlop={spacing.s1}
              onPress={() => void handleRefresh()}
              style={({ pressed }) => [
                styles.headerIcon,
                { backgroundColor: pressed ? colors.surfacePressed : colors.surfaceElevated },
              ]}
            >
              <RefreshCw size={layout.iconSm} strokeWidth={1.75} color={colors.inkPrimary} />
            </Pressable>
          </View>
        }
      />

      <FlashList
        data={hasData ? visible : []}
        keyExtractor={(contact) => String(contact.id)}
        estimatedItemSize={108}
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={{ paddingBottom: bottom }}
        ItemSeparatorComponent={Separator}
        ListHeaderComponent={listHeader}
        ListFooterComponent={listFooter}
        renderItem={renderItem}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={() => void handleRefresh()}
            tintColor={colors.accent}
            colors={[colors.accent]}
          />
        }
        ListEmptyComponent={
          hasData ? (
            <View style={gutter}>
              {deferredQuery.trim() || confidence !== 'all' ? (
                <StateView
                  state="empty"
                  title="No contacts match"
                  message="Try fewer letters or show all contacts."
                  actionLabel="Show all"
                  onAction={() => {
                    setQuery('');
                    setConfidence('all');
                    setShown(PAGE_SIZE);
                  }}
                />
              ) : (
                <StateView
                  state="empty"
                  title="No HR contacts yet"
                  message="Look for recruiter and HR emails by city, state, country, or company."
                  actionLabel="Find contacts"
                  onAction={() => {
                    setFindError(null);
                    setFindOpen(true);
                  }}
                />
              )}
            </View>
          ) : null
        }
      />

      <StatusBarScrim tone="panel" />

      {/* Contact detail & actions sheet */}
      <RecessedBottomSheet visible={selected !== null} onClose={() => setSelected(null)}>
        {selected
          ? (() => {
              const selectedName = selected.name.trim();
              const selectedEmail = selected.email.trim();
              const selectedCompany = selected.company.trim();
              const selectedTitle =
                selectedName && selectedName.toLowerCase() !== selectedEmail.toLowerCase()
                  ? selectedName
                  : selectedCompany || selectedEmail;
              const showSelectedEmail =
                selectedTitle.toLowerCase() !== selectedEmail.toLowerCase();
              const selectedMeta = [
                selected.role.trim(),
                selectedCompany && selectedCompany.toLowerCase() !== selectedTitle.toLowerCase()
                  ? selectedCompany
                  : '',
                selected.city.trim(),
              ].filter(Boolean);
              return (
          <View style={styles.sheetStack}>
            <View style={styles.tight}>
              <ThemedText variant="title" accessibilityRole="header">
                {selectedTitle}
              </ThemedText>
              {showSelectedEmail ? (
                <ThemedText tone="secondary" selectable>
                  {selectedEmail}
                </ThemedText>
              ) : null}
              {selectedMeta.length > 0 ? (
                <ThemedText variant="caption" tone="tertiary">
                  {selectedMeta.join(' · ')}
                </ThemedText>
              ) : null}
            </View>

            <View style={styles.rowChips}>
              <StatusChip tone={STATUS[selected.status].tone} label={STATUS[selected.status].label} />
              <StatusChip label={confidenceLabel(selected.confidence)} />
            </View>

            {selected.source_url ? (
              <ThemedText variant="caption" tone="tertiary" selectable>
                {`Source: ${selected.source_url}`}
              </ThemedText>
            ) : null}

            <ActionButton
              label={selected.status === 'emailed' ? 'Draft another email' : 'Draft email'}
              icon={Mail}
              disabled={selected.status === 'suppressed'}
              onPress={() => {
                const target = selected;
                setSelected(null);
                openDraftEmail(target);
              }}
            />

            <HairlineGroup>
              <HairlineRow
                icon={Share2}
                title="Copy / share email address"
                subtitle="Share sheet or long-press the address above."
                onPress={() => void copyEmail(selected.email)}
              />
              <HairlineRow
                icon={ShieldCheck}
                title={verifying ? 'Checking address…' : 'Check address works'}
                subtitle="Confidence is about the match, not the mailbox."
                disabled={verifying}
                onPress={() => void checkAddress(selected.email)}
              />
              {selected.status !== 'suppressed' ? (
                <>
                  <HairlineRow
                    icon={Ban}
                    title="Never email again"
                    subtitle={selected.email}
                    destructive
                    onPress={() => suppress(selected.email, false)}
                  />
                  {selected.email.includes('@') ? (
                    <HairlineRow
                      icon={Ban}
                      title="Suppress domain"
                      subtitle={selected.email.slice(selected.email.indexOf('@') + 1)}
                      destructive
                      onPress={() =>
                        suppress(selected.email.slice(selected.email.indexOf('@') + 1), true)
                      }
                    />
                  ) : null}
                </>
              ) : null}
            </HairlineGroup>

            {verifyNote ? (
              <Panel>
                <ThemedText variant="caption" tone="secondary" selectable accessibilityLiveRegion="polite">
                  {verifyNote}
                </ThemedText>
              </Panel>
            ) : null}
          </View>
              );
            })()
          : null}
      </RecessedBottomSheet>

      {/* Add contact manually sheet */}
      <RecessedBottomSheet visible={addOpen} onClose={() => setAddOpen(false)} locked={addBusy}>
        <View style={styles.sheetStack}>
          <ThemedText variant="title" accessibilityRole="header">
            Add contact manually
          </ThemedText>
          <ThemedText variant="caption" tone="secondary">
            Store a recruiter or HR email with the public URL where it appeared.
          </ThemedText>
          <TextField
            label="Email address"
            placeholder="recruiter@company.com"
            keyboardType="email-address"
            autoCapitalize="none"
            value={addEmail}
            onChangeText={setAddEmail}
          />
          <TextField
            label="Source URL"
            placeholder="https://company.com/careers"
            keyboardType="url"
            autoCapitalize="none"
            value={addSourceUrl}
            onChangeText={setAddSourceUrl}
          />
          <TextField label="Company" value={addCompany} onChangeText={setAddCompany} />
          <TextField label="Role" placeholder="Technical Recruiter" value={addRole} onChangeText={setAddRole} />
          <TextField label="City" value={addCity} onChangeText={setAddCity} />
          <HairlineGroup>
            <HairlineRow
              title="Post asks for resumes"
              subtitle="Required for personal mailboxes like Gmail or Outlook."
              trailing={
                <Switch
                  accessibilityLabel="Post asks for resumes"
                  value={addPostAsks}
                  onValueChange={setAddPostAsks}
                  trackColor={{ true: colors.accent, false: colors.borderStrong }}
                  thumbColor={colors.surface}
                />
              }
            />
          </HairlineGroup>
          {addError ? (
            <ThemedText variant="caption" tone="danger" selectable accessibilityLiveRegion="polite">
              {addError}
            </ThemedText>
          ) : null}
          <ActionButton
            label="Save contact"
            loading={addBusy}
            disabled={addBusy}
            onPress={() => void submitAddContact()}
          />
        </View>
      </RecessedBottomSheet>

      {/* Find HR or company emails sheet */}
      <RecessedBottomSheet visible={findOpen} onClose={() => setFindOpen(false)} locked={findBusy}>
        <View style={styles.sheetStack}>
          <ThemedText variant="title" accessibilityRole="header">
            Find contacts
          </ThemedText>
          <ScrollView
            horizontal
            showsHorizontalScrollIndicator={false}
            contentContainerStyle={styles.chipScroll}
            keyboardShouldPersistTaps="handled"
          >
            {(
              [
                { value: 'location', label: 'By location' },
                { value: 'company', label: 'By company' },
              ] as const
            ).map((option) => {
              const active = findMode === option.value;
              return (
                <Pressable
                  key={option.value}
                  accessibilityRole="tab"
                  accessibilityState={{ selected: active }}
                  onPress={() => {
                    hapticSelection();
                    setFindMode(option.value);
                    setFindError(null);
                  }}
                  style={[
                    styles.filterChip,
                    {
                      borderColor: active ? colors.accent : colors.borderStrong,
                      backgroundColor: active ? colors.accentSoft : 'transparent',
                    },
                  ]}
                >
                  <ThemedText
                    variant="caption"
                    strong={active}
                    color={active ? colors.accentInk : colors.inkSecondary}
                  >
                    {option.label}
                  </ThemedText>
                </Pressable>
              );
            })}
          </ScrollView>

          {findMode === 'location' ? (
            <View style={styles.sheetStack}>
              <TextField label="City" placeholder="e.g. Bengaluru" value={findCity} onChangeText={setFindCity} />
              <TextField label="State" placeholder="Optional" value={findState} onChangeText={setFindState} />
              <TextField label="Country" placeholder="e.g. India" value={findCountry} onChangeText={setFindCountry} />
              <TextField
                label="Industry"
                placeholder="Leave blank for all industries"
                value={findIndustry}
                onChangeText={setFindIndustry}
              />
            </View>
          ) : (
            <View style={styles.sheetStack}>
              <TextField
                label="Company name"
                placeholder="e.g. Northwind Cloud"
                value={findCompany}
                onChangeText={setFindCompany}
              />
              <TextField
                label="Domain"
                placeholder="e.g. northwind.com"
                autoCapitalize="none"
                value={findDomain}
                onChangeText={setFindDomain}
              />
            </View>
          )}

          {findError ? (
            <ThemedText variant="caption" tone="danger" selectable accessibilityLiveRegion="polite">
              {findError}
            </ThemedText>
          ) : null}

          <ActionButton
            label={findMode === 'location' ? 'Search HR emails' : 'Search company emails'}
            loading={findBusy}
            disabled={findBusy}
            onPress={() => void submitFind()}
          />
          {findMode === 'company' ? (
            <ActionButton
              label="Open full tool options"
              variant="quiet"
              onPress={() => {
                setFindOpen(false);
                router.push(asHref('/(tabs)/agent/tool/find_company_emails'));
              }}
            />
          ) : null}
        </View>
      </RecessedBottomSheet>

      {/* Email best contacts preview sheet */}
      <RecessedBottomSheet visible={bulkOpen} onClose={() => setBulkOpen(false)} locked={bulkBusy}>
        <View style={styles.sheetStack}>
          <ThemedText variant="title" accessibilityRole="header">
            Email best contacts
          </ThemedText>
          <ThemedText variant="caption" tone="secondary">
            Preview drafts first. Daily caps and one email per company are always enforced.
          </ThemedText>
          <TextField
            label="Maximum contacts"
            keyboardType="number-pad"
            value={bulkLimit}
            onChangeText={setBulkLimit}
          />
          {bulkError ? (
            <ThemedText variant="caption" tone="danger" selectable accessibilityLiveRegion="polite">
              {bulkError}
            </ThemedText>
          ) : null}
          <ActionButton
            label="Preview drafts"
            variant="secondary"
            loading={bulkBusy}
            disabled={bulkBusy}
            onPress={() => void runBulkPreview()}
          />

          {bulkPreview ? (
            <View style={styles.sheetStack}>
              <ThemedText strong tnum>
                {`${bulkPreview.drafts} ${bulkPreview.drafts === 1 ? 'draft' : 'drafts'} ready (nothing sent)`}
              </ThemedText>
              {bulkPreview.note ? (
                <ThemedText variant="caption" tone="secondary">
                  {bulkPreview.note}
                </ThemedText>
              ) : null}
              {bulkPreview.results.map((item, idx) => (
                <Panel key={`${item.to}-${idx}`}>
                  <ThemedText variant="caption" strong selectable>
                    {`${item.to}${item.company ? ` · ${item.company}` : ''}`}
                  </ThemedText>
                  <ThemedText variant="caption" tone="secondary">
                    {item.subject}
                  </ThemedText>
                  <ThemedText variant="caption" tone="tertiary" numberOfLines={4}>
                    {item.body_preview}
                  </ThemedText>
                </Panel>
              ))}
              {bulkPreview.results.length > 0 ? (
                <ActionButton
                  label={isLive ? 'Review & send batch' : 'Queue practice batch'}
                  icon={Send}
                  onPress={confirmBulkSend}
                />
              ) : null}
            </View>
          ) : null}
        </View>
      </RecessedBottomSheet>

      {/* Per-row Draft email sheet */}
      <RecessedBottomSheet visible={draftContact !== null} onClose={() => setDraftContact(null)}>
        {draftContact ? (
          <View style={styles.sheetStack}>
            <View style={styles.tight}>
              <ThemedText variant="title" accessibilityRole="header">
                Draft email
              </ThemedText>
              <ThemedText variant="caption" tone="secondary" selectable>
                {`To: ${draftContact.email}`}
              </ThemedText>
            </View>
            <TextField label="Subject" value={draftSubject} onChangeText={setDraftSubject} />
            <TextField label="Message" multiline value={draftBody} onChangeText={setDraftBody} />
            <HairlineGroup>
              <HairlineRow
                title="Attach resume"
                subtitle={resumeMeta.filename || 'Active resume PDF'}
                trailing={
                  <Switch
                    accessibilityLabel="Attach resume"
                    value={draftAttach}
                    onValueChange={setDraftAttach}
                    trackColor={{ true: colors.accent, false: colors.borderStrong }}
                    thumbColor={colors.surface}
                  />
                }
              />
            </HairlineGroup>
            {draftError ? (
              <ThemedText variant="caption" tone="danger" accessibilityLiveRegion="polite">
                {draftError}
              </ThemedText>
            ) : null}
            <ActionButton
              label={isLive ? 'Review & send' : 'Preview send receipt'}
              icon={Send}
              onPress={confirmDraftEmail}
            />
            <ActionButton
              label="Open send_email tool"
              variant="quiet"
              onPress={() => {
                setDraftContact(null);
                router.push(asHref('/(tabs)/agent/tool/send_email'));
              }}
            />
          </View>
        ) : null}
      </RecessedBottomSheet>
    </View>
  );
}

function Separator() {
  return <View style={styles.separator} />;
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  flex: { flex: 1 },
  tight: { gap: spacing.micro },
  headerActions: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 },
  headerIcon: {
    width: layout.minTouchTarget,
    height: layout.minTouchTarget,
    borderRadius: radius.full,
    alignItems: 'center',
    justifyContent: 'center',
  },
  headerBody: {
    paddingTop: spacing.s1,
    paddingBottom: spacing.s1,
    gap: spacing.s1,
  },
  searchWrap: { gap: spacing.micro },
  searchBox: {
    minHeight: layout.minTouchTarget,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    borderWidth: 1,
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: spacing.s2,
    gap: spacing.s1,
  },
  searchInput: {
    flex: 1,
    minHeight: layout.minTouchTarget,
    paddingVertical: spacing.s1,
  },
  systemFont: { fontFamily: undefined },
  chipScroll: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
    paddingEnd: spacing.s2,
  },
  filterChip: {
    minHeight: layout.pillVisualHeight,
    paddingHorizontal: spacing.s2,
    borderRadius: radius.full,
    borderWidth: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  actionPair: { flexDirection: 'row', gap: spacing.s1 },
  rowCard: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.s2,
    paddingHorizontal: spacing.s2,
    paddingVertical: spacing.s1 + spacing.micro,
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderTopWidth: StyleSheet.hairlineWidth,
  },
  monogram: {
    width: spacing.s5,
    height: spacing.s5,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    alignItems: 'center',
    justifyContent: 'center',
  },
  rowBody: { flex: 1, minWidth: 0, gap: spacing.micro },
  rowChips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1, paddingTop: spacing.micro },
  rowTrailing: { alignSelf: 'center' },
  iconAction: {
    width: layout.minTouchTarget,
    height: layout.minTouchTarget,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    alignItems: 'center',
    justifyContent: 'center',
  },
  separator: { height: spacing.s1 },
  footer: { paddingTop: spacing.s2 },
  sheetStack: { gap: spacing.s2 },
});
