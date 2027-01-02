// A receipt is confirmed in the mode it was written in. Any change before the confirmation voids it.
import type { AutomationStatus } from '@/types';

export function isDryRun(status: AutomationStatus): boolean {
  return status.dry_run || !status.real_actions_allowed;
}

export function receiptModeKey(connection: 'demo' | 'live', status: AutomationStatus): string {
  const known = status.state === 'Status unavailable' ? 'unknown' : 'known';
  return `${connection}|${isDryRun(status) ? 'practice' : 'live'}|${known}`;
}
