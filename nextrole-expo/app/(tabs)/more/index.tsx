import { router } from 'expo-router';
import {
  Activity,
  ArrowUpRight,
  AtSign,
  BarChart3,
  Bell,
  BellRing,
  Briefcase,
  ChevronDown,
  ChevronUp,
  Download,
  FileCheck,
  FileText,
  FolderLock,
  Grid2x2,
  Inbox,
  KeyRound,
  LayoutTemplate,
  Megaphone,
  MessageCircle,
  MessageSquare,
  RefreshCw,
  Search,
  Send,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  SquarePen,
  Terminal,
  UserRound,
  Users,
  UsersRound,
  X,
  type LucideIcon,
} from 'lucide-react-native';
import React, { useMemo, useState } from 'react';
import { Pressable, StyleSheet, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import {
  asHref,
  HairlineGroup,
  HairlineRow,
  HeroHeader,
  ScreenScroll,
  StateView,
  StatusChip,
  ThemedText,
} from '@/components';
import { StatusBarScrim } from '@/components/StatusBarScrim';
import { shallowEqual, useStoreSelector } from '@/state';
import { BORDER_CURVE, layout, radius, spacing, textVariants, useTheme } from '@/theme';

interface MenuEntry {
  key: string;
  title: string;
  subtitle: string;
  route: string;
  icon: LucideIcon;
  keywords: string;
  canSend?: boolean;
}

interface TabDestination {
  title: string;
  place: string;
  route: string;
  keywords: string;
}

const GROUPS: Array<{ id: string; title: string; entries: MenuEntry[] }> = [
  {
    id: 'find',
    title: 'Find and apply',
    entries: [
      {
        key: 'autopilot',
        title: 'Start applying',
        subtitle: 'Search, match, apply and prepare recruiter emails in one go.',
        route: '/(tabs)/agent/tool/autopilot_run',
        icon: Briefcase,
        keywords: 'autopilot full cycle automatic mode run',
        canSend: true,
      },
      {
        key: 'naukri-alerts',
        title: 'Naukri alerts',
        subtitle: 'Bring in direct links from Gmail, or paste them here.',
        route: '/(tabs)/profile/naukri-alerts',
        icon: Bell,
        keywords: 'paste job listings direct link gmail import',
      },
      {
        key: 'hiring-posts',
        title: 'Hiring posts',
        subtitle: 'Scan LinkedIn hiring posts and extract direct contacts.',
        route: '/(tabs)/search?mode=posts',
        icon: Megaphone,
        keywords: 'linkedin hiring posts scan recruiters',
      },
      {
        key: 'search-boards',
        title: 'Search boards',
        subtitle: 'Search LinkedIn, Naukri, Indeed and company career pages.',
        route: '/(tabs)/search',
        icon: Search,
        keywords: 'search jobs boards career pages discover',
      },
    ],
  },
  {
    id: 'recruiters',
    title: 'Recruiters and email',
    entries: [
      {
        key: 'inbox',
        title: 'Recruiter inbox',
        subtitle: 'Read replies and send drafted answers.',
        route: '/replies',
        icon: Inbox,
        keywords: 'email replies messages recruiter inbox drafts',
      },
      {
        key: 'hr-contacts',
        title: 'HR contacts',
        subtitle: 'Verified recruiter directory and outreach history.',
        route: '/contacts',
        icon: Users,
        keywords: 'hr contacts directory recruiters list suppress',
      },
      {
        key: 'find-emails',
        title: 'Find emails at a company',
        subtitle: 'Look up hiring contacts at one company.',
        route: '/(tabs)/agent/tool/find_company_emails',
        icon: AtSign,
        keywords: 'find company emails lookup contact mailscout',
      },
      {
        key: 'verify-email',
        title: 'Check an email address',
        subtitle: 'See if an address is real before you write.',
        route: '/(tabs)/agent/tool/verify_email',
        icon: ShieldCheck,
        keywords: 'verify email reacher validate check address',
      },
      {
        key: 'compose-email',
        title: 'Write an application email',
        subtitle: 'Draft an application email for a saved job.',
        route: '/(tabs)/agent/tool/compose_email',
        icon: SquarePen,
        keywords: 'compose email draft pitch application',
      },
      {
        key: 'send-email',
        title: 'Send one email',
        subtitle: 'One custom email, to one person.',
        route: '/(tabs)/agent/tool/send_email',
        icon: Send,
        keywords: 'send individual email single message',
        canSend: true,
      },
      {
        key: 'whatsapp',
        title: 'WhatsApp outreach',
        subtitle: 'Link WhatsApp, import numbers and manage replies.',
        route: '/whatsapp',
        icon: MessageCircle,
        keywords: 'whatsapp outreach contacts link bulk messages',
        canSend: true,
      },
    ],
  },
  {
    id: 'resume',
    title: 'Resume and answers',
    entries: [
      {
        key: 'resume-ats',
        title: 'Resume & ATS score',
        subtitle: 'Replace your PDF, check its score and see roles that fit.',
        route: '/(tabs)/profile/resume',
        icon: FileText,
        keywords: 'resume cv upload pdf pages naukri sync',
      },
      {
        key: 'ats-checker',
        title: 'ATS checker',
        subtitle: 'Score breakdown, keyword match and suggested roles.',
        route: '/(tabs)/profile/ats',
        icon: FileCheck,
        keywords: 'ats score keywords breakdown format check',
      },
      {
        key: 'vault',
        title: 'Document vault',
        subtitle: 'Files the agent can attach to job forms.',
        route: '/(tabs)/profile/vault',
        icon: FolderLock,
        keywords: 'documents vault cover letter certifications payslips attachments',
      },
      {
        key: 'master-prompt',
        title: 'Your profile & Master prompt',
        subtitle: 'Instructions and facts used to answer forms and emails.',
        route: '/(tabs)/agent/master-prompt',
        icon: UserRound,
        keywords: 'master prompt profile facts instructions salary notice',
      },
      {
        key: 'questions',
        title: 'Saved form answers & questions',
        subtitle: 'Answer pending form questions and manage memory vault.',
        route: '/(tabs)/agent/questions',
        icon: MessageSquare,
        keywords: 'saved form answers pending questions memory vault screening',
      },
      {
        key: 'sync-naukri',
        title: 'Update resume on Naukri',
        subtitle: 'Push your saved PDF to your Naukri profile.',
        route: '/(tabs)/agent/tool/sync_resume',
        icon: RefreshCw,
        keywords: 'sync naukri resume update upload',
        canSend: true,
      },
    ],
  },
  {
    id: 'results',
    title: 'Results',
    entries: [
      {
        key: 'analytics',
        title: 'Reports / Analytics',
        subtitle: 'Applications, funnel conversion and answer sources.',
        route: '/(tabs)/home/analytics',
        icon: BarChart3,
        keywords: 'reports analytics funnel conversion chart results',
      },
      {
        key: 'server-status',
        title: 'Server status',
        subtitle: 'Check that everything is connected and ready.',
        route: '/server-status',
        icon: Activity,
        keywords: 'server status health connection paused services',
      },
    ],
  },
  {
    id: 'settings',
    title: 'Accounts and settings',
    entries: [
      {
        key: 'settings',
        title: 'Settings & linked accounts',
        subtitle: 'Server connection, appearance, AI rules and safety.',
        route: '/(tabs)/profile',
        icon: Settings,
        keywords: 'settings appearance dark light theme server token safety rules',
      },
      {
        key: 'site-logins',
        title: 'Site logins',
        subtitle: 'LinkedIn, Naukri, Indeed, Gmail and company site sessions.',
        route: '/(tabs)/profile/accounts',
        icon: UsersRound,
        keywords: 'site logins accounts linkedin naukri indeed gmail passwords',
      },
      {
        key: 'notifications',
        title: 'Phone alerts & notifications',
        subtitle: 'Push permission, FCM, ntfy backup and Telegram alerts.',
        route: '/(tabs)/profile/notifications',
        icon: BellRing,
        keywords: 'phone alerts notifications fcm push ntfy telegram',
      },
      {
        key: 'secrets',
        title: 'Secrets',
        subtitle: 'Write-only API keys for AI models, mail and search.',
        route: '/(tabs)/profile/secrets',
        icon: KeyRound,
        keywords: 'secrets api keys groq openai gemini grok telegram firecrawl',
      },
      {
        key: 'updates',
        title: 'Check for updates',
        subtitle: 'Download and verify the latest NextRole Android build.',
        route: '/(tabs)/profile/updates',
        icon: Download,
        keywords: 'update updates apk release version download install',
      },
    ],
  },
];

const TAB_DESTINATIONS: TabDestination[] = [
  { title: 'Home dashboard', place: 'Home', route: '/(tabs)/home', keywords: 'home summary autopilot pause stop' },
  { title: 'Waiting decisions', place: 'Home', route: '/(tabs)/home/decisions', keywords: 'decisions unsure outage retry' },
  { title: 'Needs review queue', place: 'Home', route: '/(tabs)/home/review', keywords: 'review confirm sent receipts' },
  { title: 'Job search', place: 'Search', route: '/(tabs)/search', keywords: 'search boards linkedin naukri indeed career' },
  { title: 'Saved jobs and applications', place: 'Jobs', route: '/(tabs)/jobs', keywords: 'jobs pipeline applied failed retry drafts' },
  { title: 'Live runs and history', place: 'Runs', route: '/(tabs)/runs', keywords: 'runs history logs progress cancel stop' },
  { title: 'Alarms and schedules', place: 'Agent', route: '/(tabs)/agent/alarms', keywords: 'alarms schedule timer presets repeat run now' },
  { title: 'Guided profile setup', place: 'Profile', route: '/(tabs)/profile/guided', keywords: 'guided questions setup wizard' },
  { title: 'Standing answer rules', place: 'Profile', route: '/(tabs)/profile/rules', keywords: 'standing rules safety answers toggles' },
  { title: 'Profile YAML/JSON editor', place: 'Profile', route: '/(tabs)/profile/editor', keywords: 'yaml json editor profile raw' },
];

const ADVANCED_ENTRIES: MenuEntry[] = [
  {
    key: 'all-tools',
    title: 'All 66 tools',
    subtitle: 'Raw server tool catalogue and manual runner for developers.',
    route: '/(tabs)/agent',
    icon: Grid2x2,
    keywords: 'all tools 66 developer raw json catalogue advanced',
    canSend: true,
  },
  {
    key: 'mcp-inspector',
    title: 'MCP inspector',
    subtitle: 'Raw JSON-RPC diagnostics and tool schema inspection.',
    route: '/(tabs)/agent/mcp-inspector',
    icon: Terminal,
    keywords: 'mcp inspector json rpc debug diagnostics developer',
  },
  {
    key: 'form-layouts',
    title: 'Form layouts',
    subtitle: 'Saved structural recipes learned across ATS hosts.',
    route: '/(tabs)/agent/layouts',
    icon: LayoutTemplate,
    keywords: 'form layouts ats recipes learned developer',
  },
];

function initialsOf(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return 'NR';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

export default function MoreScreen() {
  const { profile, formQuestions, siteAccounts, toolsCount } = useStoreSelector(
    (state) => ({
      profile: state.profile,
      formQuestions: state.formQuestions,
      siteAccounts: state.siteAccounts,
      toolsCount: state.tools.length,
    }),
    shallowEqual
  );
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const [query, setQuery] = useState('');
  const [advancedOpen, setAdvancedOpen] = useState(false);

  const pendingQuestions = formQuestions.filter((q) => q.status === 'pending').length;
  const loginsNeedingYou = siteAccounts.filter((a) => a.state === 'needs_sign_in' || a.state === 'unfinished').length;

  const missingFields = useMemo(() => {
    const missing: string[] = [];
    if (!profile.full_name.trim()) missing.push('name');
    if (!profile.email.trim()) missing.push('email');
    if (!profile.location.trim()) missing.push('location');
    if (!profile.headline.trim()) missing.push('headline');
    if (!profile.master_prompt.trim()) missing.push('master prompt');
    return missing;
  }, [profile]);

  const q = query.trim().toLowerCase();

  const searchResults = useMemo(() => {
    if (!q) return null;
    const allFeatures = [
      ...GROUPS.flatMap((g) => g.entries.map((entry) => ({ ...entry, groupTitle: g.title }))),
      ...ADVANCED_ENTRIES.map((entry) => ({ ...entry, groupTitle: 'Advanced' })),
    ];
    const features = allFeatures.filter((entry) =>
      `${entry.title} ${entry.subtitle} ${entry.keywords} ${entry.groupTitle}`.toLowerCase().includes(q)
    );
    const tabs = TAB_DESTINATIONS.filter((dest) =>
      `${dest.title} ${dest.place} ${dest.keywords}`.toLowerCase().includes(q)
    );
    return { features, tabs };
  }, [q]);

  const openEntry = (route: string) => router.push(asHref(route));

  return (
    <View style={[styles.fill, { backgroundColor: colors.canvas }]}>
      <StatusBarScrim tone="panel" />
      <ScreenScroll
        header={
          <HeroHeader
            title="Menu"
            subtitle="Profile, tools, accounts and settings"
          >
            <View
              style={[
                styles.searchBar,
                {
                  backgroundColor: colors.surface,
                  borderColor: colors.borderSubtle,
                },
              ]}
            >
              <Search size={layout.iconSm} strokeWidth={1.75} color={colors.inkTertiary} />
              <TextInput
                value={query}
                onChangeText={setQuery}
                placeholder="Search features, tabs or tools"
                placeholderTextColor={colors.inkTertiary}
                accessibilityLabel="Search features, tabs or tools"
                autoCorrect={false}
                autoCapitalize="none"
                returnKeyType="search"
                style={[textVariants.body, styles.searchInput, { color: colors.inkPrimary }]}
              />
              {query ? (
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel="Clear search"
                  hitSlop={spacing.s2}
                  onPress={() => setQuery('')}
                >
                  <X size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
                </Pressable>
              ) : null}
            </View>
          </HeroHeader>
        }
        bodyStyle={{ paddingStart: insets.left + spacing.s2, paddingEnd: insets.right + spacing.s2 }}
      >
        {searchResults ? (
          searchResults.features.length === 0 && searchResults.tabs.length === 0 ? (
            <StateView
              state="empty"
              title="Nothing called that"
              message="Try email, resume, alerts, updates or alarms."
              actionLabel="Clear search"
              onAction={() => setQuery('')}
            />
          ) : (
            <View style={styles.sections}>
              {searchResults.tabs.length > 0 ? (
                <HairlineGroup title="Tabs & destinations">
                  {searchResults.tabs.map((dest) => (
                    <HairlineRow
                      key={dest.route}
                      title={dest.title}
                      subtitle={`In ${dest.place}`}
                      icon={ArrowUpRight}
                      onPress={() => openEntry(dest.route)}
                    />
                  ))}
                </HairlineGroup>
              ) : null}
              {searchResults.features.length > 0 ? (
                <HairlineGroup title="Features">
                  {searchResults.features.map((entry) => (
                    <HairlineRow
                      key={entry.key}
                      title={entry.title}
                      subtitle={entry.canSend ? `Can send · ${entry.subtitle}` : entry.subtitle}
                      icon={entry.icon}
                      onPress={() => openEntry(entry.route)}
                    />
                  ))}
                </HairlineGroup>
              ) : null}
            </View>
          )
        ) : (
          <View style={styles.sections}>
            {/* Compact "How NextRole works" flow strip */}
            <View
              style={[
                styles.flowCard,
                {
                  backgroundColor: colors.surfacePanel,
                  borderColor: colors.glassBorder,
                  borderTopColor: colors.specularTop,
                },
              ]}
            >
              <ThemedText variant="caption" tone="secondary" strong>
                How NextRole works
              </ThemedText>
              <View style={styles.flowSteps}>
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel="Step 1: Search jobs"
                  onPress={() => openEntry('/(tabs)/search')}
                  style={({ pressed }) => [
                    styles.flowStep,
                    { backgroundColor: pressed ? colors.surfacePressed : colors.surfaceElevated, borderColor: colors.borderSubtle },
                  ]}
                >
                  <ThemedText variant="caption" strong color={colors.accentInk} tnum>
                    1. Search
                  </ThemedText>
                </Pressable>
                <ThemedText variant="caption" tone="tertiary">
                  →
                </ThemedText>
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel="Step 2: Review and apply to jobs"
                  onPress={() => openEntry('/(tabs)/jobs')}
                  style={({ pressed }) => [
                    styles.flowStep,
                    { backgroundColor: pressed ? colors.surfacePressed : colors.surfaceElevated, borderColor: colors.borderSubtle },
                  ]}
                >
                  <ThemedText variant="caption" strong color={colors.accentInk} tnum>
                    2. Review & Apply
                  </ThemedText>
                </Pressable>
                <ThemedText variant="caption" tone="tertiary">
                  →
                </ThemedText>
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel="Step 3: Check runs and replies"
                  onPress={() => openEntry('/replies')}
                  style={({ pressed }) => [
                    styles.flowStep,
                    { backgroundColor: pressed ? colors.surfacePressed : colors.surfaceElevated, borderColor: colors.borderSubtle },
                  ]}
                >
                  <ThemedText variant="caption" strong color={colors.accentInk} tnum>
                    3. Runs & Replies
                  </ThemedText>
                </Pressable>
              </View>
            </View>

            {/* Owner profile card */}
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={`Open profile for ${profile.full_name || 'Your profile'}`}
              onPress={() => openEntry('/(tabs)/profile')}
              style={({ pressed }) => [
                styles.profileCard,
                {
                  backgroundColor: colors.surface,
                  borderColor: colors.borderSubtle,
                },
                pressed && { backgroundColor: colors.surfaceRowPressed },
              ]}
            >
              <View style={[styles.avatar, { backgroundColor: colors.accentSoft }]}>
                <ThemedText variant="title" color={colors.accentInk}>
                  {initialsOf(profile.full_name)}
                </ThemedText>
              </View>
              <View style={styles.profileText}>
                <ThemedText variant="title" numberOfLines={1}>
                  {profile.full_name.trim() || 'Your profile'}
                </ThemedText>
                <ThemedText variant="caption" tone="secondary" numberOfLines={1}>
                  {profile.headline.trim() || 'Facts used on every form and email'}
                </ThemedText>
                {missingFields.length > 0 ? (
                  <ThemedText variant="caption" color={colors.attentionInk}>
                    {`${missingFields.length} ${missingFields.length === 1 ? 'detail' : 'details'} missing: ${missingFields.join(', ')}`}
                  </ThemedText>
                ) : (
                  <ThemedText variant="caption" color={colors.verifiedInk}>
                    Required details filled in
                  </ThemedText>
                )}
              </View>
            </Pressable>

            {/* Grouped friendly sections */}
            {GROUPS.map((group) => (
              <HairlineGroup key={group.id} title={group.title}>
                {group.entries.map((entry) => {
                  const badge =
                    entry.key === 'questions' && pendingQuestions > 0 ? (
                      <StatusChip tone="attention" label={`${pendingQuestions} waiting`} tnum />
                    ) : entry.key === 'site-logins' && loginsNeedingYou > 0 ? (
                      <StatusChip tone="attention" label={`${loginsNeedingYou} need you`} tnum />
                    ) : undefined;
                  return (
                    <HairlineRow
                      key={entry.key}
                      title={entry.title}
                      subtitle={entry.canSend ? `Can send · ${entry.subtitle}` : entry.subtitle}
                      icon={entry.icon}
                      trailing={badge}
                      onPress={() => openEntry(entry.route)}
                    />
                  );
                })}
              </HairlineGroup>
            ))}

            {/* Collapsed Advanced Developer Tools disclosure */}
            <View
              style={[
                styles.advancedCard,
                { backgroundColor: colors.surface, borderColor: colors.borderSubtle },
              ]}
            >
              <Pressable
                accessibilityRole="button"
                accessibilityState={{ expanded: advancedOpen }}
                onPress={() => setAdvancedOpen((open) => !open)}
                style={styles.advancedHead}
              >
                <View style={[styles.well, { backgroundColor: colors.canvasSunken }]}>
                  <SlidersHorizontal size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
                </View>
                <View style={styles.profileText}>
                  <ThemedText strong>Advanced (Developer Tools)</ThemedText>
                  <ThemedText variant="caption" tone="secondary">
                    {`All ${toolsCount || 66} tools, MCP inspector and form layouts`}
                  </ThemedText>
                </View>
                {advancedOpen ? (
                  <ChevronUp size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
                ) : (
                  <ChevronDown size={layout.iconSm} strokeWidth={1.75} color={colors.inkSecondary} />
                )}
              </Pressable>
              {advancedOpen ? (
                <View style={[styles.advancedBody, { borderTopColor: colors.borderSubtle }]}>
                  {ADVANCED_ENTRIES.map((entry) => (
                    <HairlineRow
                      key={entry.key}
                      title={entry.key === 'all-tools' && toolsCount ? `All ${toolsCount} tools` : entry.title}
                      subtitle={entry.subtitle}
                      icon={entry.icon}
                      onPress={() => openEntry(entry.route)}
                    />
                  ))}
                </View>
              ) : null}
            </View>
          </View>
        )}
      </ScreenScroll>
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  sections: { gap: spacing.s2 },
  flowCard: {
    padding: spacing.s2,
    gap: spacing.s1,
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderWidth: 1,
    borderTopWidth: 1,
  },
  flowSteps: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: spacing.s1,
  },
  flowStep: {
    paddingHorizontal: spacing.s1,
    paddingVertical: spacing.micro,
    borderRadius: radius.sm,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  searchBar: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
    paddingHorizontal: spacing.s2,
    minHeight: layout.minTouchTarget,
    borderRadius: radius.md,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  searchInput: { flex: 1, paddingVertical: spacing.s1 },
  profileCard: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s2,
    padding: spacing.s2,
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
  },
  avatar: {
    width: 48,
    height: 48,
    borderRadius: radius.full,
    alignItems: 'center',
    justifyContent: 'center',
  },
  profileText: { flex: 1, minWidth: 0, gap: 2 },
  advancedCard: {
    borderRadius: radius.lg,
    borderCurve: BORDER_CURVE,
    borderWidth: StyleSheet.hairlineWidth,
    overflow: 'hidden',
  },
  advancedHead: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s1,
    padding: spacing.s2,
    minHeight: layout.minTouchTarget,
  },
  well: {
    width: spacing.s5,
    height: spacing.s5,
    borderRadius: radius.sm,
    borderCurve: BORDER_CURVE,
    alignItems: 'center',
    justifyContent: 'center',
  },
  advancedBody: {
    borderTopWidth: StyleSheet.hairlineWidth,
    paddingHorizontal: spacing.s1,
    paddingVertical: spacing.micro,
  },
});
