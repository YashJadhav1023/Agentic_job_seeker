// 64-bit FNV-1a hex + base36 length (SPEC.md Sec 3.4). Used for small IDs, filenames and tap keys, not for security.
const OFFSET = BigInt('0xcbf29ce484222325');
const PRIME = BigInt('0x100000001b3');
const MASK = BigInt('0xffffffffffffffff');

export function digestOf(value: string): string {
  let hash = OFFSET;
  for (let i = 0; i < value.length; i += 1) {
    hash = ((hash ^ BigInt(value.charCodeAt(i))) * PRIME) & MASK;
  }
  return `${hash.toString(16).padStart(16, '0')}-${value.length.toString(36)}`;
}

// Fast non-BigInt dual 32-bit hash for large-payload dedup (bounded work for >16k strings).
const FULL_HASH_LIMIT = 16_384;
const SAMPLE_EDGE = 4_096;
const SAMPLE_MID_CHUNKS = 64;
const SAMPLE_CHUNK_LEN = 32;

function mixChar(h1: number, h2: number, code: number): [number, number] {
  return [Math.imul(h1 ^ code, 0x01000193), Math.imul(h2 ^ code, 0x85ebca6b)];
}

export function fastHash(value: string): string {
  const len = value.length;
  let h1 = 0x811c9dc5 ^ len;
  let h2 = 0x9e3779b9 ^ len;
  if (len <= FULL_HASH_LIMIT) {
    for (let i = 0; i < len; i += 1) {
      [h1, h2] = mixChar(h1, h2, value.charCodeAt(i));
    }
  } else {
    for (let i = 0; i < SAMPLE_EDGE; i += 1) {
      [h1, h2] = mixChar(h1, h2, value.charCodeAt(i));
    }
    const midSpan = len - SAMPLE_EDGE * 2;
    const step = Math.max(SAMPLE_CHUNK_LEN, Math.floor(midSpan / SAMPLE_MID_CHUNKS));
    for (let pos = SAMPLE_EDGE; pos < len - SAMPLE_EDGE; pos += step) {
      const end = Math.min(pos + SAMPLE_CHUNK_LEN, len - SAMPLE_EDGE);
      for (let i = pos; i < end; i += 1) {
        [h1, h2] = mixChar(h1, h2, value.charCodeAt(i));
      }
    }
    for (let i = len - SAMPLE_EDGE; i < len; i += 1) {
      [h1, h2] = mixChar(h1, h2, value.charCodeAt(i));
    }
  }
  h1 = Math.imul(h1 ^ (h1 >>> 16), 0x85ebca6b);
  h2 = Math.imul(h2 ^ (h2 >>> 13), 0xc2b2ae35);
  return `${(h1 >>> 0).toString(16).padStart(8, '0')}${(h2 >>> 0).toString(16).padStart(8, '0')}-${len.toString(36)}`;
}

export function utf8Length(value: string): number {
  let bytes = 0;
  for (let i = 0; i < value.length; i += 1) {
    const code = value.charCodeAt(i);
    if (code < 0x80) bytes += 1;
    else if (code < 0x800) bytes += 2;
    else if (code >= 0xd800 && code <= 0xdbff && i + 1 < value.length) {
      const next = value.charCodeAt(i + 1);
      if (next >= 0xdc00 && next <= 0xdfff) {
        bytes += 4;
        i += 1;
      } else {
        bytes += 3;
      }
    } else {
      bytes += 3;
    }
  }
  return bytes;
}

/** Fast check against a byte limit: avoids scanning UTF-8 bytes when UTF-16 length already settles the answer. */
export function exceedsUtf8Bytes(value: string, maxBytes: number): boolean {
  if (value.length > maxBytes) return true;
  if (value.length * 4 <= maxBytes) return false;
  return utf8Length(value) > maxBytes;
}
