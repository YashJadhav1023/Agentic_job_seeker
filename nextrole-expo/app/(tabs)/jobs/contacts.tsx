import { FlashList } from '@shopify/flash-list';
import React, { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { router } from 'expo-router';
import {
  ActionButton,
  asHref,
  HeroHeader,
  StateView,
  StatusChip,
  ThemedText,
  useBottomClearance,
  type StatusTone,
} from '@/components';
import { useAppStore } from '@/state';
import { spacing, useTheme } from '@/theme';
import type { HrContact } from '@/types';
import { formatRelativeTime } from '@/utils';

import { DataGate, goBack, Panel, useGutter, useHasData, useServerFirst } from '../home/_layout';

const STATUS: Record<HrContact['status'], { label: string; tone: StatusTone }> = {
  verified: { label: 'Address verified', tone: 'verified' },
  new: { label: 'New', tone: 'neutral' },
  emailed: { label: 'Emailed', tone: 'accent' },
  replied: { label: 'Replied', tone: 'accent' },
  bounced: { label: 'Bounced', tone: 'danger' },
  suppressed: { label: 'Suppressed', tone: 'neutral' },
};

export default function ContactsScreen() {
  const { colors } = useTheme();
  const { hrContacts, suppressContact, openReceipt, liveApi, syncNow, profile } = useAppStore();
  const hasData = useHasData();
  const gutter = useGutter();
  const bottom = useBottomClearance();
  const discovery = useServerFirst();
  const [notice, setNotice] = useState<string | null>(null);

  const discover = (tool: string, label: string) =>
    discovery.run(tool, () => {
      if (!liveApi) {
        return setNotice(`${label} checked. This build uses sample data, so no new contacts were added.`);
      }
      // Company search needs a company name, which the tool screen asks for.
      if (tool !== 'find_hr_emails') return router.push(asHref('/(tabs)/agent/tool/find_company_emails'));
      const city = profile.preferred_locations.find((place) => !/remote/i.test(place))?.split(',')[0];
      if (!city) return setNotice('Add a preferred city to your profile first.');
      setNotice(`${label} requested for ${city}.`);
      liveApi
        .callTool('find_hr_emails', { city })
        .then((reply) => {
          setNotice(
            typeof reply?.run_id === 'string'
              ? `${label} is running on your server. See Runs.`
              : `${label} finished.`
          );
          return syncNow();
        })
        .catch((error) => setNotice(error instanceof Error ? error.message : 'The server did not answer.'));
    });

  const suppress = (target: string, isDomain: boolean) =>
    openReceipt({
      id: `suppress_contact:${target}`,
      title: isDomain ? 'Suppress domain' : 'Suppress address',
      subtitle: 'The hub will never email this again.',
      slideLabel: 'Slide to suppress',
      fallbackButtonLabel: `Suppress ${target}`,
      verifiedTitle: 'Contact suppressed',
      tone: 'danger',
      details: [{ label: isDomain ? 'Domain' : 'Email', value: target, selectable: true }],
      warningNote: 'This adds a permanent block. It cannot be undone from the app.',
      onConfirm: async () => {
        suppressContact(target);
        return { status: 'verified', title: 'Contact suppressed', message: 'Confirmed by server response.', ctaLabel: 'Done' };
      },
    });

  return (
    <View style={[styles.fill, { backgroundColor: colors.canvas }]}>
      <FlashList
        data={hasData ? hrContacts : []}
        keyExtractor={(contact) => String(contact.id)}
        estimatedItemSize={spacing.s8 * 4}
        contentContainerStyle={{ paddingBottom: bottom }}
        ItemSeparatorComponent={Separator}
        ListHeaderComponent={
          <View style={styles.header}>
            <HeroHeader title="HR contacts" onBack={goBack} />
            <View style={[gutter, styles.stack]}>
              <DataGate emptyTitle="No contacts yet" emptyMessage="Find recruiter emails to start.">
                <ActionButton
                  label="Find HR emails"
                  loading={discovery.busy === 'find_hr_emails'}
                  disabled={discovery.busy !== null}
                  onPress={() => discover('find_hr_emails', 'HR email search')}
                />
                <ActionButton
                  label="Find company emails"
                  variant="secondary"
                  loading={discovery.busy === 'find_company_emails'}
                  disabled={discovery.busy !== null}
                  onPress={() => discover('find_company_emails', 'Company email search')}
                />
                {notice ? (
                  <ThemedText tone="secondary" accessibilityLiveRegion="polite">
                    {notice}
                  </ThemedText>
                ) : null}
              </DataGate>
            </View>
          </View>
        }
        renderItem={({ item }) => (
          <View style={gutter}>
            <Panel>
              <View style={styles.tight}>
                <ThemedText strong>{item.name}</ThemedText>
                <ThemedText tone="secondary">{`${item.role} at ${item.company}`}</ThemedText>
                <ThemedText variant="caption" tone="secondary" selectable>
                  {item.email}
                </ThemedText>
                <ThemedText variant="caption" tone="tertiary" tnum>
                  {item.last_contacted_at ? `Last contacted ${formatRelativeTime(item.last_contacted_at)}` : item.city}
                </ThemedText>
              </View>
              <View style={styles.chips}>
                <StatusChip tone={STATUS[item.status].tone} label={STATUS[item.status].label} />
                <StatusChip label={`${item.confidence} confidence`} />
              </View>
              {item.status !== 'suppressed' ? (
                <View style={styles.tight}>
                  <ActionButton
                    label="Suppress address"
                    variant="quiet"
                    accessibilityLabel={`Suppress ${item.email}`}
                    onPress={() => suppress(item.email, false)}
                  />
                  <ActionButton
                    label="Suppress domain"
                    variant="quiet"
                    accessibilityLabel={`Suppress domain of ${item.email}`}
                    onPress={() => suppress(item.email.slice(item.email.indexOf('@') + 1), true)}
                  />
                </View>
              ) : null}
            </Panel>
          </View>
        )}
        ListEmptyComponent={
          hasData ? (
            <View style={gutter}>
              <StateView
                state="empty"
                title="No contacts yet"
                message="Find recruiter emails to start."
                actionLabel="Find HR emails"
                onAction={() => discover('find_hr_emails', 'HR email search')}
              />
            </View>
          ) : null
        }
      />
    </View>
  );
}

function Separator() {
  return <View style={styles.separator} />;
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  header: { gap: spacing.s3, paddingBottom: spacing.s2 },
  stack: { gap: spacing.s1 },
  tight: { gap: spacing.micro },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  separator: { height: spacing.s2 },
});
