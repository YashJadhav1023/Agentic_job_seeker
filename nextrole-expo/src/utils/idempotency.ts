import * as Crypto from 'expo-crypto';

function bytesToHex(bytes: Uint8Array): string {
  let out = '';
  for (let i = 0; i < bytes.length; i += 1) {
    out += bytes[i].toString(16).padStart(2, '0');
  }
  return out;
}

/**
 * Generates a 32-hex CSPRNG Idempotency-Key per SPEC.md Sec 3.4.
 * Uses expo-crypto native CSPRNG with Web Crypto fallback.
 */
export function generateIdempotencyKey(): string {
  try {
    const bytes = Crypto.getRandomBytes(16);
    return bytesToHex(bytes);
  } catch {
    const webCrypto = globalThis.crypto;
    if (webCrypto && typeof webCrypto.getRandomValues === 'function') {
      const bytes = new Uint8Array(16);
      webCrypto.getRandomValues(bytes);
      return bytesToHex(bytes);
    }
    throw new Error('CSPRNG unavailable for Idempotency-Key generation');
  }
}

export function formatIdempotencyKey(hexKey: string): string {
  if (hexKey.length <= 16) return hexKey;
  return `${hexKey.slice(0, 8)}…${hexKey.slice(-6)}`;
}

/**
 * Unicode code-point length of trimmed text (matches SPEC.md Sec 3.5 max_chars = 1000).
 */
export function codePointLength(value: string): number {
  return [...value.trim()].length;
}
