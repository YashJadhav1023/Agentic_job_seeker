// Signed release-update checker matching mobile/tool/publish_update.py.
// Never trusts unsigned metadata, mismatched packageName, unexpected signerSha256, or off-repo URLs.
import Constants from 'expo-constants';

export const UPDATE_MANIFEST_URL =
  'https://github.com/YashJadhav1023/Agentic_job_seeker/releases/download/latest/nextrole-update.json';
export const UPDATE_RELEASE_PAGE_URL =
  'https://github.com/YashJadhav1023/Agentic_job_seeker/releases/tag/latest';
export const EXPECTED_PACKAGE_NAME = 'com.yashjadhav.agentic_job_seeker';
export const PINNED_SIGNER_SHA256 = 'dde1a681a67757e8afbf9655e00167901b0df3bad65807cc72c69068cd1b5c13';
export const EXPECTED_DOWNLOAD_PREFIX =
  'https://github.com/YashJadhav1023/Agentic_job_seeker/releases/download/';
export const MAX_UPDATE_APK_BYTES = 200 * 1024 * 1024;

export interface UpdateMetadata {
  versionCode: number;
  versionName: string;
  packageName: string;
  sha256: string;
  signerSha256: string;
  size: number;
  changelog: string;
  downloadUrl: string;
  /** Raw base64 SHA256withRSA signature from the release envelope (requires native X.509 cert verification). */
  signature: string;
  /** Base64-encoded JSON payload that the signature covers. */
  rawPayload: string;
  /** Always false in JS because verifying SHA256withRSA against the APK's pinned X.509 certificate requires a native module. */
  signatureCryptographicallyVerified: boolean;
}

export type UpdateCheckStatus = 'up_to_date' | 'update_available' | 'untrusted' | 'error';

export interface UpdateCheckResult {
  status: UpdateCheckStatus;
  installedVersionCode: number;
  installedVersionName: string;
  updateAvailable: boolean;
  metadata?: UpdateMetadata;
  message: string;
  /** True only when packageName, signerSha256, sha256 format, URL origin, and envelope signature field all pass (NOT cryptographic proof). */
  metadataChecksPassed: boolean;
  /** True ONLY when the RSA signature has been cryptographically verified against the pinned release certificate. Always false until native verifier is bundled. */
  cryptographicallyVerified: boolean;
  /** Always false until native signature verification + streaming SHA-256 + FileProvider installer are bundled. */
  canInstallInApp: boolean;
  /** Official GitHub release page for trusted browser download (Android still verifies signing cert on install). */
  releasePageUrl: string;
}

const HEX_64 = /^[0-9a-f]{64}$/i;
const BASE64_CHARS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';

function decodeBase64ToBytes(input: string): Uint8Array | null {
  const clean = input.replace(/[\s\r\n]+/g, '');
  if (!clean || clean.length % 4 !== 0) return null;
  const padding = clean.endsWith('==') ? 2 : clean.endsWith('=') ? 1 : 0;
  const byteLen = (clean.length / 4) * 3 - padding;
  if (byteLen < 0) return null;
  const out = new Uint8Array(byteLen);
  let outIdx = 0;
  for (let i = 0; i < clean.length; i += 4) {
    const c0 = BASE64_CHARS.indexOf(clean[i]);
    const c1 = BASE64_CHARS.indexOf(clean[i + 1]);
    const c2 = clean[i + 2] === '=' ? -1 : BASE64_CHARS.indexOf(clean[i + 2]);
    const c3 = clean[i + 3] === '=' ? -1 : BASE64_CHARS.indexOf(clean[i + 3]);
    if (c0 < 0 || c1 < 0 || (clean[i + 2] !== '=' && c2 < 0) || (clean[i + 3] !== '=' && c3 < 0)) {
      return null;
    }
    const triple = (c0 << 18) | (c1 << 12) | ((c2 < 0 ? 0 : c2) << 6) | (c3 < 0 ? 0 : c3);
    if (outIdx < byteLen) out[outIdx++] = (triple >> 16) & 0xff;
    if (outIdx < byteLen) out[outIdx++] = (triple >> 8) & 0xff;
    if (outIdx < byteLen) out[outIdx++] = triple & 0xff;
  }
  return out;
}

function decodeUtf8(bytes: Uint8Array): string {
  if (typeof TextDecoder !== 'undefined') {
    return new TextDecoder('utf-8', { fatal: false }).decode(bytes);
  }
  let out = '';
  for (let i = 0; i < bytes.length; ) {
    const b0 = bytes[i++];
    if (b0 < 0x80) {
      out += String.fromCharCode(b0);
    } else if (b0 < 0xe0 && i < bytes.length) {
      const b1 = bytes[i++];
      out += String.fromCharCode(((b0 & 0x1f) << 6) | (b1 & 0x3f));
    } else if (b0 < 0xf0 && i + 1 < bytes.length) {
      const b1 = bytes[i++];
      const b2 = bytes[i++];
      out += String.fromCharCode(((b0 & 0x0f) << 12) | ((b1 & 0x3f) << 6) | (b2 & 0x3f));
    } else if (i + 2 < bytes.length) {
      const b1 = bytes[i++];
      const b2 = bytes[i++];
      const b3 = bytes[i++];
      const cp = (((b0 & 0x07) << 18) | ((b1 & 0x3f) << 12) | ((b2 & 0x3f) << 6) | (b3 & 0x3f)) - 0x10000;
      out += String.fromCharCode(0xd800 + (cp >> 10), 0xdc00 + (cp & 0x3ff));
    }
  }
  return out;
}

export function getInstalledBuild(): { versionCode: number; versionName: string } {
  const nativeRaw = Constants.nativeBuildVersion;
  const parsedNative = nativeRaw ? Number.parseInt(nativeRaw, 10) : Number.NaN;
  const configCode = Constants.expoConfig?.android?.versionCode;
  const versionCode = Number.isFinite(parsedNative) && parsedNative > 0
    ? parsedNative
    : typeof configCode === 'number' && configCode > 0
      ? configCode
      : 0;
  const versionName = Constants.nativeAppVersion || Constants.expoConfig?.version || '1.0.0';
  return { versionCode, versionName };
}

/** Constant-time-style case-insensitive check for a SHA-256 hex digest. */
export function verifySha256Hex(actualHex: string, expectedHex: string): boolean {
  const a = actualHex.trim().toLowerCase();
  const b = expectedHex.trim().toLowerCase();
  if (!HEX_64.test(a) || !HEX_64.test(b)) return false;
  let diff = 0;
  for (let i = 0; i < 64; i += 1) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

export async function fetchLatestUpdate(signal?: AbortSignal): Promise<UpdateCheckResult> {
  const installed = getInstalledBuild();
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 15_000);
  const onAbort = () => controller.abort();
  signal?.addEventListener('abort', onAbort);

  try {
    const response = await fetch(UPDATE_MANIFEST_URL, {
      method: 'GET',
      headers: { Accept: 'application/json', 'Cache-Control': 'no-cache' },
      signal: controller.signal,
    });
    if (!response.ok) {
      return {
        status: 'error',
        installedVersionCode: installed.versionCode,
        installedVersionName: installed.versionName,
        updateAvailable: false,
        metadataChecksPassed: false,
        cryptographicallyVerified: false,
        canInstallInApp: false,
        releasePageUrl: UPDATE_RELEASE_PAGE_URL,
        message: `Update check failed (HTTP ${response.status}).`,
      };
    }

    const envelope = (await response.json()) as Record<string, unknown>;
    const rawPayload = typeof envelope?.payload === 'string' ? envelope.payload : '';
    const signature = typeof envelope?.signature === 'string' ? envelope.signature : '';

    if (!rawPayload || !signature || !decodeBase64ToBytes(signature)) {
      return {
        status: 'untrusted',
        installedVersionCode: installed.versionCode,
        installedVersionName: installed.versionName,
        updateAvailable: false,
        metadataChecksPassed: false,
        cryptographicallyVerified: false,
        canInstallInApp: false,
        releasePageUrl: UPDATE_RELEASE_PAGE_URL,
        message: 'Update metadata is unsigned or malformed. Refusing to offer this APK.',
      };
    }

    const payloadBytes = decodeBase64ToBytes(rawPayload);
    if (!payloadBytes) {
      return {
        status: 'untrusted',
        installedVersionCode: installed.versionCode,
        installedVersionName: installed.versionName,
        updateAvailable: false,
        metadataChecksPassed: false,
        cryptographicallyVerified: false,
        canInstallInApp: false,
        releasePageUrl: UPDATE_RELEASE_PAGE_URL,
        message: 'Update payload could not be decoded. Refusing to offer this APK.',
      };
    }

    const parsed = JSON.parse(decodeUtf8(payloadBytes)) as Record<string, unknown>;
    const versionCode = Number(parsed.versionCode);
    const versionName = typeof parsed.versionName === 'string' ? parsed.versionName.trim() : '';
    const packageName = typeof parsed.packageName === 'string' ? parsed.packageName.trim() : '';
    const sha256 = typeof parsed.sha256 === 'string' ? parsed.sha256.trim().toLowerCase() : '';
    const signerSha256 = typeof parsed.signerSha256 === 'string' ? parsed.signerSha256.trim().toLowerCase() : '';
    const size = Number(parsed.size);
    const changelog = typeof parsed.changelog === 'string' ? parsed.changelog.trim() : '';
    const downloadUrl = typeof parsed.downloadUrl === 'string' ? parsed.downloadUrl.trim() : '';

    if (packageName !== EXPECTED_PACKAGE_NAME) {
      return {
        status: 'untrusted',
        installedVersionCode: installed.versionCode,
        installedVersionName: installed.versionName,
        updateAvailable: false,
        metadataChecksPassed: false,
        cryptographicallyVerified: false,
        canInstallInApp: false,
        releasePageUrl: UPDATE_RELEASE_PAGE_URL,
        message: 'Update package name does not match NextRole. Refusing to install.',
      };
    }
    if (signerSha256 !== PINNED_SIGNER_SHA256) {
      return {
        status: 'untrusted',
        installedVersionCode: installed.versionCode,
        installedVersionName: installed.versionName,
        updateAvailable: false,
        metadataChecksPassed: false,
        cryptographicallyVerified: false,
        canInstallInApp: false,
        releasePageUrl: UPDATE_RELEASE_PAGE_URL,
        message: 'Update signing certificate pin mismatch. Refusing to install.',
      };
    }
    if (
      !Number.isInteger(versionCode) ||
      versionCode <= 0 ||
      !versionName ||
      !HEX_64.test(sha256) ||
      !Number.isInteger(size) ||
      size <= 0 ||
      size > MAX_UPDATE_APK_BYTES ||
      !downloadUrl.startsWith(EXPECTED_DOWNLOAD_PREFIX)
    ) {
      return {
        status: 'untrusted',
        installedVersionCode: installed.versionCode,
        installedVersionName: installed.versionName,
        updateAvailable: false,
        metadataChecksPassed: false,
        cryptographicallyVerified: false,
        canInstallInApp: false,
        releasePageUrl: UPDATE_RELEASE_PAGE_URL,
        message: 'Update metadata failed safety validation (hash, size, version, or download source).',
      };
    }

    const metadata: UpdateMetadata = {
      versionCode,
      versionName,
      packageName,
      sha256,
      signerSha256,
      size,
      changelog,
      downloadUrl,
      signature,
      rawPayload,
      signatureCryptographicallyVerified: false,
    };

    const updateAvailable = installed.versionCode > 0 ? versionCode > installed.versionCode : true;
    return {
      status: updateAvailable ? 'update_available' : 'up_to_date',
      installedVersionCode: installed.versionCode,
      installedVersionName: installed.versionName,
      updateAvailable,
      metadata,
      metadataChecksPassed: true,
      cryptographicallyVerified: false,
      canInstallInApp: false,
      releasePageUrl: UPDATE_RELEASE_PAGE_URL,
      message: updateAvailable
        ? `Build ${versionCode} (${versionName}) is listed on GitHub. Download it from the official release page — the JS client cannot verify the RSA signature yet, so Android verifies the signing key on install.`
        : `Build ${installed.versionCode} is up to date.`,
    };
  } catch (error) {
    const aborted = error instanceof Error && error.name === 'AbortError';
    return {
      status: 'error',
      installedVersionCode: installed.versionCode,
      installedVersionName: installed.versionName,
      updateAvailable: false,
      metadataChecksPassed: false,
      cryptographicallyVerified: false,
      canInstallInApp: false,
      releasePageUrl: UPDATE_RELEASE_PAGE_URL,
      message: aborted ? 'Update check timed out.' : 'Could not check for updates. Check your connection.',
    };
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', onAbort);
  }
}
