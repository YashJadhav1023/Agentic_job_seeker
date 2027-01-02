// 64-bit FNV-1a hex + base36 length (SPEC.md Sec 3.4). Used for file names and dedupe keys, not for security.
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

export function utf8Length(value: string): number {
  let bytes = 0;
  for (const char of value) {
    const code = char.codePointAt(0) as number;
    bytes += code < 0x80 ? 1 : code < 0x800 ? 2 : code < 0x10000 ? 3 : 4;
  }
  return bytes;
}
