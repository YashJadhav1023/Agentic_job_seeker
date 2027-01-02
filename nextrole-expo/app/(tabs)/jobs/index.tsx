import { FlashList } from '@shopify/flash-list';
import { router } from 'expo-router';
import { Briefcase, Mail, MessageCircle, Search, Square, SquareCheck, Users } from 'lucide-react-native';
import React, { useEffect, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import {
  ActionButton,
  asHref,
  HeroHeader,
  MatchBadge,
  StateView,
  StatusChip,
  ThemedText,
  useBottomClearance,
} from '@/components';
import { useAppStore } from '@/state';
import { layout, spacing, useTheme } from '@/theme';
import type { Job } from '@/types';
import { formatSalaryRange, platformLabel } from '@/utils';

import { ChipRow, DataGate, Panel, useGutter, useHasData } from '../home/_layout';
import { canApply, jobStatusLabel, useApplyReceipt } from './_layout';

type Bucket = 'to_apply' | 'need' | 'applied' | 'failed' | 'archived';

const BUCKETS: Array<{ value: Bucket; label: string }> = [
  { value: 'to_apply', label: 'To apply' },
  { value: 'need', label: 'Need you' },
  { value: 'applied', label: 'Applied' },
  { value: 'failed', label: 'Failed' },
  { value: 'archived', label: 'Archived' },
];

/** Server states behind each list, so the server can filter and page them. */
const BUCKET_STATES: Record<Bucket, string[]> = {
  to_apply: ['new', 'scored', 'previewed', 'queued', 'running'],
  need: ['form_unconfirmed', 'form_submitted', 'requires_input', 'human_check', 'login_required', 'needs_review', 'no_contact', 'blocked', 'retryable'],
  applied: ['applied', 'already_applied', 'emailed', 'replied'],
  failed: ['failed', 'error', 'retryable'],
  archived: ['skip', 'closed', 'cancelled'],
};

function bucketOf(job: Job): Bucket {
  if (job.status === 'skip' || job.status === 'closed') return 'archived';
  // Something only the owner can resolve outranks "will retry".
  if (job.need && job.need !== 'error') return 'need';
  if (job.status === 'failed' || job.status === 'error' || job.status === 'retryable' || job.need === 'error') {
    return 'failed';
  }
  const done =
    job.status === 'applied' || job.status === 'already_applied' || job.status === 'emailed' || job.status === 'replied';
  if (done) return job.submission_confirmed === true ? 'applied' : 'need';
  return 'to_apply';
}

export default function JobsScreen() {
  const { colors } = useTheme();
  const { jobs, selectedJobIds, toggleSelectJob, skipJob, unreadRepliesCount, jobsPage, loadJobsBucket, liveApi } =
    useAppStore();
  const apply = useApplyReceipt();
  const hasData = useHasData();
  const gutter = useGutter();
  const bottom = useBottomClearance();
  const [bucket, setBucket] = useState<Bucket>('to_apply');
  const paged = jobsPage !== null;

  // Live: once the first page is in, ask the server for the chosen list.
  useEffect(() => {
    if (liveApi && paged) void loadJobsBucket(bucket, BUCKET_STATES[bucket]);
  }, [bucket, liveApi, paged, loadJobsBucket]);

  const more = liveApi && jobsPage?.key === bucket && (jobsPage.hasMore || jobsPage.loading);

  const visible = jobs.filter((job) => bucketOf(job) === bucket).sort((a, b) => b.score - a.score);
  const options = BUCKETS.map((b) => ({
    value: b.value,
    // "+" when the server holds more than is loaded.
    label: hasData
      ? `${b.label} ${jobs.filter((job) => bucketOf(job) === b.value).length}${liveApi && jobsPage?.hasMore && jobsPage.key === b.value ? '+' : ''}`
      : b.label,
  }));
  const open = (path: string) => () => router.push(asHref(path));

  const renderJob = (job: Job) => {
    const selected = selectedJobIds.includes(job.id);
    const selectable = canApply(job);
    const busy = job.status === 'running' || job.status === 'queued';
    const Box = selected ? SquareCheck : Square;

    return (
      <View style={gutter}>
        <Panel>
          <View style={styles.head}>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={`Open ${job.title} at ${job.company}`}
              onPress={open(`/(tabs)/jobs/${job.id}`)}
              onLongPress={selectable ? () => toggleSelectJob(job.id) : undefined}
              style={({ pressed }) => [styles.titles, pressed && { backgroundColor: colors.surfaceRowPressed }]}
            >
              <ThemedText variant="caption" tone="secondary">
                {job.company}
              </ThemedText>
              <ThemedText strong>{job.title}</ThemedText>
              <ThemedText variant="caption" tone="secondary" tnum>
                {formatSalaryRange(job.salary)}
              </ThemedText>
            </Pressable>
            {selectable || selected ? (
              <Pressable
                accessibilityRole="checkbox"
                accessibilityState={{ checked: selected }}
                accessibilityLabel={`Select ${job.title}`}
                onPress={() => toggleSelectJob(job.id)}
                style={styles.select}
              >
                <Box size={layout.iconMd} strokeWidth={1.75} color={selected ? colors.accent : colors.inkSecondary} />
              </Pressable>
            ) : null}
          </View>

          <View style={styles.chips}>
            <StatusChip icon={Briefcase} label={platformLabel(job.platform)} />
            <MatchBadge score={job.score} />
            <StatusChip tone={job.need ? 'attention' : 'neutral'} label={jobStatusLabel(job)} />
          </View>

          <View style={styles.actions}>
            <ActionButton
              label="View"
              variant="secondary"
              accessibilityLabel={`View ${job.title}`}
              style={styles.flex}
              onPress={open(`/(tabs)/jobs/${job.id}`)}
            />
            {!busy && (bucket === 'to_apply' || bucket === 'need' || bucket === 'failed') ? (
              <ActionButton
                label="Skip"
                variant="quiet"
                accessibilityLabel={`Skip ${job.title}`}
                style={styles.flex}
                onPress={() => skipJob(job.id)}
              />
            ) : null}
            {selectable ? (
              <ActionButton
                label="Apply"
                accessibilityLabel={`Apply to ${job.company}`}
                style={styles.flex}
                onPress={() => apply(job)}
              />
            ) : null}
          </View>
        </Panel>
      </View>
    );
  };

  return (
    <View style={[styles.fill, { backgroundColor: colors.canvas }]}>
      <FlashList
        data={hasData ? visible : []}
        extraData={selectedJobIds}
        keyExtractor={(job) => String(job.id)}
        estimatedItemSize={spacing.s8 * 4}
        contentContainerStyle={{ paddingBottom: bottom }}
        ItemSeparatorComponent={Separator}
        ListHeaderComponent={
          <View style={styles.header}>
            <HeroHeader title="Jobs">
              <View style={styles.links}>
                <ActionButton label="Search" icon={Search} onPress={open('/(tabs)/jobs/search')} />
                <ActionButton
                  label={unreadRepliesCount > 0 ? `Replies (${unreadRepliesCount})` : 'Replies'}
                  icon={Mail}
                  variant="secondary"
                  onPress={open('/(tabs)/jobs/replies')}
                />
                <ActionButton label="Contacts" icon={Users} variant="secondary" onPress={open('/(tabs)/jobs/contacts')} />
                <ActionButton
                  label="WhatsApp"
                  icon={MessageCircle}
                  variant="secondary"
                  onPress={open('/(tabs)/jobs/whatsapp')}
                />
              </View>
            </HeroHeader>
            <View style={[gutter, styles.filters]}>
              <ChipRow options={options} selected={[bucket]} onPress={setBucket} />
              <DataGate emptyTitle="No jobs yet" emptyMessage="Search the boards to fill your pipeline." />
            </View>
          </View>
        }
        renderItem={({ item }) => renderJob(item)}
        ListFooterComponent={
          hasData && more ? (
            <View style={[gutter, styles.footer]}>
              <ActionButton
                label={jobsPage.loading ? 'Loading more jobs' : 'Load more'}
                variant="secondary"
                disabled={jobsPage.loading}
                onPress={() => void loadJobsBucket(bucket, BUCKET_STATES[bucket], true)}
              />
            </View>
          ) : null
        }
        ListEmptyComponent={
          hasData ? (
            <View style={gutter}>
              <StateView
                state="empty"
                title="No jobs in this list"
                message="Pick another list or search for more."
                actionLabel="Search jobs"
                onAction={open('/(tabs)/jobs/search')}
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
  header: { gap: spacing.s2, paddingBottom: spacing.s2 },
  filters: { gap: spacing.s2 },
  links: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  separator: { height: spacing.s2 },
  footer: { paddingTop: spacing.s2 },
  head: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.s1 },
  titles: { flex: 1, minWidth: 0, minHeight: layout.minTouchTarget, gap: spacing.micro },
  select: {
    width: layout.minTouchTarget,
    height: layout.minTouchTarget,
    alignItems: 'center',
    justifyContent: 'center',
  },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s1 },
  actions: { flexDirection: 'row', gap: spacing.s1 },
  flex: { flex: 1 },
});
