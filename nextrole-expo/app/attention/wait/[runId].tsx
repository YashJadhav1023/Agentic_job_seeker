import { router, useLocalSearchParams } from 'expo-router';
import React, { useEffect, useState } from 'react';

import { asHref, StateView, ThemedText } from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';

import { Screen } from '../../(tabs)/agent/_layout';

const RESOLVE_MS = 700;

export default function SessionWaitScreen() {
  const { runId } = useLocalSearchParams<{ runId: string }>();
  const { match, liveApi, syncNow } = useStoreSelector(
    (s) => ({
      match: s.attentionItems.find(
        (a) => a.run_id === runId && a.status === 'open' && (a.kind === 'login' || a.kind === 'human_check')
      ),
      liveApi: s.liveApi,
      syncNow: s.syncNow,
    }),
    shallowEqual
  );
  const [checked, setChecked] = useState(false);

  // Mock of GET /browser/session/{runId}/attention.
  useEffect(() => {
    if (checked || liveApi) return;
    const timer = setTimeout(() => setChecked(true), RESOLVE_MS);
    return () => clearTimeout(timer);
  }, [checked, liveApi]);

  // Live: ask until the server names the request, then load it so the next screen can show it.
  const [failed, setFailed] = useState<string>();
  useEffect(() => {
    if (!liveApi || checked) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    let tries = 0;
    const ask = async () => {
      try {
        const reply = (await liveApi.browserSessionAttention(runId)) as {
          attention_id?: number | null;
          status?: string;
        } | null;
        if (stopped) return;
        setFailed(undefined);
        if (reply?.attention_id && reply.status === 'open') await syncNow();
        else if (reply?.status === 'done') {
          setFailed('This sign-in is already finished.');
          return setChecked(true);
        }
      } catch (error) {
        if (!stopped) setFailed(error instanceof Error ? error.message : 'The server did not answer.');
      }
      if (stopped) return;
      tries += 1;
      if (tries >= 40) setChecked(true);
      else timer = setTimeout(() => void ask(), 3000);
    };
    void ask();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [liveApi, checked, runId, syncNow]);

  useEffect(() => {
    if (checked && match) router.replace(asHref(`/attention/${match.id}`));
  }, [checked, match]);

  return (
    <Screen title="Opening browser session" gate={false}>
      <ThemedText variant="caption" tone="tertiary" selectable>
        {`Run ${runId}`}
      </ThemedText>
      {!checked || match ? (
        <>
          <ThemedText tone="secondary">Waiting for the browser to ask for you.</ThemedText>
          {failed ? <ThemedText tone="danger">{failed}</ThemedText> : null}
          <StateView state="loading" skeleton="card" />
        </>
      ) : (
        <StateView
          state="empty"
          title="No sign-in request yet"
          message="The browser has not asked for anything in this session."
          actionLabel="Check again"
          onAction={() => setChecked(false)}
        />
      )}
    </Screen>
  );
}
