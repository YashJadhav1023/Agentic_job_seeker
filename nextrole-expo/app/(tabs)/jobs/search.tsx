import { router, useLocalSearchParams } from 'expo-router';
import {
  AlertTriangle,
  Briefcase,
  Check,
  ExternalLink,
  Globe,
  Mail,
  MapPin,
  MessageCircle,
  Newspaper,
  Plus,
  Search,
  Send,
  ShieldCheck,
  Square,
  SquareCheck,
  UserPlus,
  Users,
  X,
  Zap,
  type LucideIcon,
} from 'lucide-react-native';
import React, { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActivityIndicator,
  AppState,
  Linking,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Switch,
  TextInput,
  View,
  type TextInputProps,
} from 'react-native';
import { KeyboardAwareScrollView } from 'react-native-keyboard-controller';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { canApply, mapJob } from '@/api/mappers';
import {
  ActionButton,
  asHref,
  HairlineGroup,
  HairlineRow,
  HeroHeader,
  MatchBadge,
  RecessedBottomSheet,
  runDetailHref,
  StateView,
  StatusBarScrim,
  StatusChip,
  ThemedText,
  useBottomClearance,
  type StatusTone,
} from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { BORDER_CURVE, layout, radius, spacing, textVariants, useTheme } from '@/theme';
import type { HrContact, Job, WhatsAppStatus } from '@/types';
import { formatRelativeTime, hapticSelection, platformLabel } from '@/utils';

import { goBack, Panel } from '../home/_layout';

type SearchMode = 'boards' | 'career' | 'posts' | 'hr';
type SearchPhase = 'form' | 'searching' | 'results';

type BoardId = 'linkedin' | 'indeed' | 'naukri' | 'feeds' | 'google' | 'glassdoor' | 'career';

interface BoardDef {
  id: BoardId;
  label: string;
  subtitle?: string;
}

const BOARDS: ReadonlyArray<BoardDef> = [
  { id: 'linkedin', label: 'LinkedIn' },
  { id: 'indeed', label: 'Indeed' },
  { id: 'naukri', label: 'Naukri' },
  { id: 'feeds', label: 'Free Feeds' },
  { id: 'google', label: 'Google Jobs', subtitle: 'Needs a key, add it in Settings' },
  { id: 'glassdoor', label: 'Glassdoor', subtitle: 'Needs a key, add it in Settings' },
  { id: 'career', label: 'Company sites', subtitle: 'Jobs on company career pages' },
];

const DEFAULT_BOARDS: readonly BoardId[] = ['linkedin', 'indeed', 'naukri', 'feeds'];
const MAX_CAREER_LINKS = 10;
const MAX_SELECT_JOBS = 100;
const POLL_INTERVAL_MS = 4000;

const MODES: ReadonlyArray<{ value: SearchMode; label: string; icon: LucideIcon }> = [
  { value: 'boards', label: 'Boards', icon: Globe },
  { value: 'career', label: 'Career', icon: Briefcase },
  { value: 'posts', label: 'Hiring posts', icon: Newspaper },
  { value: 'hr', label: 'HR emails', icon: Mail },
];

const NO_BOARDS_ERROR = 'Choose at least one job board.';
const TOO_MANY_LINKS_ERROR = `Add ${MAX_CAREER_LINKS} links or fewer.`;

const DOMAIN_RE = /^[^\s/]+\.[a-z]{2,}$/i;
const CAREER_URL_RE = /^(https?:\/\/)?[^\s/]+\.[a-z]{2,}(\/\S*)?$/i;

interface SearchResultItem {
  job: Job;
  raw: Record<string, unknown>;
}

interface ApplicationLaunchParsed {
  acceptedIds: Set<number>;
  skipped: Array<{ job_id?: number; reason: string }>;
  jobRunIds: Map<number, string>;
  runIds: string[];
}

interface HiringPostItem {
  key: string;
  title: string;
  company: string;
  author: string;
  location?: string;
  snippet: string;
  url?: string;
  links: string[];
  emails: string[];
  postedAt?: string;
  applyStatus?: string;
  applyReason?: string;
  emailStatus?: string;
  jobId?: number;
  applicationRunId?: string;
}

interface LiveWhatsAppExtra {
  loading: boolean;
  error: boolean;
  configured?: boolean;
  linked?: boolean;
  gatewayError?: string;
}

function parseMode(raw?: string): SearchMode {
  switch ((raw ?? '').toLowerCase()) {
    case 'career':
      return 'career';
    case 'posts':
      return 'posts';
    case 'hr':
      return 'hr';
    default:
      return 'boards';
  }
}

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function strOf(value: unknown, fallback = ''): string {
  return typeof value === 'string' ? value.trim() : typeof value === 'number' ? String(value) : fallback;
}

function splitCsv(raw: string): string[] {
  return raw
    .split(',')
    .map((part) => part.trim())
    .filter(Boolean);
}

function parseCareerUrls(raw: string): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const piece of raw.split(/[\s,;]+/)) {
    const cleaned = piece.trim();
    if (!cleaned) continue;
    const key = cleaned.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(cleaned);
  }
  return out;
}

function boardName(site: string): string {
  const key = site.toLowerCase();
  return BOARDS.find((b) => b.id === key)?.label ?? site;
}

function whatsappGatewayMessage(gatewayError: string): string {
  const err = gatewayError.toLowerCase();
  return err.includes('not activated') || err.includes('503') || err.includes('license')
    ? "WhatsApp messaging isn't activated yet. Finish the one-time license registration on your server, then link your number."
    : 'WhatsApp is temporarily unavailable. Check your server connection and try again.';
}

function isSafeWebUrl(url?: string): url is string {
  if (!url) return false;
  return /^https?:\/\/\S+$/i.test(url.trim());
}

function canSelectResult(item: SearchResultItem): boolean {
  const status = item.job.status;
  if (status === 'running' || status === 'queued' || status === 'applied' || status === 'already_applied') {
    return false;
  }
  if (item.job.active_run_id || item.job.submission_confirmed === true) return false;
  return true;
}

function canApplyResult(item: SearchResultItem): boolean {
  return canApply(item.job);
}

function parseApplicationLaunch(
  payload: unknown,
  requested: number[],
  failed = false
): ApplicationLaunchParsed {
  const data = asRecord(payload);
  const rawSkipped = Array.isArray(data.skipped) ? data.skipped : [];
  const skipped = rawSkipped
    .filter((entry): entry is Record<string, unknown> => typeof entry === 'object' && entry !== null)
    .map((entry) => {
      const parsedId = Number(entry.job_id);
      return {
        job_id: Number.isFinite(parsedId) && parsedId > 0 ? parsedId : undefined,
        reason: strOf(entry.reason, 'Needs review'),
      };
    });
  const skippedIds = new Set<number>();
  for (const s of skipped) {
    if (s.job_id !== undefined) skippedIds.add(s.job_id);
  }
  const requestedSet = new Set(requested);
  const accepted = new Set<number>();
  if (!failed) {
    if (Array.isArray(data.routes)) {
      for (const route of data.routes) {
        const rid = Number(asRecord(route).job_id);
        if (Number.isFinite(rid) && requestedSet.has(rid)) accepted.add(rid);
      }
    } else if (Array.isArray(data.done)) {
      for (const doneId of data.done) {
        const rid = Number(doneId);
        if (Number.isFinite(rid) && requestedSet.has(rid)) accepted.add(rid);
      }
    } else {
      for (const rid of requestedSet) accepted.add(rid);
    }
  }
  for (const sid of skippedIds) accepted.delete(sid);

  const fallbackRunId = strOf(data.run_id);
  const jobRunIds = new Map<number, string>();
  const runIds: string[] = [];
  const seenRuns = new Set<string>();
  const addRun = (raw: unknown) => {
    const rid = strOf(raw);
    if (rid && !seenRuns.has(rid)) {
      seenRuns.add(rid);
      runIds.push(rid);
    }
  };

  if (!failed) {
    const rawJobRuns = asRecord(data.job_run_ids);
    for (const [k, v] of Object.entries(rawJobRuns)) {
      const jid = Number(k);
      const rid = strOf(v);
      if (Number.isFinite(jid) && rid && accepted.has(jid)) {
        jobRunIds.set(jid, rid);
      }
    }
    const serverRuns = new Set<string>();
    if (fallbackRunId) serverRuns.add(fallbackRunId);
    if (Array.isArray(data.run_ids)) {
      for (const item of data.run_ids) {
        const rid = strOf(item);
        if (rid) serverRuns.add(rid);
      }
    }
    if (Array.isArray(data.lanes)) {
      for (const lane of data.lanes) {
        const rid = strOf(asRecord(lane).run_id);
        if (rid) serverRuns.add(rid);
      }
    }
    for (const val of Object.values(rawJobRuns)) {
      const rid = strOf(val);
      if (rid) serverRuns.add(rid);
    }
    if (fallbackRunId && serverRuns.size === 1) {
      for (const jid of accepted) {
        if (!jobRunIds.has(jid)) jobRunIds.set(jid, fallbackRunId);
      }
    }
    if (Array.isArray(data.run_ids)) data.run_ids.forEach(addRun);
    if (Array.isArray(data.lanes)) data.lanes.forEach((lane) => addRun(asRecord(lane).run_id));
    Object.values(rawJobRuns).forEach(addRun);
    addRun(fallbackRunId);
  }

  return { acceptedIds: accepted, skipped, jobRunIds, runIds };
}

function parseProviderFailures(
  data: Record<string, unknown>,
  alreadyRecorded: boolean,
  retryUntilMap: Map<string, number>,
  nowMs: number
): string {
  const outcomes = data.provider_outcomes;
  if (!Array.isArray(outcomes)) return '';
  const messages = new Set<string>();
  const finishedParsed = Date.parse(strOf(data.finished));
  const responseTimeMs = alreadyRecorded
    ? null
    : Number.isFinite(finishedParsed)
      ? finishedParsed
      : nowMs;

  for (const rawOutcome of outcomes) {
    const outcome = asRecord(rawOutcome);
    const status = strOf(outcome.status).toLowerCase();
    if (status !== 'failed' && status !== 'partial') continue;
    const site = strOf(outcome.site).toLowerCase();
    const label = boardName(site || 'Board');
    const reason = strOf(outcome.error, 'Provider did not complete the search');
    const normalized = reason.toLowerCase().replace(/[_-]+/g, ' ');
    const retryMatch = reason.match(/retry[- ]after\s*[:=]?\s*(\d+)/i);
    const retrySeconds = Number(outcome.retry_after_seconds ?? retryMatch?.[1] ?? 0);
    const retry = Number.isFinite(retrySeconds) && retrySeconds > 0 ? Math.round(retrySeconds) : 0;

    if (retry > 0 && responseTimeMs !== null && site) {
      const until = responseTimeMs + retry * 1000;
      const prev = retryUntilMap.get(site) ?? 0;
      if (until > prev) retryUntilMap.set(site, until);
    }

    const limited =
      normalized.includes('rate limit') ||
      normalized.includes('throttl') ||
      /\b(429|406)\b/.test(normalized);
    const timeout = normalized.includes('timeout') || normalized.includes('timed out');
    const wait =
      retry > 0
        ? `Try again in ${Math.max(1, Math.ceil(retry / 60))} min.`
        : limited
          ? 'Wait until the provider lifts its rate limit before retrying.'
          : timeout
            ? 'Try again in 1 min.'
            : 'Check the provider before retrying.';
    const kindText = limited ? 'rate limit' : timeout ? 'network timeout' : reason;
    messages.add(`${label}: ${kindText}. ${wait}`);
  }
  return Array.from(messages).join('\n');
}

function parseHiringPosts(payload: unknown): { items: HiringPostItem[]; summary: string } {
  const root = asRecord(payload);
  const outcomeSummary = asRecord(root.outcome_summary);
  const outcomeDetails = asRecord(outcomeSummary.details ?? root.details);
  const rawList = Array.isArray(outcomeDetails.post_findings)
    ? outcomeDetails.post_findings
    : Array.isArray(root.post_findings)
      ? root.post_findings
      : Array.isArray(root.posts)
        ? root.posts
        : Array.isArray(root.items)
          ? root.items
          : Array.isArray(root.results)
            ? root.results
            : Array.isArray(root.jobs)
              ? root.jobs
              : Array.isArray(root.contacts)
                ? root.contacts
                : Array.isArray(payload)
                  ? payload
                  : [];

  const items: HiringPostItem[] = [];
  rawList.forEach((entry, idx) => {
    const rec = asRecord(entry);
    const emailSingle = strOf(rec.email);
    const emailList = Array.isArray(rec.emails)
      ? rec.emails.map((e) => strOf(e)).filter(Boolean)
      : emailSingle
        ? [emailSingle]
        : [];
    const linkList = Array.isArray(rec.links)
      ? rec.links.map((u) => strOf(u)).filter(Boolean)
      : [];
    const singleUrl = strOf(rec.url) || strOf(rec.source_url) || strOf(rec.post_url) || strOf(rec.apply_url);
    const allLinks = Array.from(new Set([...(singleUrl ? [singleUrl] : []), ...linkList]));
    const url = allLinks[0] || undefined;
    const text = strOf(rec.snippet) || strOf(rec.text) || strOf(rec.body) || strOf(rec.summary);
    const title = strOf(rec.title) || strOf(rec.role) || strOf(rec.headline) || 'Hiring post';
    const company = strOf(rec.company) || strOf(rec.organization);
    const author = strOf(rec.author) || strOf(rec.poster) || strOf(rec.name);
    const location = strOf(rec.location) || undefined;
    const postedAt = strOf(rec.posted_at) || strOf(rec.posted) || strOf(rec.found_at) || undefined;
    const applyStatus = strOf(rec.apply_status) || undefined;
    const applyReason = strOf(rec.apply_reason) || undefined;
    const emailStatus = strOf(rec.email_status) || undefined;
    const parsedJobId = Number(rec.job_id);
    const jobId = Number.isFinite(parsedJobId) && parsedJobId > 0 ? parsedJobId : undefined;
    const applicationRunId = strOf(rec.application_run_id) || undefined;
    if (!title && !text && emailList.length === 0 && allLinks.length === 0) return;
    items.push({
      key: strOf(rec.id) || (jobId ? `job-${jobId}` : url) || `${title}-${company}-${idx}`,
      title,
      company,
      author,
      location,
      snippet: text.slice(0, 260),
      url,
      links: allLinks,
      emails: Array.from(new Set(emailList)),
      postedAt,
      applyStatus,
      applyReason,
      emailStatus,
      jobId,
      applicationRunId,
    });
  });

  const summaryParts: string[] = [];
  const phaseNotesRaw = Array.isArray(outcomeDetails.phase_notes)
    ? outcomeDetails.phase_notes
    : Array.isArray(root.phase_notes)
      ? root.phase_notes
      : [];
  const phaseNotes = phaseNotesRaw.map((n) => strOf(n)).filter(Boolean);
  if (phaseNotes.length > 0) summaryParts.push(phaseNotes.join(' · '));
  const note = strOf(root.note) || strOf(root.summary) || strOf(root.message);
  if (note) summaryParts.push(note);
  const savedCount = Number(root.saved ?? root.saved_count ?? root.contacts_saved);
  if (Number.isFinite(savedCount) && savedCount > 0) {
    summaryParts.push(`${savedCount} saved.`);
  }
  return { items, summary: summaryParts.join(' ') };
}

function makeDemoHiringPosts(keywords: string[], locations: string[]): HiringPostItem[] {
  const roleHint = keywords[0] || 'Platform / DevOps Engineer';
  const locHint = locations[0] || 'Remote';
  return [
    {
      key: 'demo-post-1',
      title: `Hiring: ${roleHint}`,
      company: 'Atlan',
      author: 'Sample recruiter post',
      location: locHint,
      snippet: `Looking for a hands-on engineer (${locHint}) with Kubernetes, Terraform, and CI/CD experience. Share your resume directly.`,
      url: 'https://www.linkedin.com/feed/',
      links: ['https://www.linkedin.com/feed/'],
      emails: ['careers-sample@atlan.example'],
      postedAt: new Date(Date.now() - 2 * 3600_000).toISOString(),
    },
    {
      key: 'demo-post-2',
      title: `Open role: Senior ${roleHint}`,
      company: 'Postman',
      author: 'Sample engineering manager',
      location: locHint,
      snippet: `Team is expanding across ${locHint}. Drop a quick intro and resume link — fast interview loop.`,
      url: 'https://www.linkedin.com/feed/',
      links: ['https://www.linkedin.com/feed/'],
      emails: ['talent-sample@postman.example'],
      postedAt: new Date(Date.now() - 9 * 3600_000).toISOString(),
    },
  ];
}

function filterDemoJobs(jobs: Job[], query: string, locations: string[], sites: readonly BoardId[]): SearchResultItem[] {
  const q = query.trim().toLowerCase();
  const locs = locations.map((l) => l.toLowerCase());
  const boardSet = new Set<string>(sites);
  const allowAllBoards = boardSet.has('feeds') || boardSet.has('google') || boardSet.has('glassdoor') || boardSet.has('career');
  return jobs
    .filter((job) => {
      if (q && !`${job.title} ${job.company} ${job.description}`.toLowerCase().includes(q)) return false;
      if (locs.length > 0 && !locs.some((l) => job.location.toLowerCase().includes(l) || job.work_mode === 'remote' && l === 'remote')) {
        return false;
      }
      if (!allowAllBoards && !boardSet.has(job.platform)) return false;
      return true;
    })
    .slice(0, 20)
    .map((job) => ({ job, raw: { id: job.id, title: job.title, company: job.company } }));
}

// ---- Reusable lightweight UI building blocks ----

const SearchField = memo(function SearchField({
  label,
  icon: Icon,
  trailing,
  value,
  onChangeText,
  onClear,
  style,
  multiline,
  editable = true,
  ...rest
}: TextInputProps & {
  label?: string;
  icon?: LucideIcon;
  trailing?: React.ReactNode;
  onClear?: () => void;
}) {
  const { colors, fontsLoaded } = useTheme();
  const [focused, setFocused] = useState(false);

  return (
    <View style={styles.fieldWrap}>
      {label ? (
        <ThemedText variant="caption" tone="secondary">
          {label}
        </ThemedText>
      ) : null}
      <View
        style={[
          styles.fieldShell,
          multiline && styles.fieldShellMulti,
          {
            backgroundColor: colors.canvasSunken,
            borderColor: focused ? colors.accent : colors.borderStrong,
          },
        ]}
      >
        {Icon ? (
          <Icon
            size={layout.iconSm}
            strokeWidth={1.75}
            color={focused ? colors.accentInk : colors.inkTertiary}
            style={multiline ? styles.iconTop : undefined}
          />
        ) : null}
        <TextInput
          accessibilityLabel={label ?? rest.placeholder ?? 'Text input'}
          placeholderTextColor={colors.inkTertiary}
          value={value}
          onChangeText={onChangeText}
          multiline={multiline}
          editable={editable}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          {...rest}
          style={[
            textVariants.body,
            !fontsLoaded && styles.systemFont,
            styles.fieldInput,
            multiline && styles.fieldInputMulti,
            { color: editable ? colors.inkPrimary : colors.inkSecondary },
            style,
          ]}
        />
        {onClear && value && value.length > 0 ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Clear text"
            hitSlop={spacing.s1}
            onPress={onClear}
            style={styles.fieldIconBtn}
          >
            <X size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
          </Pressable>
        ) : null}
        {trailing}
      </View>
    </View>
  );
});

const NoticeBanner = memo(function NoticeBanner({
  tone = 'attention',
  message,
  actionLabel,
  onAction,
}: {
  tone?: 'attention' | 'danger' | 'accent';
  message: string;
  actionLabel?: string;
  onAction?: () => void;
}) {
  const { colors } = useTheme();
  const palette =
    tone === 'danger'
      ? { bg: colors.dangerSoft, border: colors.danger, ink: colors.dangerInk, textTone: 'danger' as const }
      : tone === 'accent'
        ? { bg: colors.accentSoft, border: colors.accent, ink: colors.accentInk, textTone: 'accent' as const }
        : {
            bg: colors.attentionSoft,
            border: colors.attentionBorder,
            ink: colors.attentionInk,
            textTone: 'attention' as const,
          };

  return (
    <View
      accessibilityLiveRegion="polite"
      style={[styles.notice, { backgroundColor: palette.bg, borderColor: palette.border }]}
    >
      <View style={styles.noticeRow}>
        <AlertTriangle size={layout.iconSm} strokeWidth={1.75} color={palette.ink} style={styles.noticeIcon} />
        <ThemedText variant="caption" tone={palette.textTone} style={styles.flex} selectable>
          {message}
        </ThemedText>
      </View>
      {actionLabel && onAction ? (
        <ActionButton label={actionLabel} variant="quiet" dense onPress={onAction} style={styles.alignStart} />
      ) : null}
    </View>
  );
});

const ModeSegmentedBar = memo(function ModeSegmentedBar({
  value,
  onChange,
}: {
  value: SearchMode;
  onChange: (next: SearchMode) => void;
}) {
  const { colors } = useTheme();
  return (
    <ScrollView
      horizontal
      showsHorizontalScrollIndicator={false}
      accessibilityRole="tablist"
      contentContainerStyle={[
        styles.modeTrack,
        { backgroundColor: colors.surfaceElevated, borderColor: colors.borderSubtle },
      ]}
    >
      {MODES.map((item) => {
        const active = value === item.value;
        const Icon = item.icon;
        return (
          <Pressable
            key={item.value}
            accessibilityRole="tab"
            accessibilityState={{ selected: active }}
            accessibilityLabel={item.label}
            onPress={() => {
              if (!active) {
                hapticSelection();
                onChange(item.value);
              }
            }}
            style={({ pressed }) => [
              styles.modePill,
              active
                ? { backgroundColor: colors.accent }
                : pressed
                  ? { backgroundColor: colors.surfacePressed }
                  : null,
            ]}
          >
            <Icon
              size={16}
              strokeWidth={1.85}
              color={active ? colors.onAccent : colors.inkSecondary}
            />
            <ThemedText
              variant="caption"
              strong={active}
              color={active ? colors.onAccent : colors.inkSecondary}
              numberOfLines={1}
            >
              {item.label}
            </ThemedText>
          </Pressable>
        );
      })}
    </ScrollView>
  );
});

const RoleChips = memo(function RoleChips({
  roles,
  selected,
  onToggle,
}: {
  roles: string[];
  selected: Set<string>;
  onToggle: (role: string) => void;
}) {
  const { colors } = useTheme();
  const [expanded, setExpanded] = useState(false);
  if (roles.length === 0) return null;
  const shown = expanded ? roles : roles.slice(0, 4);
  const hiddenCount = roles.length - shown.length;

  return (
    <View style={styles.chipWrap}>
      {shown.map((role) => {
        const active = selected.has(role.toLowerCase());
        return (
          <Pressable
            key={role}
            accessibilityRole="button"
            accessibilityState={{ selected: active }}
            onPress={() => {
              hapticSelection();
              onToggle(role);
            }}
            style={({ pressed }) => [
              styles.pillChip,
              {
                borderColor: active ? colors.accent : colors.borderStrong,
                backgroundColor: active
                  ? colors.accentSoft
                  : pressed
                    ? colors.surfaceRowPressed
                    : colors.surface,
              },
            ]}
          >
            <ThemedText
              variant="caption"
              strong={active}
              color={active ? colors.accentInk : colors.inkSecondary}
              numberOfLines={1}
            >
              {role}
            </ThemedText>
          </Pressable>
        );
      })}
      {hiddenCount > 0 ? (
        <Pressable
          accessibilityRole="button"
          onPress={() => setExpanded(true)}
          style={[styles.pillChip, { borderColor: colors.borderSubtle, backgroundColor: colors.surfacePanel }]}
        >
          <ThemedText variant="caption" tone="secondary">
            {`${hiddenCount} more`}
          </ThemedText>
        </Pressable>
      ) : null}
    </View>
  );
});

const SearchResultRow = memo(function SearchResultRow({
  item,
  selecting,
  selected,
  busy,
  onOpen,
  onToggleSelect,
  onReview,
}: {
  item: SearchResultItem;
  selecting: boolean;
  selected: boolean;
  busy: boolean;
  onOpen: (id: number) => void;
  onToggleSelect: (id: number) => void;
  onReview: (item: SearchResultItem) => void;
}) {
  const { colors } = useTheme();
  const { job } = item;
  const selectable = canSelectResult(item);
  const applyable = canApplyResult(item);
  const Box = selected ? SquareCheck : Square;
  const initials = (job.logo_initials || job.company.slice(0, 2) || 'NR').toUpperCase();

  const claimsDone =
    job.status === 'applied' || job.status === 'already_applied' || job.status === 'emailed';
  const unconfirmedDone = claimsDone && job.submission_confirmed !== true;

  const statusTone: StatusTone = unconfirmedDone
    ? 'attention'
    : claimsDone
      ? 'verified'
      : job.status === 'failed' || job.status === 'error'
        ? 'danger'
        : job.status === 'running' || job.status === 'queued'
          ? 'accent'
          : 'neutral';

  const statusText = unconfirmedDone
    ? 'Not confirmed'
    : job.status === 'queued'
      ? 'Queued'
      : job.status === 'running'
        ? 'Running'
        : job.display.label;

  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${job.title} at ${job.company}`}
      accessibilityState={selecting ? { selected } : undefined}
      onPress={() => {
        if (selecting) {
          if (selectable && !busy) onToggleSelect(job.id);
        } else {
          onOpen(job.id);
        }
      }}
      onLongPress={() => {
        if (selectable && !busy) {
          hapticSelection();
          onToggleSelect(job.id);
        }
      }}
      style={({ pressed }) => [
        styles.resultRow,
        pressed && { backgroundColor: colors.surfaceRowPressed },
        selected && { backgroundColor: colors.accentSoft },
      ]}
    >
      <View style={[styles.monogram, { backgroundColor: colors.surfaceElevated, borderColor: colors.borderSubtle }]}>
        <ThemedText variant="caption" strong color={colors.accentInk}>
          {initials}
        </ThemedText>
      </View>
      <View style={styles.resultBody}>
        <View style={styles.resultTop}>
          <ThemedText variant="caption" tone="secondary" numberOfLines={1} style={styles.flex}>
            {`${job.company} · ${platformLabel(job.platform)}`}
          </ThemedText>
          {job.score > 0 ? <MatchBadge score={job.score} /> : null}
        </View>
        <ThemedText strong numberOfLines={2}>
          {job.title}
        </ThemedText>
        <ThemedText variant="caption" tone="tertiary" numberOfLines={1}>
          {[job.location || null, job.experience_range !== 'Not stated' ? job.experience_range : null]
            .filter(Boolean)
            .join(' · ') || 'Location unlisted'}
        </ThemedText>
        <View style={styles.resultBadges}>
          <StatusChip label={statusText} tone={statusTone} />
          {job.manual_employer_link ? <StatusChip label="Needs employer link" tone="attention" /> : null}
          {job.discovered_at ? (
            <ThemedText variant="caption" tone="tertiary" tnum>
              {formatRelativeTime(job.discovered_at)}
            </ThemedText>
          ) : null}
        </View>
        {!selecting && applyable ? (
          <View style={styles.rowActionWrap}>
            <ActionButton
              label="Review & apply"
              variant="secondary"
              dense
              disabled={busy}
              onPress={() => onReview(item)}
            />
          </View>
        ) : null}
      </View>
      {selecting || selected ? (
        <Pressable
          accessibilityRole="checkbox"
          accessibilityState={{ checked: selected, disabled: !selectable || busy }}
          accessibilityLabel={`Select ${job.title}`}
          disabled={!selectable || busy}
          hitSlop={spacing.s1}
          onPress={() => onToggleSelect(job.id)}
          style={styles.selectBox}
        >
          <Box
            size={layout.iconMd}
            strokeWidth={1.75}
            color={selected ? colors.accent : selectable ? colors.inkSecondary : colors.borderSubtle}
          />
        </Pressable>
      ) : null}
    </Pressable>
  );
});

const HiringPostRow = memo(function HiringPostRow({
  item,
  onSaveEmail,
}: {
  item: HiringPostItem;
  onSaveEmail: (email: string, item: HiringPostItem) => void;
}) {
  const { colors } = useTheme();
  return (
    <View style={styles.postRow}>
      <View style={styles.resultTop}>
        <ThemedText variant="caption" tone="secondary" numberOfLines={1} style={styles.flex}>
          {[item.company, item.author].filter(Boolean).join(' · ') || 'Hiring post'}
        </ThemedText>
        {item.postedAt ? (
          <ThemedText variant="caption" tone="tertiary" tnum>
            {formatRelativeTime(item.postedAt)}
          </ThemedText>
        ) : null}
      </View>
      <ThemedText strong>{item.title}</ThemedText>
      {item.location ? (
        <ThemedText variant="caption" tone="tertiary">
          {item.location}
        </ThemedText>
      ) : null}
      {item.snippet ? (
        <ThemedText variant="caption" tone="secondary">
          {item.snippet}
        </ThemedText>
      ) : null}
      {item.applyStatus || item.emailStatus ? (
        <View style={styles.resultBadges}>
          {item.applyStatus && item.applyStatus !== 'not_requested' ? (
            <StatusChip
              label={item.applyStatus.replace(/_/g, ' ')}
              tone={
                item.applyStatus === 'emailed' || item.applyStatus === 'applied'
                  ? 'verified'
                  : item.applyStatus === 'needs_review'
                    ? 'attention'
                    : item.applyStatus === 'queued' || item.applyStatus === 'email_queued'
                      ? 'accent'
                      : 'neutral'
              }
            />
          ) : null}
          {item.emailStatus ? (
            <StatusChip label={`Email: ${item.emailStatus.replace(/_/g, ' ')}`} tone="neutral" />
          ) : null}
        </View>
      ) : null}
      {item.applyReason ? (
        <ThemedText variant="caption" tone="attention">
          {item.applyReason}
        </ThemedText>
      ) : null}
      {item.emails.length > 0 ? (
        <View style={styles.emailList}>
          {item.emails.map((email) => (
            <View
              key={email}
              style={[styles.emailRow, { backgroundColor: colors.canvasSunken, borderColor: colors.borderSubtle }]}
            >
              <Mail size={16} strokeWidth={1.75} color={colors.accentInk} />
              <ThemedText variant="caption" mono selectable numberOfLines={1} style={styles.flex}>
                {email}
              </ThemedText>
              <ActionButton
                label="Save"
                variant="secondary"
                dense
                icon={UserPlus}
                onPress={() => onSaveEmail(email, item)}
              />
            </View>
          ))}
        </View>
      ) : null}
      {item.links.filter(isSafeWebUrl).length > 0 || item.jobId || item.applicationRunId ? (
        <View style={styles.resultBadges}>
          {item.links.filter(isSafeWebUrl).map((link, idx) => (
            <ActionButton
              key={link}
              label={item.links.length > 1 ? `Open link ${idx + 1}` : 'Open post'}
              variant="quiet"
              dense
              icon={ExternalLink}
              onPress={() => void Linking.openURL(link)}
            />
          ))}
          {item.jobId ? (
            <ActionButton
              label="Open job"
              variant="quiet"
              dense
              icon={Briefcase}
              onPress={() => router.push(asHref(`/(tabs)/jobs/${item.jobId}`))}
            />
          ) : null}
          {item.applicationRunId ? (
            <ActionButton
              label="Application progress"
              variant="quiet"
              dense
              onPress={() => router.push(runDetailHref(item.applicationRunId!))}
            />
          ) : null}
        </View>
      ) : null}
    </View>
  );
});

const HrContactPreviewRow = memo(function HrContactPreviewRow({
  contact,
  onPress,
}: {
  contact: HrContact;
  onPress: () => void;
}) {
  const nameClean = contact.name.trim();
  const emailClean = contact.email.trim();
  const hasDistinctName = Boolean(nameClean && nameClean.toLowerCase() !== emailClean.toLowerCase());
  const title = hasDistinctName ? nameClean : emailClean || contact.company.trim();
  const meta = [contact.company, contact.role, contact.city]
    .map((part) => part.trim())
    .filter((part) => part && part.toLowerCase() !== title.toLowerCase())
    .join(' · ');
  const subtitle = hasDistinctName ? [emailClean, meta].filter(Boolean).join(' · ') : meta || undefined;
  return (
    <HairlineRow
      title={title}
      subtitle={subtitle}
      value={contact.status === 'verified' ? 'Verified' : undefined}
      onPress={onPress}
    />
  );
});

// ---- Main Screen ----

export default function SearchScreen() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const bottom = useBottomClearance();
  const params = useLocalSearchParams<{ mode?: string }>();

  // Fine-grained store selector so typing & polling never trigger unrelated re-renders.
  const {
    profileRoles,
    profileLocations,
    realActionsAllowed,
    hrContacts,
    whatsAppStatus,
    jobs,
    liveApi,
    syncNow,
    adapterMode,
  } = useStoreSelector(
    (s) => ({
      profileRoles: s.profile.target_roles,
      profileLocations: s.profile.preferred_locations,
      realActionsAllowed: s.automationStatus.real_actions_allowed,
      hrContacts: s.hrContacts,
      whatsAppStatus: s.whatsAppStatus,
      jobs: s.jobs,
      liveApi: s.liveApi,
      syncNow: s.syncNow,
      adapterMode: s.adapterMode,
    }),
    shallowEqual
  );

  const isLiveMode = Boolean(liveApi);
  const canGoBack = router.canGoBack();

  // Mode & phase
  const [mode, setMode] = useState<SearchMode>(() => parseMode(params.mode));
  const [phase, setPhase] = useState<SearchPhase>('form');

  useEffect(() => {
    if (params.mode) {
      const next = parseMode(params.mode);
      setMode(next);
      setPhase('form');
    }
  }, [params.mode]);

  // Shared board/career search form state (per-search practiceMode NEVER flips global dry_run_default!)
  const [query, setQuery] = useState('');
  const [cityInput, setCityInput] = useState('');
  const [cities, setCities] = useState<string[]>(() => profileLocations.slice());
  const citiesTouchedRef = useRef(false);
  const [sites, setSites] = useState<BoardId[]>(() => [...DEFAULT_BOARDS]);
  const [careerLinksText, setCareerLinksText] = useState('');
  const [autoApply, setAutoApply] = useState(false);
  const [practiceMode, setPracticeMode] = useState(true);

  useEffect(() => {
    if (!citiesTouchedRef.current && cities.length === 0 && profileLocations.length > 0) {
      setCities(profileLocations.slice());
    }
  }, [profileLocations, cities.length]);

  useEffect(() => {
    if (!realActionsAllowed && !practiceMode) {
      setPracticeMode(true);
    }
  }, [realActionsAllowed, practiceMode]);

  // Sheets
  const [placesSheetOpen, setPlacesSheetOpen] = useState(false);
  const [boardsSheetOpen, setBoardsSheetOpen] = useState(false);
  const [confirmLiveOpen, setConfirmLiveOpen] = useState(false);
  const [batchReviewItems, setBatchReviewItems] = useState<SearchResultItem[] | null>(null);
  const [batchPractice, setBatchPractice] = useState(true);
  const [skippedSummary, setSkippedSummary] = useState<Array<{ job_id?: number; reason: string }>>([]);
  const [addContactOpen, setAddContactOpen] = useState(false);
  const [sendHrOpen, setSendHrOpen] = useState(false);

  // Live board/career run & polling
  const [runId, setRunId] = useState<string | null>(null);
  const [runState, setRunState] = useState<Record<string, unknown> | null>(null);
  const [applyRuns, setApplyRuns] = useState<string[]>([]);
  const [results, setResults] = useState<SearchResultItem[]>([]);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [searchWarning, setSearchWarning] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [applying, setApplying] = useState(false);
  const [picking, setPicking] = useState(false);
  const [pickedIds, setPickedIds] = useState<Set<number>>(() => new Set());
  const [isDemoResults, setIsDemoResults] = useState(false);

  const pollTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const pollingRef = useRef(false);
  const generationRef = useRef(0);
  const retryUntilBySiteRef = useRef<Map<string, number>>(new Map());
  const recordedRunIdsRef = useRef<Set<string>>(new Set());
  const appStateRef = useRef(AppState.currentState);
  const mountedRef = useRef(true);
  const resumeBoardPollRef = useRef<() => void>(() => {});
  const resumePostPollRef = useRef<() => void>(() => {});

  // Hiring posts state
  const [postKeywords, setPostKeywords] = useState('');
  const [postLocations, setPostLocations] = useState('');
  const [postBusy, setPostBusy] = useState(false);
  const [postRunId, setPostRunId] = useState<string | null>(null);
  const [postError, setPostError] = useState<string | null>(null);
  const [postSummary, setPostSummary] = useState<string | null>(null);
  const [postItems, setPostItems] = useState<HiringPostItem[]>([]);
  const postTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const postPollingRef = useRef(false);
  const postGenRef = useRef(0);

  // HR emails state
  const [companyQuery, setCompanyQuery] = useState('');
  const [hrBusy, setHrBusy] = useState(false);
  const [hrNotice, setHrNotice] = useState<string | null>(null);
  const [hrRunId, setHrRunId] = useState<string | null>(null);
  const [liveWa, setLiveWa] = useState<LiveWhatsAppExtra>({ loading: false, error: false });

  // Add contact sheet state
  const [newEmail, setNewEmail] = useState('');
  const [newSourceUrl, setNewSourceUrl] = useState('');
  const [newCompany, setNewCompany] = useState('');
  const [newRole, setNewRole] = useState('');
  const [newCity, setNewCity] = useState('');
  const [newAsksResume, setNewAsksResume] = useState(true);
  const [addContactBusy, setAddContactBusy] = useState(false);
  const [addContactError, setAddContactError] = useState<string | null>(null);

  // Send HR sheet state
  const [sendHrPractice, setSendHrPractice] = useState(true);
  const [sendHrLimit, setSendHrLimit] = useState('10');
  const [sendHrBusy, setSendHrBusy] = useState(false);
  const [sendHrError, setSendHrError] = useState<string | null>(null);

  const clearBoardTimer = useCallback(() => {
    if (pollTimerRef.current) {
      clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  const clearPostTimer = useCallback(() => {
    if (postTimerRef.current) {
      clearInterval(postTimerRef.current);
      postTimerRef.current = null;
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    const sub = AppState.addEventListener('change', (nextState) => {
      appStateRef.current = nextState;
      if (nextState === 'active') {
        resumeBoardPollRef.current();
        resumePostPollRef.current();
      }
    });
    return () => {
      mountedRef.current = false;
      sub.remove();
      clearBoardTimer();
      clearPostTimer();
    };
  }, [clearBoardTimer, clearPostTimer]);

  // Fetch exact WhatsApp gateway status when entering HR tab in Live mode.
  const loadLiveWhatsApp = useCallback(async () => {
    if (!liveApi) return;
    setLiveWa((prev) => ({ ...prev, loading: true, error: false }));
    try {
      const reply = asRecord(await liveApi.callTool('whatsapp_status'));
      if (!mountedRef.current) return;
      setLiveWa({
        loading: false,
        error: false,
        configured: reply.configured === true,
        linked: reply.linked === true,
        gatewayError: strOf(reply.gateway_error) || undefined,
      });
    } catch {
      if (!mountedRef.current) return;
      setLiveWa({ loading: false, error: true });
    }
  }, [liveApi]);

  useEffect(() => {
    if (mode === 'hr' && liveApi) {
      void loadLiveWhatsApp();
    }
  }, [mode, liveApi, loadLiveWhatsApp]);

  // Helper: add cities from input text (comma-separated, deduped case-insensitively)
  const commitCityInput = useCallback((raw?: string) => {
    const text = (raw ?? cityInput).trim();
    if (!text) return;
    citiesTouchedRef.current = true;
    setCities((prev) => {
      const existing = new Set(prev.map((c) => c.toLowerCase()));
      const next = [...prev];
      for (const piece of text.split(',')) {
        const cleaned = piece.trim();
        if (cleaned && !existing.has(cleaned.toLowerCase())) {
          existing.add(cleaned.toLowerCase());
          next.push(cleaned);
        }
      }
      return next;
    });
    setCityInput('');
  }, [cityInput]);

  const removeCity = useCallback((city: string) => {
    citiesTouchedRef.current = true;
    setCities((prev) => prev.filter((item) => item !== city));
  }, []);

  const toggleProfileCity = useCallback((city: string) => {
    citiesTouchedRef.current = true;
    setCities((prev) =>
      prev.some((c) => c.toLowerCase() === city.toLowerCase())
        ? prev.filter((c) => c.toLowerCase() !== city.toLowerCase())
        : [...prev, city]
    );
  }, []);

  const toggleSite = useCallback((boardId: BoardId) => {
    setSites((prev) => {
      const next = prev.includes(boardId) ? prev.filter((id) => id !== boardId) : [...prev, boardId];
      if (next.length > 0) setSearchError((err) => (err === NO_BOARDS_ERROR ? null : err));
      return next;
    });
  }, []);

  const toggleSingleRole = useCallback((role: string) => {
    setQuery((prev) => (prev.trim().toLowerCase() === role.toLowerCase() ? '' : role));
  }, []);

  const togglePostRole = useCallback((role: string) => {
    setPostKeywords((prev) => {
      const list = splitCsv(prev);
      const exists = list.some((item) => item.toLowerCase() === role.toLowerCase());
      return exists ? list.filter((item) => item.toLowerCase() !== role.toLowerCase()).join(', ') : [...list, role].join(', ');
    });
  }, []);

  const togglePostLocation = useCallback((place: string) => {
    setPostLocations((prev) => {
      const list = splitCsv(prev);
      const exists = list.some((item) => item.toLowerCase() === place.toLowerCase());
      return exists ? list.filter((item) => item.toLowerCase() !== place.toLowerCase()).join(', ') : [...list, place].join(', ');
    });
  }, []);

  // Derived sets for RoleChips
  const singleRoleSelected = useMemo(
    () => (query.trim() ? new Set([query.trim().toLowerCase()]) : new Set<string>()),
    [query]
  );
  const postRoleSelected = useMemo(
    () => new Set(splitCsv(postKeywords).map((r) => r.toLowerCase())),
    [postKeywords]
  );
  const postLocSelected = useMemo(
    () => new Set(splitCsv(postLocations).map((l) => l.toLowerCase())),
    [postLocations]
  );

  // Career links validation
  const parsedCareerUrls = useMemo(() => parseCareerUrls(careerLinksText), [careerLinksText]);
  const invalidCareerUrls = useMemo(
    () => parsedCareerUrls.filter((u) => !CAREER_URL_RE.test(u)),
    [parsedCareerUrls]
  );

  const activeSites: BoardId[] = useMemo(
    () => (mode === 'career' ? ['career'] : sites),
    [mode, sites]
  );

  const chosenBoardNames = useMemo(
    () => BOARDS.filter((b) => sites.includes(b.id)).map((b) => b.label),
    [sites]
  );

  // Load search_results after run completes
  const loadSearchResults = useCallback(
    async (targetRunId: string, gen: number, fallbackRunState?: Record<string, unknown> | null) => {
      if (!liveApi) return;
      let data: Record<string, unknown>;
      try {
        data = asRecord(await liveApi.searchResults(targetRunId));
      } catch (error) {
        if (!mountedRef.current || gen !== generationRef.current) return;
        const msg = error instanceof Error ? error.message : 'Search results could not be loaded.';
        if (msg.toLowerCase().includes('no results yet')) {
          const st = strOf(fallbackRunState?.state ?? runState?.state);
          setSearchError(
            st === 'failed'
              ? 'Search failed before saving results. Open progress for details, then try again.'
              : 'The search ended without saving results. Open progress for details, then try again.'
          );
          setPhase('form');
          return;
        }
        throw error;
      }

      if (!mountedRef.current || gen !== generationRef.current) return;
      const status = strOf(data.search_status);
      const alreadyRecorded = recordedRunIdsRef.current.has(targetRunId);
      const details = parseProviderFailures(data, alreadyRecorded, retryUntilBySiteRef.current, Date.now());
      recordedRunIdsRef.current.add(targetRunId);

      const automatic = asRecord(data.auto_apply);
      const autoRunIds = Object.keys(automatic).length
        ? parseApplicationLaunch(automatic, [], false).runIds
        : [];
      const refusal = strOf(automatic.error) || null;

      if (status === 'failed') {
        const failure = details || 'No provider completed the search.';
        setSearchError(`Search failed. ${failure}${refusal ? `\n${refusal}` : ''}`);
        setPhase('form');
        return;
      }

      const rawJobs = Array.isArray(data.jobs) ? data.jobs : [];
      const mappedItems: SearchResultItem[] = rawJobs
        .filter((entry): entry is Record<string, unknown> => typeof entry === 'object' && entry !== null)
        .map((raw) => ({ raw, job: mapJob(raw) }));

      const selectableSet = new Set(mappedItems.filter(canSelectResult).map((it) => it.job.id));
      setResults(mappedItems);
      setIsDemoResults(false);
      setPickedIds((prev) => {
        const next = new Set<number>();
        prev.forEach((id) => {
          if (selectableSet.has(id)) next.add(id);
        });
        return next;
      });
      setSearchError(refusal);
      const warnings: string[] = [];
      if (status === 'partial') {
        warnings.push(
          `Partial search results. Some boards could not complete the search.${details ? ` ${details}` : ''}`
        );
      }
      const reasonCode = strOf(automatic.reason_code);
      const autoNote = strOf(automatic.note);
      if (
        !refusal &&
        autoRunIds.length === 0 &&
        (reasonCode === 'no_eligible_matches' || reasonCode === 'unverified_career_links') &&
        autoNote
      ) {
        warnings.push(autoNote);
      }
      setSearchWarning(warnings.length > 0 ? warnings.join('\n') : null);
      if (autoRunIds.length > 0) setApplyRuns(autoRunIds);
      setPhase('results');
      void syncNow();
    },
    [liveApi, runState, syncNow]
  );

  // Poll live global_search run
  const pollBoardRun = useCallback(
    async (targetRunId: string, gen: number) => {
      if (!liveApi || !mountedRef.current || gen !== generationRef.current || pollingRef.current) return;
      if (appStateRef.current !== 'active') return;
      pollingRef.current = true;
      try {
        const run = asRecord(await liveApi.run(targetRunId, 12));
        if (!mountedRef.current || gen !== generationRef.current) return;
        setRunState(run);
        setSearchError(null);
        if (run.queued !== true && run.running !== true) {
          const st = strOf(run.state);
          if (st === 'ok' || st === 'failed') {
            await loadSearchResults(targetRunId, gen, run);
            if (gen === generationRef.current) clearBoardTimer();
          } else {
            clearBoardTimer();
            setSearchError(`Search ${st || 'stopped'}. Open progress for details, then try again.`);
            setPhase('form');
          }
        }
      } catch (error) {
        if (mountedRef.current && gen === generationRef.current) {
          setSearchError(
            `Progress is temporarily unavailable: ${error instanceof Error ? error.message : 'Network error'}`
          );
        }
      } finally {
        pollingRef.current = false;
      }
    },
    [liveApi, loadSearchResults, clearBoardTimer]
  );

  useEffect(() => {
    resumeBoardPollRef.current = () => {
      if (phase === 'searching' && runId && liveApi) {
        void pollBoardRun(runId, generationRef.current);
      }
    };
  }, [phase, runId, liveApi, pollBoardRun]);

  const executeBoardSearch = useCallback(async () => {
    const sitesToUse = mode === 'career' ? (['career'] as BoardId[]) : sites;
    if (sitesToUse.length === 0) {
      setSearchError(NO_BOARDS_ERROR);
      return;
    }

    // Enforce provider rate-limit wait deadlines recorded from earlier searches.
    const nowMs = Date.now();
    let maxRemainingMs = 0;
    for (const site of sitesToUse) {
      const until = retryUntilBySiteRef.current.get(site) ?? 0;
      if (until - nowMs > maxRemainingMs) maxRemainingMs = until - nowMs;
    }
    if (maxRemainingMs > 0) {
      const minutes = Math.max(1, Math.ceil(maxRemainingMs / 60000));
      setSearchError(`Try again in ${minutes} min. A search provider requested a wait.`);
      return;
    }

    const useCareerUrls = sitesToUse.includes('career') ? parsedCareerUrls : [];
    if (useCareerUrls.length > MAX_CAREER_LINKS) {
      setSearchError(TOO_MANY_LINKS_ERROR);
      return;
    }
    if (useCareerUrls.length > 0 && invalidCareerUrls.length > 0) {
      setSearchError(`Check career link format: ${invalidCareerUrls.slice(0, 2).join(', ')}`);
      return;
    }

    // Commit any typed-but-unadded city.
    let finalCities = cities;
    if (cityInput.trim()) {
      const existing = new Set(cities.map((c) => c.toLowerCase()));
      finalCities = [...cities];
      for (const piece of cityInput.split(',')) {
        const cleaned = piece.trim();
        if (cleaned && !existing.has(cleaned.toLowerCase())) {
          existing.add(cleaned.toLowerCase());
          finalCities.push(cleaned);
        }
      }
      citiesTouchedRef.current = true;
      setCities(finalCities);
      setCityInput('');
    }

    const effectiveDryRun = !realActionsAllowed ? true : practiceMode;
    const gen = ++generationRef.current;
    clearBoardTimer();
    setPhase('searching');
    setSearchError(null);
    setSearchWarning(null);
    setRunId(null);
    setRunState(null);
    setApplyRuns([]);
    setPicking(false);
    setPickedIds(new Set());
    setResults([]);
    setSkippedSummary([]);

    if (!liveApi) {
      // Demo fallback so full flow can be exercised offline.
      setTimeout(() => {
        if (!mountedRef.current || gen !== generationRef.current) return;
        const matched = filterDemoJobs(jobs, query, finalCities, sitesToUse);
        setResults(matched);
        setIsDemoResults(true);
        setRunId('demo-search-run');
        setSearchWarning('Sample data build: showing matching local jobs. No live search ran.');
        setPhase('results');
      }, 450);
      return;
    }

    try {
      const reply = asRecord(
        await liveApi.globalSearch({
          ...(query.trim() ? { query: query.trim() } : {}),
          ...(finalCities.length > 0 ? { locations: finalCities } : {}),
          sites: sitesToUse,
          ...(useCareerUrls.length > 0 ? { career_urls: useCareerUrls } : {}),
          auto_apply: autoApply,
          dry_run: effectiveDryRun,
        })
      );
      if (!mountedRef.current || gen !== generationRef.current) return;
      const newRunId = strOf(reply.run_id);
      if (!newRunId) {
        const rawJobs = Array.isArray(reply.jobs) ? reply.jobs : [];
        if (rawJobs.length > 0) {
          setResults(
            rawJobs
              .filter((entry): entry is Record<string, unknown> => typeof entry === 'object' && entry !== null)
              .map((raw) => ({ raw, job: mapJob(raw) }))
          );
          setIsDemoResults(false);
          setPhase('results');
          void syncNow();
          return;
        }
        throw new Error(strOf(reply.error, 'Search could not be started.'));
      }
      setRunId(newRunId);
      void syncNow();
      pollTimerRef.current = setInterval(() => {
        void pollBoardRun(newRunId, gen);
      }, POLL_INTERVAL_MS);
      await pollBoardRun(newRunId, gen);
    } catch (error) {
      if (!mountedRef.current || gen !== generationRef.current) return;
      setSearchError(error instanceof Error ? error.message : 'Search could not be started.');
      setPhase('form');
    }
  }, [
    mode,
    sites,
    parsedCareerUrls,
    invalidCareerUrls,
    cities,
    cityInput,
    realActionsAllowed,
    practiceMode,
    clearBoardTimer,
    liveApi,
    jobs,
    query,
    autoApply,
    syncNow,
    pollBoardRun,
  ]);

  const startBoardSearch = useCallback(() => {
    if (phase === 'searching') return;
    if (autoApply && !practiceMode && realActionsAllowed) {
      setConfirmLiveOpen(true);
      return;
    }
    void executeBoardSearch();
  }, [phase, autoApply, practiceMode, realActionsAllowed, executeBoardSearch]);

  const newSearch = useCallback(() => {
    clearBoardTimer();
    generationRef.current += 1;
    setPhase('form');
    setSearchError(null);
    setPicking(false);
    setPickedIds(new Set());
  }, [clearBoardTimer]);

  const refreshResults = useCallback(async () => {
    if (!runId || !liveApi) return;
    setRefreshing(true);
    try {
      await loadSearchResults(runId, generationRef.current);
    } catch (error) {
      if (mountedRef.current) {
        setSearchError(error instanceof Error ? error.message : 'Could not refresh results.');
      }
    } finally {
      if (mountedRef.current) setRefreshing(false);
    }
  }, [runId, liveApi, loadSearchResults]);

  // Selection & batch apply
  const selecting = phase === 'results' && (picking || pickedIds.size > 0);
  const selectableIds = useMemo(
    () => results.filter(canSelectResult).map((item) => item.job.id),
    [results]
  );
  const allSelectablePicked =
    selectableIds.length > 0 && selectableIds.every((id) => pickedIds.has(id));

  const togglePickJob = useCallback((id: number) => {
    setPicking(true);
    setPickedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) {
        next.delete(id);
      } else {
        if (next.size >= MAX_SELECT_JOBS) {
          setSearchWarning(`Select up to ${MAX_SELECT_JOBS} jobs per batch.`);
          return prev;
        }
        next.add(id);
      }
      return next;
    });
  }, []);

  const toggleSelectAll = useCallback(() => {
    setPicking(true);
    if (allSelectablePicked) {
      setPickedIds(new Set());
      return;
    }
    const capped = selectableIds.slice(0, MAX_SELECT_JOBS);
    if (selectableIds.length > MAX_SELECT_JOBS) {
      setSearchWarning(`Selected the first ${MAX_SELECT_JOBS} jobs (batch limit).`);
    }
    setPickedIds(new Set(capped));
  }, [allSelectablePicked, selectableIds]);

  const leaveSelection = useCallback(() => {
    setPicking(false);
    setPickedIds(new Set());
  }, []);

  const openBatchReview = useCallback(
    (items: SearchResultItem[]) => {
      if (items.length === 0) return;
      if (items.length > MAX_SELECT_JOBS) {
        setSearchError(`You can apply to at most ${MAX_SELECT_JOBS} jobs at once.`);
        return;
      }
      setBatchPractice(!realActionsAllowed ? true : practiceMode);
      setBatchReviewItems(items);
    },
    [realActionsAllowed, practiceMode]
  );

  const confirmBatchApply = useCallback(async () => {
    const items = batchReviewItems;
    if (!items || items.length === 0 || applying) return;
    const ids = items.map((item) => item.job.id).filter((id) => id > 0);
    if (ids.length === 0) return;
    const effectiveDryRun = !realActionsAllowed ? true : batchPractice;
    setApplying(true);
    setSearchError(null);
    try {
      if (!liveApi) {
        setResults((prev) =>
          prev.map((entry) =>
            ids.includes(entry.job.id)
              ? {
                  ...entry,
                  job: {
                    ...entry.job,
                    status: 'queued',
                    display: { state: 'running', label: 'Applying…', action: 'view_progress' },
                  },
                }
              : entry
          )
        );
        setPickedIds(new Set());
        setPicking(false);
        setBatchReviewItems(null);
        setSearchWarning(
          `${effectiveDryRun ? 'Practice' : 'Sample'} batch queued for ${ids.length} job${ids.length === 1 ? '' : 's'}. No real applications were sent.`
        );
        return;
      }

      const reply = asRecord(
        await liveApi.callTool('apply_to_jobs', { job_ids: ids, dry_run: effectiveDryRun })
      );
      if (!mountedRef.current) return;
      const hasRun = Boolean(strOf(reply.run_id)) || (Array.isArray(reply.run_ids) && reply.run_ids.length > 0);
      const launch = parseApplicationLaunch(reply, ids, !hasRun && reply.is_error === true);
      if (!hasRun && launch.skipped.length === 0) {
        throw new Error(strOf(reply.error, 'The application task could not be started.'));
      }

      if (launch.acceptedIds.size > 0 && launch.runIds.length > 0) {
        setApplyRuns(launch.runIds);
      }
      setPickedIds((prev) => {
        const next = new Set(prev);
        launch.acceptedIds.forEach((id) => next.delete(id));
        if (next.size === 0) setPicking(false);
        return next;
      });
      setResults((prev) =>
        prev.map((entry) => {
          const jid = entry.job.id;
          const jobRunId = launch.jobRunIds.get(jid);
          if (launch.acceptedIds.has(jid) && jobRunId) {
            return {
              ...entry,
              job: {
                ...entry.job,
                status: 'queued',
                active_run_id: jobRunId,
                display: { state: 'running', label: 'Applying…', action: 'view_progress' },
              },
            };
          }
          return entry;
        })
      );
      if (launch.skipped.length > 0) setSkippedSummary(launch.skipped);
      setBatchReviewItems(null);
      void syncNow();
    } catch (error) {
      if (mountedRef.current) {
        setSearchError(error instanceof Error ? error.message : 'The application task could not be started.');
        setBatchReviewItems(null);
      }
    } finally {
      if (mountedRef.current) setApplying(false);
    }
  }, [batchReviewItems, applying, realActionsAllowed, batchPractice, liveApi, syncNow]);

  const openJobDetail = useCallback((id: number) => {
    router.push(asHref(`/(tabs)/jobs/${id}`));
  }, []);

  const handleReviewSingle = useCallback(
    (item: SearchResultItem) => {
      openBatchReview([item]);
    },
    [openBatchReview]
  );

  // Hiring posts trigger & poll
  const pollPostRun = useCallback(
    async (targetRunId: string, gen: number) => {
      if (!liveApi || !mountedRef.current || gen !== postGenRef.current || postPollingRef.current) return;
      if (appStateRef.current !== 'active') return;
      postPollingRef.current = true;
      try {
        const run = asRecord(await liveApi.run(targetRunId, 20));
        if (!mountedRef.current || gen !== postGenRef.current) return;
        if (run.queued !== true && run.running !== true) {
          clearPostTimer();
          setPostBusy(false);
          const state = strOf(run.state, 'ok');
          const outcomeSummary = asRecord(run.outcome_summary);
          const source =
            outcomeSummary.details !== undefined
              ? run
              : (run.result ?? run.output ?? run.data ?? run);
          const parsed = parseHiringPosts(source);
          setPostItems(parsed.items);
          if (state === 'failed') {
            setPostError(parsed.summary || 'Hiring post scan failed. Open progress for details.');
          } else {
            setPostSummary(
              parsed.summary ||
                (parsed.items.length > 0
                  ? `${parsed.items.length} hiring post${parsed.items.length === 1 ? '' : 's'} returned.`
                  : `Hiring post scan finished (${state}). Open progress for details.`)
            );
          }
          void syncNow();
        }
      } catch (error) {
        if (mountedRef.current && gen === postGenRef.current) {
          setPostError(error instanceof Error ? error.message : 'Could not check hiring post progress.');
        }
      } finally {
        postPollingRef.current = false;
      }
    },
    [liveApi, clearPostTimer, syncNow]
  );

  useEffect(() => {
    resumePostPollRef.current = () => {
      if (postBusy && postRunId && liveApi) {
        void pollPostRun(postRunId, postGenRef.current);
      }
    };
  }, [postBusy, postRunId, liveApi, pollPostRun]);

  const runHiringPostsScan = useCallback(async () => {
    if (postBusy) return;
    const keywords = splitCsv(postKeywords);
    const locations = splitCsv(postLocations);
    const gen = ++postGenRef.current;
    clearPostTimer();
    setPostBusy(true);
    setPostError(null);
    setPostSummary(null);
    setPostRunId(null);

    if (!liveApi) {
      setTimeout(() => {
        if (!mountedRef.current || gen !== postGenRef.current) return;
        setPostItems(makeDemoHiringPosts(keywords, locations));
        setPostSummary('Sample data: showing example hiring posts. No live scan ran.');
        setPostBusy(false);
      }, 450);
      return;
    }

    try {
      const reply = asRecord(
        await liveApi.callTool('scan_hiring_posts', {
          auto_apply: false,
          dry_run: true,
          ...(keywords.length > 0 ? { keywords } : {}),
          ...(locations.length > 0 ? { locations } : {}),
        })
      );
      if (!mountedRef.current || gen !== postGenRef.current) return;
      const newRunId = strOf(reply.run_id);
      const parsed = parseHiringPosts(reply);
      if (parsed.items.length > 0) {
        setPostItems(parsed.items);
        setPostSummary(parsed.summary || `${parsed.items.length} hiring post${parsed.items.length === 1 ? '' : 's'} found.`);
      }
      if (newRunId) {
        setPostRunId(newRunId);
        setPostSummary(parsed.summary || 'Scanning hiring posts on your server. You can stay here or open progress.');
        postTimerRef.current = setInterval(() => {
          void pollPostRun(newRunId, gen);
        }, POLL_INTERVAL_MS);
        await pollPostRun(newRunId, gen);
      } else {
        setPostBusy(false);
        if (parsed.items.length === 0) {
          setPostSummary(parsed.summary || 'Scan finished. No new hiring posts returned.');
        }
        void syncNow();
      }
    } catch (error) {
      if (!mountedRef.current || gen !== postGenRef.current) return;
      setPostBusy(false);
      setPostError(error instanceof Error ? error.message : 'Hiring post scan could not be started.');
    }
  }, [postBusy, postKeywords, postLocations, clearPostTimer, liveApi, pollPostRun, syncNow]);

  const openSavePostEmail = useCallback((email: string, item: HiringPostItem) => {
    setNewEmail(email);
    setNewSourceUrl(item.url ?? '');
    setNewCompany(item.company);
    setNewRole(item.title);
    setNewCity(cities[0] ?? '');
    setNewAsksResume(true);
    setAddContactError(null);
    setAddContactOpen(true);
  }, [cities]);

  // HR emails discovery
  const runFindHr = useCallback(async () => {
    if (hrBusy) return;
    const text = companyQuery.trim();
    setHrNotice(null);
    setHrRunId(null);

    if (!liveApi) {
      setHrNotice(
        text
          ? `Sample data: HR email lookup checked for "${text}". Connect a live server to run it.`
          : 'Sample data: HR email lookup checked. Connect a live server to run it.'
      );
      return;
    }

    setHrBusy(true);
    try {
      let reply: Record<string, unknown>;
      if (!text) {
        const city =
          cities.find((c) => !/remote/i.test(c)) ??
          profileLocations.find((c) => !/remote/i.test(c))?.split(',')[0]?.trim();
        if (!city) {
          setHrNotice('Enter a company or website, or add a preferred city in your profile.');
          setHrBusy(false);
          return;
        }
        reply = asRecord(await liveApi.callTool('find_hr_emails', { city }));
      } else {
        const isDomain = DOMAIN_RE.test(text);
        reply = asRecord(
          await liveApi.callTool('find_company_emails', isDomain ? { domain: text } : { company: text })
        );
      }
      if (!mountedRef.current) return;
      const rid = strOf(reply.run_id);
      if (rid) {
        setHrRunId(rid);
        setHrNotice(text ? `Looking up HR emails for ${text}.` : 'Looking up HR emails on your server.');
      } else {
        setHrNotice(strOf(reply.note) || strOf(reply.message) || 'HR email lookup finished.');
      }
      void syncNow();
    } catch (error) {
      if (mountedRef.current) {
        setHrNotice(error instanceof Error ? error.message : 'HR email lookup failed.');
      }
    } finally {
      if (mountedRef.current) setHrBusy(false);
    }
  }, [hrBusy, companyQuery, liveApi, cities, profileLocations, syncNow]);

  const submitAddContact = useCallback(async () => {
    const email = newEmail.trim();
    const sourceUrl = newSourceUrl.trim();
    if (!email || !email.includes('@')) {
      setAddContactError('Enter a valid email address.');
      return;
    }
    if (!sourceUrl) {
      setAddContactError('Enter the source URL where you found this email.');
      return;
    }
    if (!liveApi) {
      setAddContactOpen(false);
      setHrNotice(`Sample data: "${email}" validated. Connect a live server to save contacts.`);
      return;
    }
    setAddContactBusy(true);
    setAddContactError(null);
    try {
      await liveApi.addHrContact({
        email,
        source_url: sourceUrl,
        ...(newCompany.trim() ? { company: newCompany.trim() } : {}),
        ...(newRole.trim() ? { role: newRole.trim() } : {}),
        ...(newCity.trim() ? { city: newCity.trim() } : {}),
        post_asks_for_resume: newAsksResume,
      });
      if (!mountedRef.current) return;
      setAddContactOpen(false);
      setNewEmail('');
      setNewSourceUrl('');
      setNewCompany('');
      setNewRole('');
      setNewCity('');
      setHrNotice(`Saved ${email} to HR contacts.`);
      void syncNow();
    } catch (error) {
      if (mountedRef.current) {
        setAddContactError(error instanceof Error ? error.message : 'Could not save contact.');
      }
    } finally {
      if (mountedRef.current) setAddContactBusy(false);
    }
  }, [newEmail, newSourceUrl, newCompany, newRole, newCity, newAsksResume, liveApi, syncNow]);

  const submitSendHrEmails = useCallback(async () => {
    const parsedLimit = Math.max(1, Math.min(100, Number(sendHrLimit) || 10));
    const effectiveDryRun = !realActionsAllowed ? true : sendHrPractice;
    if (!liveApi) {
      setSendHrOpen(false);
      setHrNotice(
        `Sample data: ${effectiveDryRun ? 'practice' : 'live'} email batch (${parsedLimit} max) checked. No emails sent.`
      );
      return;
    }
    setSendHrBusy(true);
    setSendHrError(null);
    try {
      const reply = asRecord(await liveApi.sendHrEmails({ dry_run: effectiveDryRun, limit: parsedLimit }));
      if (!mountedRef.current) return;
      const rid = strOf(reply.run_id);
      if (rid) setHrRunId(rid);
      setSendHrOpen(false);
      setHrNotice(
        rid
          ? `${effectiveDryRun ? 'Practice' : 'Live'} HR email run started.`
          : strOf(reply.message) || strOf(reply.note) || 'HR email run finished.'
      );
      void syncNow();
    } catch (error) {
      if (mountedRef.current) {
        setSendHrError(error instanceof Error ? error.message : 'Could not start HR email run.');
      }
    } finally {
      if (mountedRef.current) setSendHrBusy(false);
    }
  }, [sendHrLimit, realActionsAllowed, sendHrPractice, liveApi, syncNow]);

  // Filtered best HR contacts (high confidence, max 10)
  const bestContacts = useMemo(() => {
    const q = companyQuery.trim().toLowerCase();
    return hrContacts
      .filter((c) => c.confidence === 'high')
      .filter((c) => !q || `${c.email} ${c.company} ${c.name}`.toLowerCase().includes(q));
  }, [hrContacts, companyQuery]);
  const shownBestContacts = useMemo(() => bestContacts.slice(0, 10), [bestContacts]);

  // WhatsApp row descriptor
  const waSummary = useMemo((): {
    badge: string;
    tone: StatusTone;
    subtitle: string;
    onPress?: () => void;
  } => {
    const openWa = () => router.push(asHref('/whatsapp'));
    if (liveApi) {
      if (liveWa.loading && liveWa.configured === undefined) {
        return { badge: 'Checking…', tone: 'neutral', subtitle: 'Checking the WhatsApp connection.' };
      }
      if (liveWa.error) {
        return {
          badge: 'Unavailable',
          tone: 'neutral',
          subtitle: 'Could not check WhatsApp. Tap to try again.',
          onPress: () => void loadLiveWhatsApp(),
        };
      }
      if (liveWa.configured === false) {
        return {
          badge: 'Not set up',
          tone: 'neutral',
          subtitle: 'WhatsApp is not set up on your server.',
        };
      }
      if (liveWa.configured && liveWa.gatewayError) {
        return {
          badge: 'Unavailable',
          tone: 'attention',
          subtitle: whatsappGatewayMessage(liveWa.gatewayError),
          onPress: openWa,
        };
      }
      if (liveWa.configured && !liveWa.linked) {
        return {
          badge: 'Not linked',
          tone: 'attention',
          subtitle: 'Link your number before you send.',
          onPress: openWa,
        };
      }
      if (liveWa.configured && liveWa.linked) {
        return {
          badge: 'Linked',
          tone: 'verified',
          subtitle: 'Message a list of numbers.',
          onPress: openWa,
        };
      }
    }
    const ws: WhatsAppStatus = whatsAppStatus;
    if (!ws.gateway_online) {
      return {
        badge: 'Unavailable',
        tone: 'attention',
        subtitle: 'WhatsApp is temporarily unavailable. Check your server connection.',
        onPress: openWa,
      };
    }
    if (!ws.linked) {
      return {
        badge: 'Not linked',
        tone: 'attention',
        subtitle: 'Link your number before you send.',
        onPress: openWa,
      };
    }
    return { badge: 'Linked', tone: 'verified', subtitle: 'Message a list of numbers.', onPress: openWa };
  }, [liveApi, liveWa, loadLiveWhatsApp, whatsAppStatus]);

  // Header metadata per phase
  const headerTitle =
    phase === 'searching'
      ? runState?.queued === true || runState?.state === 'queued'
        ? 'Waiting to start'
        : 'Searching'
      : 'Search';

  const headerSubtitle =
    phase === 'results'
      ? `${results.length} ${results.length === 1 ? 'job' : 'jobs'} found`
      : phase === 'searching'
        ? query.trim() || 'Every role in your profile'
        : undefined;

  const headerTrailing =
    phase === 'results' ? (
      selecting ? (
        <ActionButton
          label="Cancel"
          variant="quiet"
          dense
          disabled={applying}
          onPress={leaveSelection}
        />
      ) : (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="New search"
          hitSlop={spacing.s1}
          disabled={applying}
          onPress={newSearch}
          style={styles.headerIconBtn}
        >
          <Search size={layout.iconMd} strokeWidth={1.75} color={colors.inkPrimary} />
        </Pressable>
      )
    ) : null;

  const startButtonLabel =
    mode === 'career'
      ? !autoApply
        ? 'Scan career pages'
        : practiceMode || !realActionsAllowed
          ? 'Scan and practice applying'
          : 'Scan and apply for real'
      : !autoApply
        ? 'Find jobs'
        : practiceMode || !realActionsAllowed
          ? 'Find jobs and practice applying'
          : 'Find jobs and apply for real';

  const selectedItems = useMemo(
    () => results.filter((item) => pickedIds.has(item.job.id)),
    [results, pickedIds]
  );

  const selectionBarInset = layout.tabBarHeight + insets.bottom;
  const scrollBottomPad = selecting ? selectionBarInset + spacing.s8 + spacing.s3 : bottom;

  return (
    <View style={[styles.root, { backgroundColor: colors.canvas }]}>
      <HeroHeader
        title={headerTitle}
        subtitle={headerSubtitle}
        onBack={canGoBack ? goBack : undefined}
        trailing={headerTrailing}
      >
        {phase === 'form' ? <ModeSegmentedBar value={mode} onChange={setMode} /> : null}
      </HeroHeader>
      <StatusBarScrim tone="panel" />

      <KeyboardAwareScrollView
        style={styles.flex}
        contentInsetAdjustmentBehavior="never"
        keyboardShouldPersistTaps="handled"
        bottomOffset={spacing.s3}
        refreshControl={
          phase === 'results' && runId && liveApi ? (
            <RefreshControl
              refreshing={refreshing}
              onRefresh={() => void refreshResults()}
              tintColor={colors.accent}
              colors={[colors.accent]}
            />
          ) : undefined
        }
        contentContainerStyle={[
          styles.scrollContent,
          {
            paddingStart: insets.left + spacing.s2,
            paddingEnd: insets.right + spacing.s2,
            paddingBottom: scrollBottomPad,
          },
        ]}
      >
        {adapterMode === 'loading' && !isLiveMode ? (
          <StateView state="loading" skeleton="list" />
        ) : phase === 'searching' ? (
          <View style={styles.sectionStack}>
            <Panel>
              <ThemedText variant="title">
                {query.trim() || 'Every role in your profile'}
              </ThemedText>
              <ThemedText tone="secondary">
                {cities.length > 0 ? cities.join(', ') : 'Places from your profile'}
              </ThemedText>
              <View style={styles.progressRow}>
                <ActivityIndicator size="small" color={colors.accent} />
                <ThemedText variant="caption" tone="secondary" style={styles.flex}>
                  {runState?.queued === true || runState?.state === 'queued'
                    ? 'Waiting for your server to start this search.'
                    : `Looking on ${
                        activeSites.map((id) => boardName(id)).join(', ')
                      } and comparing each job with your profile.`}
                </ThemedText>
              </View>
              <ThemedText variant="caption" tone="tertiary">
                You can leave this screen. The search keeps running on your server.
              </ThemedText>
            </Panel>

            {searchError ? (
              <NoticeBanner
                tone="danger"
                message={searchError}
                actionLabel={runId && liveApi ? 'Try again' : undefined}
                onAction={runId && liveApi ? () => void pollBoardRun(runId, generationRef.current) : undefined}
              />
            ) : null}

            {runId && liveApi ? (
              <ActionButton
                label="View search progress"
                variant="secondary"
                onPress={() => router.push(runDetailHref(runId))}
              />
            ) : null}
          </View>
        ) : phase === 'results' ? (
          <View style={styles.sectionStack}>
            <ThemedText variant="display" tnum>
              {`${results.length} ${results.length === 1 ? 'job' : 'jobs'} found`}
            </ThemedText>

            {searchError ? <NoticeBanner tone="danger" message={searchError} /> : null}
            {searchWarning ? <NoticeBanner tone="attention" message={searchWarning} /> : null}

            {skippedSummary.length > 0 ? (
              <NoticeBanner
                tone="attention"
                message={`${skippedSummary.length} skipped: ${Array.from(
                  new Set(skippedSummary.map((s) => s.reason))
                )
                  .slice(0, 3)
                  .join(' · ')}`}
              />
            ) : null}

            {applyRuns.length > 0 ? (
              <NoticeBanner
                tone="accent"
                message={
                  applyRuns.length === 1
                    ? 'Application run started. Each job updates once confirmed.'
                    : `${applyRuns.length} application runs started.`
                }
                actionLabel={applyRuns.length === 1 ? 'Follow progress' : 'Open Runs'}
                onAction={() =>
                  router.push(
                    applyRuns.length === 1
                      ? runDetailHref(applyRuns[0])
                      : asHref('/(tabs)/runs')
                  )
                }
              />
            ) : null}

            {results.length > 0 ? (
              <>
                <View style={styles.resultsToolbar}>
                  {selecting ? (
                    <ActionButton
                      label={allSelectablePicked ? 'Clear selection' : 'Select all'}
                      variant="quiet"
                      dense
                      disabled={applying || selectableIds.length === 0}
                      onPress={toggleSelectAll}
                    />
                  ) : (
                    <ThemedText variant="caption" tone="secondary" style={styles.flex}>
                      Tap a job to inspect it, or hold to select several.
                    </ThemedText>
                  )}
                  {!selecting && selectableIds.length > 0 ? (
                    <ActionButton
                      label="Select several"
                      variant="quiet"
                      dense
                      disabled={applying}
                      onPress={() => setPicking(true)}
                    />
                  ) : null}
                </View>

                <View
                  style={[
                    styles.resultsGroup,
                    { backgroundColor: colors.surfacePanel, borderTopColor: colors.specularTop },
                  ]}
                >
                  {results.map((item, index) => (
                    <React.Fragment key={`${item.job.id}-${index}`}>
                      {index > 0 ? (
                        <View style={[styles.divider, { backgroundColor: colors.borderSubtle }]} />
                      ) : null}
                      <SearchResultRow
                        item={item}
                        selecting={selecting}
                        selected={pickedIds.has(item.job.id)}
                        busy={applying}
                        onOpen={openJobDetail}
                        onToggleSelect={togglePickJob}
                        onReview={handleReviewSingle}
                      />
                    </React.Fragment>
                  ))}
                </View>

                {runId && !isDemoResults ? (
                  <ActionButton
                    label="Open in Jobs"
                    icon={Briefcase}
                    variant="secondary"
                    onPress={() =>
                      router.push(asHref(`/(tabs)/jobs?run_id=${encodeURIComponent(runId)}`))
                    }
                  />
                ) : null}
                <ActionButton label="Change the search" variant="quiet" onPress={newSearch} />
              </>
            ) : (
              <Panel>
                <StateView
                  state="empty"
                  title="No matches this time"
                  message="Try another role, another place, or more job boards. Profile filters can also narrow results."
                  actionLabel="Change the search"
                  onAction={newSearch}
                />
              </Panel>
            )}
          </View>
        ) : mode === 'boards' || mode === 'career' ? (
          <View style={styles.sectionStack}>
            {searchError ? (
              <NoticeBanner
                tone="danger"
                message={searchError}
                actionLabel={
                  searchError === NO_BOARDS_ERROR || searchError === TOO_MANY_LINKS_ERROR
                    ? 'Open job boards'
                    : runId && liveApi
                      ? 'View search progress'
                      : undefined
                }
                onAction={
                  searchError === NO_BOARDS_ERROR || searchError === TOO_MANY_LINKS_ERROR
                    ? () => setBoardsSheetOpen(true)
                    : runId && liveApi
                      ? () => router.push(runDetailHref(runId))
                      : undefined
                }
              />
            ) : null}

            <View style={styles.stackTight}>
              <SearchField
                label={mode === 'career' ? 'Role filter (optional)' : 'Role'}
                icon={Search}
                placeholder="All roles in my profile"
                value={query}
                onChangeText={setQuery}
                onClear={() => setQuery('')}
                returnKeyType="search"
                onSubmitEditing={startBoardSearch}
              />
              <RoleChips roles={profileRoles} selected={singleRoleSelected} onToggle={toggleSingleRole} />
            </View>

            {mode === 'career' ? (
              <View style={styles.stackTight}>
                <SearchField
                  label={`Company or career page links (optional, max ${MAX_CAREER_LINKS})`}
                  icon={Globe}
                  placeholder="acme.com/careers, jobs.lever.co/example"
                  value={careerLinksText}
                  onChangeText={(text) => {
                    setCareerLinksText(text);
                    if (searchError === TOO_MANY_LINKS_ERROR) setSearchError(null);
                  }}
                  multiline
                  keyboardType="url"
                  autoCapitalize="none"
                  autoCorrect={false}
                />
                <ThemedText
                  variant="caption"
                  tone={
                    parsedCareerUrls.length > MAX_CAREER_LINKS || invalidCareerUrls.length > 0
                      ? 'danger'
                      : 'tertiary'
                  }
                  tnum
                >
                  {invalidCareerUrls.length > 0
                    ? `Check link format: ${invalidCareerUrls.slice(0, 2).join(', ')}`
                    : parsedCareerUrls.length > 0
                      ? `${parsedCareerUrls.length} / ${MAX_CAREER_LINKS} links added. Leave empty to scan saved company career pages.`
                      : 'Leave empty to scan saved company career pages, or paste up to 10 links separated by commas or lines.'}
                </ThemedText>
              </View>
            ) : null}

            <HairlineGroup>
              <HairlineRow
                icon={MapPin}
                title="Where"
                subtitle={cities.length > 0 ? cities.join(', ') : 'Places from your profile'}
                onPress={() => setPlacesSheetOpen(true)}
              />
              {mode === 'boards' ? (
                <HairlineRow
                  icon={Globe}
                  title="Job boards"
                  subtitle={chosenBoardNames.length > 0 ? chosenBoardNames.join(', ') : 'None chosen'}
                  onPress={() => setBoardsSheetOpen(true)}
                />
              ) : null}
              <HairlineRow
                icon={Zap}
                title="Apply automatically"
                subtitle={
                  !autoApply
                    ? 'Off. You pick the jobs.'
                    : practiceMode || !realActionsAllowed
                      ? 'Matching applications are filled in after the search, not sent.'
                      : 'Real applications are sent to matching jobs after the search.'
                }
                trailing={
                  <Switch
                    accessibilityLabel="Apply automatically"
                    value={autoApply}
                    onValueChange={setAutoApply}
                    trackColor={{ true: colors.accent, false: colors.borderStrong }}
                    thumbColor={colors.surface}
                  />
                }
              />
              {autoApply ? (
                <HairlineRow
                  icon={ShieldCheck}
                  title="Practice mode"
                  subtitle={
                    !realActionsAllowed
                      ? 'Live sends are blocked by your server.'
                      : practiceMode
                        ? 'This search only — nothing is sent or submitted.'
                        : 'Off for this search. We ask to confirm before starting.'
                  }
                  trailing={
                    <Switch
                      accessibilityLabel="Practice mode for this search"
                      value={!realActionsAllowed ? true : practiceMode}
                      disabled={!realActionsAllowed}
                      onValueChange={setPracticeMode}
                      trackColor={{ true: colors.accent, false: colors.danger }}
                      thumbColor={colors.surface}
                    />
                  }
                />
              ) : null}
            </HairlineGroup>

            {cities.length > 0 ? (
              <View style={styles.chipWrap}>
                {cities.map((city) => (
                  <Pressable
                    key={city}
                    accessibilityRole="button"
                    accessibilityLabel={`Remove ${city}`}
                    onPress={() => removeCity(city)}
                    style={[
                      styles.cityChip,
                      { backgroundColor: colors.accentSoft, borderColor: colors.borderSubtle },
                    ]}
                  >
                    <ThemedText variant="caption" color={colors.accentInk} numberOfLines={1}>
                      {city}
                    </ThemedText>
                    <X size={14} strokeWidth={2} color={colors.accentInk} />
                  </Pressable>
                ))}
              </View>
            ) : null}

            <ActionButton
              label={startButtonLabel}
              icon={Search}
              disabled={mode === 'boards' && sites.length === 0}
              onPress={startBoardSearch}
            />
            {!autoApply ? (
              <ThemedText variant="caption" tone="tertiary" style={styles.centerText}>
                Searching only reads listings. Nothing is sent.
              </ThemedText>
            ) : null}
          </View>
        ) : mode === 'posts' ? (
          <View style={styles.sectionStack}>
            <View style={styles.stackTight}>
              <SearchField
                label="Keywords (optional)"
                icon={Search}
                placeholder="All roles in my profile"
                value={postKeywords}
                onChangeText={setPostKeywords}
                onClear={() => setPostKeywords('')}
              />
              <RoleChips roles={profileRoles} selected={postRoleSelected} onToggle={togglePostRole} />
            </View>

            <View style={styles.stackTight}>
              <SearchField
                label="Locations (optional)"
                icon={MapPin}
                placeholder="City, region or Remote"
                value={postLocations}
                onChangeText={setPostLocations}
                onClear={() => setPostLocations('')}
              />
              {profileLocations.length > 0 ? (
                <RoleChips
                  roles={profileLocations}
                  selected={postLocSelected}
                  onToggle={togglePostLocation}
                />
              ) : null}
              <ThemedText variant="caption" tone="tertiary">
                Separate several roles or places with commas.
              </ThemedText>
            </View>

            <ActionButton
              label="Look through hiring posts"
              icon={Newspaper}
              loading={postBusy}
              onPress={() => void runHiringPostsScan()}
            />

            <ThemedText variant="caption" tone="tertiary" style={styles.centerText}>
              Practice mode: nothing is sent. Recruiters often post openings before they reach a job board.
            </ThemedText>

            {postError ? <NoticeBanner tone="danger" message={postError} /> : null}
            {postSummary ? (
              <NoticeBanner
                tone="accent"
                message={postSummary}
                actionLabel={postRunId && liveApi ? 'View search progress' : undefined}
                onAction={postRunId && liveApi ? () => router.push(runDetailHref(postRunId)) : undefined}
              />
            ) : null}

            {postItems.length > 0 ? (
              <View style={styles.stackTight}>
                <ThemedText variant="title" tnum>
                  {`Results (${postItems.length})`}
                </ThemedText>
                <View
                  style={[
                    styles.resultsGroup,
                    { backgroundColor: colors.surfacePanel, borderTopColor: colors.specularTop },
                  ]}
                >
                  {postItems.map((item, idx) => (
                    <React.Fragment key={item.key}>
                      {idx > 0 ? (
                        <View style={[styles.divider, { backgroundColor: colors.borderSubtle }]} />
                      ) : null}
                      <HiringPostRow item={item} onSaveEmail={openSavePostEmail} />
                    </React.Fragment>
                  ))}
                </View>
              </View>
            ) : null}
          </View>
        ) : (
          <View style={styles.sectionStack}>
            <SearchField
              label="Company or website"
              icon={Search}
              placeholder="Acme or acme.com"
              value={companyQuery}
              onChangeText={setCompanyQuery}
              onClear={() => setCompanyQuery('')}
              autoCapitalize="none"
              autoCorrect={false}
              returnKeyType="search"
              onSubmitEditing={() => void runFindHr()}
            />

            <ActionButton
              label="Find HR emails"
              icon={Search}
              loading={hrBusy}
              onPress={() => void runFindHr()}
            />

            <ScrollView
              horizontal
              showsHorizontalScrollIndicator={false}
              contentContainerStyle={styles.quickActionsRow}
            >
              <ActionButton
                label="Send HR emails"
                icon={Send}
                variant="secondary"
                dense
                onPress={() => {
                  setSendHrPractice(true);
                  setSendHrError(null);
                  setSendHrOpen(true);
                }}
              />
              <ActionButton
                label="All HR contacts"
                icon={Users}
                variant="secondary"
                dense
                onPress={() => router.push(asHref('/contacts'))}
              />
              <ActionButton
                label="Add a contact"
                icon={UserPlus}
                variant="secondary"
                dense
                onPress={() => {
                  setNewEmail('');
                  setNewSourceUrl('');
                  setNewCompany(companyQuery.trim());
                  setNewRole('');
                  setNewCity(cities[0] ?? '');
                  setAddContactError(null);
                  setAddContactOpen(true);
                }}
              />
            </ScrollView>

            {hrNotice ? (
              <NoticeBanner
                tone="accent"
                message={hrNotice}
                actionLabel={hrRunId && liveApi ? 'Open progress' : undefined}
                onAction={hrRunId && liveApi ? () => router.push(runDetailHref(hrRunId)) : undefined}
              />
            ) : null}

            <View style={styles.stackTight}>
              <View style={styles.sectionHead}>
                <ThemedText variant="title" tnum style={styles.flex}>
                  {`Best contacts (${bestContacts.length})`}
                </ThemedText>
                <ActionButton
                  label={`See all ${hrContacts.length}`}
                  variant="quiet"
                  dense
                  onPress={() => router.push(asHref('/contacts'))}
                />
              </View>
              {shownBestContacts.length === 0 ? (
                <Panel>
                  <ThemedText tone="secondary">
                    {companyQuery.trim()
                      ? `No high-confidence contact matches "${companyQuery.trim()}". Tap Find HR emails to look it up.`
                      : 'No high-confidence contacts yet. Tap Find HR emails to search by city or company.'}
                  </ThemedText>
                </Panel>
              ) : (
                <HairlineGroup>
                  {shownBestContacts.map((contact) => (
                    <HrContactPreviewRow
                      key={contact.id}
                      contact={contact}
                      onPress={() => router.push(asHref('/contacts'))}
                    />
                  ))}
                </HairlineGroup>
              )}
            </View>

            <HairlineGroup title="WhatsApp">
              <HairlineRow
                icon={MessageCircle}
                title="WhatsApp"
                subtitle={waSummary.subtitle}
                trailing={<StatusChip label={waSummary.badge} tone={waSummary.tone} />}
                onPress={waSummary.onPress}
              />
            </HairlineGroup>
          </View>
        )}
      </KeyboardAwareScrollView>

      {/* Sticky multi-select action bar above the grounded tab bar */}
      {selecting ? (
        <View
          style={[
            styles.selectionBar,
            {
              bottom: selectionBarInset,
              backgroundColor: colors.surfacePanel,
              borderTopColor: colors.borderSubtle,
              paddingStart: insets.left + spacing.s2,
              paddingEnd: insets.right + spacing.s2,
            },
          ]}
        >
          <ThemedText strong tnum style={styles.flex}>
            {`${pickedIds.size} selected`}
          </ThemedText>
          <ActionButton
            label="Review selected"
            loading={applying}
            disabled={pickedIds.size === 0 || applying}
            onPress={() => openBatchReview(selectedItems)}
          />
        </View>
      ) : null}

      {/* Multi-city picker sheet */}
      <RecessedBottomSheet
        visible={placesSheetOpen}
        onClose={() => {
          if (cityInput.trim()) commitCityInput();
          setPlacesSheetOpen(false);
        }}
      >
        <ThemedText variant="title">Where</ThemedText>
        <SearchField
          icon={MapPin}
          placeholder="City, country or Remote"
          value={cityInput}
          onChangeText={setCityInput}
          onClear={() => setCityInput('')}
          returnKeyType="done"
          onSubmitEditing={() => commitCityInput()}
          trailing={
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Add location"
              hitSlop={spacing.s1}
              onPress={() => commitCityInput()}
              style={styles.fieldIconBtn}
            >
              <Plus size={layout.iconSm} strokeWidth={2} color={colors.accentInk} />
            </Pressable>
          }
        />
        <ThemedText variant="caption" tone="tertiary">
          Separate several places with commas.
        </ThemedText>

        {profileLocations.length > 0 ? (
          <View style={styles.stackTight}>
            <ThemedText variant="caption" tone="secondary">
              From your profile
            </ThemedText>
            <View style={styles.chipWrap}>
              {profileLocations.map((loc) => {
                const active = cities.some((c) => c.toLowerCase() === loc.toLowerCase());
                return (
                  <Pressable
                    key={loc}
                    accessibilityRole="button"
                    accessibilityState={{ selected: active }}
                    onPress={() => {
                      hapticSelection();
                      toggleProfileCity(loc);
                    }}
                    style={[
                      styles.pillChip,
                      {
                        borderColor: active ? colors.accent : colors.borderStrong,
                        backgroundColor: active ? colors.accentSoft : colors.surface,
                      },
                    ]}
                  >
                    <ThemedText variant="caption" color={active ? colors.accentInk : colors.inkSecondary}>
                      {loc}
                    </ThemedText>
                  </Pressable>
                );
              })}
            </View>
          </View>
        ) : null}

        {cities.length === 0 ? (
          <Panel>
            <ThemedText tone="secondary">
              No place added. The search uses the places in your profile.
            </ThemedText>
          </Panel>
        ) : (
          <HairlineGroup title={`Selected (${cities.length})`}>
            {cities.map((city) => (
              <HairlineRow
                key={city}
                title={city}
                trailing={
                  <Pressable
                    accessibilityRole="button"
                    accessibilityLabel={`Remove ${city}`}
                    hitSlop={spacing.s1}
                    onPress={() => removeCity(city)}
                    style={styles.fieldIconBtn}
                  >
                    <X size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
                  </Pressable>
                }
              />
            ))}
          </HairlineGroup>
        )}

        <ActionButton
          label="Done"
          onPress={() => {
            if (cityInput.trim()) commitCityInput();
            setPlacesSheetOpen(false);
          }}
        />
      </RecessedBottomSheet>

      {/* Boards picker sheet */}
      <RecessedBottomSheet visible={boardsSheetOpen} onClose={() => setBoardsSheetOpen(false)}>
        <ThemedText variant="title">Job boards</ThemedText>
        <HairlineGroup>
          {BOARDS.map((board) => {
            const checked = sites.includes(board.id);
            return (
              <HairlineRow
                key={board.id}
                title={board.label}
                subtitle={board.subtitle}
                accessibilityRole="checkbox"
                accessibilityState={{ checked }}
                onPress={() => toggleSite(board.id)}
                trailing={
                  <View
                    style={[
                      styles.checkBadge,
                      {
                        backgroundColor: checked ? colors.accent : 'transparent',
                        borderColor: checked ? colors.accent : colors.borderStrong,
                      },
                    ]}
                  >
                    {checked ? <Check size={14} strokeWidth={2.5} color={colors.onAccent} /> : null}
                  </View>
                }
              />
            );
          })}
        </HairlineGroup>
        <ThemedText variant="caption" tone="tertiary">
          Google Jobs and Glassdoor use an OpenWeb Ninja or SerpApi key from Settings. Free Feeds need no key.
        </ThemedText>

        {sites.includes('career') ? (
          <View style={styles.stackTight}>
            <SearchField
              label={`Company or career page links (optional, max ${MAX_CAREER_LINKS})`}
              placeholder="acme.com/careers, jobs.lever.co/example"
              value={careerLinksText}
              onChangeText={(text) => {
                setCareerLinksText(text);
                if (searchError === TOO_MANY_LINKS_ERROR) setSearchError(null);
              }}
              multiline
              keyboardType="url"
              autoCapitalize="none"
              autoCorrect={false}
            />
            <ThemedText
              variant="caption"
              tone={
                parsedCareerUrls.length > MAX_CAREER_LINKS || invalidCareerUrls.length > 0
                  ? 'danger'
                  : 'tertiary'
              }
              tnum
            >
              {invalidCareerUrls.length > 0
                ? `Check link format: ${invalidCareerUrls.slice(0, 2).join(', ')}`
                : `${parsedCareerUrls.length} / ${MAX_CAREER_LINKS} links`}
            </ThemedText>
          </View>
        ) : null}

        <ActionButton label="Done" onPress={() => setBoardsSheetOpen(false)} />
      </RecessedBottomSheet>

      {/* Confirm live auto-apply sheet */}
      <RecessedBottomSheet
        visible={confirmLiveOpen}
        onClose={() => setConfirmLiveOpen(false)}
        dismissOnScrim={false}
      >
        <ThemedText variant="title">Apply to new matches automatically?</ThemedText>
        <ThemedText tone="secondary">
          This search can submit forms and send application emails for matching jobs using your saved resume and profile. It does not change your global practice setting.
        </ThemedText>
        <ActionButton
          label="Confirm live search"
          variant="danger"
          onPress={() => {
            setConfirmLiveOpen(false);
            void executeBoardSearch();
          }}
        />
        <ActionButton
          label="Keep reviewing"
          variant="quiet"
          onPress={() => setConfirmLiveOpen(false)}
        />
      </RecessedBottomSheet>

      {/* Per-batch apply review sheet */}
      <RecessedBottomSheet
        visible={batchReviewItems !== null}
        onClose={() => {
          if (!applying) setBatchReviewItems(null);
        }}
        locked={applying}
      >
        {batchReviewItems ? (
          <>
            <ThemedText variant="title">
              {`Review ${batchReviewItems.length} job${batchReviewItems.length === 1 ? '' : 's'}`}
            </ThemedText>
            <HairlineGroup>
              {batchReviewItems.slice(0, 5).map((item) => (
                <HairlineRow
                  key={item.job.id}
                  title={item.job.title}
                  subtitle={`${item.job.company} · ${platformLabel(item.job.platform)}`}
                />
              ))}
              {batchReviewItems.length > 5 ? (
                <HairlineRow title={`+${batchReviewItems.length - 5} more selected`} />
              ) : null}
            </HairlineGroup>

            <HairlineGroup>
              <HairlineRow
                icon={ShieldCheck}
                title="Practice first"
                subtitle={
                  !realActionsAllowed
                    ? 'Live sends are blocked by your server.'
                    : batchPractice
                      ? 'Fills in applications without sending them.'
                      : 'Off — real applications will be submitted.'
                }
                trailing={
                  <Switch
                    accessibilityLabel="Practice first for this batch"
                    value={!realActionsAllowed ? true : batchPractice}
                    disabled={!realActionsAllowed || applying}
                    onValueChange={setBatchPractice}
                    trackColor={{ true: colors.accent, false: colors.danger }}
                    thumbColor={colors.surface}
                  />
                }
              />
            </HairlineGroup>

            <ActionButton
              label={
                batchPractice || !realActionsAllowed
                  ? `Practice apply (${batchReviewItems.length})`
                  : `Apply now (${batchReviewItems.length})`
              }
              variant={batchPractice || !realActionsAllowed ? 'primary' : 'danger'}
              loading={applying}
              onPress={() => void confirmBatchApply()}
            />
            <ActionButton
              label="Cancel"
              variant="quiet"
              disabled={applying}
              onPress={() => setBatchReviewItems(null)}
            />
          </>
        ) : null}
      </RecessedBottomSheet>

      {/* Add HR contact sheet */}
      <RecessedBottomSheet
        visible={addContactOpen}
        onClose={() => {
          if (!addContactBusy) setAddContactOpen(false);
        }}
        locked={addContactBusy}
      >
        <ThemedText variant="title">Add a contact</ThemedText>
        {addContactError ? <NoticeBanner tone="danger" message={addContactError} /> : null}
        <SearchField
          label="Email"
          placeholder="hr@company.com"
          value={newEmail}
          onChangeText={setNewEmail}
          keyboardType="email-address"
          autoCapitalize="none"
          autoCorrect={false}
        />
        <SearchField
          label="Source URL"
          placeholder="https://www.linkedin.com/posts/..."
          value={newSourceUrl}
          onChangeText={setNewSourceUrl}
          keyboardType="url"
          autoCapitalize="none"
          autoCorrect={false}
        />
        <SearchField label="Company (optional)" placeholder="Company name" value={newCompany} onChangeText={setNewCompany} />
        <SearchField label="Role (optional)" placeholder="Role title" value={newRole} onChangeText={setNewRole} />
        <SearchField label="City (optional)" placeholder="Bengaluru or Remote" value={newCity} onChangeText={setNewCity} />
        <HairlineGroup>
          <HairlineRow
            title="Post asks for resume"
            trailing={
              <Switch
                accessibilityLabel="Post asks for resume"
                value={newAsksResume}
                onValueChange={setNewAsksResume}
                trackColor={{ true: colors.accent, false: colors.borderStrong }}
                thumbColor={colors.surface}
              />
            }
          />
        </HairlineGroup>
        <ActionButton
          label="Save contact"
          loading={addContactBusy}
          onPress={() => void submitAddContact()}
        />
      </RecessedBottomSheet>

      {/* Send HR emails sheet */}
      <RecessedBottomSheet
        visible={sendHrOpen}
        onClose={() => {
          if (!sendHrBusy) setSendHrOpen(false);
        }}
        locked={sendHrBusy}
      >
        <ThemedText variant="title">Send HR emails</ThemedText>
        {sendHrError ? <NoticeBanner tone="danger" message={sendHrError} /> : null}
        <SearchField
          label="Max emails"
          placeholder="10"
          value={sendHrLimit}
          onChangeText={setSendHrLimit}
          keyboardType="number-pad"
        />
        <HairlineGroup>
          <HairlineRow
            icon={ShieldCheck}
            title="Practice mode"
            subtitle={
              !realActionsAllowed
                ? 'Live sends are blocked by your server.'
                : sendHrPractice
                  ? 'Builds drafts only. Nothing is sent.'
                  : 'Emails are really sent from your connected Gmail.'
            }
            trailing={
              <Switch
                accessibilityLabel="Practice mode for HR emails"
                value={!realActionsAllowed ? true : sendHrPractice}
                disabled={!realActionsAllowed || sendHrBusy}
                onValueChange={setSendHrPractice}
                trackColor={{ true: colors.accent, false: colors.danger }}
                thumbColor={colors.surface}
              />
            }
          />
        </HairlineGroup>
        <ActionButton
          label={sendHrPractice || !realActionsAllowed ? 'Preview HR email batch' : 'Send HR emails now'}
          variant={sendHrPractice || !realActionsAllowed ? 'primary' : 'danger'}
          loading={sendHrBusy}
          onPress={() => void submitSendHrEmails()}
        />
        <ActionButton
          label="Open full tool screen"
          variant="quiet"
          onPress={() => {
            setSendHrOpen(false);
            router.push(asHref('/(tabs)/agent/tool/send_hr_emails'));
          }}
        />
      </RecessedBottomSheet>
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1 },
  flex: { flex: 1 },
  alignStart: { alignSelf: 'flex-start' },
  centerText: { textAlign: 'center' },
  systemFont: { fontFamily: undefined },
  scrollContent: {
    width: '100%',
    maxWidth: layout.readingMaxWidth,
    alignSelf: 'center',
    paddingTop: spacing.s2,
    gap: spacing.s2,
  },
  sectionStack: { gap: spacing.s2 },
  stackTight: { gap: spacing.s1 },
  headerIconBtn: {
    width: layout.minTouchTarget,
    height: layout.minTouchTarget,
    alignItems: 'center',
    justifyContent: 'center',
  },
  modeTrack: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.micro,
    padding: spacing.micro,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    borderCurve: BORDER_CURVE,
  },
  modePill: {
    minHeight: layout.pillVisualHeight,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: spacing.micro,
    paddingHorizontal: spacing.s1 + spacing.micro,
    borderRadius: radius.sm,
    borderCurve: BORDER_CURVE,
  },
  fieldWrap: { gap: spacing.micro },
  fieldShell: {
    minHeight: layout.minTouchTarget,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
    paddingHorizontal: spacing.s2,
    borderWidth: 1,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
  },
  fieldShellMulti: {
    minHeight: spacing.s8 * 1.5,
    alignItems: 'flex-start',
    paddingVertical: spacing.s1,
  },
  iconTop: { marginTop: spacing.micro },
  fieldInput: { flex: 1, minWidth: 0, paddingVertical: spacing.s1 },
  fieldInputMulti: { textAlignVertical: 'top', minHeight: spacing.s8 },
  fieldIconBtn: {
    minWidth: spacing.s4,
    minHeight: spacing.s4,
    alignItems: 'center',
    justifyContent: 'center',
  },
  chipWrap: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  pillChip: {
    minHeight: layout.pillVisualHeight,
    paddingHorizontal: spacing.s2,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: radius.full,
    borderWidth: 1,
  },
  cityChip: {
    minHeight: layout.pillVisualHeight,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.micro,
    paddingHorizontal: spacing.s1 + spacing.micro,
    borderRadius: radius.full,
    borderWidth: 1,
  },
  notice: {
    padding: spacing.s2,
    gap: spacing.s1,
    borderRadius: radius.md,
    borderWidth: 1,
    borderCurve: BORDER_CURVE,
  },
  noticeRow: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.s1 },
  noticeIcon: { marginTop: 2 },
  progressRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.s2 },
  resultsToolbar: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.s1,
  },
  resultsGroup: {
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderTopWidth: StyleSheet.hairlineWidth,
    padding: spacing.s1,
  },
  divider: { height: StyleSheet.hairlineWidth, marginHorizontal: spacing.s1 },
  resultRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.s1 + spacing.micro,
    padding: spacing.s1,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
  },
  monogram: {
    width: spacing.s5,
    height: spacing.s5,
    borderRadius: radius.full,
    borderWidth: StyleSheet.hairlineWidth,
    alignItems: 'center',
    justifyContent: 'center',
    marginTop: 2,
  },
  resultBody: { flex: 1, minWidth: 0, gap: spacing.micro },
  resultTop: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 },
  resultBadges: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.s1, marginTop: spacing.micro },
  rowActionWrap: { alignSelf: 'flex-start', marginTop: spacing.micro },
  selectBox: {
    width: layout.minTouchTarget,
    height: layout.minTouchTarget,
    alignItems: 'center',
    justifyContent: 'center',
  },
  selectionBar: {
    position: 'absolute',
    left: 0,
    right: 0,
    minHeight: layout.dockHeight,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s2,
    paddingVertical: spacing.s1,
    borderTopWidth: StyleSheet.hairlineWidth,
  },
  postRow: { padding: spacing.s1, gap: spacing.s1 },
  emailList: { gap: spacing.micro },
  emailRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
    paddingStart: spacing.s1 + spacing.micro,
    paddingEnd: spacing.micro,
    paddingVertical: spacing.micro,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    borderCurve: BORDER_CURVE,
  },
  quickActionsRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
  },
  sectionHead: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
  },
  checkBadge: {
    width: spacing.s3,
    height: spacing.s3,
    borderRadius: radius.sm,
    borderWidth: 1.5,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
