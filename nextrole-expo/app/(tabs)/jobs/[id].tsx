import { Image } from 'expo-image';
import { router, useLocalSearchParams } from 'expo-router';
import {
  AlertTriangle,
  Check,
  Copy,
  ExternalLink,
  Globe,
  ListChecks,
  Mail,
  MessageCircle,
  Phone,
  RefreshCw,
  Share2,
  ShieldCheck,
  UserSearch,
  Users,
  X,
} from 'lucide-react-native';
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Linking, Pressable, Share, StyleSheet, View } from 'react-native';

import {
  ActionButton,
  asHref,
  HairlineGroup,
  HairlineRow,
  HeroHeader,
  MatchBadge,
  QuotaRing,
  RecessedBottomSheet,
  runDetailHref,
  ScreenScroll,
  StateView,
  StatusChip,
  ThemedText,
} from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { receiptCheckText } from '@/state/liveActions';
import { loadCredentials } from '@/storage/secureStore';
import { BORDER_CURVE, layout, radius, spacing, useTheme } from '@/theme';
import type { Job } from '@/types';
import { formatPercent, formatRelativeTime, formatSalaryRange, hapticSelection, platformLabel } from '@/utils';

import { DataGate, goBack, Panel, useHasData, useReviewActions } from '../home/_layout';
import {
  canApply,
  canRetryCompanySite,
  isRetryBlocked,
  isSafeHttpUrl,
  jobMethodLabel,
  jobStatusLabel,
  jobUsefulReason,
  pageHost,
  phoneHandoffPlatform,
  phoneHandoffUrl,
  readableReason,
  TextField,
  useApplyReceipt,
} from './_layout';

type Obj = Record<string, unknown>;

interface EditableQuestion {
  id: number;
  question: string;
  options: string[];
  multi: boolean;
  answer: string;
  scope?: string;
  company?: string;
}

interface ExtraJobMeta {
  taskId?: number;
  detail?: string;
  screenshot?: string;
  missingAnswers: string[];
  questions: EditableQuestion[];
  outcomeEvidence?: string;
  outcomeAt?: string;
  outcomeReason?: string;
  applicationDryRun?: boolean;
  routeIssue?: string;
  contact?: string;
  experienceText?: string;
  employerUrl?: string;
  boardUrl?: string;
  manualEmployerLink?: boolean;
  canReopenForm?: boolean;
  notSent?: boolean;
  likelyNotSent?: boolean;
  duplicateOf?: Job['duplicate_of'];
}

interface MatchReport {
  resumeReadable: boolean;
  coveragePct: number | null;
  matchedSkills: string[];
  missingSkills: string[];
  minYears?: number | null;
  profileYears?: number | null;
  evidence: string[];
  note: string;
}

interface OutreachResult {
  tool: 'compose_email' | 'find_contact' | 'generate_linkedin_pitch';
  title: string;
  subject?: string;
  body: string;
  rawText: string;
}

const asObj = (v: unknown): Obj => (typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Obj) : {});
const str = (v: unknown): string => (typeof v === 'string' ? v.trim() : '');
const numOrUndef = (v: unknown): number | undefined => {
  const n = Number(v);
  return Number.isFinite(n) && n > 0 ? n : undefined;
};

function parseQuestions(raw: unknown): EditableQuestion[] {
  if (!Array.isArray(raw)) return [];
  const out: EditableQuestion[] = [];
  for (const item of raw) {
    const q = asObj(item);
    const id = Number(q.id);
    const text = str(q.question) || str(q.label);
    if (!Number.isFinite(id) || id <= 0 || !text) continue;
    const options = Array.isArray(q.options) ? q.options.map((o) => String(o).trim()).filter(Boolean) : [];
    const multi = q.multi === true || q.qtype === 'checkbox_group';
    out.push({
      id,
      question: text,
      options,
      multi,
      answer: str(q.answer),
      scope: typeof q.scope === 'string' ? q.scope.trim() : undefined,
      company: str(q.company) || undefined,
    });
  }
  return out;
}

function parseMultiAnswer(raw: string): string[] {
  const trimmed = raw.trim();
  if (!trimmed) return [];
  if (trimmed.startsWith('[')) {
    try {
      const parsed: unknown = JSON.parse(trimmed);
      if (Array.isArray(parsed)) return parsed.map((x) => String(x).trim()).filter(Boolean);
    } catch {
      // fall through
    }
  }
  return trimmed
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean);
}

function titleCase(s: string): string {
  return s
    .split(/\s+/)
    .filter(Boolean)
    .map((w) => w[0].toUpperCase() + w.slice(1))
    .join(' ');
}

function questionScopeSummary(questions: EditableQuestion[], company: string, saved: boolean): string {
  const verb = saved ? 'Saved' : 'Will be saved';
  const mixed = `Each answer ${saved ? 'is' : 'will be'} saved only for its matching company, country, or general field.`;
  if (questions.length === 0 || !questions.every((q) => q.scope !== undefined)) return mixed;
  const scopes = questions.map((q) => (q.scope ?? '').trim());
  if (scopes.every((s) => s === '')) return `${verb} for every later form that asks the same thing.`;
  const unique = new Set(scopes);
  if (scopes.some((s) => s === '') || unique.size !== 1) return mixed;
  const scope = scopes[0];
  if (scope.endsWith('@__unknown_location__')) {
    return `${verb} for ${company || 'this company'} only — location unknown, so it will not be reused in other countries.`;
  }
  if (scope.includes('@')) {
    const [compPart, locPart] = scope.split('@');
    const cName = questions[0].company || company || titleCase(compPart.trim());
    const lName = !locPart || locPart.trim() === '__unknown_location__' ? 'Location unknown' : titleCase(locPart.trim());
    return `${verb} only for ${cName} · ${lName}.`;
  }
  if (scope === '__unknown_company__') return mixed;
  return `${verb} only for ${company || 'this company'} (not shared with other companies).`;
}

function sameOriginPortsMatch(a: URL, b: URL): boolean {
  const portOf = (u: URL) => u.port || (u.protocol === 'https:' ? '443' : '80');
  return (
    a.protocol === b.protocol &&
    a.hostname.toLowerCase() === b.hostname.toLowerCase() &&
    portOf(a) === portOf(b)
  );
}

function formatOutreachPayload(
  tool: OutreachResult['tool'],
  raw: unknown,
  fallbackTitle: string
): OutreachResult {
  const r = asObj(raw);
  const title =
    tool === 'compose_email'
      ? 'Draft application email'
      : tool === 'find_contact'
        ? 'Find a contact'
        : 'LinkedIn introduction';

  if (tool === 'compose_email') {
    const subject = str(r.subject) || fallbackTitle;
    const body = str(r.body) || str(r.email_body) || str(r.draft) || str(r.text) || str(r.message);
    const composed = body || JSON.stringify(r, null, 2);
    return { tool, title, subject, body: composed, rawText: `Subject: ${subject}\n\n${composed}` };
  }
  if (tool === 'generate_linkedin_pitch') {
    const pitch = str(r.pitch) || str(r.message) || str(r.draft) || str(r.text) || str(r.note);
    const composed = pitch || JSON.stringify(r, null, 2);
    return { tool, title, body: composed, rawText: composed };
  }
  const contacts = Array.isArray(r.contacts) ? r.contacts : Array.isArray(r.emails) ? r.emails : [];
  if (contacts.length > 0) {
    const lines = contacts.map((item) => {
      if (typeof item === 'string') return item;
      const c = asObj(item);
      return [str(c.name), str(c.role), str(c.email), str(c.confidence) ? `(${str(c.confidence)})` : '']
        .filter(Boolean)
        .join(' · ');
    });
    const text = lines.filter(Boolean).join('\n');
    return { tool, title, body: text || JSON.stringify(r, null, 2), rawText: text || JSON.stringify(r, null, 2) };
  }
  const email = str(r.email);
  const note = str(r.note) || str(r.message) || str(r.summary);
  const combined = [email, note].filter(Boolean).join('\n\n') || JSON.stringify(r, null, 2);
  return { tool, title, body: combined, rawText: combined };
}

export default function JobDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const jobIdNum = Number(id);
  const { colors } = useTheme();

  const slice = useStoreSelector(
    (s) => ({
      job: s.jobs.find((j) => j.id === jobIdNum),
      todaySummary: s.todaySummary,
      liveApi: s.liveApi,
    }),
    shallowEqual
  );
  const actions = useStoreSelector(
    (s) => ({
      skipJob: s.skipJob,
      markReviewJob: s.markReviewJob,
      syncNow: s.syncNow,
    }),
    shallowEqual
  );

  const { job, todaySummary, liveApi } = slice;
  const { skipJob, markReviewJob, syncNow } = actions;

  const { busy, notice, mark } = useReviewActions();
  const apply = useApplyReceipt();
  const hasData = useHasData();

  // Extra metadata fetched defensively from /review and list_jobs in Live mode
  const [extra, setExtra] = useState<ExtraJobMeta | null>(null);
  const [screenshotSource, setScreenshotSource] = useState<{ uri: string; headers?: Record<string, string> } | null>(null);
  const [screenshotModalOpen, setScreenshotModalOpen] = useState(false);

  // Company site & phone handoff confirmation state
  const [confirmingCompanySite, setConfirmingCompanySite] = useState(false);
  const [confirmingPhone, setConfirmingPhone] = useState(false);
  const [localBusy, setLocalBusy] = useState<string | null>(null);
  const [localNotice, setLocalNotice] = useState<string | null>(null);
  const [emailNotFound, setEmailNotFound] = useState(false);

  // Inline screening Q&A drafts
  const [textDrafts, setTextDrafts] = useState<Record<number, string>>({});
  const [singleDrafts, setSingleDrafts] = useState<Record<number, string>>({});
  const [multiDrafts, setMultiDrafts] = useState<Record<number, string[]>>({});
  const [savedQids, setSavedQids] = useState<Set<number>>(() => new Set());

  // review_application outcome dialog state
  const [outcomeModal, setOutcomeModal] = useState<'applied' | 'not_submitted' | null>(null);
  const [outcomeChecked, setOutcomeChecked] = useState(false);
  const [outcomeNote, setOutcomeNote] = useState('');
  const [outcomeError, setOutcomeError] = useState<string | null>(null);
  const [outcomeRecorded, setOutcomeRecorded] = useState(false);

  // Resume match panel (on-demand only — never fires on mount)
  const [matchBusy, setMatchBusy] = useState(false);
  const [matchError, setMatchError] = useState<string | null>(null);
  const [matchReport, setMatchReport] = useState<MatchReport | null>(null);

  // Outreach inline runner state
  const [outreachBusy, setOutreachBusy] = useState<string | null>(null);
  const [outreachResult, setOutreachResult] = useState<OutreachResult | null>(null);
  const [outreachError, setOutreachError] = useState<string | null>(null);

  // Reset per-job transient state when navigating between jobs (e.g. duplicate_of link).
  useEffect(() => {
    setExtra(null);
    setScreenshotSource(null);
    setScreenshotModalOpen(false);
    setConfirmingCompanySite(false);
    setConfirmingPhone(false);
    setLocalBusy(null);
    setLocalNotice(null);
    setEmailNotFound(false);
    setTextDrafts({});
    setSingleDrafts({});
    setMultiDrafts({});
    setSavedQids(new Set());
    setOutcomeModal(null);
    setOutcomeChecked(false);
    setOutcomeNote('');
    setOutcomeError(null);
    setOutcomeRecorded(false);
    setMatchBusy(false);
    setMatchError(null);
    setMatchReport(null);
    setOutreachBusy(null);
    setOutreachResult(null);
    setOutreachError(null);
  }, [jobIdNum]);

  // Fetch extra review/job metadata in Live mode (for questions, screenshot, detail, evidence, dry_run, etc.)
  useEffect(() => {
    if (!liveApi || !Number.isFinite(jobIdNum) || jobIdNum <= 0) return;
    let active = true;

    const loadExtra = async () => {
      try {
        const [reviewRes, listRes] = await Promise.allSettled([
          liveApi.review(),
          liveApi.listJobs({ job_ids: [jobIdNum] }),
        ]);
        if (!active) return;

        let reviewRow: Obj | undefined;
        if (reviewRes.status === 'fulfilled' && Array.isArray(reviewRes.value?.items)) {
          reviewRow = reviewRes.value.items.find((r) => Number(r.job_id ?? r.id) === jobIdNum) as Obj | undefined;
        }
        let jobRow: Obj | undefined;
        if (listRes.status === 'fulfilled' && Array.isArray(listRes.value?.jobs)) {
          jobRow = listRes.value.jobs.find((r) => Number(r.job_id ?? r.id) === jobIdNum) as Obj | undefined;
        }

        if (!reviewRow && !jobRow) return;
        const mergedOutcome = { ...asObj(jobRow?.application_outcome), ...asObj(reviewRow?.application_outcome) };
        const rawMissing = reviewRow?.missing ?? jobRow?.missing;
        const notSent = reviewRow?.not_sent === true || jobRow?.not_sent === true;
        const dupRaw = asObj(reviewRow?.duplicate_of ?? jobRow?.duplicate_of);
        const dupId = numOrUndef(dupRaw.job_id ?? dupRaw.id);
        const expObj = asObj(jobRow?.experience ?? reviewRow?.experience);
        const dryRunRaw = reviewRow?.application_dry_run ?? jobRow?.application_dry_run;

        const nextMeta: ExtraJobMeta = {
          taskId: numOrUndef(reviewRow?.task_id ?? jobRow?.application_task_id),
          detail: str(reviewRow?.detail) || str(jobRow?.detail) || undefined,
          screenshot: str(reviewRow?.screenshot) || str(jobRow?.screenshot) || undefined,
          missingAnswers:
            notSent && Array.isArray(rawMissing)
              ? rawMissing.map((x) => String(x).trim()).filter(Boolean)
              : [],
          questions: parseQuestions(reviewRow?.questions ?? jobRow?.questions),
          outcomeEvidence: str(mergedOutcome.evidence) || undefined,
          outcomeAt: str(mergedOutcome.at) || undefined,
          outcomeReason: str(mergedOutcome.reason) || str(mergedOutcome.message) || undefined,
          applicationDryRun: typeof dryRunRaw === 'boolean' ? dryRunRaw : undefined,
          routeIssue: str(reviewRow?.route_issue) || str(jobRow?.route_issue) || undefined,
          contact: str(jobRow?.contact) || str(reviewRow?.contact) || undefined,
          experienceText: str(expObj.text) || undefined,
          employerUrl: str(reviewRow?.employer_url) || str(jobRow?.employer_url) || undefined,
          boardUrl: str(reviewRow?.board_url) || str(jobRow?.board_url) || undefined,
          manualEmployerLink:
            reviewRow?.manual_employer_link === true || jobRow?.manual_employer_link === true || undefined,
          canReopenForm: reviewRow?.can_reopen_form === true || jobRow?.can_reopen_form === true || undefined,
          notSent: notSent || undefined,
          likelyNotSent: reviewRow?.likely_not_sent === true || jobRow?.likely_not_sent === true || undefined,
          duplicateOf:
            dupId || str(dupRaw.message)
              ? {
                  job_id: dupId,
                  title: str(dupRaw.title) || undefined,
                  company: str(dupRaw.company) || undefined,
                  message: str(dupRaw.message) || undefined,
                }
              : undefined,
        };

        setExtra(nextMeta);

        // Hydrate question drafts cleanly without overwriting user edits.
        if (nextMeta.questions.length > 0) {
          setTextDrafts((prev) => {
            const copy = { ...prev };
            for (const q of nextMeta.questions) {
              if (q.options.length === 0 && !q.multi && copy[q.id] === undefined) {
                copy[q.id] = q.answer;
              }
            }
            return copy;
          });
          setSingleDrafts((prev) => {
            const copy = { ...prev };
            for (const q of nextMeta.questions) {
              if (q.options.length > 0 && !q.multi && copy[q.id] === undefined) {
                copy[q.id] = q.answer;
              }
            }
            return copy;
          });
          setMultiDrafts((prev) => {
            const copy = { ...prev };
            for (const q of nextMeta.questions) {
              if (q.multi && copy[q.id] === undefined) {
                copy[q.id] = parseMultiAnswer(q.answer);
              }
            }
            return copy;
          });
        }
      } catch {
        // Store job remains the fallback source of truth.
      }
    };

    void loadExtra();
    return () => {
      active = false;
    };
  }, [liveApi, jobIdNum]);

  // Resolve screenshot source safely (attach Bearer token ONLY on exact same-origin match!).
  useEffect(() => {
    const raw = (extra?.screenshot ?? '').trim();
    if (!raw) {
      setScreenshotSource(null);
      return;
    }
    if (raw.startsWith('data:image/')) {
      setScreenshotSource({ uri: raw });
      return;
    }
    let cancelled = false;
    void (async () => {
      const creds = liveApi ? await loadCredentials().catch(() => null) : null;
      if (cancelled) return;
      const isAbs = raw.startsWith('http://') || raw.startsWith('https://');
      const resolved = isAbs ? raw : creds ? `${creds.baseUrl}/${raw.replace(/^\/+/, '')}` : '';
      if (!isSafeHttpUrl(resolved)) {
        setScreenshotSource(null);
        return;
      }
      if (creds) {
        try {
          if (sameOriginPortsMatch(new URL(resolved), new URL(creds.baseUrl))) {
            setScreenshotSource({ uri: resolved, headers: { Authorization: `Bearer ${creds.token}` } });
            return;
          }
        } catch {
          // fall through without auth headers
        }
      }
      setScreenshotSource({ uri: resolved });
    })();
    return () => {
      cancelled = true;
    };
  }, [extra?.screenshot, liveApi]);

  const handleShareLink = useCallback(
    async (url: string, label: string) => {
      try {
        await Share.share({
          title: job?.title ?? label,
          message: url,
        });
        setLocalNotice(`Shared ${label.toLowerCase()}.`);
      } catch {
        setLocalNotice('Could not open the share sheet. Long-press the link below to copy.');
      }
    },
    [job?.title]
  );

  const handleCompareResume = useCallback(async () => {
    if (!job || matchBusy) return;
    setMatchBusy(true);
    setMatchError(null);
    try {
      if (!liveApi) {
        await new Promise<void>((r) => setTimeout(r, 350));
        const total = job.matched_skills.length + job.missing_skills.length;
        const pct = total > 0 ? Math.round((job.matched_skills.length / total) * 100) : job.score;
        setMatchReport({
          resumeReadable: true,
          coveragePct: pct,
          matchedSkills: job.matched_skills,
          missingSkills: job.missing_skills,
          evidence: [],
          note: 'Sample preview. Connect your server to run local resume analysis.',
        });
        return;
      }
      const res = await liveApi.jobMatch(job.id);
      const r = asObj(res);
      const covRaw = r.skill_coverage_pct;
      const exp = asObj(r.experience);
      const evidenceList = Array.isArray(r.evidence)
        ? r.evidence.map((e) => str(asObj(e).text)).filter(Boolean)
        : [];
      setMatchReport({
        resumeReadable: r.resume_readable === true,
        coveragePct: typeof covRaw === 'number' && Number.isFinite(covRaw) ? Math.round(covRaw) : null,
        matchedSkills: Array.isArray(r.matched_skills) ? r.matched_skills.map(String).filter(Boolean) : [],
        missingSkills: Array.isArray(r.skills_not_found_in_resume)
          ? r.skills_not_found_in_resume.map(String).filter(Boolean)
          : [],
        minYears: typeof exp.minimum_years === 'number' ? exp.minimum_years : null,
        profileYears: typeof exp.profile_years === 'number' ? exp.profile_years : null,
        evidence: evidenceList,
        note: str(r.note),
      });
    } catch (error) {
      setMatchError(error instanceof Error ? error.message : 'Resume analysis is unavailable.');
    } finally {
      setMatchBusy(false);
    }
  }, [job, liveApi, matchBusy]);

  const handleRunOutreach = useCallback(
    async (tool: OutreachResult['tool']) => {
      if (!job || outreachBusy) return;
      setOutreachBusy(tool);
      setOutreachError(null);
      try {
        if (!liveApi) {
          await new Promise<void>((r) => setTimeout(r, 300));
          if (tool === 'compose_email') {
            const subject = `Application for ${job.title} — ${job.company}`;
            const body = `Hi hiring team,\n\nI saw the ${job.title} role at ${job.company} and would love to share how my background in ${job.matched_skills.slice(0, 3).join(', ') || 'this area'} fits.\n\nBest regards`;
            setOutreachResult({ tool, title: 'Draft application email', subject, body, rawText: `Subject: ${subject}\n\n${body}` });
          } else if (tool === 'find_contact') {
            const body = `Sample preview for ${job.company}. Connect your server to search verified recruiter contacts.`;
            setOutreachResult({ tool, title: 'Find a contact', body, rawText: body });
          } else {
            const body = `Hi — I just applied for the ${job.title} role at ${job.company}. Would be glad to connect!`;
            setOutreachResult({ tool, title: 'LinkedIn introduction', body, rawText: body });
          }
          return;
        }
        const reply =
          tool === 'compose_email'
            ? await liveApi.composeEmail({
                job_id: job.id,
                title: job.title,
                company: job.company,
                jd_text: job.description,
              })
            : tool === 'find_contact'
              ? await liveApi.findContact({
                  job_id: job.id,
                  company: job.company,
                  jd_text: job.description,
                })
              : await liveApi.generateLinkedinPitch({
                  job_id: job.id,
                  title: job.title,
                  company: job.company,
                  jd_text: job.description,
                });
        setOutreachResult(formatOutreachPayload(tool, reply, `${job.title} — ${job.company}`));
      } catch (error) {
        setOutreachError(error instanceof Error ? error.message : 'The server did not answer.');
      } finally {
        setOutreachBusy(null);
      }
    },
    [job, liveApi, outreachBusy]
  );

  const handleCheckEmail = useCallback(async () => {
    if (localBusy) return;
    setLocalBusy('check_email');
    setLocalNotice(null);
    try {
      if (!liveApi) {
        await new Promise<void>((r) => setTimeout(r, 350));
        setEmailNotFound(true);
        setLocalNotice('No confirmation email found yet. (Sample data)');
        return;
      }
      const res = await liveApi.confirmEmail();
      const confirmed = Array.isArray(asObj(res).confirmed) ? (asObj(res).confirmed as unknown[]).length : 0;
      const reason = str(asObj(res).reason);
      setLocalNotice(receiptCheckText(res));
      if (confirmed > 0) {
        setEmailNotFound(false);
        void syncNow();
      } else if (!reason) {
        setEmailNotFound(true);
      }
    } catch (error) {
      setLocalNotice(error instanceof Error ? error.message : 'Could not check Gmail.');
    } finally {
      setLocalBusy(null);
    }
  }, [localBusy, liveApi, syncNow]);

  const handleConfirmOutcome = useCallback(async () => {
    if (!job || !outcomeModal || !outcomeChecked || localBusy === 'outcome') return;
    setLocalBusy('outcome');
    setOutcomeError(null);
    const taskId = extra?.taskId ?? job.latest_task_id;
    const note = outcomeNote.trim();
    try {
      if (!liveApi) {
        await new Promise<void>((r) => setTimeout(r, 350));
        setOutcomeRecorded(true);
        setOutcomeModal(null);
        setOutcomeChecked(false);
        setOutcomeNote('');
        setLocalNotice(
          outcomeModal === 'applied'
            ? 'Recorded the existing submission you verified. (Sample data)'
            : 'Recorded as not submitted. No new application was started. (Sample data)'
        );
        return;
      }
      if (!(typeof taskId === 'number' && Number.isFinite(taskId) && taskId > 0)) {
        setOutcomeError('No recorded attempt ID is available for this job yet. Refresh and try again.');
        return;
      }
      const reply = await liveApi.reviewApplication({
        job_id: job.id,
        task_id: taskId,
        outcome: outcomeModal,
        ...(note ? { note } : {}),
      });
      if (asObj(reply).reviewed !== true) {
        throw new Error('The outcome was not saved. Refresh and review it again.');
      }
      setOutcomeRecorded(true);
      setOutcomeModal(null);
      setOutcomeChecked(false);
      setOutcomeNote('');
      setLocalNotice(
        outcomeModal === 'applied'
          ? 'Recorded the existing submission you verified.'
          : 'Recorded as not submitted. No new application was started.'
      );
      void syncNow();
    } catch (error) {
      setOutcomeError(error instanceof Error ? error.message : 'Could not save outcome.');
    } finally {
      setLocalBusy(null);
    }
  }, [job, outcomeModal, outcomeChecked, localBusy, extra?.taskId, liveApi, outcomeNote, syncNow]);

  const questions = useMemo(
    () => (extra?.duplicateOf?.job_id || job?.duplicate_of?.job_id ? [] : extra?.questions ?? []),
    [extra?.questions, extra?.duplicateOf?.job_id, job?.duplicate_of?.job_id]
  );

  const answerForQuestion = useCallback(
    (q: EditableQuestion): string => {
      if (q.multi) {
        const picked = multiDrafts[q.id] ?? [];
        return picked.length > 0 ? JSON.stringify(picked) : '';
      }
      if (q.options.length > 0) return (singleDrafts[q.id] ?? '').trim();
      return (textDrafts[q.id] ?? '').trim();
    },
    [multiDrafts, singleDrafts, textDrafts]
  );

  const handleSaveAnswers = useCallback(
    async (thenApply: boolean) => {
      if (!job || localBusy || questions.length === 0) return;
      setLocalBusy('save_answers');
      setLocalNotice(null);
      try {
        let saved = 0;
        const newlySaved = new Set(savedQids);
        for (const q of questions) {
          const val = answerForQuestion(q);
          if (!val) continue;
          if (liveApi) {
            const res = await liveApi.answerFormQuestion(q.id, val);
            if (res?.declined || res?.saved !== true) {
              throw new Error(`Could not save answer for "${q.question}". Please check and try again.`);
            }
          }
          newlySaved.add(q.id);
          saved += 1;
        }
        setSavedQids(newlySaved);
        if (saved === 0 && !thenApply) {
          setLocalNotice('Type or choose an answer to save.');
          return;
        }
        setLocalNotice(`Saved ${saved} answer${saved === 1 ? '' : 's'}.`);
        if (liveApi) void syncNow();
        if (thenApply) {
          apply(job, { action: 'retry' });
        }
      } catch (error) {
        setLocalNotice(error instanceof Error ? error.message : 'Could not save answers.');
      } finally {
        setLocalBusy(null);
      }
    },
    [job, localBusy, questions, savedQids, answerForQuestion, liveApi, syncNow, apply]
  );

  if (!job || !hasData) {
    return (
      <ScreenScroll header={<HeroHeader title="Job detail" onBack={goBack} />}>
        <DataGate emptyTitle="No job details" emptyMessage="Reload to fetch this job again." skeleton="card">
          <StateView
            state="empty"
            title="Job not found"
            message="It may have been removed from your pipeline."
            actionLabel="Back to jobs"
            onAction={() => router.replace(asHref('/(tabs)/jobs'))}
          />
        </DataGate>
      </ScreenScroll>
    );
  }

  const skills = job.matched_skills.length + job.missing_skills.length;
  const running = job.status === 'running' || job.status === 'queued';
  const finished =
    job.status === 'applied' || job.status === 'already_applied' || job.status === 'skip' || job.status === 'closed';
  const duplicate = extra?.duplicateOf ?? job.duplicate_of;
  const phoneUrl = !duplicate?.job_id ? phoneHandoffUrl(job) : null;
  const phonePlatform = phoneHandoffPlatform(job);
  const manualEmployer = extra?.manualEmployerLink ?? job.manual_employer_link === true;
  const employerUrl = extra?.employerUrl ?? job.employer_url;
  const boardUrl = extra?.boardUrl ?? job.board_url;
  const companySiteUrl =
    (isSafeHttpUrl(employerUrl) ? employerUrl : undefined) ??
    (isSafeHttpUrl(job.apply_url) ? job.apply_url : undefined) ??
    (isSafeHttpUrl(job.url) ? job.url : undefined);
  const separateBoardUrl =
    isSafeHttpUrl(boardUrl) && boardUrl !== companySiteUrl && pageHost(boardUrl) !== pageHost(companySiteUrl)
      ? boardUrl
      : undefined;
  const companyHost = pageHost(companySiteUrl);
  const boardHost = pageHost(separateBoardUrl);
  const taskId = extra?.taskId ?? job.latest_task_id;
  const uncertain = job.need === 'check_sent' || job.stopped?.sent === 'maybe' || job.display.state === 'check_sent';
  const stoppedReason = readableReason(job.stopped?.what ?? job.reason);
  const attentionId = job.waiting_for?.attention_id;
  const retryBlocked = isRetryBlocked(job);
  const canReopen =
    job.need === 'answer' &&
    !duplicate?.job_id &&
    questions.length === 0 &&
    (extra?.canReopenForm ?? job.can_reopen_form) === true &&
    !retryBlocked &&
    !manualEmployer;
  const canRetry =
    !manualEmployer &&
    !duplicate?.job_id &&
    !phoneUrl &&
    !retryBlocked &&
    ((job.status === 'failed' && job.retry?.possible !== false) ||
      job.status === 'retryable' ||
      canRetryCompanySite(job, questions.length > 0));
  const openQuestionsCount = questions.filter((q) => !answerForQuestion(q)).length;
  const allSaved = questions.length > 0 && questions.every((q) => savedQids.has(q.id));
  const isConfirmed =
    (job.status === 'applied' || job.status === 'already_applied' || job.status === 'emailed' || job.status === 'replied') &&
    job.submission_confirmed === true;
  const statusTone = isConfirmed
    ? 'verified'
    : job.status === 'failed' || job.status === 'error'
      ? 'danger'
      : phoneUrl || job.need || job.status === 'retryable' || manualEmployer
        ? 'attention'
        : running
          ? 'accent'
          : 'neutral';

  const latestAttemptLines = [
    extra?.applicationDryRun === true
      ? 'Practice attempt: nothing was sent'
      : extra?.applicationDryRun === false
        ? 'Real attempt'
        : '',
    `Result: ${jobStatusLabel(job)}`,
    extra?.outcomeReason || stoppedReason ? `Why: ${extra?.outcomeReason || stoppedReason}` : '',
    extra?.outcomeEvidence ? `Confirmation: ${extra.outcomeEvidence}` : '',
    extra?.outcomeAt ? `At: ${formatRelativeTime(extra.outcomeAt)}` : '',
  ].filter(Boolean);

  const openExternal = (url: string, logHandoff = false) => {
    const target = logHandoff && liveApi && job.handoff_url && taskId ? job.handoff_url : url;
    void Linking.openURL(target)
      .then(() => (logHandoff && liveApi && taskId ? liveApi.conversionOpened(taskId) : null))
      .catch(() => setLocalNotice('Could not open the link on this phone.'));
  };

  const openCompanySiteWithPrompt = () => {
    if (!companySiteUrl) return;
    void Linking.openURL(companySiteUrl)
      .then(() => {
        setConfirmingCompanySite(true);
        if (liveApi && job.handoff_url && taskId) {
          void liveApi.conversionOpened(taskId).catch(() => {});
        }
      })
      .catch(() => setLocalNotice('The posting could not be opened.'));
  };

  return (
    <ScreenScroll
      header={
        <HeroHeader
          title={job.title}
          subtitle={[job.company, job.location].filter(Boolean).join(' · ')}
          onBack={goBack}
        >
          <View style={styles.hero}>
            <View style={styles.score}>
              <ThemedText variant="display" tnum>
                {formatPercent(job.score)}
              </ThemedText>
              <MatchBadge score={job.score} />
              <ThemedText variant="caption" tone="secondary" tnum>
                {skills > 0
                  ? `${job.matched_skills.length} of ${skills} listed skills matched`
                  : `${job.matched_skills.length} matched skills`}
              </ThemedText>
            </View>
            <QuotaRing
              label="Applications today"
              value={todaySummary.applications_today}
              limit={todaySummary.applications_limit}
            />
          </View>
        </HeroHeader>
      }
    >
      <DataGate emptyTitle="No job details" emptyMessage="Reload to fetch this job again.">
        {/* Duplicate listing banner */}
        {duplicate?.job_id ? (
          <Panel style={{ borderWidth: 1, borderColor: colors.attentionBorder, backgroundColor: colors.attentionSoft }}>
            <View style={styles.inlineRow}>
              <Copy size={layout.iconSm} strokeWidth={1.75} color={colors.attentionInk} />
              <ThemedText strong color={colors.attentionInk} style={styles.flex}>
                Duplicate of another listing
              </ThemedText>
            </View>
            <ThemedText variant="caption" tone="attention">
              {duplicate.message ||
                `Matches ${duplicate.title ?? `Job #${duplicate.job_id}`}${duplicate.company ? ` at ${duplicate.company}` : ''}.`}
            </ThemedText>
            <ActionButton
              dense
              label="View the other listing"
              variant="secondary"
              onPress={() => router.push(asHref(`/(tabs)/jobs/${duplicate.job_id}`))}
            />
          </Panel>
        ) : null}

        {/* Status & Primary Action Panel */}
        <Panel>
          <View style={styles.chips}>
            <StatusChip
              tone={statusTone}
              icon={phoneUrl ? Phone : job.status === 'previewed' ? ShieldCheck : undefined}
              label={jobStatusLabel(job)}
            />
            {extra?.notSent || job.not_sent ? <StatusChip tone="neutral" label="Not sent" /> : null}
            {extra?.likelyNotSent || job.likely_not_sent ? (
              <StatusChip tone="attention" label="Likely not sent" />
            ) : null}
          </View>

          {stoppedReason ? <ThemedText selectable>{stoppedReason}</ThemedText> : null}
          {extra?.routeIssue ? (
            <ThemedText variant="caption" tone="attention">
              {extra.routeIssue}
            </ThemedText>
          ) : null}
          {manualEmployer && !duplicate?.job_id ? (
            <ThemedText variant="caption" tone="attention">
              {`Check the employer and role on ${companyHost || 'the company site'} before applying.`}
            </ThemedText>
          ) : null}
          {extra?.missingAnswers && extra.missingAnswers.length > 0 && !duplicate?.job_id ? (
            <View style={styles.stack}>
              {extra.missingAnswers.map((q) => (
                <ThemedText key={q} variant="caption" tone="secondary">
                  {`• ${q}`}
                </ThemedText>
              ))}
            </View>
          ) : null}
          {uncertain ? (
            <ThemedText variant="caption" tone="attention">
              Status unknown. Check Sent mail and the employer site before retrying.
            </ThemedText>
          ) : null}
          {job.waiting_for ? (
            <ThemedText tone="secondary">{`Waiting for: ${job.waiting_for.text}`}</ThemedText>
          ) : null}
          {job.retry ? (
            <ThemedText variant="caption" tone="secondary">
              {job.retry.text}
            </ThemedText>
          ) : null}
          {canReopen ? (
            <ThemedText variant="caption" tone="attention">
              The form timed out before submission. Reopen it to review the question again.
            </ThemedText>
          ) : null}
          {notice || localNotice ? (
            <ThemedText tone="secondary" accessibilityLiveRegion="polite">
              {localNotice ?? notice}
            </ThemedText>
          ) : null}

          {/* Phone Handoff flow */}
          {phoneUrl ? (
            <View style={[styles.subCard, { backgroundColor: colors.attentionSoft, borderColor: colors.attentionBorder }]}>
              <ThemedText strong color={colors.attentionInk}>
                {confirmingPhone ? 'Did you submit this application?' : `Apply on your phone (${phonePlatform})`}
              </ThemedText>
              <ThemedText variant="caption" tone="attention">
                {confirmingPhone
                  ? `Only mark it applied if ${phonePlatform} or the employer confirmed it.`
                  : `Nothing was sent. Open this posting in the ${phonePlatform} app or browser, then come back to record the result.`}
              </ThemedText>
              {confirmingPhone ? (
                <View style={styles.pair}>
                  <ActionButton
                    dense
                    label="Yes, mark applied"
                    style={styles.flex}
                    disabled={busy !== null}
                    loading={busy === `mark_applied:${job.id}`}
                    onPress={() => {
                      setConfirmingPhone(false);
                      mark(job, 'mark_applied');
                    }}
                  />
                  <ActionButton
                    dense
                    label="Not yet"
                    variant="secondary"
                    style={styles.flex}
                    onPress={() => setConfirmingPhone(false)}
                  />
                </View>
              ) : (
                <View style={styles.stack}>
                  <ActionButton
                    label={`Open in ${phonePlatform}`}
                    icon={ExternalLink}
                    onPress={() => {
                      openExternal(phoneUrl, true);
                      setConfirmingPhone(true);
                    }}
                  />
                  <View style={styles.pair}>
                    <ActionButton
                      dense
                      label="I already applied"
                      variant="secondary"
                      style={styles.flex}
                      onPress={() => setConfirmingPhone(true)}
                    />
                    <ActionButton
                      dense
                      label="Share link"
                      icon={Share2}
                      variant="quiet"
                      style={styles.flex}
                      onPress={() => void handleShareLink(phoneUrl, `${phonePlatform} link`)}
                    />
                  </View>
                </View>
              )}
            </View>
          ) : null}

          {/* Company-site confirmation after opening */}
          {confirmingCompanySite && !phoneUrl ? (
            <View style={[styles.subCard, { backgroundColor: colors.accentSoft, borderColor: colors.accent }]}>
              <ThemedText strong color={colors.accentInk}>
                Did you send this application?
              </ThemedText>
              <ThemedText variant="caption" tone="secondary">
                Only mark it applied after the employer site confirms your submission.
              </ThemedText>
              <View style={styles.pair}>
                <ActionButton
                  dense
                  label="I applied"
                  style={styles.flex}
                  disabled={busy !== null}
                  loading={busy === `mark_applied:${job.id}`}
                  onPress={() => {
                    setConfirmingCompanySite(false);
                    mark(job, 'mark_applied');
                  }}
                />
                <ActionButton
                  dense
                  label="Not yet"
                  variant="secondary"
                  style={styles.flex}
                  onPress={() => setConfirmingCompanySite(false)}
                />
              </View>
            </View>
          ) : null}

          {/* Action buttons */}
          <View style={styles.stack}>
            {running && job.active_run_id ? (
              <ActionButton label="View progress" onPress={() => router.push(runDetailHref(job.active_run_id!))} />
            ) : null}
            {canApply(job) && !phoneUrl && !duplicate?.job_id ? (
              <ActionButton label="Apply" onPress={() => apply(job)} />
            ) : null}
            {canReopen ? (
              <ActionButton
                label="Reopen form"
                icon={RefreshCw}
                onPress={() => apply(job, { action: 'retry' })}
              />
            ) : null}
            {attentionId ? (
              <ActionButton label="Resolve wait" onPress={() => router.push(asHref(`/attention/${attentionId}`))} />
            ) : null}
            {uncertain ? (
              <>
                <ActionButton
                  label="Check email"
                  icon={Mail}
                  loading={localBusy === 'check_email'}
                  disabled={localBusy !== null}
                  onPress={() => void handleCheckEmail()}
                />
                {emailNotFound ? (
                  <ActionButton
                    label="Retry applying"
                    icon={RefreshCw}
                    variant="secondary"
                    onPress={() => apply(job, { action: 'retry' })}
                  />
                ) : null}
              </>
            ) : null}
            {canRetry && !uncertain && !canReopen ? (
              <ActionButton
                label="Retry"
                icon={RefreshCw}
                variant={canApply(job) ? 'secondary' : 'primary'}
                disabled={retryBlocked}
                onPress={() => apply(job, { action: 'retry' })}
              />
            ) : null}
            {!finished && !running && !phoneUrl ? (
              <>
                {companySiteUrl && !confirmingCompanySite ? (
                  <ActionButton
                    label={companyHost ? `Open ${companyHost}` : 'Open company site'}
                    icon={ExternalLink}
                    variant="secondary"
                    onPress={openCompanySiteWithPrompt}
                  />
                ) : null}
                {separateBoardUrl ? (
                  <ActionButton
                    label={`See the posting on ${boardHost}`}
                    icon={Globe}
                    variant="quiet"
                    onPress={() => openExternal(separateBoardUrl)}
                  />
                ) : null}
                <ActionButton
                  label="Open Copilot"
                  variant="secondary"
                  onPress={() => router.push(asHref(`/copilot/${job.id}`))}
                />
                <ActionButton
                  label="Mark applied"
                  variant="secondary"
                  disabled={busy !== null}
                  loading={busy === `mark_applied:${job.id}`}
                  onPress={() => mark(job, 'mark_applied')}
                />
                {uncertain ? (
                  <ActionButton
                    label="Not sent"
                    variant="secondary"
                    disabled={busy !== null}
                    loading={busy === `not_applied:${job.id}`}
                    onPress={() => mark(job, 'not_applied')}
                  />
                ) : null}
                <ActionButton
                  label="Skip"
                  variant="quiet"
                  disabled={busy !== null}
                  onPress={() => skipJob(job.id)}
                />
              </>
            ) : null}
            {job.undo ? (
              <ActionButton label={job.undo.label} variant="quiet" onPress={() => void markReviewJob(job.id, 'undo')} />
            ) : null}
          </View>
        </Panel>

        {/* Inline Screening Q&A with single-select & multi-select chips */}
        {questions.length > 0 ? (
          <Panel>
            <View style={styles.inlineRow}>
              <MessageCircle size={layout.iconSm} strokeWidth={1.75} color={colors.attentionInk} />
              <ThemedText variant="title" style={styles.flex}>
                {`${questions.length} question${questions.length === 1 ? '' : 's'}`}
              </ThemedText>
            </View>
            <ThemedText variant="caption" tone="secondary">
              We never guess your answers. Saved answers fill matching questions in future applications.
            </ThemedText>
            {!job.location ? (
              <ThemedText variant="caption" tone="attention">
                {companySiteUrl
                  ? 'Location not listed — open company site to confirm before answering.'
                  : 'Location not listed — verify before answering.'}
              </ThemedText>
            ) : null}

            <View style={styles.qList}>
              {questions.map((q) => {
                const selectedMulti = multiDrafts[q.id] ?? [];
                const selectedSingle = singleDrafts[q.id] ?? '';
                const textVal = textDrafts[q.id] ?? '';
                return (
                  <View key={q.id} style={styles.qItem}>
                    <ThemedText strong>{q.question}</ThemedText>
                    {q.options.length > 0 && q.multi ? (
                      <View style={styles.chips}>
                        {q.options.map((opt) => {
                          const on = selectedMulti.includes(opt);
                          return (
                            <Pressable
                              key={opt}
                              accessibilityRole="checkbox"
                              accessibilityState={{ checked: on }}
                              onPress={() => {
                                hapticSelection();
                                setMultiDrafts((prev) => {
                                  const cur = prev[q.id] ?? [];
                                  const next = cur.includes(opt) ? cur.filter((x) => x !== opt) : [...cur, opt];
                                  return { ...prev, [q.id]: next };
                                });
                              }}
                              style={[
                                styles.choiceChip,
                                {
                                  backgroundColor: on ? colors.accent : colors.canvasSunken,
                                  borderColor: on ? colors.accent : colors.borderStrong,
                                },
                              ]}
                            >
                              {on ? <Check size={14} strokeWidth={2.5} color={colors.onAccent} /> : null}
                              <ThemedText variant="caption" strong={on} color={on ? colors.onAccent : colors.inkPrimary}>
                                {opt}
                              </ThemedText>
                            </Pressable>
                          );
                        })}
                      </View>
                    ) : q.options.length > 0 ? (
                      <View style={styles.chips}>
                        {q.options.map((opt) => {
                          const on = selectedSingle === opt;
                          return (
                            <Pressable
                              key={opt}
                              accessibilityRole="radio"
                              accessibilityState={{ selected: on }}
                              onPress={() => {
                                hapticSelection();
                                setSingleDrafts((prev) => ({ ...prev, [q.id]: prev[q.id] === opt ? '' : opt }));
                              }}
                              style={[
                                styles.choiceChip,
                                {
                                  backgroundColor: on ? colors.accent : colors.canvasSunken,
                                  borderColor: on ? colors.accent : colors.borderStrong,
                                },
                              ]}
                            >
                              <ThemedText variant="caption" strong={on} color={on ? colors.onAccent : colors.inkPrimary}>
                                {opt}
                              </ThemedText>
                            </Pressable>
                          );
                        })}
                      </View>
                    ) : (
                      <TextField
                        label="Your answer"
                        placeholder="Type your answer"
                        multiline
                        value={textVal}
                        onChangeText={(val) => setTextDrafts((prev) => ({ ...prev, [q.id]: val }))}
                        style={styles.shortMultiline}
                      />
                    )}
                  </View>
                );
              })}
            </View>

            <ThemedText variant="caption" tone={openQuestionsCount > 0 ? 'attention' : 'secondary'}>
              {openQuestionsCount > 0
                ? `${openQuestionsCount} question${openQuestionsCount === 1 ? '' : 's'} still open. ${questionScopeSummary(questions, job.company, allSaved)}`
                : questionScopeSummary(questions, job.company, allSaved)}
            </ThemedText>

            <ActionButton
              label={canRetry ? 'Save and apply' : 'Save answers'}
              loading={localBusy === 'save_answers'}
              disabled={localBusy !== null}
              onPress={() => void handleSaveAnswers(canRetry)}
            />
          </Panel>
        ) : null}

        {/* Outcome review (review_application) when submission is uncertain */}
        {uncertain && !outcomeRecorded ? (
          <Panel>
            <ThemedText variant="title">What happened?</ThemedText>
            <ThemedText variant="caption" tone="secondary">
              Open the original posting and check your application history before recording what happened.
            </ThemedText>
            {liveApi && !(typeof taskId === 'number' && Number.isFinite(taskId) && taskId > 0) ? (
              <ThemedText variant="caption" tone="attention">
                No recorded attempt ID is available for this job yet. Refresh before recording an outcome.
              </ThemedText>
            ) : null}
            <View style={styles.stack}>
              <ActionButton
                label="I found a submitted application"
                variant="secondary"
                disabled={Boolean(liveApi && !(typeof taskId === 'number' && Number.isFinite(taskId) && taskId > 0))}
                onPress={() => {
                  setOutcomeChecked(false);
                  setOutcomeNote('');
                  setOutcomeError(null);
                  setOutcomeModal('applied');
                }}
              />
              <ActionButton
                label="I confirmed it was not submitted"
                variant="secondary"
                disabled={Boolean(liveApi && !(typeof taskId === 'number' && Number.isFinite(taskId) && taskId > 0))}
                onPress={() => {
                  setOutcomeChecked(false);
                  setOutcomeNote('');
                  setOutcomeError(null);
                  setOutcomeModal('not_submitted');
                }}
              />
            </View>
          </Panel>
        ) : null}

        {/* Latest attempt summary & screenshot viewer (cachePolicy="none") */}
        {latestAttemptLines.length > 1 || screenshotSource ? (
          <Panel>
            <ThemedText variant="title">Latest attempt</ThemedText>
            <View style={styles.stack}>
              {latestAttemptLines.map((line) => (
                <ThemedText key={line} variant="caption" tone="secondary" selectable>
                  {line}
                </ThemedText>
              ))}
            </View>
            {extra?.detail ? (
              <ThemedText variant="caption" tone="tertiary" selectable>
                {extra.detail}
              </ThemedText>
            ) : null}
            {screenshotSource ? (
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="Open full screenshot"
                onPress={() => setScreenshotModalOpen(true)}
                style={[styles.shotWrap, { borderColor: colors.borderSubtle, backgroundColor: colors.canvasSunken }]}
              >
                <Image
                  source={screenshotSource}
                  cachePolicy="none"
                  contentFit="contain"
                  style={styles.shotImage}
                />
                <ThemedText variant="caption" tone="secondary" style={styles.shotCaption}>
                  Tap screenshot to inspect
                </ThemedText>
              </Pressable>
            ) : null}
          </Panel>
        ) : null}

        {/* Compare with my resume (on-demand job_match panel) */}
        <Panel>
          <View style={styles.inlineRow}>
            <ListChecks size={layout.iconSm} strokeWidth={1.75} color={colors.accentInk} />
            <View style={styles.flex}>
              <ThemedText variant="title">Compare with my resume</ThemedText>
              <ThemedText variant="caption" tone="secondary">
                See which skills it asks for are in your resume. Nothing is sent.
              </ThemedText>
            </View>
          </View>

          <ActionButton
            dense
            label={matchBusy ? 'Comparing…' : matchReport ? 'Compare again' : 'Compare with my resume'}
            icon={ListChecks}
            variant={matchReport ? 'secondary' : 'primary'}
            loading={matchBusy}
            disabled={matchBusy}
            onPress={() => void handleCompareResume()}
          />

          {matchError ? (
            <ThemedText variant="caption" tone="danger" accessibilityLiveRegion="polite">
              {matchError}
            </ThemedText>
          ) : null}

          {matchReport ? (
            <View style={styles.stack}>
              {!matchReport.resumeReadable ? (
                <ThemedText variant="caption" tone="attention">
                  Upload a readable resume to see skill evidence.
                </ThemedText>
              ) : matchReport.coveragePct !== null ? (
                <View style={styles.coverageWrap}>
                  <ThemedText strong tnum>
                    {`${matchReport.coveragePct}% of recognized skills found`}
                  </ThemedText>
                  <View style={[styles.barTrack, { backgroundColor: colors.canvasSunken }]}>
                    <View
                      style={[
                        styles.barFill,
                        {
                          width: `${Math.max(0, Math.min(100, matchReport.coveragePct))}%`,
                          backgroundColor: colors.accent,
                        },
                      ]}
                    />
                  </View>
                </View>
              ) : (
                <ThemedText variant="caption" tone="secondary">
                  Not enough job-description skill data to calculate coverage.
                </ThemedText>
              )}

              {matchReport.matchedSkills.length > 0 ? (
                <View style={styles.stack}>
                  <ThemedText variant="caption" strong tone="secondary">
                    Found in your resume
                  </ThemedText>
                  <View style={styles.chips}>
                    {matchReport.matchedSkills.map((s) => (
                      <StatusChip key={s} tone="verified" label={s} />
                    ))}
                  </View>
                </View>
              ) : null}

              {matchReport.missingSkills.length > 0 ? (
                <View style={styles.stack}>
                  <ThemedText variant="caption" strong tone="secondary">
                    Not found in your resume text
                  </ThemedText>
                  <View style={styles.chips}>
                    {matchReport.missingSkills.map((s) => (
                      <StatusChip key={s} tone="attention" label={s} />
                    ))}
                  </View>
                </View>
              ) : null}

              {matchReport.minYears !== null && matchReport.minYears !== undefined ? (
                <ThemedText variant="caption" tone="secondary" tnum>
                  {`Stated experience: ${matchReport.minYears} years. Profile: ${matchReport.profileYears ?? 'not specified'}.`}
                </ThemedText>
              ) : null}

              {matchReport.evidence.map((line, i) => (
                <ThemedText key={`${i}-${line.slice(0, 12)}`} variant="caption" tone="secondary" selectable>
                  {`“${line}”`}
                </ThemedText>
              ))}

              {matchReport.note ? (
                <ThemedText variant="caption" tone="tertiary">
                  {matchReport.note}
                </ThemedText>
              ) : null}
            </View>
          ) : null}
        </Panel>

        {/* Outreach: More ways to reach out */}
        <HairlineGroup title="More ways to reach out">
          <HairlineRow
            title="Draft application email"
            subtitle="Generate a tailored outreach email for this role"
            icon={Mail}
            trailing={
              outreachBusy === 'compose_email' ? (
                <ActivityIndicator size={layout.iconSm} color={colors.accent} />
              ) : undefined
            }
            onPress={() => void handleRunOutreach('compose_email')}
          />
          <HairlineRow
            title="Find a contact"
            subtitle={`Look up a recruiter or hiring lead at ${job.company}`}
            icon={UserSearch}
            trailing={
              outreachBusy === 'find_contact' ? (
                <ActivityIndicator size={layout.iconSm} color={colors.accent} />
              ) : undefined
            }
            onPress={() => void handleRunOutreach('find_contact')}
          />
          <HairlineRow
            title="Draft LinkedIn introduction"
            subtitle="Short connection note referencing this posting"
            icon={MessageCircle}
            trailing={
              outreachBusy === 'generate_linkedin_pitch' ? (
                <ActivityIndicator size={layout.iconSm} color={colors.accent} />
              ) : undefined
            }
            onPress={() => void handleRunOutreach('generate_linkedin_pitch')}
          />
          <HairlineRow
            title="Find HR emails"
            subtitle="Browse verified HR contacts"
            icon={Users}
            onPress={() => router.push(asHref('/(tabs)/jobs/contacts'))}
          />
          <HairlineRow
            title="WhatsApp"
            subtitle="Message recruiter contacts on WhatsApp"
            icon={Phone}
            onPress={() => router.push(asHref('/(tabs)/jobs/whatsapp'))}
          />
        </HairlineGroup>

        {outreachError ? (
          <ThemedText variant="caption" tone="danger" accessibilityLiveRegion="polite">
            {outreachError}
          </ThemedText>
        ) : null}

        {/* Posting check */}
        <View style={styles.stack}>
          <ThemedText variant="title">Posting check</ThemedText>
          <StatusChip
            tone={
              job.guard.checked === false
                ? 'neutral'
                : !job.guard.safe
                  ? 'danger'
                  : job.guard.flags.length > 0
                    ? 'attention'
                    : 'verified'
            }
            label={
              job.guard.checked === false
                ? 'Not checked'
                : !job.guard.safe
                  ? 'Unsafe posting'
                  : job.guard.flags.length > 0
                    ? 'Safe with notes'
                    : 'Safe'
            }
          />
          <ThemedText tone="secondary">{job.guard.summary}</ThemedText>
          {job.guard.flags.map((flag) => (
            <StatusChip key={flag} tone="attention" label={flag} />
          ))}
        </View>

        {/* Skills, real missing_skills, disclaimer & How it applies */}
        <View style={styles.stack}>
          <ThemedText variant="title">Skills &amp; fit</ThemedText>
          {job.match_notes ? (
            <ThemedText variant="caption" tone="secondary">
              {job.match_notes}
            </ThemedText>
          ) : null}
          {job.matched_skills.length > 0 ? (
            <View style={styles.chips}>
              {job.matched_skills.map((skill) => (
                <StatusChip key={skill} tone="verified" label={skill} />
              ))}
            </View>
          ) : null}
          {job.missing_skills.length > 0 ? (
            <>
              <ThemedText variant="caption" tone="secondary">
                Missing from your resume
              </ThemedText>
              <View style={styles.chips}>
                {job.missing_skills.map((skill) => (
                  <StatusChip key={skill} tone="attention" label={skill} />
                ))}
              </View>
            </>
          ) : null}
          <ThemedText variant="caption" tone="tertiary">
            The match is a guide to what to read first, not a promise that you qualify.
          </ThemedText>
        </View>

        {/* Details */}
        <HairlineGroup title="Details">
          <HairlineRow title="How it applies" value={jobMethodLabel(job)} />
          <HairlineRow title="Salary" value={formatSalaryRange(job.salary)} tnum />
          <HairlineRow title="Experience" value={extra?.experienceText || job.experience_range} tnum />
          <HairlineRow title="Location" value={job.location || 'Not listed'} />
          <HairlineRow title="Work mode" value={job.work_mode} />
          <HairlineRow title="Platform" value={platformLabel(job.platform)} />
          {extra?.contact ? <HairlineRow title="Contact" value={extra.contact} /> : null}
          <HairlineRow title="Posted" value={formatRelativeTime(job.posted_at)} tnum />
          {companySiteUrl ? (
            <HairlineRow
              title={companyHost ? `Open ${companyHost}` : 'Open posting'}
              icon={ExternalLink}
              accessibilityRole="link"
              onPress={openCompanySiteWithPrompt}
            />
          ) : null}
          {separateBoardUrl ? (
            <HairlineRow
              title={`See the posting on ${boardHost}`}
              icon={Globe}
              accessibilityRole="link"
              onPress={() => openExternal(separateBoardUrl)}
            />
          ) : null}
          {companySiteUrl ? (
            <HairlineRow
              title="Share link"
              subtitle={companySiteUrl}
              icon={Share2}
              onPress={() => void handleShareLink(companySiteUrl, 'Posting link')}
            />
          ) : null}
        </HairlineGroup>

        {/* Description */}
        <View style={styles.stack}>
          <ThemedText variant="title">Description</ThemedText>
          <ThemedText selectable>{job.description || 'No description saved for this posting.'}</ThemedText>
        </View>
      </DataGate>

      {/* review_application Confirmation Modal / Sheet */}
      <RecessedBottomSheet
        visible={outcomeModal !== null}
        onClose={() => {
          if (localBusy === 'outcome') return;
          setOutcomeModal(null);
        }}
        locked={localBusy === 'outcome'}
      >
        {outcomeModal ? (
          <>
            <ThemedText variant="title" accessibilityRole="header">
              {outcomeModal === 'applied' ? 'Record an existing submission?' : 'Record no submission?'}
            </ThemedText>
            <ThemedText tone="secondary">
              {outcomeModal === 'applied'
                ? 'Use this after you find the application in your employer account or a submission confirmation. It records the earlier attempt.'
                : 'Use this only after you verify that the employer did not receive this application. You can review a fresh attempt separately.'}
            </ThemedText>

            <Pressable
              accessibilityRole="checkbox"
              accessibilityState={{ checked: outcomeChecked }}
              onPress={() => {
                hapticSelection();
                setOutcomeChecked((prev) => !prev);
              }}
              style={[
                styles.checkRow,
                {
                  borderColor: outcomeChecked ? colors.accent : colors.borderStrong,
                  backgroundColor: outcomeChecked ? colors.accentSoft : colors.canvasSunken,
                },
              ]}
            >
              <View
                style={[
                  styles.checkBox,
                  {
                    borderColor: outcomeChecked ? colors.accent : colors.borderStrong,
                    backgroundColor: outcomeChecked ? colors.accent : 'transparent',
                  },
                ]}
              >
                {outcomeChecked ? <Check size={14} strokeWidth={2.5} color={colors.onAccent} /> : null}
              </View>
              <ThemedText style={styles.flex}>
                I checked the original posting and my application history.
              </ThemedText>
            </Pressable>

            <TextField
              label="What did you verify? (optional)"
              placeholder="e.g. Confirmed in employer portal or inbox"
              multiline
              maxLength={2000}
              value={outcomeNote}
              onChangeText={setOutcomeNote}
              style={styles.shortMultiline}
            />

            {outcomeError ? (
              <ThemedText variant="caption" tone="danger">
                {outcomeError}
              </ThemedText>
            ) : null}

            <ThemedText variant="caption" tone="tertiary">
              This updates your record. It does not send or retry an application.
            </ThemedText>

            <ActionButton
              label={outcomeModal === 'applied' ? 'Confirm submitted' : 'Confirm not submitted'}
              disabled={!outcomeChecked || localBusy === 'outcome'}
              loading={localBusy === 'outcome'}
              onPress={() => void handleConfirmOutcome()}
            />
            <ActionButton
              label="Keep checking"
              variant="quiet"
              disabled={localBusy === 'outcome'}
              onPress={() => setOutcomeModal(null)}
            />
          </>
        ) : null}
      </RecessedBottomSheet>

      {/* Outreach Result Sheet */}
      <RecessedBottomSheet visible={outreachResult !== null} onClose={() => setOutreachResult(null)}>
        {outreachResult ? (
          <>
            <View style={styles.inlineRow}>
              <ThemedText variant="title" accessibilityRole="header" style={styles.flex}>
                {outreachResult.title}
              </ThemedText>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="Close outreach result"
                onPress={() => setOutreachResult(null)}
                style={styles.closeBtn}
              >
                <X size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
              </Pressable>
            </View>
            {outreachResult.subject ? (
              <View style={styles.stack}>
                <ThemedText variant="caption" tone="secondary">
                  Subject
                </ThemedText>
                <ThemedText strong selectable>
                  {outreachResult.subject}
                </ThemedText>
              </View>
            ) : null}
            <View style={[styles.outreachBox, { backgroundColor: colors.canvasSunken, borderColor: colors.borderSubtle }]}>
              <ThemedText selectable mono={outreachResult.tool === 'find_contact'}>
                {outreachResult.body}
              </ThemedText>
            </View>
            <ActionButton
              label="Share"
              icon={Share2}
              onPress={() => void handleShareLink(outreachResult.rawText, outreachResult.title)}
            />
            <ActionButton
              label="Open full tool"
              variant="secondary"
              onPress={() => {
                const targetTool = outreachResult.tool;
                setOutreachResult(null);
                router.push(asHref(`/(tabs)/agent/tool/${targetTool}`));
              }}
            />
          </>
        ) : null}
      </RecessedBottomSheet>

      {/* Fullscreen Screenshot Inspection Sheet */}
      <RecessedBottomSheet
        visible={screenshotModalOpen && screenshotSource !== null}
        onClose={() => setScreenshotModalOpen(false)}
        snapPoints={['85%']}
      >
        <View style={styles.inlineRow}>
          <ThemedText variant="title" style={styles.flex}>
            Attempt screenshot
          </ThemedText>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Close screenshot"
            onPress={() => setScreenshotModalOpen(false)}
            style={styles.closeBtn}
          >
            <X size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
          </Pressable>
        </View>
        {screenshotSource ? (
          <Image
            source={screenshotSource}
            cachePolicy="none"
            contentFit="contain"
            style={styles.shotFull}
          />
        ) : null}
        <View style={styles.inlineRow}>
          <AlertTriangle size={14} strokeWidth={1.75} color={colors.inkTertiary} />
          <ThemedText variant="caption" tone="tertiary" style={styles.flex}>
            Loaded in memory only (not cached on disk).
          </ThemedText>
        </View>
      </RecessedBottomSheet>
    </ScreenScroll>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1, minWidth: 0 },
  hero: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.s3,
  },
  score: { flex: 1, minWidth: spacing.s8 * 2, gap: spacing.s1 },
  stack: { gap: spacing.s1 },
  pair: { flexDirection: 'row', gap: spacing.s1 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  inlineRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.s1 },
  subCard: {
    gap: spacing.s1,
    padding: spacing.s2,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    borderCurve: BORDER_CURVE,
  },
  qList: { gap: spacing.s2 },
  qItem: { gap: spacing.s1 },
  choiceChip: {
    minHeight: layout.pillVisualHeight,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.micro,
    paddingHorizontal: spacing.s2,
    paddingVertical: spacing.s1,
    borderRadius: radius.full,
    borderWidth: 1,
  },
  shortMultiline: { minHeight: spacing.s8 * 1.4 },
  shotWrap: {
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    overflow: 'hidden',
    borderCurve: BORDER_CURVE,
  },
  shotImage: { width: '100%', height: 220 },
  shotCaption: { padding: spacing.s1, textAlign: 'center' },
  shotFull: { width: '100%', height: 480 },
  coverageWrap: { gap: spacing.s1 },
  barTrack: {
    height: 8,
    borderRadius: radius.full,
    overflow: 'hidden',
  },
  barFill: {
    height: '100%',
    borderRadius: radius.full,
  },
  checkRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s2,
    padding: spacing.s2,
    borderRadius: radius.md,
    borderWidth: 1,
    borderCurve: BORDER_CURVE,
  },
  checkBox: {
    width: 22,
    height: 22,
    borderRadius: 6,
    borderWidth: 1.5,
    alignItems: 'center',
    justifyContent: 'center',
  },
  outreachBox: {
    padding: spacing.s2,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    borderCurve: BORDER_CURVE,
  },
  closeBtn: {
    width: layout.minTouchTarget,
    height: layout.minTouchTarget,
    alignItems: 'center',
    justifyContent: 'center',
    marginEnd: -spacing.s1,
  },
});
