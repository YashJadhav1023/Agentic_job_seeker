import { router } from 'expo-router';
import { AlertCircle, CheckCircle2, ChevronDown, ChevronUp, Info, RefreshCw } from 'lucide-react-native';
import React, { useCallback, useEffect, useState } from 'react';
import { Pressable, RefreshControl, StyleSheet, View } from 'react-native';

import {
  ActionButton,
  asHref,
  HairlineGroup,
  HeroHeader,
  ScreenScroll,
  ShimmerSkeleton,
  StateView,
  ThemedText,
} from '@/components';
import { shallowEqual, useStoreSelector } from '@/state';
import { BORDER_CURVE, layout, radius, spacing, useTheme } from '@/theme';
import { formatBytes } from '@/utils';

import { goBack } from './_layout';

interface CheckItem {
  key: string;
  label: string;
  ok: boolean;
  detail: string;
  optional?: boolean;
  proven?: boolean;
  fixPath?: string;
}

function asObj(value: unknown): Record<string, unknown> {
  return typeof value === 'object' && value !== null ? (value as Record<string, unknown>) : {};
}

function asStringList(value: unknown): string[] {
  return Array.isArray(value) ? value.map((v) => String(v)).filter(Boolean) : [];
}

function num(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : 0;
}

export default function ServerStatusScreen() {
  const { colors } = useTheme();
  const {
    liveApi,
    syncNow,
    resumeMeta,
    hasProfileIdentity,
    accountsOverview,
    automationStatus,
    pausedServices,
    runningCount,
    maxParallel,
    todaySummary,
    connectionMode,
  } = useStoreSelector(
    (s) => ({
      liveApi: s.liveApi,
      syncNow: s.syncNow,
      resumeMeta: s.resumeMeta,
      hasProfileIdentity: Boolean(s.profile.full_name && s.profile.email),
      accountsOverview: s.accountsOverview,
      automationStatus: s.automationStatus,
      pausedServices: s.pausedServices,
      runningCount: s.queueSnapshot.running.length,
      maxParallel: s.queueSnapshot.max_parallel,
      todaySummary: s.todaySummary,
      connectionMode: s.connectionMode,
    }),
    shallowEqual
  );

  const [refreshing, setRefreshing] = useState(false);
  const [loading, setLoading] = useState(Boolean(liveApi));
  const [error, setError] = useState<string | null>(null);
  const [hub, setHub] = useState<Record<string, unknown> | null>(null);
  const [showWorking, setShowWorking] = useState(false);

  const load = useCallback(async () => {
    if (!liveApi) {
      setHub(null);
      setError(null);
      setLoading(false);
      return;
    }
    setError(null);
    try {
      const reply = await liveApi.callTool('hub_status');
      setHub(asObj(reply));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load server status.');
    } finally {
      setLoading(false);
    }
  }, [liveApi]);

  useEffect(() => {
    void load();
  }, [load]);

  const onRefresh = useCallback(async () => {
    setRefreshing(true);
    try {
      await Promise.all([load(), syncNow()]);
    } finally {
      setRefreshing(false);
    }
  }, [load, syncNow]);

  const checks: CheckItem[] = (() => {
    if (hub) {
      const creds = asObj(hub.credentials);
      const sessions = asObj(hub.login_sessions_saved);
      const resume = asObj(hub.resume);
      const llm = asObj(hub.llm);
      const ap = asObj(hub.autopilot);
      const missing = asStringList(hub.missing_profile_fields);
      const cooldowns = asObj(ap.cooldowns);
      const coolKeys = Object.keys(cooldowns);

      return [
        {
          key: 'resume',
          label: 'Resume',
          ok: resume.exists === true,
          detail:
            resume.exists === true
              ? `${String(resume.original_filename ?? 'resume.pdf')}, ${formatBytes(num(resume.bytes))}`
              : 'Upload a PDF in Resume settings',
          fixPath: '/(tabs)/profile/resume',
        },
        {
          key: 'profile',
          label: 'Profile',
          ok: missing.length === 0,
          detail: missing.length === 0 ? 'Complete' : `Missing: ${missing.join(', ')}`,
          fixPath: '/(tabs)/profile/editor',
        },
        {
          key: 'gmail',
          label: 'Gmail for sending',
          ok: creds.gmail_app_password === true,
          detail:
            creds.gmail_app_password === true
              ? `Saved, not checked yet (${String(creds.gmail_user ?? '')})`
              : 'Not linked',
          proven: false,
          fixPath: '/(tabs)/profile/accounts',
        },
        ...(
          [
            ['linkedin', 'LinkedIn', false],
            ['naukri', 'Naukri', false],
            ['indeed', 'Indeed', true],
          ] as const
        ).map(([id, name, optional]) => ({
          key: `login-${id}`,
          label: `${name} sign-in`,
          ok: sessions[id] === true,
          detail:
            sessions[id] === true
              ? 'Saved, not checked yet'
              : optional
                ? 'Not signed in (optional)'
                : 'Not signed in',
          optional,
          proven: false,
          fixPath: '/(tabs)/profile/accounts',
        })),
        {
          key: 'llm',
          label: 'AI for reading posts',
          ok: llm.ready === true,
          detail:
            llm.ready === true
              ? [llm.provider, llm.model].filter((p) => typeof p === 'string' && p.trim()).join(', ')
              : String(llm.reason ?? 'Not configured'),
          optional: true,
          fixPath: '/(tabs)/profile/secrets',
        },
        {
          key: 'live',
          label: 'Sending for real',
          ok: hub.real_actions_allowed === true,
          detail:
            hub.real_actions_allowed === true
              ? 'Allowed. Emails and applications are real.'
              : String(hub.real_actions_blocked_reason ?? 'Blocked in safety settings'),
          optional: true,
          fixPath: '/(tabs)/profile/rules',
        },
        {
          key: 'browser',
          label: 'Browser for job sites',
          ok: hub.chromium_installed === true,
          detail: hub.chromium_installed === true ? 'Installed' : 'Missing on the server',
        },
        {
          key: 'autopilot',
          label: 'Automatic mode',
          ok: ap.stopped !== true,
          detail: ap.stopped === true ? 'Off. Everything is stopped. Turn it back on from Home.' : 'On',
          fixPath: '/(tabs)/home',
        },
        {
          key: 'cooldowns',
          label: 'Job site wait timers',
          ok: coolKeys.length === 0,
          detail: coolKeys.length === 0 ? 'None' : coolKeys.map((k) => `${k}: ${String(cooldowns[k])}`).join('; '),
        },
      ];
    }

    // Demo fallback derived from store slices.
    return [
      {
        key: 'resume',
        label: 'Resume',
        ok: Boolean(resumeMeta.filename),
        detail: resumeMeta.filename ? `${resumeMeta.filename}, ${formatBytes(resumeMeta.bytes)}` : 'Upload a PDF',
        fixPath: '/(tabs)/profile/resume',
      },
      {
        key: 'profile',
        label: 'Profile',
        ok: hasProfileIdentity,
        detail: hasProfileIdentity ? 'Complete' : 'Add your name and email',
        fixPath: '/(tabs)/profile/editor',
      },
      {
        key: 'gmail',
        label: 'Gmail for sending',
        ok: accountsOverview.gmail.app_password,
        detail: accountsOverview.gmail.app_password
          ? `Saved, not checked yet (${accountsOverview.gmail.user})`
          : 'Not linked',
        proven: false,
        fixPath: '/(tabs)/profile/accounts',
      },
      {
        key: 'login-linkedin',
        label: 'LinkedIn sign-in',
        ok: accountsOverview.platforms.linkedin,
        detail: accountsOverview.platforms.linkedin ? 'Saved, not checked yet' : 'Not signed in',
        proven: false,
        fixPath: '/(tabs)/profile/accounts',
      },
      {
        key: 'login-naukri',
        label: 'Naukri sign-in',
        ok: accountsOverview.platforms.naukri,
        detail: accountsOverview.platforms.naukri ? 'Saved, not checked yet' : 'Not signed in',
        proven: false,
        fixPath: '/(tabs)/profile/accounts',
      },
      {
        key: 'login-indeed',
        label: 'Indeed sign-in',
        ok: accountsOverview.platforms.indeed,
        detail: accountsOverview.platforms.indeed ? 'Saved, not checked yet' : 'Not signed in (optional)',
        optional: true,
        proven: false,
        fixPath: '/(tabs)/profile/accounts',
      },
      {
        key: 'live',
        label: 'Sending for real',
        ok: automationStatus.real_actions_allowed,
        detail: automationStatus.real_actions_allowed
          ? 'Allowed. Emails and applications are real.'
          : 'Practice mode or safety gate active',
        optional: true,
        fixPath: '/(tabs)/profile/rules',
      },
      {
        key: 'autopilot',
        label: 'Automatic mode',
        ok: !automationStatus.autopilot_stopped,
        detail: automationStatus.autopilot_stopped ? 'Off. Turn it back on from Home.' : 'On',
        fixPath: '/(tabs)/home',
      },
      {
        key: 'cooldowns',
        label: 'Job site wait timers',
        ok: pausedServices.length === 0,
        detail:
          pausedServices.length === 0
            ? 'None'
            : pausedServices.map((s) => `${s.label}: ${s.reason}`).join('; '),
      },
    ];
  })();

  const problems = checks.filter((c) => !c.ok && !c.optional);
  const options = checks.filter((c) => !c.ok && c.optional);
  const unproven = checks.filter((c) => c.ok && c.proven === false);
  const fine = checks.filter((c) => c.ok && c.proven !== false);

  const hubToday = asObj(hub?.today);
  const hubCaps = asObj(hubToday.caps);
  const hubRuns = asObj(hub?.runs);
  const applied = hub ? num(hubToday.applications) : todaySummary.applications_today;
  const appliedCap = hub ? (hubCaps.applications == null ? null : num(hubCaps.applications)) : todaySummary.applications_limit;
  const emails = hub ? num(hubToday.emails_sent) : todaySummary.emails_today;
  const emailsCap = hub ? (hubCaps.emails == null ? null : num(hubCaps.emails)) : todaySummary.emails_limit;
  const runningNow = hub ? (Array.isArray(hubRuns.running) ? hubRuns.running.length : 0) : runningCount;
  const slots = hub ? num(hubRuns.max_parallel) : maxParallel;

  const headline =
    problems.length > 1
      ? `${problems.length} things need fixing`
      : problems.length === 1
        ? '1 thing needs fixing'
        : unproven.length === 0
          ? 'Everything needed is working'
          : 'Nothing needs fixing';

  return (
    <ScreenScroll
      refreshControl={
        <RefreshControl refreshing={refreshing} onRefresh={() => void onRefresh()} tintColor={colors.accent} />
      }
      header={
        <HeroHeader
          title="Server status"
          subtitle={connectionMode === 'live' ? 'Readiness checks from your hub' : 'Demo readiness snapshot'}
          onBack={goBack}
          trailing={
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Refresh server status"
              onPress={() => void onRefresh()}
              hitSlop={spacing.s1}
              style={[styles.iconBtn, { backgroundColor: colors.surfaceElevated }]}
            >
              <RefreshCw size={layout.iconSm} strokeWidth={1.75} color={colors.accent} />
            </Pressable>
          }
        />
      }
    >
      {loading ? (
        <ShimmerSkeleton preset="list" />
      ) : error ? (
        <StateView
          state="error"
          title="Could not check status"
          message={error}
          actionLabel="Try again"
          onAction={() => void onRefresh()}
        />
      ) : (
        <>
          <View style={styles.headlineWrap}>
            <ThemedText variant="display">{headline}</ThemedText>
            {problems.length === 0 && unproven.length > 0 ? (
              <ThemedText variant="caption" tone="secondary">
                Saved sign-ins were not checked just now.
              </ThemedText>
            ) : null}
          </View>

          <View style={styles.statsRow}>
            <StatTile value={applied} label="Applied today" detail={appliedCap === null ? 'no limit' : `of ${appliedCap}`} />
            <StatTile value={emails} label="Emails today" detail={emailsCap === null ? 'no limit' : `of ${emailsCap}`} />
            <StatTile value={runningNow} label="Running now" detail={slots > 0 ? `of ${slots}` : undefined} />
          </View>

          {problems.length > 0 ? (
            <HairlineGroup title="Needs fixing">
              {problems.map((item) => (
                <CheckRow key={item.key} item={item} />
              ))}
            </HairlineGroup>
          ) : null}

          {options.length > 0 ? (
            <HairlineGroup title="Could be better">
              {options.map((item) => (
                <CheckRow key={item.key} item={item} />
              ))}
            </HairlineGroup>
          ) : null}

          {unproven.length > 0 ? (
            <HairlineGroup title="Saved, not checked yet">
              {unproven.map((item) => (
                <CheckRow key={item.key} item={item} />
              ))}
            </HairlineGroup>
          ) : null}

          {fine.length > 0 ? (
            <View style={[styles.disclosure, { backgroundColor: colors.surfacePanel, borderColor: colors.borderSubtle }]}>
              <Pressable
                accessibilityRole="button"
                accessibilityState={{ expanded: showWorking }}
                onPress={() => setShowWorking((prev) => !prev)}
                style={styles.disclosureHead}
              >
                <CheckCircle2 size={layout.iconSm} strokeWidth={1.75} color={colors.verified} />
                <ThemedText strong style={styles.flex}>
                  {`${fine.length} of ${checks.length} working`}
                </ThemedText>
                {showWorking ? (
                  <ChevronUp size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
                ) : (
                  <ChevronDown size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
                )}
              </Pressable>
              {showWorking ? (
                <View style={[styles.disclosureBody, { borderTopColor: colors.borderSubtle }]}>
                  {fine.map((item) => (
                    <CheckRow key={item.key} item={item} />
                  ))}
                </View>
              ) : null}
            </View>
          ) : null}
        </>
      )}
    </ScreenScroll>
  );
}

function StatTile({ value, label, detail }: { value: number; label: string; detail?: string }) {
  const { colors } = useTheme();
  return (
    <View
      accessible
      accessibilityLabel={`${label}: ${value}${detail ? `, ${detail}` : ''}`}
      style={[styles.statTile, { backgroundColor: colors.surfacePanel, borderColor: colors.borderSubtle }]}
    >
      <ThemedText variant="title" strong tnum>
        {String(value)}
      </ThemedText>
      <ThemedText variant="caption" tone="secondary">
        {label}
      </ThemedText>
      {detail ? (
        <ThemedText variant="caption" tone="tertiary" tnum>
          {detail}
        </ThemedText>
      ) : null}
    </View>
  );
}

function CheckRow({ item }: { item: CheckItem }) {
  const { colors } = useTheme();
  const Icon = item.ok ? (item.proven === false ? Info : CheckCircle2) : item.optional ? Info : AlertCircle;
  const iconColor = item.ok
    ? item.proven === false
      ? colors.inkSecondary
      : colors.verified
    : item.optional
      ? colors.attention
      : colors.danger;

  return (
    <View style={styles.checkRow}>
      <Icon size={layout.iconSm} strokeWidth={1.75} color={iconColor} />
      <View style={styles.flex}>
        <ThemedText strong>{item.label}</ThemedText>
        <ThemedText variant="caption" tone="secondary">
          {item.detail}
        </ThemedText>
      </View>
      {!item.ok && item.fixPath ? (
        <ActionButton
          label="Fix"
          variant="secondary"
          dense
          onPress={() => router.push(asHref(item.fixPath!))}
        />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  iconBtn: {
    width: layout.minTouchTarget - spacing.s1,
    height: layout.minTouchTarget - spacing.s1,
    borderRadius: radius.full,
    alignItems: 'center',
    justifyContent: 'center',
  },
  headlineWrap: { gap: spacing.micro },
  statsRow: { flexDirection: 'row', gap: spacing.s1 },
  statTile: {
    flex: 1,
    padding: spacing.s1 + 4,
    gap: spacing.micro / 2,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  checkRow: {
    minHeight: layout.minTouchTarget + spacing.s1,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1 + 2,
    paddingHorizontal: spacing.s2,
    paddingVertical: spacing.s1 + 2,
  },
  disclosure: {
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
    overflow: 'hidden',
  },
  disclosureHead: {
    minHeight: layout.minTouchTarget + spacing.s1,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1 + 2,
    paddingHorizontal: spacing.s2,
  },
  disclosureBody: { borderTopWidth: StyleSheet.hairlineWidth },
  flex: { flex: 1, gap: spacing.micro / 2 },
});
