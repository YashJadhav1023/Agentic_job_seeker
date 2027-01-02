// Balanced headline helper preventing single-word orphans on iOS (DESIGN.md Sec 2.3)
// Android uses native textBreakStrategy="balanced" for display/title variants.
export function balanceHeadline(text: string): string {
  if (!text) return text;
  const trimmed = text.trim();
  // Skip URLs, emails, multiline strings, or long prose
  if (
    trimmed.length > 90 ||
    trimmed.includes('\n') ||
    trimmed.includes('http://') ||
    trimmed.includes('https://') ||
    trimmed.includes('@')
  ) {
    return text;
  }

  const parts = trimmed.split(/\s+/);
  if (parts.length < 3) return text;

  const last = parts[parts.length - 1];
  if (last.length > 10) return text;

  const prefix = parts.slice(0, -2).join(' ');
  const pair = `${parts[parts.length - 2]}\u00A0${last}`;
  return prefix ? `${prefix} ${pair}` : pair;
}
