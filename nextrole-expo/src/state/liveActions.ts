// Live-mode writes. A result is "verified" or "queued" only when the server's reply says so; a lost or unclear reply
// is "uncertain"; everything else is "failed". Nothing here is queued offline.
import { ApiError } from '@/api/client';
import type { Endpoints, FileUpload, JsonObject } from '@/api/endpoints';
import { asObj } from '@/api/liveMappers';
import type { Alarm, IrreversibleActionSpec, ReceiptResultPayload, SecretName } from '@/types';

export interface LiveContext {
  /** True unless the server says practice mode is off and live actions are allowed. */
  dryRun: boolean;
  profileVersion: string;
  alarmIds: string[];
  outageJobIds: number[];
  latestTaskId: (jobId: number) => number | undefined;
}

export interface LiveOutcome {
  result: ReceiptResultPayload;
  data?: unknown;
}

const UNCLEAR = /could not be confirmed|needs review|send_uncertain/i;

const text = (v: unknown): string => (typeof v === 'string' ? v : '');

/** What POST /review/confirm-email actually did. */
export function receiptCheckText(reply: unknown): string {
  const r = asObj(reply);
  if (text(r.error)) return `Gmail was not checked: ${text(r.error)}`;
  if (text(r.reason)) return `Gmail was not checked: ${text(r.reason)}.`;
  const checked = Number(r.checked);
  if (!Number.isFinite(checked) || !Array.isArray(r.confirmed)) return 'The server did not report a result.';
  if (checked === 0) return 'No application is waiting for a receipt.';
  const found = r.confirmed.length;
  return `Checked ${checked} waiting, confirmed ${found === 0 ? 'none' : found}.`;
}

/** Many routes answer 200 with the refusal inside the body; turn that into an error. */
export function ensureDone<T>(reply: T): T {
  const r = asObj(reply);
  const skipped = Array.isArray(r.skipped) ? asObj(r.skipped[0]) : {};
  const message = text(r.error) || text(r.reason) || text(r.message) || text(r.note) || text(skipped.reason);
  if (r.error || r.ok === false || r.not_started === true) {
    throw new ApiError('refused', message || 'The server did not do this.', { status: 200 });
  }
  return reply;
}

export function errorText(error: unknown): string {
  return error instanceof Error ? error.message : 'The server did not answer.';
}

export function failureResult(error: unknown): ReceiptResultPayload {
  const unclear = (error instanceof ApiError && error.maybeDone) || UNCLEAR.test(errorText(error));
  return {
    status: unclear ? 'uncertain' : 'failed',
    title: unclear ? 'Status unknown' : 'Not done',
    message: errorText(error),
    ctaLabel: 'Close',
  };
}

const verified = (title: string, message = 'Confirmed by server response.'): ReceiptResultPayload => ({
  status: 'verified',
  title,
  message,
  ctaLabel: 'Done',
});

const queued = (message: string, runId?: string): ReceiptResultPayload => ({
  status: 'queued',
  title: 'Queued — waiting for proof',
  message,
  runId,
  ctaLabel: runId ? 'Track progress' : 'Done',
});

const runIdOf = (reply: unknown): string => {
  const r = asObj(reply);
  return text(r.run_id) || (Array.isArray(r.run_ids) ? text(r.run_ids[0]) : '');
};

/** Every run a launch reply names, and every job it says it did not start. */
export function launchSummary(reply: unknown) {
  const r = asObj(reply);
  const byJob = asObj(r.job_run_ids);
  const runIds = [
    ...new Set(
      [text(r.run_id), ...(Array.isArray(r.run_ids) ? r.run_ids.map(text) : []), ...Object.values(byJob).map(text)].filter(
        Boolean
      )
    ),
  ];
  const skipped = (Array.isArray(r.skipped) ? r.skipped : []).map(asObj).map((s) => ({
    jobId: Number(s.job_id),
    reason: text(s.reason) || 'No reason given.',
  }));
  const started = Object.keys(byJob).length || (Array.isArray(r.done) ? r.done.length : 0);
  return { runIds, skipped, started };
}

/** A launch counts only with a run id. */
export function launched(reply: unknown, dryRun: boolean): ReceiptResultPayload {
  ensureDone(reply);
  const { runIds, skipped, started } = launchSummary(reply);
  if (!runIds.length) {
    throw new ApiError('refused', skipped[0]?.reason || 'The server did not start a run.', { status: 200 });
  }
  const parts = [
    dryRun ? 'Practice run queued. Nothing is submitted.' : 'Submission counts only after the server confirms it.',
  ];
  if (runIds.length > 1) parts.push(`${runIds.length} runs started${started ? ` for ${started} jobs` : ''}.`);
  if (skipped.length) {
    const reasons = [...new Set(skipped.map((s) => s.reason))].join(' ');
    parts.push(`${skipped.length} ${skipped.length === 1 ? 'job was' : 'jobs were'} not started: ${reasons}`);
  }
  const result = queued(parts.join(' '), runIds[0]);
  return runIds.length > 1 ? { ...result, runId: undefined, runIds, ctaLabel: 'View runs' } : result;
}

export async function saveAlarm(api: Endpoints, alarm: Alarm, knownIds: string[]) {
  return ensureDone(
    await api.callTool('alarm_set', {
      // The server names new alarms itself and refuses an id it does not know.
      ...(knownIds.includes(alarm.id) ? { id: alarm.id } : {}),
      label: alarm.label,
      time: alarm.time,
      days: alarm.days,
      tasks: alarm.tasks,
      enabled: alarm.enabled,
      dry_run: alarm.dry_run,
      auto_apply: alarm.auto_apply,
      bulk_limit: alarm.bulk_limit,
    })
  );
}

/** `uiId` is `kind:id`, as made by mapDecisions. */
export async function decideMessage(api: Endpoints, uiId: string, sent: boolean, idempotencyKey?: string) {
  const [kind, id] = uiId.split(':');
  return ensureDone(await api.callTool('decide_message', { kind, id: Number(id), sent }, { idempotencyKey }));
}

/** The server's `all` covers only jobs that certainly sent nothing; uncertain ones must be named. */
export async function retryOutage(
  api: Endpoints,
  includeMaybeSent: boolean,
  allIds: number[],
  idempotencyKey?: string
) {
  const args: JsonObject = includeMaybeSent ? { job_ids: allIds } : { all: true };
  const reply = ensureDone(await api.callTool('retry_outage_jobs', args, { idempotencyKey }));
  if (Array.isArray(reply?.done) && reply.done.length === 0) {
    throw new ApiError('refused', 'No job was put back in line.', { status: 200 });
  }
  return reply;
}

/** Sends one confirmed receipt to its endpoint. The spec's id picks the route, its payload carries typed values. */
export async function routeReceipt(
  api: Endpoints,
  spec: IrreversibleActionSpec,
  idempotencyKey: string | undefined,
  context: LiveContext
): Promise<LiveOutcome> {
  const { id } = spec;
  const payload = spec.payload ?? {};
  const key = { idempotencyKey };
  const after = (prefix: string) => (id.startsWith(prefix) ? id.slice(prefix.length) : null);
  const tool = async (name: string, args: JsonObject = {}) => ensureDone(await api.callTool(name, args, key));
  const done = (result: ReceiptResultPayload, data?: unknown): LiveOutcome => ({ result, data });

  try {
    let rest: string | null;

    if ((rest = after('cancel_run:')) !== null) {
      const reply = await tool('cancel_run', { run_id: rest });
      if (asObj(reply).cancelled === false) {
        throw new ApiError('refused', text(asObj(reply).note) || 'The server did not stop this run.', { status: 200 });
      }
      return done(verified('Run stopped'), reply);
    }
    if ((rest = after('apply_to_jobs:') ?? after('apply_jobs:')) !== null) {
      const jobIds = rest.split(',').map(Number);
      const reply = await tool('apply_to_jobs', { job_ids: jobIds, dry_run: context.dryRun });
      return done(launched(reply, context.dryRun), reply);
    }
    if ((rest = after('retry:')) !== null) {
      if (context.dryRun) {
        throw new ApiError('refused', 'Practice mode is on, so nothing was retried or sent.', { status: 200 });
      }
      const reply = await api.reviewAction(
        { action: 'retry', job_ids: [Number(rest)], dry_run: false },
        idempotencyKey
      );
      return done(launched(reply, false), reply);
    }
    if (after('run-') !== null) {
      const name = text(payload.tool);
      const reply = await tool(name, asObj(payload.args));
      const replyObj = asObj(reply);
      if (replyObj.job_run_ids) return done(launched(reply, context.dryRun), reply);
      if (Array.isArray(replyObj.started)) {
        const started = replyObj.started.map(asObj);
        const runIds = [
          ...new Set(
            started
              .map((entry) => text(entry.run_id))
              .filter(Boolean)
          ),
        ];
        const errors = started
          .map((entry) => {
            const err = text(entry.error);
            if (!err) return '';
            const task = text(entry.task);
            return task ? `${task}: ${err}` : err;
          })
          .filter(Boolean);
        if (!runIds.length && errors.length) {
          throw new ApiError('refused', errors.join(' · '), { status: 200 });
        }
        if (runIds.length) {
          const message = errors.length
            ? `Started ${runIds.length} ${runIds.length === 1 ? 'task' : 'tasks'}. Issues: ${errors.join(' · ')}`
            : `Started ${runIds.length} ${runIds.length === 1 ? 'task' : 'tasks'}. Submission counts only after the server confirms it.`;
          return done(
            runIds.length > 1
              ? { ...queued(message), runIds, ctaLabel: 'View runs' }
              : queued(message, runIds[0]),
            reply
          );
        }
      }
      const runId = runIdOf(reply);
      return done(
        runId ? queued('Submission counts only after the server confirms it.', runId) : verified(`Ran ${name}`),
        reply
      );
    }
    if ((rest = after('tool:')) !== null) {
      const required = text(payload.required);
      if (required) {
        throw new ApiError('refused', `Add ${required} in the tool inputs first. Nothing was sent.`, { status: 200 });
      }
      const reply = await tool(rest, payload.acceptsDryRun ? { dry_run: context.dryRun } : {});
      if (asObj(reply).job_run_ids) return done(launched(reply, context.dryRun), reply);
      const runId = runIdOf(reply);
      return done(runId ? queued('The server started a run.', runId) : verified('Tool finished'), reply);
    }
    if (after('alarm-set-') !== null) {
      return done(verified('Alarm saved'), await saveAlarm(api, payload.alarm as Alarm, context.alarmIds));
    }
    if ((rest = after('alarm-delete-')) !== null) {
      return done(verified('Alarm deleted'), await tool('alarm_delete', { id: rest }));
    }
    if ((rest = after('decide_message:')) !== null) {
      const parts = rest.split(':');
      const sent = parts.pop() === 'true';
      return done(verified('Decision saved'), await decideMessage(api, parts.join(':'), sent, idempotencyKey));
    }
    if ((rest = after('retry_outage_jobs:')) !== null) {
      const reply = await retryOutage(api, rest === 'true', context.outageJobIds, idempotencyKey);
      return done(queued('Each job counts only after the server confirms the submission.'), reply);
    }
    if ((rest = after('send_reply:')) !== null) {
      const reply = await api.sendReply(
        Number(rest),
        {
          draft: text(payload.draft),
          attach_resume: payload.attachResume === true,
          expected_recipient: text(payload.to),
        },
        idempotencyKey
      );
      if (asObj(reply).ok !== true) ensureDone({ ok: false, ...asObj(reply) });
      return done(verified('Reply sent'), reply);
    }
    if ((rest = after('suppress_contact:')) !== null) {
      return done(verified('Contact suppressed'), await tool('suppress_contact', { email_or_domain: rest }));
    }
    if (id === 'enable_live_sends') {
      const reply = ensureDone(
        await api.patchProfile({ safety: { dry_run_default: false } }, context.profileVersion || undefined)
      );
      return done(verified('Live sends on'), reply);
    }
    if (id === 'whatsapp_send') {
      const reply = await tool('whatsapp_send', { dry_run: context.dryRun, limit: Number(payload.limit) || 1 });
      if (context.dryRun) return done(verified('Preview prepared', 'Practice run. No messages were sent.'), reply);
      return done(launched(reply, false), reply);
    }
    if (id === 'whatsapp_unlink') return done(verified('WhatsApp unlinked'), await tool('whatsapp_unlink'));
    // The tool screen's ids start with "run-", so "unlink-" here is only the Accounts screen.
    if ((rest = after('unlink-')) !== null) {
      return done(verified('Platform unlinked'), await tool('unlink_platform', { platform: rest }));
    }
    if (id === 'gmail-save') {
      const reply = ensureDone(await api.saveGmail(text(payload.email), text(payload.password), true));
      if (asObj(reply).app_password_saved !== true) {
        throw new ApiError('refused', 'The server did not store the app password.', { status: 200 });
      }
      return done(verified('Gmail saved'), reply);
    }
    if (id === 'profile-safety') {
      const reply = ensureDone(await api.putProfile(text(payload.yaml), text(payload.version) || undefined));
      return done(verified('Profile saved'), reply);
    }
    if (id === 'ntfy-rotate') {
      const reply = ensureDone(await api.setupNtfy(true, idempotencyKey));
      return done(verified('Topic rotated'), reply);
    }
    if (id === 'sync-resume' && payload.file) {
      const reply = ensureDone(
        await api.uploadResume(payload.file as FileUpload, payload.flags as Parameters<Endpoints['uploadResume']>[1])
      );
      const sync = asObj(asObj(reply).naukri_sync);
      if (sync.error) {
        throw new ApiError('refused', `Resume uploaded, but Naukri was not updated: ${text(sync.error)}`, { status: 200 });
      }
      if (context.dryRun && !runIdOf(sync)) {
        return done(verified('Resume uploaded', 'Practice mode: the Naukri resume was not changed.'), reply);
      }
      return done(queued('Resume uploaded. Check the run history for the Naukri result.', runIdOf(sync)), reply);
    }
    if (id === 'sync-resume') {
      const reply = await tool('sync_resume', { dry_run: context.dryRun });
      const runId = runIdOf(reply);
      if (runId) return done(queued('The server reports the Naukri result when the run finishes.', runId), reply);
      return done(
        context.dryRun
          ? verified('Preview only', 'Practice mode: the Naukri resume was not changed.')
          : queued('The server accepted the request. Check the run history for the Naukri result.'),
        reply
      );
    }
    if ((rest = after('secret-')) !== null) {
      const reply = ensureDone(await api.putSecret(rest as SecretName, text(payload.value)));
      return done(verified('Secret replaced'), reply);
    }
    if ((rest = after('delete-doc-')) !== null) {
      const reply = await api.deleteDocument(rest, idempotencyKey);
      if (reply?.deleted !== true) throw new ApiError('refused', 'The server did not delete this file.', { status: 200 });
      return done(verified('File deleted'), reply);
    }
    if ((rest = after('copilot-submitted-')) !== null) {
      const jobId = Number(rest);
      const reply = ensureDone(
        await api.markSubmitted(
          jobId,
          Number(payload.taskId) || context.latestTaskId(jobId),
          undefined,
          idempotencyKey
        )
      );
      return done(verified('Marked as submitted', 'Recorded as unconfirmed, waiting for an email receipt.'), reply);
    }
    if ((rest = after('create-account-')) !== null) {
      const reply = ensureDone(await api.viewInput(Number(rest), [{ type: 'create_account' }], 0, idempotencyKey));
      return done(queued('The browser was asked to create the account. Watch the request for the result.'), reply);
    }
    return done({
      status: 'failed',
      title: 'Not connected yet',
      message: 'This action is not connected to your server yet. Nothing was changed or sent.',
      ctaLabel: 'Close',
    });
  } catch (error) {
    return done(failureResult(error));
  }
}
