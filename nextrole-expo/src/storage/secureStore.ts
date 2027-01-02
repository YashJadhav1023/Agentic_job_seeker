// Keystore-backed preferences (SPEC.md Sec 5.1). The only place the bearer token is stored.
// Nothing here is ever logged.
import * as SecureStore from 'expo-secure-store';

const KEYS = {
  baseUrl: 'base_url',
  apiToken: 'api_token',
  fcmPrompted: 'fcm_permission_prompted',
  mailsNotForJob: 'mails_not_for_job',
} as const;

export const MIN_TOKEN_LENGTH = 32;
const MAILS_CAP = 200;

export interface Credentials {
  baseUrl: string;
  token: string;
}

/** HTTPS only, no credentials, query or fragment; trailing slashes removed. Throws on anything else. */
export function normalizeBaseUrl(value: string): string {
  const trimmed = value.trim();
  if (!/^https:\/\/[^\s/?#@\\]+(\/[^\s?#\\]*)?$/i.test(trimmed)) {
    throw new Error('Enter an HTTPS address, such as https://hub.example.com.');
  }
  return trimmed.replace(/\/+$/, '').replace(/^https:/i, 'https:');
}

export function isValidToken(token: string): boolean {
  const value = token.trim();
  return value.length >= MIN_TOKEN_LENGTH && !/\s/.test(value);
}

function withTimeout<T>(work: Promise<T>, ms: number): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('Keystore read timed out')), ms);
    work.then(
      (value) => {
        clearTimeout(timer);
        resolve(value);
      },
      (error) => {
        clearTimeout(timer);
        reject(error);
      }
    );
  });
}

async function readPair(): Promise<[string | null, string | null]> {
  return Promise.all([SecureStore.getItemAsync(KEYS.baseUrl), SecureStore.getItemAsync(KEYS.apiToken)]);
}

/**
 * Returns null when nothing is configured. Throws when the Keystore cannot be read, so the caller never mistakes a
 * slow or broken Keystore for "not paired" and wipes data.
 */
export async function loadCredentials(): Promise<Credentials | null> {
  let pair: [string | null, string | null];
  try {
    pair = await withTimeout(readPair(), 10_000);
  } catch {
    await new Promise((resolve) => setTimeout(resolve, 50));
    pair = await withTimeout(readPair(), 5_000);
  }
  const [baseUrl, token] = pair;
  if (!baseUrl || !token || !isValidToken(token)) return null;
  try {
    return { baseUrl: normalizeBaseUrl(baseUrl), token };
  } catch {
    return null;
  }
}

export async function saveCredentials(baseUrl: string, token: string): Promise<Credentials> {
  const url = normalizeBaseUrl(baseUrl);
  if (!isValidToken(token)) throw new Error(`The token needs at least ${MIN_TOKEN_LENGTH} characters.`);
  await SecureStore.setItemAsync(KEYS.apiToken, token.trim());
  await SecureStore.setItemAsync(KEYS.baseUrl, url);
  return { baseUrl: url, token: token.trim() };
}

/** Disconnect: removes all four keys. */
export async function clearSecureStore(): Promise<void> {
  await Promise.all(Object.values(KEYS).map((key) => SecureStore.deleteItemAsync(key)));
}

export async function getFcmPermissionPrompted(): Promise<boolean> {
  return (await SecureStore.getItemAsync(KEYS.fcmPrompted)) === 'true';
}

export async function setFcmPermissionPrompted(value: boolean): Promise<void> {
  await SecureStore.setItemAsync(KEYS.fcmPrompted, value ? 'true' : 'false');
}

export async function getMailsNotForJob(): Promise<string[]> {
  try {
    const parsed: unknown = JSON.parse((await SecureStore.getItemAsync(KEYS.mailsNotForJob)) ?? '[]');
    return Array.isArray(parsed) ? parsed.filter((v): v is string => typeof v === 'string') : [];
  } catch {
    return [];
  }
}

/** Entry format `<task_or_job_id>|<mail_key_or_at>`; the oldest entries drop past 200. */
export async function addMailNotForJob(id: number, mailKeyOrAt: string): Promise<void> {
  const entry = `${id}|${mailKeyOrAt}`;
  const next = [...(await getMailsNotForJob()).filter((v) => v !== entry), entry].slice(-MAILS_CAP);
  await SecureStore.setItemAsync(KEYS.mailsNotForJob, JSON.stringify(next));
}
