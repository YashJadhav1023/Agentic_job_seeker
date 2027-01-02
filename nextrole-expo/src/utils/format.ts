import type { PlatformName, SalaryRange } from '@/types';

const inrFormatter = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  maximumFractionDigits: 0,
});

const usdFormatter = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  maximumFractionDigits: 0,
});

export function formatInrExact(amount: number): string {
  return inrFormatter.format(amount);
}

export function formatInrLpa(amount: number): string {
  const lakhs = amount / 100000;
  const formatted = Number.isInteger(lakhs) ? String(lakhs) : lakhs.toFixed(1).replace(/\.0$/, '');
  return `₹${formatted} LPA`;
}

export function formatUsdExact(amount: number): string {
  return usdFormatter.format(amount);
}

export function formatUsdCompact(amount: number): string {
  if (amount >= 1000) {
    const k = amount / 1000;
    const formatted = Number.isInteger(k) ? String(k) : k.toFixed(1).replace(/\.0$/, '');
    return `$${formatted}k`;
  }
  return usdFormatter.format(amount);
}

export function formatSalaryRange(range?: SalaryRange): string {
  if (!range) return 'Compensation unlisted';
  if (range.currency === 'INR') {
    if (range.period === 'year') {
      const minL = (range.min / 100000).toFixed(1).replace(/\.0$/, '');
      const maxL = (range.max / 100000).toFixed(1).replace(/\.0$/, '');
      return `₹${minL}–${maxL} LPA`;
    }
    return `${formatInrExact(range.min)}–${formatInrExact(range.max)}/mo`;
  }
  if (range.currency === 'USD') {
    if (range.period === 'year') {
      return `${formatUsdCompact(range.min)}–${formatUsdCompact(range.max)}`;
    }
    return `${formatUsdExact(range.min)}–${formatUsdExact(range.max)}/mo`;
  }
  const symbol = range.currency === 'EUR' ? '€' : '£';
  const minK = Math.round(range.min / 1000);
  const maxK = Math.round(range.max / 1000);
  return `${symbol}${minK}k–${maxK}k`;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatClockTime(isoOrDate: string | Date): string {
  const d = typeof isoOrDate === 'string' ? new Date(isoOrDate) : isoOrDate;
  if (Number.isNaN(d.getTime())) return '--:--';
  const hh = String(d.getHours()).padStart(2, '0');
  const mm = String(d.getMinutes()).padStart(2, '0');
  return `${hh}:${mm}`;
}

export function formatRelativeTime(iso: string, nowMs: number = Date.now()): string {
  const ts = new Date(iso).getTime();
  if (Number.isNaN(ts)) return iso;
  const diffSec = Math.floor((nowMs - ts) / 1000);
  if (diffSec < 45) return 'Just now';
  if (diffSec < 3600) return `${Math.max(1, Math.floor(diffSec / 60))}m ago`;
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}h ago`;
  const days = Math.floor(diffSec / 86400);
  if (days === 1) return 'Yesterday';
  if (days < 7) return `${days}d ago`;
  const d = new Date(ts);
  return `${d.getDate()} ${d.toLocaleString('en-US', { month: 'short' })}`;
}

export function formatPercent(value: number): string {
  return `${Math.round(value)}%`;
}

export function platformLabel(platform: PlatformName): string {
  switch (platform) {
    case 'linkedin':
      return 'LinkedIn';
    case 'naukri':
      return 'Naukri';
    case 'indeed':
      return 'Indeed';
    case 'wellfound':
      return 'Wellfound';
    case 'direct':
      return 'Direct';
  }
}
