// FCM push handling (SPEC.md Sec 8, DESIGN.md Sec 7.2). Push data is untrusted: only known kinds and numeric ids
// ever reach a route.
import * as Notifications from 'expo-notifications';
import { Platform } from 'react-native';

import type { Endpoints } from '@/api/endpoints';
import { getFcmPermissionPrompted, setFcmPermissionPrompted } from '@/storage/secureStore';

export const URGENT_CHANNEL = 'nextrole_urgent';

export const PUSH_KINDS = [
  'login',
  'human_check',
  'otp',
  'question',
  'form_question',
  'email_reply',
  'whatsapp_reply',
  'review',
  'job_match',
  'application',
  'site_login',
  'message_unknown',
  'service',
  'key_alert',
  'alert',
  'test',
] as const;

/** Extra names the server treats as urgent. */
export const PUSH_KIND_ALIASES = { captcha: 'human_check', reply: 'email_reply' } as const;

export type PushKind = (typeof PUSH_KINDS)[number];

export interface PushData {
  kind?: unknown;
  job_id?: unknown;
  attention_id?: unknown;
  title?: string;
}

const positiveId = (value: unknown): string | null =>
  typeof value === 'string' || typeof value === 'number'
    ? /^[1-9]\d{0,15}$/.test(String(value))
      ? String(value)
      : null
    : null;

type RouteFor = (ids: { job: string | null; attention: string | null; title: string }) => string | null;

const waitRoute: RouteFor = ({ attention }) => (attention ? `/attention/${attention}` : '/attention');
const jobRoute: RouteFor = ({ job }) => (job ? `/(tabs)/jobs/${job}` : '/(tabs)/jobs');

const ROUTES: Record<PushKind, RouteFor> = {
  login: waitRoute, // the request screen opens the remote view
  human_check: waitRoute,
  otp: waitRoute,
  question: ({ attention, job }) =>
    attention ? `/attention/${attention}` : job ? `/(tabs)/jobs/${job}` : '/attention',
  form_question: () => '/(tabs)/agent/questions',
  email_reply: () => '/(tabs)/jobs/replies',
  whatsapp_reply: () => '/(tabs)/jobs/whatsapp',
  review: ({ job }) => (job ? `/(tabs)/jobs/${job}` : '/(tabs)/home/review'),
  job_match: jobRoute,
  application: jobRoute,
  site_login: () => '/(tabs)/profile/accounts',
  message_unknown: () => '/(tabs)/home/decisions',
  service: () => '/(tabs)/home',
  key_alert: () => '/(tabs)/profile/secrets',
  alert: ({ title }) => (/resume/i.test(title) ? '/(tabs)/profile/resume' : '/(tabs)/home'),
  test: () => null, // stay on the current screen
};

export function resolvePushKind(kind: unknown): PushKind {
  const name = typeof kind === 'string' ? kind : '';
  if (name === 'captcha' || name === 'reply') return PUSH_KIND_ALIASES[name];
  return (PUSH_KINDS as ReadonlyArray<string>).includes(name) ? (name as PushKind) : 'alert';
}

/** null means "do not navigate". */
export function routeForPush(data: PushData): string | null {
  return ROUTES[resolvePushKind(data.kind)]({
    job: positiveId(data.job_id),
    attention: positiveId(data.attention_id),
    title: data.title ?? '',
  });
}

/** The FCM data map arrives in content.data, or in the remote message when Android drew the notification. */
export function pushDataOf(notification: Notifications.Notification): PushData {
  const { content, trigger } = notification.request;
  const remote = (trigger as { remoteMessage?: { data?: Record<string, unknown> } } | null)?.remoteMessage?.data;
  return {
    ...remote,
    ...(content.data as Record<string, unknown> | undefined),
    title: content.title ?? undefined,
  };
}

export async function ensureUrgentChannel(): Promise<void> {
  if (Platform.OS !== 'android') return;
  await Notifications.setNotificationChannelAsync(URGENT_CHANNEL, {
    name: 'Urgent waits',
    importance: Notifications.AndroidImportance.HIGH,
    lockscreenVisibility: Notifications.AndroidNotificationVisibility.PRIVATE,
  });
}

// expo-modules-core is not hoisted here, so the inherited `granted` field is invisible to tsc.
const granted = (result: unknown) => (result as { granted?: boolean }).granted === true;

/** Shows the Android 13+ prompt. Pass onlyOnce to skip it when it was already shown. */
export async function requestPushPermission(onlyOnce = false): Promise<boolean> {
  try {
    await ensureUrgentChannel(); // the prompt appears only once a channel exists
    if (onlyOnce && (await getFcmPermissionPrompted())) {
      return granted(await Notifications.getPermissionsAsync());
    }
    const result = await Notifications.requestPermissionsAsync();
    await setFcmPermissionPrompted(true);
    return granted(result);
  } catch {
    return false;
  }
}

/** Sends this device's FCM token to the server. Fails quietly on builds without google-services.json. */
export async function registerFcmToken(api: Endpoints): Promise<boolean> {
  if (Platform.OS !== 'android') return false;
  try {
    if (!granted(await Notifications.getPermissionsAsync())) return false;
    const token = await Notifications.getDevicePushTokenAsync();
    if (typeof token.data !== 'string' || !token.data) return false;
    return (await api.registerFcmToken(token.data))?.saved === true;
  } catch {
    return false;
  }
}

/** Foreground pushes still show a banner. */
export function configureForegroundNotifications(): void {
  Notifications.setNotificationHandler({
    handleNotification: async () => ({ shouldShowAlert: true, shouldPlaySound: true, shouldSetBadge: false }),
  });
}
