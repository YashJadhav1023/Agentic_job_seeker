import { BellRing, RotateCw, Smartphone } from 'lucide-react-native';
import React, { useState } from 'react';

import { ActionButton, HairlineGroup, HairlineRow, StatusChip } from '@/components';
import { registerFcmToken } from '@/notifications/pushHandler';
import { useAppStore } from '@/state';
import { formatRelativeTime } from '@/utils';

import { Notice, Screen, verified } from '../agent/_layout';

export default function NotificationsScreen() {
  const { notificationStatus, rotateNtfyTopic, openReceipt, liveApi, syncNow } = useAppStore();
  const { ntfy, telegram, fcm, last_test } = notificationStatus;
  const [test, setTest] = useState(last_test);
  const [ntfyReady, setNtfyReady] = useState(ntfy.configured);
  const [note, setNote] = useState<string>();
  // Live values come from the server on every refresh, never from this screen's first render.
  const shownTest = liveApi ? last_test : test;
  const shownNtfy = liveApi ? ntfy.configured : ntfyReady;

  const ask = (work: Promise<unknown>, done: (reply: Record<string, unknown>) => string) => {
    setNote(undefined);
    work
      .then((reply) => {
        setNote(done((reply ?? {}) as Record<string, unknown>));
        return syncNow();
      })
      .catch((error) => setNote(error instanceof Error ? error.message : 'The server did not answer.'));
  };

  const register = async () => {
    if (!liveApi) return setNote('Mock mode: no push token was sent to the server.');
    setNote('Registering this phone.');
    await registerFcmToken(liveApi);
    await syncNow();
    setNote('Registration requested. The device count above is what your server reports.');
  };

  const setup = () => {
    if (!liveApi) return setNtfyReady(true);
    ask(liveApi.setupNtfy(false), (r) => `Subscribe in the ntfy app: ${String(r.web_url ?? r.subscribe_url ?? '')}`);
  };

  const sendTest = () => {
    if (!liveApi) return setTest({ at: new Date().toISOString(), sent: true, message: 'Test alert accepted (mock).' });
    ask(liveApi.testNotification(), (r) =>
      r.sent === true ? 'Your server sent the test alert.' : String(r.message ?? 'The test alert was not sent.')
    );
  };

  const rotate = () =>
    openReceipt({
      id: 'ntfy-rotate',
      title: 'Rotate ntfy topic',
      subtitle: 'Anyone subscribed to the old topic stops getting alerts.',
      slideLabel: 'Slide to rotate topic',
      fallbackButtonLabel: 'Confirm: rotate ntfy topic',
      verifiedTitle: 'Topic rotated',
      tone: 'danger',
      details: [{ label: 'Current topic', value: ntfy.topic_hint }],
      warningNote: 'Subscribe to the new topic on every device.',
      onConfirm: async () => {
        rotateNtfyTopic();
        return verified('Topic rotated', 'The old topic no longer receives alerts.');
      },
    });

  const status = (on: boolean) => <StatusChip tone={on ? 'verified' : 'neutral'} label={on ? 'Ready' : 'Not set up'} />;

  return (
    <Screen title="Notifications" subtitle="How urgent waits reach you">
      <HairlineGroup title="Channels">
        <HairlineRow title="Push (FCM)" subtitle={`${fcm.devices} registered ${fcm.devices === 1 ? 'device' : 'devices'}`} trailing={status(fcm.configured)} />
        <HairlineRow title="ntfy" subtitle={`${ntfy.server}\n${ntfy.topic_hint}`} trailing={status(shownNtfy)} />
        <HairlineRow title="Telegram" trailing={status(telegram.configured)} />
      </HairlineGroup>

      <ActionButton
        label="Register this phone"
        variant="secondary"
        icon={Smartphone}
        onPress={() => void register()}
      />
      {shownNtfy ? (
        <ActionButton label="Rotate ntfy topic" variant="secondary" icon={RotateCw} onPress={rotate} />
      ) : (
        <ActionButton label="Set up ntfy" variant="secondary" icon={BellRing} onPress={setup} />
      )}
      <ActionButton
        label="Send test alert"
        icon={BellRing}
        onPress={sendTest}
      />
      {note ? <Notice text={note} /> : null}

      <HairlineGroup title="Last test">
        <HairlineRow
          title={shownTest.message}
          subtitle={shownTest.at ? formatRelativeTime(shownTest.at) : undefined}
          trailing={
            shownTest.at ? (
              <StatusChip tone={shownTest.sent ? 'verified' : 'danger'} label={shownTest.sent ? 'Sent' : 'Failed'} />
            ) : undefined
          }
        />
      </HairlineGroup>
    </Screen>
  );
}
