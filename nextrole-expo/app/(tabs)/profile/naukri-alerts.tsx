import { RefreshCw } from 'lucide-react-native';
import React, { useEffect, useRef, useState } from 'react';

import { ActionButton, HairlineGroup, HairlineRow } from '@/components';
import { useAppStore } from '@/state';
import { formatRelativeTime } from '@/utils';

import { Card, Notice, Screen, ToggleRow } from '../agent/_layout';

export default function NaukriAlertsScreen() {
  const { naukriAlerts, toggleNaukriAlerts, liveApi, syncNow, lastErrorBanner } = useAppStore();
  const [note, setNote] = useState<string>();
  const [syncing, setSyncing] = useState(false);
  const [syncedAt, setSyncedAt] = useState(naukriAlerts.last_synced_at);
  const timer = useRef<ReturnType<typeof setTimeout>>();

  useEffect(() => () => clearTimeout(timer.current), []);

  const sync = () => {
    if (liveApi) {
      setSyncing(true);
      setNote(undefined);
      liveApi
        .syncNaukriAlerts()
        .then((reply) => {
          const r = (reply ?? {}) as { status?: string; saved?: number; checked?: number; error?: string };
          setNote(
            r.error ??
              (r.status && r.status !== 'ok' && r.status !== 'done'
                ? `Server answered: ${r.status.replace(/_/g, ' ')}.`
                : `Checked ${r.checked ?? 0} emails, saved ${r.saved ?? 0} jobs.`)
          );
          return syncNow();
        })
        .catch((error) => setNote(error instanceof Error ? error.message : 'The server did not answer.'))
        .finally(() => setSyncing(false));
      return;
    }
    setSyncing(true);
    timer.current = setTimeout(() => {
      setSyncing(false);
      setSyncedAt(new Date().toISOString());
    }, 900);
  };

  return (
    <Screen title="Naukri alerts" subtitle="Import jobs from alert emails">
      <Card>
        <ToggleRow
          title="Sync Naukri job-alert emails"
          subtitle="Saves at once and can be undone"
          value={naukriAlerts.enabled}
          onValueChange={toggleNaukriAlerts}
        />
      </Card>
      <HairlineGroup>
        <HairlineRow title="Last synced" value={(liveApi ? naukriAlerts.last_synced_at : syncedAt) ? formatRelativeTime((liveApi ? naukriAlerts.last_synced_at : syncedAt) as string) : 'Never'} tnum />
        <HairlineRow title="Imported last time" value={String(naukriAlerts.last_imported_count)} tnum />
        {liveApi ? null : <HairlineRow title="Unread alerts" value={String(naukriAlerts.unread_alerts)} tnum />}
      </HairlineGroup>
      {note ? <Notice text={note} /> : null}
      {liveApi && lastErrorBanner ? <Notice tone="danger" text={lastErrorBanner} /> : null}
      {!naukriAlerts.enabled ? <Notice text="Automatic sync is off. You can still sync by hand." /> : null}
      <ActionButton label={syncing ? 'Syncing alerts…' : 'Sync now'} icon={RefreshCw} loading={syncing} onPress={sync} />
    </Screen>
  );
}
