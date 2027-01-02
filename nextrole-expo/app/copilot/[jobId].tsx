import * as Linking from 'expo-linking';
import { useLocalSearchParams } from 'expo-router';
import { Check, ExternalLink, Paperclip, PenLine, WandSparkles } from 'lucide-react-native';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { WebView, type WebViewMessageEvent } from 'react-native-webview';

import {
  isAllowed,
  originOf,
  PAGE_STATE_TEXT,
  readMessage,
  readPayload,
  RESUME_DONE,
  wrapScript,
  type CopilotPlan,
  type PageQuestion,
  type PageReport,
} from '@/api/copilot';
import type { Endpoints } from '@/api/endpoints';
import { asObj } from '@/api/liveMappers';
import { ActionButton, HairlineGroup, HairlineRow, StateView, ThemedText } from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { BORDER_CURVE, radius, spacing, useTheme, type SemanticColors } from '@/theme';
import type { Job } from '@/types';
import { formatInrLpa } from '@/utils';

import { Card, Chips, Field, goBack, Notice, Screen, verified } from '../(tabs)/agent/_layout';

// Demo mode only: a local sample form.
const OPEN_FIELDS = [
  { id: 'why', label: 'Why are you interested in this role?' },
  { id: 'buyout', label: 'Can you join in 15 days with a notice buyout?' },
];

export default function CopilotScreen() {
  const { jobId } = useLocalSearchParams<{ jobId: string }>();
  const { job, liveApi, connectionMode } = useStoreSelector(
    (s) => ({
      job: s.getJobById(Number(jobId)),
      liveApi: s.liveApi,
      connectionMode: s.connectionMode,
    }),
    shallowEqual
  );

  if (!job) {
    return (
      <Screen title="Copilot" gate={false}>
        <StateView state="empty" title="This job is not in your pipeline" actionLabel="Go back" onAction={goBack} />
      </Screen>
    );
  }
  // The sample form exists only in Demo mode. Live never fills a page the app made up.
  if (connectionMode === 'demo') return <Copilot key={job.id} job={job} />;
  if (!liveApi) {
    return (
      <Screen title="Copilot" gate={false}>
        <StateView state="empty" title="Not connected to your server" actionLabel="Go back" onAction={goBack} />
      </Screen>
    );
  }
  return <LiveCopilot key={job.id} job={job} api={liveApi} />;
}

const escapeHtml = (value: string) =>
  value.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

/** Local form shell. Submit stays disabled: the script only ever sets values. */
function formHtml(colors: SemanticColors, title: string, labels: Array<{ id: string; label: string }>): string {
  const inputs = labels
    .map((f) => `<label for="${f.id}">${escapeHtml(f.label)}</label><input id="${f.id}" autocomplete="off">`)
    .join('');
  return `<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
body{margin:16px;font-family:sans-serif;background:${colors.surface};color:${colors.inkPrimary}}
label{display:block;margin:16px 0 4px}
input,button{box-sizing:border-box;width:100%;min-height:48px;padding:8px;border-radius:12px;border:1px solid ${colors.borderStrong};background:${colors.canvasSunken};color:${colors.inkPrimary}}
input.amber{border:3px solid ${colors.attention};background:${colors.attentionSoft}}
button{margin-top:24px;opacity:.5}
</style>
<h3>${escapeHtml(title)}</h3>${inputs}<button disabled>Submit on the employer site yourself</button>`;
}

function Copilot({ job }: { job: Job }) {
  const { profile, resumeMeta, openReceipt } = useStoreSelector(
    (s) => ({
      profile: s.profile,
      resumeMeta: s.resumeMeta,
      openReceipt: s.openReceipt,
    }),
    shallowEqual
  );
  const { colors } = useTheme();
  const web = useRef<WebView>(null);
  const [filled, setFilled] = useState(false);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [submitted, setSubmitted] = useState(false);
  const [openError, setOpenError] = useState(false);

  // Safe payload only: no KYC documents, bank details or ask-tier files.
  const payload = [
    { id: 'name', label: 'Full name', value: profile.full_name },
    { id: 'email', label: 'Email', value: profile.email },
    { id: 'phone', label: 'Phone', value: profile.phone },
    { id: 'location', label: 'Location', value: profile.location },
    { id: 'notice', label: 'Notice period', value: `${profile.notice_period_days} days` },
    { id: 'ctc', label: 'Expected salary', value: formatInrLpa(profile.expected_ctc_inr) },
    { id: 'auth', label: 'Work authorization', value: profile.work_authorization },
  ];

  const html = useMemo(
    () => formHtml(colors, `${job.title} at ${job.company}`, [...payload, ...OPEN_FIELDS]),
    // Payload labels are fixed; only the theme and the job change the shell.
    [colors, job.title, job.company]
  );

  const inject = (values: Record<string, string>, markOpen: boolean) => {
    const script = `(function(){
var v=${JSON.stringify(values)};
Object.keys(v).forEach(function(k){var e=document.getElementById(k);if(e){e.value=v[k];e.classList.remove('amber');}});
${markOpen ? "Array.prototype.forEach.call(document.querySelectorAll('input'),function(e){if(!e.value){e.classList.add('amber');}});" : ''}
})();true;`;
    web.current?.injectJavaScript(script);
  };

  const autofill = () => {
    inject(Object.fromEntries(payload.map((p) => [p.id, p.value])), true);
    setFilled(true);
  };

  const draft = () =>
    setDrafts({
      why: `The ${job.title} role matches my work in ${job.matched_skills.slice(0, 3).join(', ') || 'platform engineering'}.`,
      buyout: `My notice period is ${profile.notice_period_days} days. I can discuss an earlier start.`,
    });

  const markSubmitted = () =>
    openReceipt({
      id: `copilot-submitted-${job.id}`,
      title: `Mark ${job.company} as submitted`,
      subtitle: 'Only confirm if you already tapped Submit on the employer site.',
      slideLabel: 'Slide to mark submitted',
      fallbackButtonLabel: 'Confirm: mark submitted',
      verifiedTitle: 'Marked as submitted',
      tone: 'attention',
      details: [
        { label: 'Job', value: job.title },
        { label: 'Company', value: job.company },
        { label: 'Address', value: job.apply_url ?? job.url, selectable: true },
      ],
      warningNote: 'It stays unconfirmed until the employer sends a receipt.',
      onConfirm: async () => {
        setSubmitted(true);
        return verified('Marked as submitted', 'Recorded as unconfirmed, waiting for an email receipt.');
      },
    });

  return (
    <Screen title="Copilot" subtitle={`${job.title} at ${job.company}`}>
      <Notice text="Copilot fills safe fields. It never taps Submit and never touches identity or bank documents." />
      <View style={[styles.web, { borderColor: colors.borderStrong, backgroundColor: colors.surface }]}>
        <WebView
          ref={web}
          source={{ html }}
          originWhitelist={['about:*']}
          onShouldStartLoadWithRequest={(request) => request.url.startsWith('about:')}
          onLoadStart={() => setFilled(false)}
          nestedScrollEnabled
          incognito
        />
      </View>
      <ActionButton label="Autofill this page" icon={WandSparkles} onPress={autofill} />
      {filled ? <Notice tone="attention" text="Fields outlined in amber still need an answer." /> : null}

      <ActionButton label="Draft answers" variant="secondary" icon={PenLine} onPress={draft} />
      {OPEN_FIELDS.filter((f) => drafts[f.id] !== undefined).map((f) => (
        <Card key={f.id}>
          <Field
            label={f.label}
            value={drafts[f.id]}
            onChangeText={(value) => setDrafts((prev) => ({ ...prev, [f.id]: value }))}
            max={1000}
            multiline
          />
          <ActionButton label="Fill this field" variant="secondary" onPress={() => inject({ [f.id]: drafts[f.id] }, false)} />
        </Card>
      ))}

      <HairlineGroup title="What autofill sends" footer={`Attach ${resumeMeta.filename} yourself when the site asks.`}>
        {payload.map((p) => (
          <HairlineRow key={p.id} title={p.label} subtitle={p.value} />
        ))}
      </HairlineGroup>

      <ActionButton
        label="Open employer site"
        variant="secondary"
        icon={ExternalLink}
        onPress={() => {
          setOpenError(false);
          Linking.openURL(job.apply_url ?? job.url).catch(() => setOpenError(true));
        }}
      />
      {openError ? <Notice tone="danger" text="Could not open the employer site." /> : null}
      <ActionButton label={submitted ? 'Marked as submitted' : 'I submitted'} icon={Check} disabled={submitted} onPress={markSubmitted} />
      {submitted ? <ThemedText tone="secondary">Waiting for an email receipt.</ThemedText> : null}
    </Screen>
  );
}

/** Reads the saved resume as base64 for the server's attach script. Memory only. */
async function resumeBase64(api: Endpoints, maxBytes: number): Promise<string> {
  const response = await api.resumeFile();
  const blob = await response.blob();
  if (maxBytes && blob.size > maxBytes) throw new Error('Your saved resume is too large to attach.');
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error('Could not read the resume.'));
    reader.onload = () => resolve(String(reader.result).split(',')[1] ?? '');
    reader.readAsDataURL(blob);
  });
}

const STATUS_POLL_MS = 500;
const STATUS_POLLS = 70;

/**
 * The employer's own page, filled by the server's scripts. It loads only on an approved address, and nothing here
 * submits; the owner does that on the page.
 */
function LiveCopilot({ job, api }: { job: Job; api: Endpoints }) {
  const openReceipt = useStoreSelector((s) => s.openReceipt);
  const { colors } = useTheme();
  const web = useRef<WebView>(null);
  const [plan, setPlan] = useState<CopilotPlan>();
  const [report, setReport] = useState<PageReport>();
  const [questions, setQuestions] = useState<PageQuestion[]>([]);
  const [manual, setManual] = useState<string[]>([]);
  const [resume, setResume] = useState<PageReport['resume']>();
  const [answers, setAnswers] = useState<Record<string, string | string[]>>({});
  const [note, setNote] = useState<string>();
  const [blocked, setBlocked] = useState<string>();
  const [busy, setBusy] = useState<string>();
  const [submitted, setSubmitted] = useState(false);
  const tag = useRef('');
  const sequence = useRef(0);
  const polls = useRef(0);
  const pageUrl = useRef('');
  const timer = useRef<ReturnType<typeof setTimeout>>();
  const why = (failure: unknown) => (failure instanceof Error ? failure.message : 'The server did not answer.');

  useEffect(() => {
    let active = true;
    api
      .copilotPayload(job.id)
      .then((reply) => {
        if (!active) return;
        const next = readPayload(reply);
        pageUrl.current = next.url;
        setPlan(next);
        setBlocked(next.refusal);
      })
      .catch((failure) => active && setNote(why(failure)));
    return () => {
      active = false;
      clearTimeout(timer.current);
    };
  }, [api, job.id]);

  const forgetPage = () => {
    clearTimeout(timer.current);
    tag.current = '';
    setReport(undefined);
    setQuestions([]);
    setManual([]);
    setResume(undefined);
    setAnswers({});
  };

  const run = (script: string) => {
    if (!plan || !script) return false;
    if (!isAllowed(pageUrl.current, plan.allowed)) {
      setNote('This page is not an approved address for this job. Nothing was filled.');
      return false;
    }
    sequence.current += 1;
    tag.current = `${job.id}-${Date.now()}-${sequence.current}`;
    web.current?.injectJavaScript(wrapScript(script, tag.current, plan.allowed));
    return true;
  };

  const runAndWatch = (script: string) => {
    clearTimeout(timer.current);
    polls.current = 0;
    return run(script);
  };

  const onMessage = (event: WebViewMessageEvent) => {
    if (!plan || !isAllowed(event.nativeEvent.url, plan.allowed)) return;
    const message = readMessage(event.nativeEvent.data, tag.current);
    if (!message) return;
    if ('error' in message) {
      setNote(
        message.error === 'origin'
          ? 'This page is not an approved address for this job. Nothing was filled.'
          : 'This page did not accept the script. Fill it by hand.'
      );
      return;
    }
    const next = message.report;
    // Status reports after a resume upload carry no form state; keep the last one.
    if (next.state && next.state !== 'none') setReport(next);
    else if (next.pending) setReport((prev) => prev && { ...prev, pending: true });
    if (next.questions) setQuestions(next.questions);
    if (next.manual) setManual(next.manual);
    if (next.resume) setResume(next.resume);
    const waiting = next.pending || next.resume?.status === 'attaching';
    if (waiting && polls.current < STATUS_POLLS) {
      polls.current += 1;
      clearTimeout(timer.current);
      timer.current = setTimeout(() => run(plan.statusJs), STATUS_POLL_MS);
    }
  };

  const autofill = () => {
    setNote(undefined);
    if (plan) runAndWatch(plan.js);
  };

  const attach = async () => {
    if (!plan) return;
    setNote(undefined);
    setBusy('resume');
    try {
      const data = await resumeBase64(api, plan.resume.maxBytes);
      runAndWatch(`(${plan.resumeJs.trim().replace(/;+$/, '')})(${JSON.stringify(data)})`);
    } catch (failure) {
      setNote(why(failure));
    } finally {
      setBusy(undefined);
    }
  };

  const draft = async () => {
    setNote(undefined);
    setBusy('draft');
    try {
      const reply = asObj(await api.copilotDraft(job.id, questions.slice(0, 25).map((q) => q.raw)));
      const list = Array.isArray(reply.answers) ? reply.answers.map(asObj) : [];
      const found: Record<string, string | string[]> = {};
      for (const a of list) {
        if (a.status !== 'answered' || !a.answer) continue;
        found[String(a.id)] = Array.isArray(a.answer) ? a.answer.map(String) : String(a.answer);
      }
      setAnswers((prev) => ({ ...found, ...prev }));
      const script = typeof reply.js === 'string' ? reply.js : '';
      if (script) runAndWatch(script);
      const left = questions.length - Object.keys(found).length;
      if (left > 0) setNote(`${left} ${left === 1 ? 'question needs' : 'questions need'} your own answer.`);
    } catch (failure) {
      setNote(why(failure));
    } finally {
      setBusy(undefined);
    }
  };

  const give = async (question: PageQuestion, save: boolean) => {
    const answer = answers[question.id];
    if (!answer || !answer.length) return setNote('Enter an answer first.');
    setNote(undefined);
    setBusy(question.id);
    try {
      const reply = asObj(await api.copilotAnswer(job.id, question.raw, answer, save));
      const script = typeof reply.js === 'string' ? reply.js : '';
      const filling = script ? runAndWatch(script) : false;
      const serverNote = typeof reply.note === 'string' ? reply.note : '';
      if (save) {
        setNote(reply.saved === true ? 'Answer saved on your server.' : serverNote || 'The server did not save this answer.');
      } else if (!filling) {
        setNote(serverNote || 'The server sent nothing to fill. Type it on the page.');
      }
    } catch (failure) {
      setNote(why(failure));
    } finally {
      setBusy(undefined);
    }
  };

  const markSubmitted = () =>
    openReceipt({
      id: `copilot-submitted-${job.id}`,
      title: `Mark ${job.company} as submitted`,
      subtitle: 'Only confirm if you already tapped Submit on the employer site.',
      slideLabel: 'Slide to mark submitted',
      fallbackButtonLabel: 'Confirm: mark submitted',
      verifiedTitle: 'Marked as submitted',
      tone: 'attention',
      details: [
        { label: 'Job', value: job.title },
        { label: 'Company', value: job.company },
        { label: 'Address', value: plan?.url || job.apply_url || job.url, selectable: true },
      ],
      warningNote: 'It stays unconfirmed until the employer sends a receipt.',
      payload: { taskId: plan?.taskId },
      onSettled: (outcome) => setSubmitted(outcome.status === 'verified'),
    });

  const ready = Boolean(plan && !blocked);
  const stateText = report && report.state !== 'form' ? PAGE_STATE_TEXT[report.state] : undefined;

  return (
    <Screen title="Copilot" subtitle={`${job.title} at ${job.company}`}>
      <Notice text="Copilot fills safe fields. It never taps Submit and never touches identity or bank documents." />
      {blocked ? <Notice tone="danger" text={blocked} /> : null}
      {note ? <Notice tone="attention" text={note} /> : null}
      {plan && !blocked ? (
        <View style={[styles.web, { borderColor: colors.borderStrong, backgroundColor: colors.surface }]}>
          <WebView
            ref={web}
            source={{ uri: plan.url }}
            // Every address reaches the check below, so nothing is handed to another app.
            originWhitelist={['*']}
            onShouldStartLoadWithRequest={(request) => {
              // Android does not say which frame is loading, so any other web address is refused.
              if (request.isTopFrame === false || request.url.startsWith('about:')) return true;
              if (isAllowed(request.url, plan.allowed)) return true;
              setNote(`Blocked ${originOf(request.url) || 'a non-https address'}: it is not approved for this job.`);
              return false;
            }}
            onNavigationStateChange={(state) => {
              if (!state.url || state.url.startsWith('about:')) return;
              pageUrl.current = state.url;
              // A redirect can get past the check above.
              if (!isAllowed(state.url, plan.allowed)) {
                forgetPage();
                setBlocked(
                  `The page moved to ${originOf(state.url) || 'a non-https address'}, which is not approved for this job.`
                );
              }
            }}
            onLoadStart={forgetPage}
            onMessage={onMessage}
            onError={() => setNote('The employer page did not load.')}
            setSupportMultipleWindows={false}
            nestedScrollEnabled
            incognito
          />
        </View>
      ) : null}
      {blocked && plan && !plan.refusal ? (
        <ActionButton
          label="Reload the approved page"
          variant="secondary"
          onPress={() => {
            pageUrl.current = plan.url;
            setBlocked(undefined);
          }}
        />
      ) : null}
      <ActionButton label="Autofill this page" icon={WandSparkles} disabled={!ready || !plan?.js} onPress={autofill} />
      {stateText ? <Notice tone="attention" text={stateText} /> : null}
      {report?.state === 'form' ? (
        <ThemedText tone="secondary" tnum accessibilityLiveRegion="polite">
          {report.pending
            ? 'Filling the page.'
            : `${report.filled} fields filled. ${report.missing} still need you.`}
        </ThemedText>
      ) : null}

      {plan?.resume.available && plan.resumeJs ? (
        <ActionButton
          label={busy === 'resume' ? 'Reading your resume' : `Attach ${plan.resume.name}`}
          variant="secondary"
          icon={Paperclip}
          disabled={!ready || busy !== undefined}
          onPress={() => void attach()}
        />
      ) : plan?.resume.reason ? (
        <Notice tone="attention" text={plan.resume.reason} />
      ) : null}
      {resume ? (
        <Notice
          tone={RESUME_DONE.has(resume.status) ? 'neutral' : 'attention'}
          text={
            RESUME_DONE.has(resume.status)
              ? 'The page shows your resume as attached.'
              : resume.status === 'attaching'
                ? 'Attaching your resume.'
                : `Resume not confirmed on the page: ${resume.message || resume.reason || resume.status}.`
          }
        />
      ) : null}

      {questions.length ? (
        <>
          <ThemedText variant="title" accessibilityRole="header">
            Unanswered fields on this page
          </ThemedText>
          <ActionButton
            label={busy === 'draft' ? 'Drafting answers' : 'Draft answers'}
            variant="secondary"
            icon={PenLine}
            disabled={!ready || busy !== undefined}
            onPress={() => void draft()}
          />
        </>
      ) : null}
      {questions.map((q) => {
        const value = answers[q.id];
        const set = (next: string | string[]) => setAnswers((prev) => ({ ...prev, [q.id]: next }));
        const title = q.required ? `${q.title} (required)` : q.title;
        const picked = Array.isArray(value) ? value : [];
        return (
          <Card key={q.id}>
            {q.options.length ? (
              <Chips
                label={title}
                options={q.options.map((o) => ({ value: o, label: o }))}
                value={q.multi ? picked : typeof value === 'string' ? value : undefined}
                onChange={(option) =>
                  set(q.multi ? (picked.includes(option) ? picked.filter((o) => o !== option) : [...picked, option]) : option)
                }
              />
            ) : (
              <Field
                label={title}
                value={typeof value === 'string' ? value : ''}
                onChangeText={set}
                max={1000}
                multiline
              />
            )}
            <ActionButton
              label="Fill this field"
              variant="secondary"
              disabled={!ready || busy !== undefined}
              onPress={() => void give(q, false)}
            />
            <ActionButton
              label="Fill and save for later forms"
              variant="quiet"
              disabled={!ready || busy !== undefined}
              onPress={() => void give(q, true)}
            />
          </Card>
        );
      })}
      {manual.length ? (
        <HairlineGroup title="Only you can do these on the page">
          {manual.map((label, index) => (
            <HairlineRow key={`${index}-${label}`} title={label} />
          ))}
        </HairlineGroup>
      ) : null}

      {plan?.fields.length ? (
        <HairlineGroup title="What autofill sends">
          {plan.fields.map((f) => (
            <HairlineRow key={f.id} title={f.label} subtitle={f.value} />
          ))}
        </HairlineGroup>
      ) : null}
      <ActionButton
        label="Open employer site"
        variant="secondary"
        icon={ExternalLink}
        onPress={() => {
          Linking.openURL(plan?.url || job.apply_url || job.url).catch(() => setNote('Could not open the employer site.'));
        }}
      />
      <ActionButton label={submitted ? 'Marked as submitted' : 'I submitted'} icon={Check} disabled={submitted} onPress={markSubmitted} />
    </Screen>
  );
}

const styles = StyleSheet.create({
  web: {
    height: spacing.s8 * 6,
    overflow: 'hidden',
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
});
