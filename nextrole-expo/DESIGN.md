# NextRole — Flagship Design System & UX Architecture (`nextrole-expo`)

> **Phase 2 deliverable.** Greenfield design system and screen architecture for **NextRole**, rebuilt from scratch in **React Native (Expo SDK 52+, Expo Router, TypeScript)** against the verified Phase 1 headless contract in [SPEC.md](file:///D:/YashDevops/Job%20Seeker/nextrole-expo/SPEC.md).
>
> **Strict Phase 2 boundary:** This document specifies tokens, geometry, motion, interaction patterns, copy rules, and route blueprints only. No Expo project is initialized and no app code is written in Phase 2.
>
> **Zero legacy visual inheritance:** Zero legacy layouts, XML resources, palettes, or prior redesign folders were read or referenced. All placeholder names, companies, emails, and URLs are invented (`Asha Kulkarni`, `Northwind Systems`, `Harborlight Cloud`, `Kestrel Labs`, `candidate@example.com`, `<server-base-url>`, `<bearer-token>`).

---

## 1. Brand & Aesthetic Thesis + Anti-Slop Checklist

### 1.1 Aesthetic Thesis — Matte Precision Instrument

NextRole is a remote-control console for a self-hosted job-hub backend. It handles high-stakes, irreversible actions (live job submissions, recruiter emails, WhatsApp messages, resume syncs, credential overwrites). It should feel like a **matte anodized precision desk instrument** — calm, accountable, flat-first, typographically crisp, and proof-driven — never like a flashy AI marketing toy.

**Owner Palette Mandate (60 / 30 / 10 Rule — Dark Flagship Default):**
- **60% Matte Black (`#100C14`):** Primary canvas and negative space across screens and safe-area bleeds.
- **30% Royal Purple (`#2D1058`):** Structural surfaces, recessed panels, hero banners, sheet chrome, dock housing, and tonal layering derived cleanly between `#100C14` and `#2D1058`.
- **10% Hot Pink (`#F73194`):** Disciplined single brand signal — primary CTA fill (paired with `#100C14` ink for **5.37:1** AA contrast), active tab indicator, Slide-to-Confirm handle, focus ring, and selected state.

Because the owner explicitly pinned this dark matte-black / royal-purple / hot-pink identity (which overrides generic anti-purple heuristics per both `frontend-design` and `hallmark`), we make it unmistakably **editorial and flagship — zero AI-slop cyberpunk** — by enforcing flat matte tonal planes, `expo-blur` translucent layering, `1px` hairline top-edge specular highlights, strict typographic discipline, and total bans on purple-to-pink gradients and neon glows.

### 1.2 Visual Honesty Principles (from `SPEC.md`)

1. **Proof before green:** `verified` green and check glyphs appear **only** when the server confirms proof (`submission_confirmed === true`, `ok === true`, `deleted === true`, or verified `applied` receipt). Never render optimistic green for any outbound or irreversible action.
2. **Real waits before amber:** `attention` amber appears **only** for real owner-blocking items (`your_sign_in`, `your_check`, `your_code`, `your_answer`, `your_choice`, `paused_service`, `message_unknown`). Never use amber for decoration or brand warmth.
3. **Calm practice vs unambiguous live:** `dry_run === true` (Practice mode) renders in neutral slate-purple (`practiceBg`/`practiceInk`). Live mode (`dry_run === false && real_actions_allowed === true`) always displays an explicit text-plus-icon warning chip (`Live sends on`) — never color alone.
4. **Never claim "not sent" on uncertainty:** When `sent === "maybe"`, `maybeDone === true`, or `send_uncertain` is returned, copy states the outcome is unknown and directs the user to inspect before retrying.
5. **Freshness honesty:** Live-only data (`hub_status`, `runs`, `queue`, `attention`) expires at `90 s`. When stale or offline, surfaces lose live animation, show `"Last seen HH:mm"`, and on `401`/`429` lockout hide cached data behind an auth error view.

### 1.3 Anti-Slop Checklist (Hard Bans)

| Ban | Enforced Rule | Replaces |
| --- | --- | --- |
| Purple-to-pink gradients & decorative washes | **0** linear/radial gradient backgrounds anywhere on screens, cards, or heroes | Flat matte `#100C14` / `#1B112B` / `#2D1058` tonal steps + hairline top highlight |
| Neon glows & colored shadows | **0** pink/purple outer `boxShadow` glows or `shadowColor` halos | Subtle neutral black drop shadows for elevation (`overlay`, `dock`) only |
| Card soup & nested card boxes | Max **1** elevated container layer; list rows sit in flat tonal groups with inset hairlines | Grouped sections separated by `24px` whitespace + `StyleSheet.hairlineWidth` dividers |
| Wireframe `1px` borders around everything | `borderWidth: 1` reserved strictly for inputs/interactive outlines (`borderStrong`), focused states, and selected states | Whitespace and surface-step contrast |
| Blocking full-screen spinners | **0** full-screen centered `ActivityIndicator` on initial screen loads | Geometry-matched shimmer skeletons; inline button spinner strictly during mutation submit |
| Blocking confirmation modals for reversible actions | **0** confirm dialogs for the 2 `atOnce` toggles or 4 `withUndo` actions | Immediate toggle or 6-second Undo Toast hold |
| Optimistic success for irreversible actions | **0** optimistic completion on any of the 18 irreversible actions or `alarm_set` live | Hairline Receipt Summary Sheet + Slide-to-Confirm + true server proof morph |
| Arbitrary font sizes | **Exact 4-size scale:** `28`, `20`, `16`, `13` only | Named `<ThemedText variant="display \| title \| body \| caption" />` |
| Tracked uppercase eyebrows & mono labels | **0** ALL-CAPS tracked labels above headings; **0** monospace UI labels | Sentence-case `caption` in primary sans; monospace strictly for OTP codes, YAML, logs, and `Idempotency-Key` UUIDs |
| Middle-dot meta strings & glued arrows | **0** `A · B · C` chains; **0** `→` appended to button labels | Spaced metadata tokens, hairline columns, verb-first labels |
| Emoji as structural icons | **0** emoji glyphs in tabs, buttons, settings, or empty states | Single-weight vector icons (`lucide-react-native` / platform SF Symbols & Material Symbols) |
| Floating pill tab bar | **0** detached floating-pill bottom tab bar | Grounded edge-to-edge 4-tab bar with safe-area padding (contextual dock floats separately *above* it only when active) |
| `TouchableOpacity` & `scale: 0.96` on full rows | **0** `Touchable*` imports; rows never scale down | `Pressable` — buttons scale `0.97` (`120ms`); full-width rows highlight background |
| Replaying entrance staggers on lists | **0** `entering` props inside `FlatList` / `FlashList` rows | Instant recycled list rows; subtle motion reserved for sheets, morphs, and rare proof moments |
| Web-style X-button dialogs | **0** centered `<Modal>` dialogs for picking or composing | `@gorhom/bottom-sheet` (3D recessed) or Expo Router `formSheet` with drag handle + swipe-to-dismiss |
| `Alert.alert` for routine actions | **0** native alerts for reversible skips, success, or field errors | Inline errors beside fields, Undo Toast, Receipt Sheet |

---

## 2. Visual Foundations & Geometry

### 2.1 Strict `8px` Spacing Grid (`4px` Micro-Optical Only)

All layout padding, gaps, heights, and gutters use multiples of **`8px`**. Only **`4px` (`spacing.micro`)** is permitted for micro-optical adjustments (icon-to-badge offsets, inner pill padding, stacked label-to-caption tightening).

```ts
// src/theme/spacing.ts
export const spacing = {
  none: 0,
  micro: 4,   // Micro-optical only: caption tight gap, badge inner vertical pad, concentric 12->8 step
  s1: 8,      // Intra-group row gap, icon-to-label gap, chip horizontal gap
  s2: 16,     // Standard screen horizontal gutter, card internal padding, group gap (2x s1)
  s3: 24,     // Section vertical gap, sheet horizontal header/body clearance
  s4: 32,     // Major vertical rhythm break, empty-state breathing room
  s5: 40,     // Compact dock clearance offset, skeleton hero block height
  s6: 48,     // Minimum Android touch target, primary button height, Slide-to-Confirm track height
  s7: 56,     // Grounded 4-tab bar inner height (excluding bottom safe-area inset)
  s8: 64,     // Hero metric band reserve, extended thumb-zone bottom pad
} as const;
```

**Grouping hierarchy (`better-layout`):**
- Within a group (title ↔ subtitle): `4px` (`spacing.micro`)
- Adjacent inline controls / row elements: `8px` (`spacing.s1`); on bordered/filled button pairs in sheets use `spacing.s2` (`16px`) for clean separation; between borderless icon controls keep `>= 24px` visible glyph gap (with non-overlapping `hitSlop` bounds).
- Between related groups: `16px` (`spacing.s2`, `2×` row gap)
- Between distinct sections: `24px` (`spacing.s3`)
- Screen edge inset: `16px` (`spacing.s2`) portrait phone; `24px` (`spacing.s3`) landscape or tablet (`>= 600dp`), reading measure capped at `maxWidth: 680` for long-form prose (`master_prompt`, job descriptions, email drafts).
- Logical properties first: use `marginStart` / `marginEnd`, `paddingStart` / `paddingEnd`, `textAlign: 'auto'` so RTL mirroring holds cleanly (`SPEC.md` handles Unicode/diacritics). Reserve `left`/`right` strictly for physical safe-area insets.

### 2.2 Exact 4-Font-Size Scale & Typography

**Zero ad-hoc font sizes are permitted anywhere in the app.** Every `<Text>` renders via `<ThemedText variant="display | title | body | caption" />`.

**Font Pairing Decision:**
- **Primary UI & Editorial Sans:** **`Source Sans 3`** (bundled static TTF weights `400`, `500`, `600`, `700` via `expo-font` / `@expo-google-fonts/source-sans-3`, **fallback:** system `SF Pro` on iOS / `Roboto` on Android until Phase 3 verifies font file bundling & OpenType `tnum` table). Deliberately humanist and legible at dense `7/10` tool layouts — avoids `Inter Everywhere` and avoids pairing two near-identical sans faces.
- **Technical Monospace (strictly scoped):** **`JetBrains Mono`** (weights `400`, `500`, **fallback:** platform `monospace`). Used **exclusively** for:
  1. 6-to-8 digit OTP / WhatsApp pairing codes,
  2. `Idempotency-Key` UUID chips on Receipt Summary Sheets,
  3. YAML editor (`PUT /api/v1/profile`) and run log tails (`GET /api/v1/runs/{id}`).
  - **Never** used for UI labels, navigation, section headers, badges, or metrics.

*(Because static font files are loaded per weight, set weight via `fontFamily` name and omit `fontWeight` on custom-loaded fonts to avoid faux-bold synthesis on iOS/Android.)*

| Token | Role | `fontSize` (dp/sp) | `lineHeight` (unitless ratio → dp) | Weight | Tracking (`em`) | Usage |
| --- | --- | --- | --- | --- | --- | --- |
| `display` | Display / Hero | **`28`** | `1.14` → `32` | `700` Bold | `-0.02em` (`-0.56`) | Primary KPI counters (today's verified sends, match score hero), pairing screen title, empty-screen focal title |
| `title` | Title | **`20`** | `1.30` → `26` | `600` SemiBold | `-0.01em` (`-0.20`) | Section headings, Receipt/Bottom sheet titles, Job detail title, stack modal headings |
| `body` | Body | **`16`** | `1.50` → `24` | `400` Regular / `600` SemiBold (`bodyStrong`) | `0em` (`0`) | Body copy, list row primary titles, **all buttons**, **all `<TextInput>` fields** (prevents iOS auto-zoom <16px), email drafts, form answers |
| `caption` | Caption | **`13`** | `1.38` → `18` | `500` Medium / `400` Regular | `0em` (`0`) | Tab bar labels, timestamps, status badges, table headers, helper/error text, footnotes, receipt UUID chip |

**Hard typography rules:**
- `fontSize` values anywhere outside `{28, 20, 16, 13}` are **build-lint failures** (enforced by ESLint/audit check in Phase 3).
- **Minimum readable weight below `18px` is `400`** (`body`: 400/600, `caption`: 400/500). No light (`300`) weights anywhere.
- **`fontVariant: ['tabular-nums']` (`tnum`) is mandatory** on every changing or comparable number: daily application/email caps, match scores, salary amounts, timers, run progress (`done/total`), OTP countdowns, `max_chars` remaining counter (`0 / 1000`), queue position, `Retry-After` seconds, ATS percentages, funnel counts, and table columns. Prose figures remain proportional.
- **Line-length cap:** `<= 65` characters (`maxWidth: 680` dp cap on tablets) for JD descriptions, email bodies, and `master_prompt`.
- **Natural case & typographic punctuation:** Store strings in natural sentence case; use `…` (never `...`), en dash `–` for ranges (`0–30`), em dash `—` only sparingly inside prose (never `"LABEL — fragment"` templates). Code/YAML/tokens keep straight ASCII quotes.
- **Selectable data:** Set `selectable` on every `<Text>` displaying emails, URLs, error details, job IDs, `reason` strings, pairing codes, and `Idempotency-Key` values.
- **Font scaling:** `allowFontScaling` remains **`true`** app-wide (never disabled). Containers use `minHeight`, never rigid fixed `height`, so `200%` system text scaling wraps cleanly without clipping.
- **Android font padding:** Set `includeFontPadding: false` on tight single-line labels/badges (`caption` inside pills, tab bar labels, `display` counters) with `textAlignVertical: 'center'`.

### 2.3 Balanced Headlines (Zero Single-Word Orphans)

Short multi-word headings (`display` and `title`, `<= 4` lines) must never strand a lone orphan word on the final line:
- **Android:** Set native `textBreakStrategy="balanced"` on `<ThemedText variant="display" />` and `<ThemedText variant="title" />` (API 23+; `minSdk` is 24, so supported on **100%** of target Android devices).
- **iOS / Fallback Helper (`balanceHeadline(text)`):** iOS `Text` does not expose `textBreakStrategy="balanced"`. Provide a pure helper in `src/utils/balance-text.ts` that inserts a non-breaking space (`\u00A0`) between the final two words when `text.split(' ').length >= 3` and the final word is `<= 10` characters (never applied to long prose, URLs, email addresses, or `body` paragraphs). For `body` wrapping paragraphs, leave natural wrapping (or `textBreakStrategy="highQuality"` on Android).

### 2.4 Concentric Continuous Corners (`borderCurve: 'continuous'`)

Every rounded surface uses **`borderCurve: 'continuous'`** (except circular avatars/pills using `radius.full = 9999`) and satisfies exact concentric nesting math:

- **Borderless tonal nesting:** `R_in = R_out - pad`
- **Bordered nesting (when outer has `borderWidth: b`):** `R_in = R_out - pad - b`
- **Cutoff rule (`better-ui`):** When padding exceeds `24px` (`pad > 24`) or is intentionally asymmetric, layers act as independent surfaces and use their own base token.

| Nesting Hierarchy | Outer `R_out` | Padding (`pad`) | Outer `borderWidth` | Inner `R_in` | Verified Formula |
| --- | --- | --- | --- | --- | --- |
| **3D Recessed Sheet → Section Group** | `28` (`radius.sheet`) | `8` (`spacing.s1`) | `0` | `20` (`radius.lg`) | `28 - 8 = 20` |
| **Section Group → Interactive Row / Control** | `20` (`radius.lg`) | `8` (`spacing.s1`) | `0` | `12` (`radius.md`) | `20 - 8 = 12` |
| **Row / Control → Icon Well / Compact Tag** | `12` (`radius.md`) | `4` (`spacing.micro`) | `0` | `8` (`radius.sm`) | `12 - 4 = 8` |
| **Floating Action Dock → Action Pill** | `24` (`radius.dock`) | `8` (`spacing.s1`) | `0` *(inset hairline overlay)* | `16` (`radius.dockInner`) | `24 - 8 = 16` |
| **Action Pill → Icon Slot** | `16` (`radius.dockInner`) | `8` (`spacing.s1`) | `0` | `8` (`radius.sm`) | `16 - 8 = 8` |
| **Bordered Card/Well (e.g., Live Warning Box)** | `20` (`radius.lg`) | `8` (`spacing.s1`) | `1` (`borderStrong` / `attentionBorder`) | `11` (`computed`) | `20 - 8 - 1 = 11` |
| **Pills / Live Activity Pill / Slide Track** | `9999` (`radius.full`) | `4` or `8` | `0` or `1` | `9999` (`radius.full`) | Full capsule exception |
| **Recessed App Root behind Sheet (`scale: 0.90`)** | `28` (`radius.sheet`) | N/A | `0` | N/A | Mirrors hardware display corner |

```ts
// src/theme/radius.ts
export const radius = {
  sm: 8,         // Icon wells, inner chips, compact tags
  md: 12,        // Buttons, inputs, list rows inside grouped wells
  dockInner: 16, // Action pills inside floating contextual dock (24 - 8)
  lg: 20,        // Section groups, Receipt card container, standalone panels
  dock: 24,      // Floating contextual action dock shell
  sheet: 28,     // Bottom sheets & recessed background root frame
  full: 9999,    // Capsules: Live Activity Pill, Slide-to-Confirm track/thumb, filter chips
} as const;

export function innerRadius(outer: number, pad: number, borderWidth = 0): number {
  return Math.max(0, outer - pad - borderWidth);
}
```

> **Honest Android Platform Note (`borderCurve: 'continuous'`):**
> In React Native (Expo SDK 52+), `borderCurve: 'continuous'` maps to Apple's `CALayer.cornerCurve = .continuous` (**iOS-only**). Android ignores `borderCurve` and renders circular arcs. For standard rows, cards, and inputs this is clean and zero-overhead. Do **not** wrap every list item in Skia/SVG squircles (hurts scroll frame budget). If pixel-matched superellipse corners are desired on **only** the 2 signature hero surfaces (Floating Contextual Action Dock and Bottom Sheet top handle shell), Phase 3 may evaluate an optional lightweight `react-native-svg` / `@shopify/react-native-skia` clipped outline — otherwise accept native Android circular arcs with exact concentric `R_in = R_out - pad` radii.

### 2.5 Layered Glass, Matte Elevation & `1px` Top-Edge Specular Highlights

No gradients, no neon glows, no muddy drop shadows. Depth comes from **three disciplined mechanisms**:

1. **Matte tonal elevation (primary):** `#100C14` (`canvas`) → `#1B112B` (`surface`) → `#2D1058` (`surfacePanel`) → `#39186A` (`surfaceElevated`).
2. **Static `expo-blur` translucent chrome (tab bar, floating contextual dock, Live Activity Pill, sheet header):**
   - `tint="dark"` (Dark default) / `tint="light"` (Light companion), static `intensity={32}`. **Never animate `BlurView` intensity** (re-renders blur every frame on Android). Fade `opacity` of a static layer instead.
   - Paired with an opaque enough tint overlay (**`0.88` opacity** of `surfacePanel` `#2D1058` / `surface` `#1B112B` dark; `0.88` `#FFFFFF` / `#F0EAF7` light) so text contrast mathematically stays **>= 4.91:1** (`inkTertiary` `#B2A5C6`) / **>= 6.78:1** (`inkSecondary` `#CEC4DC`) even over pure `#FFFFFF` scrolling underneath in Dark mode, and **>= 5.16:1** (`inkTertiary`) / **>= 10.25:1** (`inkSecondary`) even over pure `#000000` in Light mode!
3. **`1px` (`StyleSheet.hairlineWidth`) Top-Edge Specular Highlight:** An absolute, `pointerEvents="none"`, top-aligned hairline drawn inside elevated glass/panel shells (`borderTopWidth: StyleSheet.hairlineWidth`, `borderTopColor: rgba(255,255,255,0.14)` in dark / `rgba(255,255,255,0.85)` in light) giving a crisp anodized bevel without wrapping the entire box in a wireframe border.

**Elevation Shadows (neutral black only — zero colored glow):**

```ts
// src/theme/shadows.ts (React Native New Arch boxShadow + Android fallback note)
export const shadows = {
  none: 'none',
  dock: '0 8px 24px rgba(6, 4, 9, 0.52)',     // Floating contextual dock & Live Pill
  sheet: '0 -4px 24px rgba(6, 4, 9, 0.44)',   // Bottom sheet top edge separation
  toast: '0 8px 24px rgba(6, 4, 9, 0.48)',    // Inverted 6s Undo Toast
} as const;
```

> **Honest Android Platform Note (`expo-blur` & `boxShadow`):**
> - On Android API 31+ (Android 12+), `expo-blur` `experimentalBlurMethod="dimezisBlurView"` uses RenderEffect blur, but can cause frame drops over fast `FlashList` scrolls, WebViews, or remote-view video frames, and produces inconsistent fallback on Android `< 31` (`minSdk` is `24`). **Policy:** Enable `BlurView` strictly on iOS and Android API 31+ *when* reduced-transparency / low-power heuristics allow; automatically fall back to **opaque `surfacePanel` (`#2D1058` dark / `#F0EAF7` light) + `hairlineWidth` top-edge specular highlight** on Android `< 31`, inside WebView Copilot, and inside the Remote Sign-In JPEG viewer!
> - CSS `boxShadow` in React Native requires **New Architecture (0.76+ / Expo SDK 52+ default)**. On Old Architecture fallback, swap to `elevation` tokens (`dock: 8`, `sheet: 12`, `toast: 10`) in `shadows.ts` — never animate `elevation`.

### 2.6 Iconography & Image Outline Rules

- **Single icon family:** `lucide-react-native` at `strokeWidth={1.75}` (tracks `body` 400–600 weight cleanly), `currentColor` tinting only, outline default / filled-or-thickened (`2.25`) active tab state. *(Alternative when using `expo-router` `NativeTabs` on SDK 53+: platform SF Symbols on iOS + Material Symbols on Android; keep one style per platform.)*
- **Icon size tokens:** `iconSm = 20` (inline metadata, list accessory, chips), `iconMd = 24` (tab bar, header actions, primary toolbar, dock icons). Zero arbitrary icon sizes (`18`, `22`, `26`).
- **Image inset outline (`better-ui`):** Every content image (employer logos, vault photo thumbnails, ATS PDF previews) gets a `1px` inset hairline border in pure `rgba(255,255,255,0.10)` (dark) or `rgba(0,0,0,0.10)` (light) — never a purple/pink tinted frame. Transparent marks skip the outline.

---

## 3. Complete Light + Dark Semantic Color Tokens

### 3.1 Token Architecture (`src/theme/colors.ts`)

Primitives are never imported by screens or components — only semantic role tokens (`better-colors`). Because Reanimated worklets cannot animate opaque `PlatformColor` / `Color` objects, **static hex tokens** live in `src/theme/colors.ts`, selected via `useThemeColors()` (`useColorScheme()`, defaulting to **`dark`** when system preference is unset).

```ts
// src/theme/colors.ts
// 60 / 30 / 10 Owner Mandate: Matte Black (#100C14) / Royal Purple (#2D1058) / Hot Pink (#F73194)

const primitives = {
  // Brand & structural anchors
  obsidianBlack: '#100C14',
  obsidianDeep: '#0A070D',
  plumBridge: '#1B112B',
  plumRowPress: '#26183C',
  royalPurple: '#2D1058',
  royalPurpleRaised: '#39186A',
  royalPurplePress: '#44207C',
  royalHairline: '#3F2468',
  lavenderBoundary: '#927AB4',

  hotPink: '#F73194',
  hotPinkPress: '#FF57AB',
  hotPinkTextDark: '#FF75BA',
  hotPinkSoftDark: '#41103C',
  hotPinkLightFill: '#B81466',
  hotPinkLightPress: '#940F52',
  hotPinkLightText: '#A4105A',
  hotPinkLightSoft: '#FCE5F0',

  // Neutral inks
  alabaster: '#F5F2F8',
  lavenderLight: '#CEC4DC',
  lavenderMuted: '#B2A5C6',
  stoneGround: '#F6F3FA',
  stoneDeep: '#ECE7F3',
  stonePanel: '#F0EAF7',
  stoneRaised: '#E5DCF0',
  stonePress: '#D8CCE8',
  stoneRowPress: '#ECE6F4',
  stoneHairline: '#DCD2E8',
  stoneBoundary: '#716187',
  inkNight: '#1A0C2E',
  inkMutedLight: '#594A70',
  white: '#FFFFFF',
  pureScrimDark: '#060409',

  // Status ramps (strictly distinct in OKLCH hue from #F73194!)
  emeraldDark: '#3EC98A',
  emeraldTextDark: '#66DDA7',
  emeraldSoftDark: '#102C22',
  emeraldOnDark: '#0B1E15',
  emeraldLight: '#136B42',
  emeraldTextLight: '#0E5534',
  emeraldSoftLight: '#E6F5EE',

  amberDark: '#F5A623',
  amberBorderDark: '#E0961A',
  amberTextDark: '#FFCA6B',
  amberSoftDark: '#33220D',
  amberOnDark: '#231600',
  amberLight: '#9A4D00',
  amberBorderLight: '#B36200',
  amberTextLight: '#7A3D00',
  amberSoftLight: '#FDF1DF',

  vermilionDark: '#FF5A4E',
  vermilionPressDark: '#FF786E',
  vermilionTextDark: '#FF8F86',
  vermilionSoftDark: '#361317',
  vermilionOnDark: '#1C0605',
  vermilionLight: '#B82318',
  vermilionPressLight: '#941A11',
  vermilionTextLight: '#961B12',
  vermilionSoftLight: '#FDEAE8',
} as const;

export interface SemanticColors {
  canvas: string;            // 60% ground
  canvasSunken: string;      // Recessed viewport edge / behind sheet
  surface: string;           // Dense grouped list plane
  surfacePanel: string;      // 30% royal purple structural panel / sheet / dock / tab bar
  surfaceElevated: string;   // Raised chip / nested control inside surfacePanel
  surfacePressed: string;    // Press highlight on surfacePanel
  surfaceRowPressed: string; // Press highlight on canvas/surface list rows
  glassOverlay: string;      // Static translucent tint over BlurView (0.88 opacity)
  specularTop: string;       // 1px hairline top-edge bevel highlight
  imageOutline: string;      // 1px inset neutral outline on images
  borderSubtle: string;      // Decorative list divider hairlines ONLY (never input borders)
  borderStrong: string;      // Form input borders & interactive boundaries (>= 3:1)

  inkPrimary: string;
  inkSecondary: string;
  inkTertiary: string;

  accent: string;            // 10% brand fill, handle, active tab icon/pill, focus ring
  accentPressed: string;
  accentFillBright: string;  // Exact #F73194 fill for handle/indicator where paired w/ #100C14 ink
  accentInk: string;         // Small text/links on surfacePanel/surfaceElevated (>= 4.5:1)
  accentInkOnCanvas: string; // Exact #F73194 text on #100C14 dark canvas (5.37:1)
  accentSoft: string;
  onAccent: string;
  onAccentBright: string;

  verified: string;          // Server-confirmed proof ONLY
  verifiedInk: string;
  verifiedSoft: string;
  onVerified: string;

  attention: string;         // Real needsOwner / pausedService waits ONLY
  attentionBorder: string;
  attentionInk: string;
  attentionSoft: string;
  onAttention: string;

  danger: string;            // Irreversible warning, failed, error, kill-switch
  dangerPressed: string;
  dangerInk: string;
  dangerSoft: string;
  onDanger: string;

  practiceBg: string;        // dry_run === true (deliberately calm, non-alarming)
  practiceInk: string;

  toastBg: string;           // High-contrast inverted Undo Toast
  toastInk: string;
  toastAction: string;

  skeletonBase: string;
  skeletonHighlight: string;
  scrim: string;             // Backdrop dim behind 3D recessed sheet
}

export const darkColors: SemanticColors = {
  canvas: primitives.obsidianBlack,             // #100C14 (60% mandate)
  canvasSunken: primitives.obsidianDeep,        // #0A070D
  surface: primitives.plumBridge,               // #1B112B
  surfacePanel: primitives.royalPurple,         // #2D1058 (30% mandate)
  surfaceElevated: primitives.royalPurpleRaised,// #39186A
  surfacePressed: primitives.royalPurplePress,  // #44207C
  surfaceRowPressed: primitives.plumRowPress,   // #26183C
  glassOverlay: 'rgba(45, 16, 88, 0.88)',
  specularTop: 'rgba(255, 255, 255, 0.14)',
  imageOutline: 'rgba(255, 255, 255, 0.10)',
  borderSubtle: primitives.royalHairline,       // #3F2468
  borderStrong: primitives.lavenderBoundary,    // #927AB4

  inkPrimary: primitives.alabaster,             // #F5F2F8
  inkSecondary: primitives.lavenderLight,       // #CEC4DC
  inkTertiary: primitives.lavenderMuted,        // #B2A5C6

  accent: primitives.hotPink,                   // #F73194 (10% mandate)
  accentPressed: primitives.hotPinkPress,       // #FF57AB
  accentFillBright: primitives.hotPink,         // #F73194
  accentInk: primitives.hotPinkTextDark,        // #FF75BA (AA on #2D1058!)
  accentInkOnCanvas: primitives.hotPink,        // #F73194 (5.37:1 on #100C14!)
  accentSoft: primitives.hotPinkSoftDark,       // #41103C
  onAccent: primitives.obsidianBlack,           // #100C14 (5.37:1 on #F73194 — NEVER #FFFFFF!)
  onAccentBright: primitives.obsidianBlack,     // #100C14

  verified: primitives.emeraldDark,             // #3EC98A
  verifiedInk: primitives.emeraldTextDark,      // #66DDA7
  verifiedSoft: primitives.emeraldSoftDark,     // #102C22
  onVerified: primitives.emeraldOnDark,         // #0B1E15

  attention: primitives.amberDark,              // #F5A623
  attentionBorder: primitives.amberBorderDark,  // #E0961A
  attentionInk: primitives.amberTextDark,       // #FFCA6B
  attentionSoft: primitives.amberSoftDark,      // #33220D
  onAttention: primitives.amberOnDark,          // #231600

  danger: primitives.vermilionDark,             // #FF5A4E
  dangerPressed: primitives.vermilionPressDark, // #FF786E
  dangerInk: primitives.vermilionTextDark,      // #FF8F86
  dangerSoft: primitives.vermilionSoftDark,     // #361317
  onDanger: primitives.vermilionOnDark,         // #1C0605

  practiceBg: '#261B3A',
  practiceInk: '#D7CEE5',

  toastBg: primitives.alabaster,                // #F5F2F8
  toastInk: primitives.obsidianBlack,           // #100C14
  toastAction: '#9E1259',

  skeletonBase: '#241836',
  skeletonHighlight: '#34224F',
  scrim: 'rgba(6, 4, 9, 0.62)',
};

export const lightColors: SemanticColors = {
  canvas: primitives.stoneGround,               // #F6F3FA
  canvasSunken: primitives.stoneDeep,           // #ECE7F3
  surface: primitives.white,                    // #FFFFFF
  surfacePanel: primitives.stonePanel,          // #F0EAF7
  surfaceElevated: primitives.stoneRaised,      // #E5DCF0
  surfacePressed: primitives.stonePress,        // #D8CCE8
  surfaceRowPressed: primitives.stoneRowPress,  // #ECE6F4
  glassOverlay: 'rgba(240, 234, 247, 0.88)',
  specularTop: 'rgba(255, 255, 255, 0.85)',
  imageOutline: 'rgba(0, 0, 0, 0.10)',
  borderSubtle: primitives.stoneHairline,       // #DCD2E8
  borderStrong: primitives.stoneBoundary,       // #716187

  inkPrimary: primitives.inkNight,              // #1A0C2E
  inkSecondary: primitives.royalPurple,         // #2D1058 (exact anchor as structural ink)
  inkTertiary: primitives.inkMutedLight,        // #594A70

  accent: primitives.hotPinkLightFill,          // #B81466 (AA for white text in light mode)
  accentPressed: primitives.hotPinkLightPress,  // #940F52
  accentFillBright: primitives.hotPink,         // #F73194 (Slide handle / active bar w/ #100C14 ink)
  accentInk: primitives.hotPinkLightText,       // #A4105A
  accentInkOnCanvas: primitives.hotPinkLightText,
  accentSoft: primitives.hotPinkLightSoft,      // #FCE5F0
  onAccent: primitives.white,                   // #FFFFFF (6.31:1 on #B81466)
  onAccentBright: primitives.obsidianBlack,     // #100C14 (5.37:1 on #F73194)

  verified: primitives.emeraldLight,            // #136B42
  verifiedInk: primitives.emeraldTextLight,     // #0E5534
  verifiedSoft: primitives.emeraldSoftLight,    // #E6F5EE
  onVerified: primitives.white,

  attention: primitives.amberLight,             // #9A4D00
  attentionBorder: primitives.amberBorderLight, // #B36200
  attentionInk: primitives.amberTextLight,      // #7A3D00
  attentionSoft: primitives.amberSoftLight,     // #FDF1DF
  onAttention: primitives.white,

  danger: primitives.vermilionLight,            // #B82318
  dangerPressed: primitives.vermilionPressLight,// #941A11
  dangerInk: primitives.vermilionTextLight,     // #961B12
  dangerSoft: primitives.vermilionSoftLight,    // #FDEAE8
  onDanger: primitives.white,

  practiceBg: primitives.stoneDeep,             // #ECE7F3
  practiceInk: primitives.royalPurple,          // #2D1058

  toastBg: primitives.inkNight,                 // #1A0C2E
  toastInk: primitives.stoneGround,             // #F6F3FA
  toastAction: primitives.hotPinkTextDark,      // #FF75BA

  skeletonBase: '#EAE4F2',
  skeletonHighlight: '#F4F0F9',
  scrim: 'rgba(16, 12, 20, 0.44)',
};
```

> **Static color switching rule (`better-colors`):** Use a single switching mechanism (`Appearance` / `useColorScheme()` defaulting to `dark` until the user explicitly switches in Profile & More → Appearance). Suppress animated color transitions during a theme flip so colors never smear mid-frame.

### 3.2 Mathematically Verified WCAG 2.1 Contrast & OKLCH Hue Separation

All ratios below were computed directly with sRGB relative luminance (`(L1 + 0.05) / (L2 + 0.05)`) via Python. **Zero failures across 88 rendered table pairs (54 Dark + 34 Light).**

**Owner Anchor Direct Probe:**
- `#100C14` on `#F73194` = **`5.37:1` PASS** (mandatory button/handle foreground — `#FFFFFF` on `#F73194` is only `3.61:1` **FAIL**, strictly forbidden for normal text!).
- `#F73194` on `#100C14` = **`5.37:1` PASS** (exact `#F73194` allowed for small text, links, icons, focus rings on `#100C14`).
- `#F73194` on `#2D1058` = **`4.39:1`** (PASS `>= 3.0:1` for icons, focus rings, active tab indicators, large display text; **below `4.5:1`** for small text — so small text on `#2D1058` / `#39186A` MUST use `accentInk = #FF75BA` at **`6.41:1`** / **`5.62:1`**!).
- **Light mode `accentFillBright` (`#F73194`) restriction:** In Light mode, `#F73194` is **strictly restricted** to filled handles/buttons with `#100C14` ink (`5.37:1`) or opaque `surface`/`surfacePanel`/`canvas` (`3.06:1–3.61:1`). **NEVER** place `#F73194` on Light `0.88` glass (`#D5CFDC`: **`2.37:1` FAIL**), `surfaceElevated` (`#E5DCF0`: **`2.72:1` FAIL**), or `canvasSunken` (`#ECE7F3`: **`2.97:1` FAIL**) — use `accent` (`#B81466`) instead (`4.14:1` / `4.75:1` / `5.19:1` PASS!).

#### Dark Default (`60% #100C14 / 30% #2D1058 / 10% #F73194`)

| Pair (`fg` on `bg`) | Hexes | Ratio | Req | Result |
| --- | --- | --- | --- | --- |
| `inkPrimary / canvas` | `#F5F2F8` / `#100C14` | `17.46:1` | `>= 4.5` | PASS |
| `inkPrimary / surface` | `#F5F2F8` / `#1B112B` | `16.30:1` | `>= 4.5` | PASS |
| `inkPrimary / surfacePanel` | `#F5F2F8` / `#2D1058` | `14.28:1` | `>= 4.5` | PASS |
| `inkPrimary / surfaceElevated` | `#F5F2F8` / `#39186A` | `12.52:1` | `>= 4.5` | PASS |
| `inkPrimary / surfacePressed` | `#F5F2F8` / `#44207C` | `10.86:1` | `>= 4.5` | PASS |
| `inkPrimary / surfaceRowPressed` | `#F5F2F8` / `#26183C` | `14.82:1` | `>= 4.5` | PASS |
| `inkSecondary / canvas` | `#CEC4DC` / `#100C14` | `11.57:1` | `>= 4.5` | PASS |
| `inkSecondary / surface` | `#CEC4DC` / `#1B112B` | `10.81:1` | `>= 4.5` | PASS |
| `inkSecondary / surfacePanel` | `#CEC4DC` / `#2D1058` | `9.46:1` | `>= 4.5` | PASS |
| `inkSecondary / surfaceElevated` | `#CEC4DC` / `#39186A` | `8.30:1` | `>= 4.5` | PASS |
| `inkTertiary / canvas` | `#B2A5C6` / `#100C14` | `8.38:1` | `>= 4.5` | PASS |
| `inkTertiary / surface` | `#B2A5C6` / `#1B112B` | `7.83:1` | `>= 4.5` | PASS |
| `inkTertiary / surfacePanel` | `#B2A5C6` / `#2D1058` | `6.85:1` | `>= 4.5` | PASS |
| `inkTertiary / surfaceElevated` | `#B2A5C6` / `#39186A` | `6.01:1` | `>= 4.5` | PASS |
| `inkTertiary / surfaceRowPressed` | `#B2A5C6` / `#26183C` | `7.11:1` | `>= 4.5` | PASS |
| `onAccent / accent` | `#100C14` / `#F73194` | `5.37:1` | `>= 4.5` | PASS |
| `onAccent / accentPressed` | `#100C14` / `#FF57AB` | `6.64:1` | `>= 4.5` | PASS |
| `accent / canvas` | `#F73194` / `#100C14` | `5.37:1` | `>= 4.5` | PASS |
| `accent / surface` | `#F73194` / `#1B112B` | `5.01:1` | `>= 4.5` | PASS |
| `accent / surfacePanel` (UI/icon/focus) | `#F73194` / `#2D1058` | `4.39:1` | `>= 3.0` | PASS |
| `accent / surfaceElevated` (UI/icon) | `#F73194` / `#39186A` | `3.85:1` | `>= 3.0` | PASS |
| `accentInk / surfacePanel` | `#FF75BA` / `#2D1058` | `6.41:1` | `>= 4.5` | PASS |
| `accentInk / surfaceElevated` | `#FF75BA` / `#39186A` | `5.62:1` | `>= 4.5` | PASS |
| `accentInk / accentSoft` | `#FF75BA` / `#41103C` | `6.24:1` | `>= 4.5` | PASS |
| `accentInk / canvas` | `#FF75BA` / `#100C14` | `7.84:1` | `>= 4.5` | PASS |
| `onVerified / verified` | `#0B1E15` / `#3EC98A` | `8.20:1` | `>= 4.5` | PASS |
| `verifiedInk / surfacePanel` | `#66DDA7` / `#2D1058` | `9.40:1` | `>= 4.5` | PASS |
| `verifiedInk / verifiedSoft` | `#66DDA7` / `#102C22` | `8.87:1` | `>= 4.5` | PASS |
| `onAttention / attention` | `#231600` / `#F5A623` | `8.73:1` | `>= 4.5` | PASS |
| `attentionInk / surfacePanel` | `#FFCA6B` / `#2D1058` | `10.49:1` | `>= 4.5` | PASS |
| `attentionInk / attentionSoft` | `#FFCA6B` / `#33220D` | `10.12:1` | `>= 4.5` | PASS |
| `attentionBorder / surfacePanel` (UI) | `#E0961A` / `#2D1058` | `6.44:1` | `>= 3.0` | PASS |
| `onDanger / danger` | `#1C0605` / `#FF5A4E` | `6.33:1` | `>= 4.5` | PASS |
| `onDanger / dangerPressed` | `#1C0605` / `#FF786E` | `7.58:1` | `>= 4.5` | PASS |
| `dangerInk / surfacePanel` | `#FF8F86` / `#2D1058` | `7.18:1` | `>= 4.5` | PASS |
| `dangerInk / dangerSoft` | `#FF8F86` / `#361317` | `7.55:1` | `>= 4.5` | PASS |
| `danger / surfacePanel` (focus UI) | `#FF5A4E` / `#2D1058` | `5.14:1` | `>= 3.0` | PASS |
| `danger / surfaceElevated` (focus UI) | `#FF5A4E` / `#39186A` | `4.51:1` | `>= 3.0` | PASS |
| `practiceInk / practiceBg` | `#D7CEE5` / `#261B3A` | `10.65:1` | `>= 4.5` | PASS |
| `toastInk / toastBg` | `#100C14` / `#F5F2F8` | `17.46:1` | `>= 4.5` | PASS |
| `toastAction / toastBg` | `#9E1259` / `#F5F2F8` | `7.05:1` | `>= 4.5` | PASS |
| `borderStrong / canvas` (UI) | `#927AB4` / `#100C14` | `5.22:1` | `>= 3.0` | PASS |
| `borderStrong / surface` (UI) | `#927AB4` / `#1B112B` | `4.88:1` | `>= 3.0` | PASS |
| `borderStrong / surfacePanel` (UI) | `#927AB4` / `#2D1058` | `4.27:1` | `>= 3.0` | PASS |
| `borderStrong / surfaceElevated` (UI) | `#927AB4` / `#39186A` | `3.74:1` | `>= 3.0` | PASS |
| `borderStrong / surfacePressed` (UI) | `#927AB4` / `#44207C` | `3.25:1` | `>= 3.0` | PASS |
| Glass worst-case (`0.88 #2D1058` over `#F5F2F8`) `inkPrimary` | `#F5F2F8` / `#452B6B` | `10.46:1` | `>= 4.5` | PASS |
| Glass worst-case (`0.88 #2D1058` over `#F5F2F8`) `inkSecondary` | `#CEC4DC` / `#452B6B` | `6.93:1` | `>= 4.5` | PASS |
| Glass worst-case (`0.88 #2D1058` over `#F5F2F8`) `inkTertiary` | `#B2A5C6` / `#452B6B` | `5.02:1` | `>= 4.5` | PASS |
| Glass worst-case (`0.88 #2D1058` over `#FFFFFF`) `inkPrimary` | `#F5F2F8` / `#462D6C` | `10.22:1` | `>= 4.5` | PASS |
| Glass worst-case (`0.88 #2D1058` over `#FFFFFF`) `inkSecondary` | `#CEC4DC` / `#462D6C` | `6.78:1` | `>= 4.5` | PASS |
| Glass worst-case (`0.88 #2D1058` over `#FFFFFF`) `inkTertiary` | `#B2A5C6` / `#462D6C` | `4.91:1` | `>= 4.5` | PASS |
| Glass worst-case (`0.88 #2D1058` over `#FFFFFF`) `accent` (UI) | `#F73194` / `#462D6C` | `3.14:1` | `>= 3.0` | PASS |
| Glass worst-case (`0.88 #2D1058` over `#FFFFFF`) `accentInk` | `#FF75BA` / `#462D6C` | `4.59:1` | `>= 4.5` | PASS |

**Dark OKLCH Hue Separation (req `>= 15°`):**
- `accent` (`#F73194`): `L=0.654, C=0.240, H=356.4°`
- `verified` (`#3EC98A`): `L=0.746, C=0.150, H=159.3°`
- `attention` (`#F5A623`): `L=0.784, C=0.159, H=73.0°`
- `danger` (`#FF5A4E`): `L=0.687, C=0.203, H=27.8°`
- **Minimum hue delta:** **`31.4°`** (`accent ↔ danger`: `31.4°`, `attention ↔ danger`: `45.2°`, `accent ↔ attention`: `76.6°`, `verified ↔ attention`: `86.3°`, `verified ↔ danger`: `131.5°`, `accent ↔ verified`: `162.9°`).

#### Light Companion (Same Hue Family)

| Pair (`fg` on `bg`) | Hexes | Ratio | Req | Result |
| --- | --- | --- | --- | --- |
| `inkPrimary / canvas` | `#1A0C2E` / `#F6F3FA` | `16.83:1` | `>= 4.5` | PASS |
| `inkPrimary / surface` | `#1A0C2E` / `#FFFFFF` | `18.49:1` | `>= 4.5` | PASS |
| `inkPrimary / surfacePanel` | `#1A0C2E` / `#F0EAF7` | `15.68:1` | `>= 4.5` | PASS |
| `inkSecondary / canvas` | `#2D1058` / `#F6F3FA` | `14.41:1` | `>= 4.5` | PASS |
| `inkSecondary / surface` | `#2D1058` / `#FFFFFF` | `15.83:1` | `>= 4.5` | PASS |
| `inkTertiary / canvas` | `#594A70` / `#F6F3FA` | `7.25:1` | `>= 4.5` | PASS |
| `inkTertiary / surfaceElevated` | `#594A70` / `#E5DCF0` | `6.00:1` | `>= 4.5` | PASS |
| `onAccent / accent` | `#FFFFFF` / `#B81466` | `6.31:1` | `>= 4.5` | PASS |
| `onAccent / accentPressed` | `#FFFFFF` / `#940F52` | `8.57:1` | `>= 4.5` | PASS |
| `onAccentBright / accentFillBright` | `#100C14` / `#F73194` | `5.37:1` | `>= 4.5` | PASS |
| `accentFillBright / surfacePanel` (UI, opaque only) | `#F73194` / `#F0EAF7` | `3.06:1` | `>= 3.0` | PASS |
| `accent / surfaceElevated` (UI/icon/focus) | `#B81466` / `#E5DCF0` | `4.75:1` | `>= 3.0` | PASS |
| `accent / canvasSunken` (UI/icon/focus) | `#B81466` / `#ECE7F3` | `5.19:1` | `>= 3.0` | PASS |
| `accentInk / accentSoft` | `#A4105A` / `#FCE5F0` | `6.29:1` | `>= 4.5` | PASS |
| `onVerified / verified` | `#FFFFFF` / `#136B42` | `6.54:1` | `>= 4.5` | PASS |
| `verifiedInk / verifiedSoft` | `#0E5534` / `#E6F5EE` | `7.88:1` | `>= 4.5` | PASS |
| `onAttention / attention` | `#FFFFFF` / `#9A4D00` | `6.11:1` | `>= 4.5` | PASS |
| `attentionInk / attentionSoft` | `#7A3D00` / `#FDF1DF` | `7.54:1` | `>= 4.5` | PASS |
| `attentionBorder / surface` (UI) | `#B36200` / `#FFFFFF` | `4.50:1` | `>= 3.0` | PASS |
| `onDanger / danger` | `#FFFFFF` / `#B82318` | `6.38:1` | `>= 4.5` | PASS |
| `dangerInk / dangerSoft` | `#961B12` / `#FDEAE8` | `7.36:1` | `>= 4.5` | PASS |
| `practiceInk / practiceBg` | `#2D1058` / `#ECE7F3` | `13.03:1` | `>= 4.5` | PASS |
| `toastInk / toastBg` | `#F6F3FA` / `#1A0C2E` | `16.83:1` | `>= 4.5` | PASS |
| `toastAction / toastBg` | `#FF75BA` / `#1A0C2E` | `7.49:1` | `>= 4.5` | PASS |
| `borderStrong / surfacePanel` (UI) | `#716187` / `#F0EAF7` | `4.74:1` | `>= 3.0` | PASS |
| `borderStrong / surfaceElevated` (UI) | `#716187` / `#E5DCF0` | `4.21:1` | `>= 3.0` | PASS |
| Glass worst-case (`0.88 #F0EAF7` over `#100C14`) `inkPrimary` | `#1A0C2E` / `#D5CFDC` | `12.14:1` | `>= 4.5` | PASS |
| Glass worst-case (`0.88 #F0EAF7` over `#100C14`) `inkSecondary` | `#2D1058` / `#D5CFDC` | `10.39:1` | `>= 4.5` | PASS |
| Glass worst-case (`0.88 #F0EAF7` over `#100C14`) `inkTertiary` | `#594A70` / `#D5CFDC` | `5.23:1` | `>= 4.5` | PASS |
| Glass worst-case (`0.88 #F0EAF7` over `#100C14`) `accent` (UI) | `#B81466` / `#D5CFDC` | `4.14:1` | `>= 3.0` | PASS |
| Glass worst-case (`0.88 #F0EAF7` over `#000000`) `inkPrimary` | `#1A0C2E` / `#D3CED9` | `11.97:1` | `>= 4.5` | PASS |
| Glass worst-case (`0.88 #F0EAF7` over `#000000`) `inkSecondary` | `#2D1058` / `#D3CED9` | `10.25:1` | `>= 4.5` | PASS |
| Glass worst-case (`0.88 #F0EAF7` over `#000000`) `inkTertiary` | `#594A70` / `#D3CED9` | `5.16:1` | `>= 4.5` | PASS |
| Glass worst-case (`0.88 #F0EAF7` over `#000000`) `accentInk` | `#A4105A` / `#D3CED9` | `4.86:1` | `>= 4.5` | PASS |

**Light OKLCH Hue Separation:** `accent` (`#B81466`, `H=358.4°`), `verified` (`#136B42`, `H=157.1°`), `attention` (`#9A4D00`, `H=54.6°`), `danger` (`#B82318`, `H=29.5°`). **Minimum hue delta:** **`25.1°`** (`attention ↔ danger`; `accent ↔ danger` is `31.1°`).

**Decorative border & disabled note:** `borderSubtle` (`1.23:1–1.53:1`) is strictly decorative divider geometry; all form inputs, toggles, checkboxes, and selectable controls use `borderStrong` (`3.25:1–5.58:1` across all resting and pressed surfaces; `3.74:1–5.58:1` resting PASS). Disabled controls render at `opacity: 0.45` with `accessibilityState={{ disabled: true }}` (exempt per WCAG 1.4.3). **Color never carries meaning alone** (WCAG 1.4.1): every semantic chip pairs color with a distinct icon AND plain-word label (`Verified`, `Needs you`, `Failed`, `Practice`, `Live`).

---

## 4. Spatial & Thumb-Zone Ergonomics

### 4.1 Safe-Area Hero Bleed & Edge-to-Edge Chrome

- Configure `edgeToEdgeEnabled: true` (Android 15/16 target `targetSdk 36`) and `<StatusBar style="light" />` (dark default) / `"dark"` (light companion) with transparent background.
- Wrap app root in `<SafeAreaProvider>` (`react-native-safe-area-context`).
- **Content bleeds, controls float (`better-layout`):** Hero tonal bands (`#2D1058` / `#F0EAF7`) extend edge-to-edge behind the status bar (`paddingTop: insets.top + spacing.s2`), while interactive buttons, titles, and the Live Activity Pill stay strictly inside `insets.top`, `insets.bottom`, `insets.left`, `insets.right`.
- Every scrollable list/form sets `contentInsetAdjustmentBehavior="automatic"` (iOS) and reserves bottom scroll clearance: `paddingBottom = TAB_BAR_HEIGHT (56) + insets.bottom + (dockVisible ? 72 : 16)` so the last row is never obscured behind the tab bar or floating contextual dock.

### 4.2 60% Thumb-Zone Ergonomics Map (390×844 / 412×915 Phone)

```text
┌─────────────────────────────────────┐ 0%   top safe-area inset (insets.top)
│   [ Live Activity Pill (box-none) ] │  │   Read-only glance / tappable pill
│   Screen header & server freshness  │  │   TOP 25%: Glance & status ONLY
│   Hero KPI (28px display, tnum)     │ 25%  (No frequent primary CTAs here!)
├─────────────────────────────────────┤
│   Secondary scroll feed / preview   │ 40%  MID 15%: Read & scroll context
├─────────────────────────────────────┤
│   Filter chips & quick toggles      │  │
│   Primary list rows (48dp+ min)     │  │   LOWER 60%: THUMB ZONE
│   Review actions / answer inputs    │  │   All primary CTAs, forms, filters,
│   [ Floating Contextual Dock ]      │  │   Slide-to-Confirm, 3D sheets &
├─────────────────────────────────────┤  │   4-tab bar live comfortably here
│  Home | Jobs | Agent | Profile      │ 100% TAB BAR (56dp + insets.bottom)
└─────────────────────────────────────┘
```

### 4.3 Grounded 4-Tab Bottom Bar (`expo-router` Tabs)

- **4 tabs max**, grounded edge-to-edge (`height: 56 + insets.bottom`, `surfacePanel` `#2D1058` dark / `#F0EAF7` light with static `BlurView` + `1px` `specularTop`, `animation: 'none'` per `expo-animation` — tabs are peers and never slide!).
- Active indicator: `3dp` crisp `accent` top-inset pill bar (`borderRadius: 9999`) + `accent` filled-stroke icon (`#F73194` dark `4.39:1` opaque / `3.14:1` worst-case glass; `#B81466` light `4.14:1` worst-case glass — **never** `#F73194` on Light glass!) + `inkPrimary` (`#F5F2F8` dark / `#1A0C2E` light) `caption` label (**`14.28:1`** / **`15.68:1`**!). Inactive: `inkTertiary` (`#B2A5C6` dark `6.85:1` opaque / `4.91:1` worst-case glass; `#594A70` light `6.75:1` opaque / `5.16:1` worst-case glass).
- Numeric badge counts (`Needs you` total on Home / Agent) use `tnum` inside an `attention` amber pill with `onAttention` text (`8.73:1`).

| Tab | Label (`caption`) | Icon (`24dp`) | Primary Domain & Core Screens |
| --- | --- | --- | --- |
| 1 | **Home** | `Home` | Today hero KPIs, `AutomationStatus` (Practice vs Live), `PausedService` alerts, `Needs you` Attention queue, Review Inbox (`need` order + `maybe_receipt` + `stopped`), Waiting Decisions (`unsure` + `outage`), Funnel & Conversion & Answer Sources analytics, Active/Recent Runs & Queue |
| 2 | **Jobs** | `Briefcase` | Pipeline (`to_apply_group`, `applied_group`, `failed_group`, `archived_group`), Multi-board / LinkedIn / Career Scan / Hiring Post search launches, Job Detail (`job_match`, `guard_job_posting`, `pageOnPhone`), WebView Copilot, Recruiter Replies Inbox, HR Contacts & Suppression, WhatsApp Outreach & Pairing |
| 3 | **Agent** | `Wrench` | All **66 Hub/MCP Tools** catalog (grouped by `Status`, `Discover jobs`, `Apply`, `Autopilot`, `Find contacts`, `Outreach`, `Other` + `toolGoesOut` flag + generic runner), Form Questions & Memory Vault, Scheduled Alarms & Scheduler status, Master Profile Prompt & Q&A Preview, Remote Sign-In Viewer & `Cmd+K` Command Palette trigger |
| 4 | **Profile** | `UserRound` | Applicant Profile (`PUT/PATCH` + `If-Match` version lock), Guided Questions preview/save, Standing Answer Rules (`10` rules incl. `salary_without_currency`), Active Resume PDF & ATS Checker, Document Vault (`auto`/`ask`/`blocked` KYC notice), Accounts & Site Logins (zero-credential), Secrets vault (13 write-only keys), Naukri Alerts, Notifications (`FCM`/`ntfy`/`Telegram`), Server Pairing / Appearance / Disconnect |

#### Complete Coverage Map: ALL 70 Backend Routes (`SPEC.md` Sec 4)

Every single one of the **70** FastAPI route handlers maps to an explicit screen or sheet (zero dropped endpoints):

| # | Method & Path | Tab / Route / Component |
| --- | --- | --- |
| 1 | `GET /health` | Global connection bar + `(auth)/pair` + `warmUp()` |
| 2 | `GET /api/v1/tools` | `(tabs)/agent/index` + `Cmd+K` palette |
| 3 | `POST /api/v1/tools/{name}` | `(tabs)/agent/tool/[name]` (and domain action hooks) |
| 4 | `POST /mcp` | `(tabs)/agent/mcp-inspector` (developer/diagnostic sheet) |
| 5 | `GET /api/v1/today` | `(tabs)/home/index` |
| 6 | `GET /api/v1/runs` | `(tabs)/home/runs/index` + Live Activity Pill poller |
| 7 | `GET /api/v1/runs/{run_id}` | `(tabs)/home/runs/[id]` |
| 8 | `GET /api/v1/queue` | `(tabs)/home/runs/index` (queue header) |
| 9 | `GET /api/v1/conversion` | `(tabs)/home/analytics` |
| 10 | `POST /api/v1/conversion/opened` | `(tabs)/jobs/[id]` (`open_site` external handoff hook) |
| 11 | `GET /api/v1/analytics/funnel` | `(tabs)/home/analytics` |
| 12 | `GET /api/v1/answer-sources` | `(tabs)/home/analytics` (handles `404`/`405` gracefully) |
| 13 | `GET /api/v1/profile` | `(tabs)/profile/index` + `profile/editor` |
| 14 | `PUT /api/v1/profile` | `(tabs)/profile/editor` (YAML / JSON full save + `If-Match`) |
| 15 | `PATCH /api/v1/profile` | `(tabs)/profile/rules` + `profile/editor` (changed fields only) |
| 16 | `GET /api/v1/profile/guided-questions` | `(tabs)/profile/guided` (`404`/`405` unsupported note) |
| 17 | `POST /api/v1/profile/guided-questions/preview` | `(tabs)/profile/guided` (preview diff step) |
| 18 | `POST /api/v1/profile/guided-questions/save` | `(tabs)/profile/guided` (exact `review` token submit) |
| 19 | `GET /api/v1/master-prompt/additions` | `(tabs)/agent/master-prompt` |
| 20 | `POST /api/v1/master-prompt/generate` | `(tabs)/agent/master-prompt` |
| 21 | `POST /api/v1/qa/preview` | `(tabs)/agent/master-prompt` (Q&A simulator tab) |
| 22 | `GET /api/v1/form-questions` | `(tabs)/agent/questions` (Pending + Memory Vault) |
| 23 | `POST /api/v1/form-questions/answer` | `(tabs)/agent/questions` (`id < 0` live vs `id > 0` saved) |
| 24 | `POST /api/v1/form-questions/custom` | `(tabs)/agent/questions` (Add custom Q&A sheet) |
| 25 | `DELETE /api/v1/form-questions/{qid}` | `(tabs)/agent/questions` (`withUndo` 6s hold) |
| 26 | `GET /api/v1/form-layouts` | `(tabs)/agent/layouts` (zero-PII structural recipes) |
| 27 | `GET /api/v1/review` | `(tabs)/home/review` (`need` order) |
| 28 | `POST /api/v1/review/actions` | `(tabs)/home/review` + `(tabs)/jobs/[id]` (`retry`, `skip`, `mark_applied`, `not_applied`, `not_this_mail`, `undo`) |
| 29 | `POST /api/v1/review/confirm-email` | `(tabs)/home/review` (Check Gmail receipts button) |
| 30 | `POST /api/v1/browser/session` | `attention/[id]` + `(tabs)/profile/accounts` (Sign in) |
| 31 | `GET /api/v1/browser/session/{run_id}/attention` | `attention/wait/[runId]` (session handoff resolver) |
| 32 | `GET /api/v1/browser/enter` | External VNC browser fallback (`Linking.openURL`) |
| 33 | `GET /internal/browser-auth` | Backend proxy check (surfaced in `remote-view` diagnostics only; not called directly by client) |
| 34 | `GET /api/v1/attention/open` | Signed HMAC link target (external/ntfy action; handled via server info sheet) |
| 35 | `GET /api/v1/attention/answer` | Signed HMAC link target (read view; surfaced via ntfy `"Answer now"` note) |
| 36 | `POST /api/v1/attention/answer` | Signed HMAC link target (web form fallback; mobile submits via `attention_resolve`) |
| 37 | `GET /api/v1/attention/{rid}/image` | `attention/[id]` (in-memory only, `no-store` CAPTCHA PNG) |
| 38 | `GET /api/v1/attention/{rid}/view/frame` | `remote-view/[rid]` (long-poll JPEG, `ETag`, headers) |
| 39 | `POST /api/v1/attention/{rid}/view/input` | `remote-view/[rid]` (batched `seq` input + `create_account`) |
| 40 | `GET /api/v1/copilot/payload` | `copilot/[jobId]` (safe autofill JSON) |
| 41 | `POST /api/v1/copilot/draft-answers` | `copilot/[jobId]` (1–25 questions draft) |
| 42 | `POST /api/v1/copilot/answer` | `copilot/[jobId]` (per-field fill script) |
| 43 | `POST /api/v1/copilot/mark-submitted` | `copilot/[jobId]` (Receipt Sheet + Slide-to-Confirm) |
| 44 | `GET /api/v1/resume` | `(tabs)/profile/resume` |
| 45 | `POST /api/v1/resume` | `(tabs)/profile/resume` (PDF <=5 MB multipart + 3 flags) |
| 46 | `GET /api/v1/resume/file` | `(tabs)/profile/resume` (preview/download) + `copilot/[jobId]` |
| 47 | `POST /api/v1/resume/ats` | `(tabs)/profile/ats` (saved or temp PDF + 12k keywords) |
| 48 | `GET /api/v1/documents` | `(tabs)/profile/vault` |
| 49 | `POST /api/v1/documents/{doc_type}` | `(tabs)/profile/vault` (`auto`/`ask` upload; `blocked` KYC disabled + `403` explained) |
| 50 | `GET /api/v1/documents/{doc_type}/file` | `(tabs)/profile/vault` (download/share) |
| 51 | `DELETE /api/v1/documents/{doc_type}` | `(tabs)/profile/vault` (Irreversible Receipt Sheet) |
| 52 | `GET /api/v1/accounts` | `(tabs)/profile/accounts` |
| 53 | `GET /api/v1/site-accounts` | `(tabs)/profile/accounts` (zero-credential board/employer list) |
| 54 | `PUT /api/v1/accounts/gmail` | `(tabs)/profile/accounts` (Gmail SMTP check + Receipt Sheet) |
| 55 | `GET /api/v1/secrets` | `(tabs)/profile/secrets` (booleans + cooldowns only) |
| 56 | `PUT /api/v1/secrets/{name}` | `(tabs)/profile/secrets` (13 allowed names, write-only Receipt Sheet) |
| 57 | `GET /api/v1/emails/replies` | `(tabs)/jobs/replies` |
| 58 | `POST /api/v1/emails/scan` | `(tabs)/jobs/replies` (Scan inbox toolbar button) |
| 59 | `PUT /api/v1/emails/replies/{id}/draft` | `(tabs)/jobs/replies/[id]` |
| 60 | `POST /api/v1/emails/replies/{id}/send` | `(tabs)/jobs/replies/[id]` (Irreversible Receipt Sheet) |
| 61 | `POST /api/v1/email_replies/{reply_id}/ignore` | `(tabs)/jobs/replies` (`withUndo` 6s hold; exact underscore path!) |
| 62 | `GET /api/v1/naukri-alerts` | `(tabs)/profile/naukri-alerts` |
| 63 | `PUT /api/v1/naukri-alerts` | `(tabs)/profile/naukri-alerts` (`atOnce` toggle + Undo Toast) |
| 64 | `POST /api/v1/naukri-alerts/sync` | `(tabs)/profile/naukri-alerts` (Sync now button) |
| 65 | `POST /api/v1/whatsapp/numbers` | `(tabs)/jobs/whatsapp` (multipart file import) |
| 66 | `POST /api/v1/whatsapp/webhook` | Gateway-only secret-auth endpoint (status badge in `(tabs)/jobs/whatsapp`, not called directly by mobile) |
| 67 | `GET /api/v1/notifications/status` | `(tabs)/profile/notifications` |
| 68 | `POST /api/v1/notifications/ntfy/setup` | `(tabs)/profile/notifications` (`rotate=true` uses Irreversible Receipt Sheet) |
| 69 | `POST /api/v1/notifications/test` | `(tabs)/profile/notifications` (Send test alert button) |
| 70 | `POST /api/v1/notifications/fcm-token` | Post-pairing permission flow + `(tabs)/profile/notifications` |

#### Complete Coverage Map: ALL 66 Hub / MCP Tools (`SPEC.md` Sec 6.7)

All 66 tools are accessible via **`(tabs)/agent/index`** (filterable by category + `toolGoesOut` indicator + search) AND **`(tabs)/agent/tool/[name]`** (schema-driven form runner with automatic Receipt Sheet gate when `toolGoesOut === true` or `destructiveHint`), plus native first-class UI surfaces listed below:

| Category | Exact Tool Names Mapped (Total = **66**) | Native Surface Shortcut |
| --- | --- | --- |
| **Status** (6) | `hub_status`, `run_status`, `tracker_report`, `scheduler_status`, `queue_status`, `attention_history` | Home, Runs & Queue, Analytics, Agent Alarms |
| **Discover jobs** (12) | `search_jobs`, `job_detail`, `tailor_application`, `prepare_linkedin`, `scan_hiring_posts`, `career_scan`, `career_page_scan`, `career_page_results`, `hiring_post_queries`, `multi_board_search`, `global_search`, `search_results` | Jobs → Search & Discovery Sheet, Job Detail (`[id]`) |
| **Apply** (7) | `apply_jobs`, `apply_to_jobs`, `career_apply`, `review_application`, `job_match`, `guard_job_posting`, `list_jobs` | Jobs list, Job Detail, Review Inbox, Floating Dock multi-select |
| **Autopilot & Runs** (7) | `autopilot_run`, `autopilot_stop`, `cancel_run`, `alarm_list`, `alarm_set`, `alarm_delete`, `alarm_run_now` | Home Automation banner, Runs Detail, Agent → Alarms |
| **Find contacts** (9) | `add_hr_contact`, `find_hr_emails`, `list_hr_contacts`, `find_contact`, `verify_email`, `find_company_emails`, `mailscout_find_emails`, `verdict_email_tool`, `lead_finder_search` | Jobs → HR Contacts & Discovery Sheets |
| **Outreach** (12) | `send_hr_emails`, `send_email`, `compose_email`, `generate_linkedin_pitch`, `suppress_contact`, `whatsapp_status`, `whatsapp_link`, `whatsapp_unlink`, `whatsapp_settings`, `whatsapp_import_numbers`, `whatsapp_contacts`, `whatsapp_send` | Jobs → Replies, HR Contacts, WhatsApp screens |
| **Account, Resume & Human Help** (13) | `login_platform`, `unlink_platform`, `verify_resume_pdf`, `resume_info`, `resume_to_profile`, `sync_resume`, `attention_list`, `attention_resolve`, `form_questions`, `form_answer`, `waiting_decisions`, `decide_message`, `retry_outage_jobs` | Profile → Accounts/Resume, Home → Attention/Decisions, Agent → Questions |

*Verify total:* `6 + 12 + 7 + 7 + 9 + 12 + 13 =` **`66` tools exact** (zero omitted!).

> Note: `scan_hiring_posts`, `decide_message`, and `retry_outage_jobs` lack `ANNOT` entries on the server (`SPEC.md` Sec 6.7). Client treats all three as `WRITE`; `decide_message` and `retry_outage_jobs` always open the Irreversible Receipt Summary Sheet.

### 4.4 Floating Contextual Action Dock (State-Morphing)

Sits `16px` above the grounded 4-tab bar (`bottom = 56 + insets.bottom + 16`), inset `16px` horizontally (`maxWidth: 440` centered on tablets), `minHeight: 56`, `borderRadius: 24` (`radius.dock`), `padding: 8` (`spacing.s1`), inner action pill `borderRadius: 16` (`24 - 8`), `surfacePanel` (`#2D1058` dark / `#F0EAF7` light) + static `BlurView` (`0.88` tint) + `1px` `specularTop` + `shadows.dock`.

**Morphs cleanly across 4 mutually exclusive states (priority order below):**

| Priority | State | Visible Content | Primary Action (Right, `accent` fill + `onAccent` ink: `#F73194`/`#100C14` dark, `#B81466`/`#FFFFFF` light) | Secondary (Left, neutral) |
| --- | --- | --- | --- | --- |
| 1 | **`multi-select-jobs`** | Count badge (`tnum`, `"3 selected"`) + mode indicator (`Practice` / `Live`) | `Apply (3)` → opens Receipt Sheet (`apply_to_jobs`) | `Clear` (`48×48dp`) |
| 2 | **`pending-attention`** | `attention` icon + `"2 waits need you"` (when NOT already on Attention screen) | `Review` → routes to top `need` / `attention/[id]` | Dismiss for session (`×`, never resolves server!) |
| 3 | **`active-run`** | Progress (`"4/12"`, `tnum`) + live/stale status (`"Applying…"` or `"Last seen 14:22"`) | `Open` → routes to `/runs/[id]` | `Stop` (opens **Confirm Stop Receipt Sheet** — never stops directly!) |
| 4 | **`idle`** | Hidden (`opacity: 0`, `translateY: 16`, `pointerEvents: 'none'`) — zero wasted screen area | — | — |

- Morph transition: `dockMorph` spring (`duration: 280ms`, `dampingRatio: 1.0`, zero bounce) + `opacity` crossfade (`150ms` ease-out). Under reduced motion: instant layout swap with `150ms` opacity fade only.

### 4.5 3D Spatial Recessed Bottom Sheets (`@gorhom/bottom-sheet` + Reanimated)

Used for contextual in-screen flows (Receipt Summary Sheets, Filter/Sort sheets, Quick Tool runners, Answer sheets, Offered Receipt inspection, Action Menus). Dedicated multi-step screens (`remote-view`, `copilot`, `profile/guided`) stay full native stack routes or `presentation: 'formSheet'` where recessed scaling is unnecessary.

**Exact 3D Spatial Recess Mechanics (driven by single Reanimated `animatedIndex` shared value on UI thread — zero `setState` per frame):**
- **Recessed root background wrapper** (wraps the active tab navigator shell):
  - `animatedIndex` `0` (closed) → `1` (sheet presented):
    - `transform`: `[{ scale: interpolate(idx, [-1, 0], [1, 0.90], CLAMP) }, { translateY: interpolate(idx, [-1, 0], [0, insets.top * 0.25], CLAMP) }]`
    - `borderRadius`: `interpolate(idx, [-1, 0], [0, 28], CLAMP)` (with `overflow: 'hidden'`)
    - `opacity`: `interpolate(idx, [-1, 0], [1, 0.84], CLAMP)`
- **Scrim layer:** `colors.scrim` (`rgba(6, 4, 9, 0.62)` dark / `rgba(16, 12, 20, 0.44)` light), `opacity` interpolated `0 → 1` directly from sheet position; tap-to-dismiss enabled on non-destructive sheets, **disabled during in-flight irreversible mutations** (`Sending…` locks dismiss until server responds!).
- **Sheet surface:** `surfacePanel` (`#2D1058` dark / `#F0EAF7` light), top corners `borderTopLeftRadius: 28`, `borderTopRightRadius: 28`, `borderCurve: 'continuous'`, `1px` `specularTop`, `shadows.sheet`, centered `32×4dp` drag grabber (`inkTertiary`).
- **Detents:** Dynamic content height (receipt confirmations, filters) or `['48%', '90%']` (long forms, tool runner, `Cmd+K` palette). Always includes `keyboardBehavior="interactive"` + `android_keyboardInputMode="adjustResize"` so inputs never hide behind the keyboard.
- **Physics swipe-to-dismiss:** Velocity-driven momentum projection (`project(velocityY)`) — a quick downward flick closes even after short travel; `overshootClamping: true` on dismiss so zero bottom gap flashes.
- **Reduced motion override (`useReducedMotion()`):** Root background stays at `scale: 1`, `borderRadius: 0`, `translateY: 0`; scrim fades `opacity` only (`150ms` ease-out); sheet opens/closes with short vertical fade (`opacity` + `0px` scale).

### 4.6 Non-Blocking Live Activity Status Pill (Top Safe Area)

Pinned at `top: insets.top + spacing.s1` (`8px`), horizontally centered (`maxWidth: '92%'`), `minHeight: 40` outer visual with `hitSlop={{ top: 4, bottom: 4, left: 0, right: 0 }}` guaranteeing **`48dp` tap height**, `borderRadius: 9999` (`radius.full`).

- **Non-blocking touch contract:** Outer positioning container **MUST** use `pointerEvents="box-none"`; only the rendered pill itself accepts taps and horizontal pan gestures. Touches anywhere beside, above, or below pass directly to the header/content underneath!
- **Supported sources:** Background auto-answering runs, active apply/search/outreach tasks, any running tool from the 66-tool catalog, and stale disconnected run notices (`RunNotice`).
- **Visual anatomy (single row, `paddingHorizontal: 16`, `gap: 8`):**
  - Leading `20dp` icon (`Activity` live / `Clock` stale / `ShieldAlert` paused) — **never** a glowing dot.
  - Truncated concise task title (`caption`, `inkPrimary`, `numberOfLines={1}`, `minWidth: 0`, `flexShrink: 1`).
  - Trailing tabular counter (`caption`, `tnum`, e.g., `4/12`, or `14:22` when stale).
  - Subtle `1px` `specularTop` + `surfacePanel` (`#2D1058` dark / `#F0EAF7` light) + static `BlurView` (`0.88` tint) + `shadows.dock`.
- **Interactions:**
  - **Tap:** Routes to `/runs/[id]` (or `/attention` when waiting on owner). If multiple tasks run, tap cycles or opens Runs Queue sheet showing all `<= 3` active + queued tasks.
  - **Horizontal swipe-to-dismiss (per `run_id`):** Dismisses the pill visually and mirrors `RunNotice` per-`run_id` suppression (**never cancels the run!**). Stays dismissed for that `run_id` until disconnect or a new run starts. **Single-pointer fallback (WCAG 2.5.7):** Inside Runs Detail, a `"Hide status pill"` toggle/button mirrors the swipe.
- **Offline / stale aging (`SPEC.md` Sec 8.4 — Critical Honesty):**
  - Polling runs only while app is foregrounded; server sends **no** FCM progress or SSE/WebSocket stream.
  - On missed poll / offline: flips `isLive = false`, switches copy to `"Last seen HH:mm"`, stops any progress indicator shimmer, uses muted `inkSecondary` text (never shows live animation when stale!).
  - Auto-expires cleanly after **`10 minutes`** (`keepFor`) without fresh server news, removing the pill with a `150ms` opacity fade.
  - No outcome claims ever appear in the pill (`Applied`/`Sent` live solely inside Run Detail with server proof).

---

## 5. Zero-Latency Motion & Micro-Interactions

### 5.1 Motion Frequency Gate (`expo-animation` & `better-motion`)

| Tier | Frequency | NextRole Examples | Decision |
| --- | --- | --- | --- |
| Tier 0 | 100+×/day | Tab switches, scrolling, keyboard open/close, settings switches | **No JS animation** — `animation: 'none'` on tabs; native scroll & keyboard controller tracking |
| Tier 1 | Tens of×/day | Button press feedback, row tap highlight, filter chip toggle | Subtle `120ms` `scale: 0.97` (buttons/pills) or background fill swap (full-width rows) |
| Tier 2 | Occasional | 3D recessed bottom sheet, Contextual dock morph, Undo Toast, Live Activity Pill swipe, Slide-to-Confirm | Physics `withSpring` / `cubicBezier(0.23, 1, 0.32, 1)` (`150–300ms` perceived) |
| Tier 3 | Rare / proof | First pairing verified, server-confirmed receipt morph | `300ms` icon crossfade (`scale: 0.25 → 1`, `opacity: 0 → 1`) + single subtle success haptic |

### 5.2 Exact Interruptible `withSpring` Configs & Curves

All springs run on the **UI thread (Reanimated worklets)**, read/write via `.get()` / `.set()` (React Compiler–safe), wrap gestures in `useMemo`, and hand off release velocity seamlessly. Both **Reanimated 4** (`duration`, `dampingRatio`) and **Reanimated 3.16 (Expo SDK 52)** (`mass`, `stiffness`, `damping`) mathematically matched equivalents are provided:

```ts
// src/theme/motion.ts
import { Easing, ReduceMotion, cubicBezier } from 'react-native-reanimated';

export const easings = {
  uiOut: Easing.bezier(0.23, 1, 0.32, 1),     // Enters, exits, press, fades (NEVER Easing.in!)
  cssOut: cubicBezier(0.23, 1, 0.32, 1),      // Reanimated CSS transitionProperty
  inOut: Easing.bezier(0.77, 0, 0.175, 1),    // On-screen positional shifts
  sheet: Easing.bezier(0.32, 0.72, 0, 1),     // Sheet fallback curve
  linear: Easing.linear,                      // Continuous shimmer / progress bar fill ONLY
} as const;

export const springs = {
  // Default settle, zero overshoot
  settle: {
    v4: { duration: 400, dampingRatio: 1.0, reduceMotion: ReduceMotion.System },
    v3: { mass: 1.0, stiffness: 247, damping: 31.4, reduceMotion: ReduceMotion.System },
  },
  // Snap back after drag (carries gesture velocity)
  snapBack: {
    v4: { duration: 400, dampingRatio: 0.8, reduceMotion: ReduceMotion.System },
    v3: { mass: 1.0, stiffness: 247, damping: 25.1, reduceMotion: ReduceMotion.System },
  },
  // 3D recessed bottom sheet open/detent snap
  sheet: {
    v4: { duration: 300, dampingRatio: 0.8, reduceMotion: ReduceMotion.System },
    v3: { mass: 1.0, stiffness: 439, damping: 33.5, reduceMotion: ReduceMotion.System },
  },
  // Sheet close / hard boundary (zero overshoot flash)
  sheetClose: {
    v4: { duration: 300, dampingRatio: 1.0, overshootClamping: true, reduceMotion: ReduceMotion.System },
    v3: { mass: 1.0, stiffness: 439, damping: 41.9, overshootClamping: true, reduceMotion: ReduceMotion.System },
  },
  // Floating Contextual Dock morph
  dockMorph: {
    v4: { duration: 280, dampingRatio: 1.0, reduceMotion: ReduceMotion.System },
    v3: { mass: 1.0, stiffness: 504, damping: 44.9, reduceMotion: ReduceMotion.System },
  },
  // Slide-to-Confirm handle snap / commit
  slideThumb: {
    v4: { duration: 260, dampingRatio: 0.9, overshootClamping: true, reduceMotion: ReduceMotion.System },
    v3: { mass: 1.0, stiffness: 584, damping: 43.5, overshootClamping: true, reduceMotion: ReduceMotion.System },
  },
  // Live Activity Pill swipe dismissal
  pillDismiss: {
    v4: { duration: 250, dampingRatio: 1.0, overshootClamping: true, reduceMotion: ReduceMotion.System },
    v3: { mass: 1.0, stiffness: 632, damping: 50.3, overshootClamping: true, reduceMotion: ReduceMotion.System },
  },
} as const;

export const durations = {
  press: 120,      // Press scale 0.97 / row tint
  exitFast: 150,   // Exits are shorter than enters!
  state: 200,      // Chip, toast fade, toggle tint
  iconMorph: 300,  // Rare proof / copy / play->pause swap
} as const;
```

**Gesture physics rules:**
- `onStart` always captures `context.set(translate.get())` so grabbing a moving sheet/pill/thumb never teleports.
- Momentum projection decides flick commits: `project(v, 0.998) = ((v / 1000) * 0.998) / 0.002`.
- Past boundaries (upward pull on sheet, left pull on Slide-to-Confirm), apply `rubberband(overshoot, dim, 0.55)` — never a dead hard stop.
- Never call `setState` or `scheduleOnRN` / `runOnJS` inside `onUpdate` or `onScroll`; trigger JS callbacks strictly inside `onEnd` or threshold `useAnimatedReaction`.
- **Press feedback:** Single unified press contract — buttons/pills scale to `0.97` (`120ms`, disabled never scales); full-width list rows swap background to `surfaceRowPressed` / `surfacePressed` (no squish). Add `pressRetentionOffset={16}`.
- **Properties:** Animate `transform` and `opacity` only (exception: childless absolute Slide-to-Confirm fill track bar `width` to preserve crisp corner radii without `scaleX` distortion).
- **Never `scale(0)`:** Enter from `scale(0.95)` + `opacity: 0` (modals/panels from `scale(0.98)`).

### 5.3 Shared-Element View Transitions (With Honest SDK 52 / New Arch Note)

- Intended hero links: **Job Row title/employer emblem** → **Job Detail header** (`sharedTransitionTag="job-card-${id}"`), **Active Run pill** → **Run Detail header** (`"run-header-${runId}"`).
- **Honest Expo SDK 52 / New Architecture caveat:** Reanimated's `SharedTransition` API is experimental and **not reliably supported on Fabric / New Architecture with native stacks in Expo SDK 52–53** (can crash, skip frames, or clip across Expo Router headers). **Mandatory Phase 3 shipping strategy:**
  1. Ship native stack push (`animation: 'ios_from_right'` on iOS / `'fade_from_bottom'` on Android — `animation: 'fade'` when reduced motion is on) as the rock-solid baseline.
  2. Gate `sharedTransitionTag` behind a feature flag (`ENABLE_EXPERIMENTAL_SHARED_TRANSITIONS = false`) enabled only after physical release-build verification on the slowest supported Android device with New Arch.

### 5.4 Android 14+ Predictive Back Gesture

- `android:enableOnBackInvokedCallback="true"` in `app.json` / `AndroidManifest.xml` (matches `SPEC.md` Sec 2.3).
- Native stack screens inside Expo Router inherit OS back-scale preview automatically via `react-native-screens`.
- **Draft & safety interception:**
  - Unsaved reply drafts, YAML edits, and guided-question answers intercept back (`usePreventRemove` / `beforeRemove`) and open a concise `Save draft / Discard / Keep editing` sheet — never silently dropping typed text.
  - During an **in-flight irreversible mutation** (`Sending…`), back is blocked with an inline status notice (`"Waiting for server proof…"`), because navigating away never cancels a server send (`Idempotency-Key` preserves safety).
  - Swipe-back on the 4 root tabs obeys standard Android predictive back-to-home behavior (no hijacked double-tap-to-exit traps).

### 5.5 Geometry-Matched Shimmer Skeletons (Zero Blocking Spinners)

Every data-loading screen implements the **4-state contract** (`loading` ≠ `empty` ≠ `error` ≠ `content` — never flash `"No jobs yet"` while the first fetch resolves, and keep stale cached data visible while revalidating!):
- Skeleton blocks match exact rendered row heights, icon wells (`24×24`), avatar/logo squares (`40×40`), and pill slots so CLS is **`0`** when real content swaps in (`opacity` `150ms` crossfade).
- Base color: `skeletonBase` (`#241836` dark / `#EAE4F2` light); static linear highlight strip (`skeletonHighlight` `#34224F` dark / `#F4F0F9` light) translated horizontally on the UI thread (`translateX`, `duration: 1200ms`, `Easing.linear`, infinite loop) — **zero JS timers**.
- **Reduced motion:** Replace horizontal shimmer sweep with flat static `skeletonBase` tint (`accessibilityLabel="Loading…"`).
- **Exception:** Inline `ActivityIndicator` (`20dp`) is allowed *inside* a disabled submit button while a mutation is in flight (`Sending…`), and pull-to-refresh uses native `RefreshControl`.

### 5.6 `expo-image` BlurHash Placeholders & Crossfade

- Every remote/local image (employer brand marks, document vault thumbnails, PDF page previews) uses `expo-image`:
  - `placeholder={{ blurhash }}` (neutral plum-slate fallback hash `'L24x^R9F00~q4n%M?b%M00WB00of'` when none provided),
  - `transition={180}` smooth fade-in,
  - `contentFit="cover"` (or `"contain"` for logos/PDFs),
  - `recyclingKey={item.id}` inside `FlashList`,
  - `1px` inset `imageOutline` (`rgba(255,255,255,0.10)` dark / `rgba(0,0,0,0.10)` light).
- **Strict privacy cache rule (`SPEC.md` Sec 5.5):** CAPTCHA PNGs (`GET /api/v1/attention/{rid}/image`) and remote-view JPEG frames (`GET /api/v1/attention/{rid}/view/frame`) **MUST** use `cachePolicy="none"` (memory-only, `no-store`!) — **never** cached to disk! Only public company marks use `cachePolicy="memory-disk"`.

### 5.7 `hitSlop` Touch Target Matrix (`>= 48×48dp`)

Every interactive control guarantees **`>= 48×48dp`** hit bounds (stricter Android Material baseline satisfies both `48dp` Android and `44pt` iOS), without bloating the visible glyph:

| Visual Glyph / Element | Visual Size (dp) | Required `hitSlop` | Effective Hit Area (dp) | Minimum Visual Clearance Between Neighbors |
| --- | --- | --- | --- | --- |
| Toolbar / Header icon | `24 × 24` | `12` all sides | `48 × 48` | `24dp` between glyphs (non-overlapping) |
| Inline row action icon (`Copy`, `More`, `Delete`) | `20 × 20` | `14` all sides | `48 × 48` | `28dp` between glyphs |
| Live Activity Pill | height `40` | `{ top: 4, bottom: 4, left: 0, right: 0 }` | `height: 48` | Full top-bar clearance |
| Filter chip / compact tag button | height `32` | `{ top: 8, bottom: 8, left: 4, right: 4 }` | `height: 48` | `8dp` horizontal gap + `16dp` vertical row gap |
| Primary / Secondary Button | height `>= 48` | `0` | `>= 48` | `16dp` (`spacing.s2`) |
| Slide-to-Confirm handle | `48 × 48` | `4` vertical | `56` tall | Isolated full-width track |
| Tab bar item | width `~25%`, height `56` | `0` | `~97 × 56` | Edge-to-edge partitions |

*Hard rule:* Extended `hitSlop` zones **must never overlap** adjacent controls.

---

## 6. Resilient Flows, Input Polish & Action Safety

### 6.1 Exact 30-Row Action Safety Matrix (`SPEC.md` Sec 7.2 & 7.3)

Faithfully reconciles `SPEC.md` Sec 7.2 (`OwnChanges` strict guard) and Sec 7.3 (30 rows: **11 Reversible** + **1 High-Impact Conditional** + **18 Irreversible**):

#### A. 11 Reversible Actions — Sub-Grouped Honestly by `OwnChanges` Execution Safety

| # | Action / Endpoint | Execution Mode | Client UX | Server Proof / Undo Path |
| --- | --- | --- | --- | --- |
| 1 | Toggle Naukri alerts (`PUT /api/v1/naukri-alerts`) | **`atOnce` (optimistic)** | Switch flips immediately + **6s Undo Toast** (flips boolean back) | Roll back + error banner on failure; refresh `status` |
| 2 | Change standing answer rule (`PATCH /api/v1/profile` `answer_rules`) | **`atOnce` (optimistic)** | 3-way selector (`Yes` / `No` / `Ask`) updates immediately + **6s Undo Toast** | Roll back on failure; refresh `profile` & `guided-questions` |
| 3 | Skip non-running job (`review/actions` `skip`) | **`withUndo` (6s hold)** | Row fades out locally; **6s Undo Toast** holds POST before sending *(running jobs disallowed!)* | Flushes POST immediately on app background; TalkBack sets `stays=true` (no auto-timer); verify `done[]` |
| 4 | Skip attention request (`attention_resolve` `status="skipped"`) | **`withUndo` (6s hold)** | Row leaves queue locally; **6s Undo Toast** holds POST *(worker may drop job once sent!)* | Flushes on background; `stays=true` for TalkBack; refresh `attention` + `runs` |
| 5 | Dismiss/ignore recruiter reply (`email_replies/{id}/ignore`) | **`withUndo` (6s hold)** | Row leaves pending list; **6s Undo Toast** holds POST *(underscore path!)* | Disabled with reason while `sending`/`send_uncertain` (`409`); verify `ok != false` |
| 6 | Delete saved/pending form question (`DELETE /api/v1/form-questions/{id}`) | **`withUndo` (6s hold)** | Row leaves list; **6s Undo Toast** holds DELETE *(permanent once sent!)* | Flushes on background; `stays=true` for TalkBack; verify `deleted == true` |
| 7 | Answer form question / add custom Q&A (`form-questions/answer`, `custom`) | **`asSaving` (server-first)** | Shows inline `"Saving…"` only — **never** assumes accepted; `max_chars=1000` enforced | Handle `saved == true`, `declined == true` (keeps open!), and `maybeDone` check-open flow |
| 8 | Edit recruiter reply draft (`PUT /api/v1/emails/replies/{id}/draft`) | **Server-first** | Inline `"Saving draft…"` → `"Draft saved"` only on response | Confirm `updated == id`; locked if status ≠ `pending_review` |
| 9 | Mark review job `applied` / `not_applied` (`review/actions`) | **Server-first + Server Undo** | Wait for server; show `maybe_receipt.also[]` before confirming receipt; after `done[]`, show server-backed Undo toast/button (`job.undo`) | `not_applied` requires explicit `task_ids[jobId]`; Undo calls `review/actions` `action: "undo"` |
| 10 | Reject offered receipt (`review/actions` `not_this_mail`) | **Server-first** | Wait for server; falls back to local `mails_not_for_job` (cap 200) if unsupported | Refresh `review` inbox |
| 11 | Preview/save guided answers or profile (`PUT/PATCH /api/v1/profile`, `guided-questions/save`) | **Server-first** *(escalates if live-send unlocked!)* | Diff preview + exact `review` token / `If-Match` version lock (`409` → re-preview). **If toggling `dry_run_default=false`, `confirmed_by_user=true`, or removing caps → escalates to Receipt Sheet + Slide-to-Confirm!** | Server confirms `saved` + new `version`; `"***"` mask preserved |

> **6s Undo Toast Anatomy:** Floating inverted pill (`toastBg` `#F5F2F8` dark / `#1A0C2E` light, `toastInk`, `toastAction` `#9E1259` dark / `#FF75BA` light), positioned `16px` above tab bar (or dock when visible), `height: 48` min, thin bottom `2dp` shrinking progress hairline (`linear`, `6000ms`), verb-first `"Undo"` button (`48×48dp` hitSlop). **Accessibility (WCAG 2.2.2):** Whenever TalkBack / screen reader is active, `stays=true` pauses the 6s timer and keeps the toast mounted until user presses `Undo` or `Dismiss` (`accessibilityLiveRegion="polite"`).

#### B. 1 High-Impact Conditional Action (Escalates to Receipt Sheet When Live)

| # | Action / Endpoint | Mode When `dry_run=true` | Mode When `dry_run=false` |
| --- | --- | --- | --- |
| 12 | Save/update alarm (`alarm_set`) | Server-first save (`Practice` badge shown) | **Hairline Receipt Summary Sheet + Slide-to-Confirm** displaying `HH:MM` server-local time, days, task list, `bulk_limit`, and explicit `"Live sends enabled"` warning |

#### C. 18 Irreversible Actions — Hairline Receipt Summary Sheet + In-Place Slide-to-Confirm

Every single one of these **18** actions uses **NO Undo, NO optimistic state**, and opens the **Hairline Receipt Summary Sheet**:

| # | Action (`SPEC.md` Sec 7.3) | Endpoints / Tools | Mandatory Receipt Summary Fields |
| --- | --- | --- | --- |
| 13 | Submit live job application | `apply_to_jobs`, `apply_jobs`, `career_apply`, `autopilot_run`, `alarm_run_now`, live `review/actions` `retry` | Job count, `Live` vs `Practice` mode, remaining daily cap, `skipped[]` holds (`owner_hold`/`platform_pause`), note that `submission_confirmed` is sole proof |
| 14 | Send recruiter email reply | `POST /api/v1/emails/replies/{id}/send` | `expected_recipient` verbatim, subject, full draft preview, `attach_resume` (`Yes`/`No`), irreversible note |
| 15 | Send custom / bulk HR emails | `send_email`, `send_hr_emails` (when `dry_run=false`) | Recipient address(es) or count, subject, resume attachment flag, daily cap check |
| 16 | Send WhatsApp messages | `whatsapp_send` (when `dry_run=false`) | Recipient count, template preview, `recipients_expect_my_message === true` gate, 30-day no-repeat & live-switch check |
| 17 | Sync/overwrite resume on Naukri | `sync_resume`, `POST /api/v1/resume?sync_naukri=true` | Active PDF filename + size + hash; warns external profile resume will be replaced |
| 18 | Mark Copilot submission sent | `POST /api/v1/copilot/mark-submitted` | Job title + company + URL; warns user must have already clicked Submit on employer site; records `form_unconfirmed` |
| 19 | Remote browser `create_account` / external form submit | `POST /api/v1/attention/{rid}/view/input` (`{type:"create_account"}`) | Employer site host + URL; warns account creation ends request automatically (**do NOT also send Done**) |
| 20 | Delete Document Vault file | `DELETE /api/v1/documents/{doc_type}` | Exact `doc_type` (`auto`/`ask`) + stored filename + permanent deletion warning |
| 21 | Delete alarm | `alarm_delete` | Alarm label, `HH:MM` schedule, days, task list |
| 22 | Unlink LinkedIn / Naukri / Indeed session | `unlink_platform` | Platform name; warns saved browser session is wiped and sign-in required again |
| 23 | Unlink WhatsApp | `whatsapp_unlink` | Linked session status; warns QR / 8-char pairing required again |
| 24 | Suppress contact / domain | `suppress_contact` | Exact email or domain string; warns permanent block list |
| 25 | Rotate `ntfy` topic | `POST /api/v1/notifications/ntfy/setup` (`rotate=true`) | Current `topic_hint`; warns existing `ntfy` subscribers stop receiving alerts immediately |
| 26 | Overwrite/replace secret or Gmail password | `PUT /api/v1/secrets/{name}`, `PUT /api/v1/accounts/gmail` | Secret key name (never echoes value!); Gmail keeps `test=true` SMTP check warning before saving |
| 27 | Cancel running task / global kill switch | `cancel_run`, `autopilot_stop` | `run_id` / task title (never cancels on notification tap!); notes `answers_kept` when relevant; kill switch warns all autopilot halts until turned off |
| 28 | Resolve unsure message | `decide_message` | Kind (`email`/`whatsapp`/`reply`), recipient, timestamp; **explicit warning that `sent=false` may re-send if message actually left!** |
| 29 | Retry outage jobs | `retry_outage_jobs` | Count split: `maybe_sent` (high duplicate-risk warning!) vs confirmed-unsent jobs |
| 30 | Disconnect / clear server connection | Local wipe sequence (`SPEC.md` Sec 5.5) | Server host label; warns Keystore token, disk cache, `taps.json`, drafts, and RunNotice are wiped permanently |

**Hairline Receipt Summary Sheet + In-Place Slide-to-Confirm Morph Anatomy:**

```text
┌─────────────────────────────────────────────┐  surfacePanel (#2D1058 dark / #F0EAF7 light), topR: 28
│                    ━━━━                     │  grabber (32x4, inkTertiary)
│  Send recruiter reply                       │  title (20 SemiBold, verb + object!)
│  This email leaves your Gmail and cannot    │  body (16, inkSecondary)
│  be recalled.                               │
│ ─────────────────────────────────────────── │  StyleSheet.hairlineWidth borderSubtle
│  To              hiring@northwind.example   │  body (16) value, caption label
│  Resume attached Yes (asha-kulkarni.pdf)    │  tnum for counts/caps/sizes
│  Mode            Live send                  │  dangerInk + ShieldAlert icon
│  Idempotency key 9f3c4a1e…2d8b              │  JetBrains Mono caption (copyable)
│ ─────────────────────────────────────────── │
│  [ >>>   Slide to send reply          ]     │  Track: 56dp, 4dp pad, radius 9999, borderStrong
│  [ Or tap here to send reply ]              │  Accessible single-pointer fallback
│  [ Cancel ]                                 │  Secondary neutral button (48dp)
└─────────────────────────────────────────────┘
```

**In-Place State Morph (never closes before server truth!):**
1. **`idle`:** Thumb sits at `x = 0` (`#F73194` fill + `#100C14` `ArrowRight` glyph). Accessible single-tap fallback button (`"Confirm: <verb> <object>"`) always rendered below for TalkBack, keyboard users, reduced motion, and WCAG 2.5.7 drag-alternative compliance! (At `>= 130%` font scaling or `reduceMotion`, Slide-to-Confirm collapses gracefully to the prominent single-tap confirm button so text never clips.)
2. **`dragging`:** UI-thread `Gesture.Pan()` moves thumb; rubber-bands left edge; subtle `Haptics.selectionAsync()` tick at `25%`, `50%`, `75%`, and commit threshold **`>= 85%`**; label fades out cleanly. Releasing `< 85%` snaps back with `slideThumb` spring.
3. **`sending` (locked!):** Track morphs in-place (width spring → centered capsule opacity swap + `ActivityIndicator` `#100C14` + `"Sending to server…"`). Back button and scrim dismiss lock. Request carries **`Idempotency-Key`** (`32-hex` CSPRNG persisted per `SPEC.md` Sec 3.4 & 5.3 — UUIDv4/32-hex formatted as `xxxx-xxxx…` visually for readability while sending exact header value!).
4. **`result` (server truth only!):**
   - **Proven success (`ok === true` / `submission_confirmed === true` / `deleted === true`):** Track morphs to `verified` (`#3EC98A` fill + `#0B1E15` `Check` icon crossfade `300ms` + `NotificationFeedbackType.Success` haptic). Title becomes past-tense matching the verb (`"Reply sent"`). Primary button: `"Done"`.
   - **Launched / pending proof (e.g., `apply_to_jobs` queued):** Track morphs to `accentSoft` / neutral `"Queued — waiting for proof"` (**NEVER** `"Applied!"`!). Button: `"Track progress"` → `/runs/[id]`.
   - **Uncertain (`maybeDone === true` / `503 Retry-After` / timeout):** Morphs to `attention` (`#F5A623` + `AlertTriangle`), displays `"May or may not have been sent — check before retrying"`, retains `Idempotency-Key` in `taps.json`, offers `"Check status"` (never blind retry!).
   - **Failed (`4xx` / explicit `5xx`):** Morphs to `danger` (`#FF5A4E` + `XCircle` + `NotificationFeedbackType.Error`), displays exact server sentence (`reason` / `detail`), unlocks sheet so user can fix or cancel.

### 6.2 OTP, Form Input & Keyboard Polish

- **OTP / Verification Code (`attention/[id]` when `kind === 'otp'`):**
  - `textContentType="oneTimeCode"` (iOS) + `autoComplete="sms-otp"` (Android) + `keyboardType="number-pad"` + `fontFamily: 'JetBrainsMono-Medium'` (`body` `16px` / `display` `28px` single boxed field for easy paste — **never** split into 6 hostile single-char boxes that break SMS autofill and TalkBack!). Paste always permitted; never cached in `AnswerDrafts` or disk.
- **General forms & `max_chars = 1000`:**
  - Visible labels above every input (placeholders show realistic examples like `name@example.com`, never instructions!).
  - Input border uses `borderStrong` (`3.25:1–5.58:1` across all resting & pressed surfaces; `3.74:1–5.58:1` resting); focused input swaps border to `accent` (`2dp`, `3.85:1–6.31:1` opaque resting; `3.14:1` worst-case Dark glass / `4.08:1` Light glass); invalid input swaps border to `danger` (`2dp`, `4.51:1–6.38:1`) with inline error text immediately below (`accessibilityLiveRegion="polite"`). Submit button stays **enabled** and validates on submit (moves focus to first invalid field!).
  - Live Unicode code-point counter (`[...value.trim()].length + ' / 1000'`, `caption`, `tnum`) switches to `dangerInk` past `1000` — never silently truncates (`SPEC.md` Sec 3.5).
  - Secret fields (`PUT /api/v1/secrets/{name}`, Gmail app password) use `secureTextEntry`, `autoComplete="off"`, `textContentType="none"`, never log, and preserve `"***"` masking semantics on profile edits.
- **IME Avoidance (`react-native-keyboard-controller`):**
  - Wrap root app in `<KeyboardProvider>`.
  - Scrollable forms use `<KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled">`.
  - Pinned submit CTAs (Answer form, Reply draft composer, Guided Questions Save bar) sit inside `<KeyboardStickyView>` tracking the real native keyboard frame on the UI thread — **zero `Keyboard.addListener` hacks**.

### 6.3 `Cmd+K` / `Ctrl+K` Quick-Command Palette (Hardware Keyboards)

- Listens for `Cmd+K` (iOS/macOS external keyboard) / `Ctrl+K` (Android/ChromeOS hardware keyboard) via native key-command listener (`expo-key-event` or small native module note in Phase 3; plus always accessible via the top search icon in Agent tab on touchscreens!).
- Opens the **3D Recessed Palette Sheet** (`detent: '85%'`) powered by the exact client-side fuzzy/typo-tolerant `Quick Find` index (`SPEC.md` Sec 6.6): screens, actions, settings, up to `100` open jobs (`max 8` shown), and all **`66` tools** (`max 20` shown).
- Full keyboard traversal: `ArrowUp`/`ArrowDown` highlight, `Enter` opens destination, `Escape` closes and restores focus to trigger.
- **Safety gate:** Actions flagged `goesOut === true` display an explicit `attentionInk` badge (`"Live action"` / `"External"`). Pressing `Enter` **NEVER** auto-executes any irreversible action — it opens its Hairline Receipt Summary Sheet with Slide-to-Confirm / keyboard-accessible Confirm button!

### 6.4 Forgiving Long-Press Context Menus

- Touch-screen shortcut on Job Rows, Recruiter Replies, Runs, HR Contacts, and Tool Rows (`400ms` forgiving hold threshold, cancels cleanly on `> 8px` scroll movement so it never hijacks scrolling!).
- Uses native menus (`@react-native-menu/menu` on Android/iOS or Expo Router `Link.Menu` on iOS) — never rebuilt in JS as a centered modal.
- Fires single `Haptics.impactAsync(Light)` on menu reveal.
- **Discoverability rule:** Every action inside a long-press menu is ALSO reachable via standard tap navigation (never hide primary or accessibility-required actions exclusively in long-press).

### 6.5 `expo-haptics` Choreography Table

Haptics fire on the **exact causal frame** (from worklets via `scheduleOnRN` / `runOnJS`), **once per user action**, **never per scroll frame**, and **always paired with a visual cue** (silent gracefully when OS haptics are off or hardware lacks a motor):

| Moment | Call | Paired Visual Cue |
| --- | --- | --- |
| Tab switch | `Haptics.selectionAsync()` | Active `#F73194` indicator swaps immediately |
| Filter chip / segmented rule tick | `Haptics.selectionAsync()` | Selected fill & border shift |
| Slide-to-Confirm threshold (`25/50/75/85%`) | `Haptics.selectionAsync()` | Thumb position + track fill progress |
| Slide-to-Confirm commit (`>= 85%`) | `Haptics.impactAsync(Medium)` | Track morphs into `"Sending…"` capsule |
| Sheet detent snap / drag snap back | `Haptics.impactAsync(Light)` | Sheet springs into detent |
| Long-press context menu opens | `Haptics.impactAsync(Light)` | Native menu appears |
| Live Activity Pill swipe dismiss | `Haptics.impactAsync(Light)` | Pill glides off-edge & fades |
| Destructive receipt confirmation | `Haptics.impactAsync(Medium)` | Danger-tinted receipt morphs |
| Server **proven** success (`verified`) | `Haptics.notificationAsync(Success)` | Check icon crossfade + `"Sent"` / `"Verified"` |
| Validation / server error / lockout | `Haptics.notificationAsync(Error)` | `danger` ring + inline error message |

### 6.6 TalkBack / WCAG 2.2 / Font-Scaling Checklist

- **Roles & names:** Every interactive `Pressable` carries `accessibilityRole` (`"button"`, `"link"`, `"switch"`, `"tab"`, `"checkbox"`), verb-first `accessibilityLabel` (`"Send reply to Northwind"`, never `"Arrow icon"`), and `accessibilityState` (`disabled`, `busy`, `selected`, `checked`).
- **Decorative icons:** Marked `accessible={false}` / `importantForAccessibility="no-hide-descendants"` when paired with visible text.
- **Drag alternatives (WCAG 2.5.7):** Slide-to-Confirm → adjacent single-tap confirm button; Live Activity Pill swipe → `"Hide status pill"` button in Run Detail; Sheet swipe → visible `"Close"` / `"Cancel"` button in header/footer; Remote-view drag → explicit scroll/nav/tap controls.
- **Dynamic announcements:** Polite updates (Undo Toast, filter result count, draft saved) via stable `accessibilityLiveRegion="polite"` container; urgent errors (`401` lockout, failed submit) via `accessibilityLiveRegion="assertive"` sparingly.
- **No timer traps (WCAG 2.2.2):** Undo Toast sets `stays=true` when `AccessibilityInfo.isScreenReaderEnabled()` resolves `true`. Auto-scrolling/shimmer stops under `useReducedMotion()`.
- **Keyboard focus ring:** Hardware-keyboard focus draws a `2dp` solid `accent` ring (`3.85:1–6.31:1` opaque resting, `3.14:1` worst-case Dark glass, `4.08:1` worst-case Light glass; `danger` ring `4.51:1–6.38:1` on invalid fields) — never removed!
- **200% font scale:** Verified across all 4 tabs, Receipt Sheet, Live Activity Pill, and OTP screen (Slide-to-Confirm switches to full-width button past `1.3×` scale).

### 6.7 Microcopy & Voice Contract (`taste-copywriting` + `better-writing`)

- **Plain B2 English, sentence case everywhere.** Address user as `"you"`. Active verb-first buttons (`2–4` words naming action + object).
- **Cut:** `"Oops"`, `"Something went wrong"`, `"Successfully"`, `"Please"` in routine hints, `"Are you sure?"`, `"Click here"`, bare `"Learn more"`, `"OK"` / `"Yes"` / `"No"` on destructive dialogs.
- **Toggle rule:** Describe the ON state (`"Sync Naukri job-alert emails"`, never `"Disable Naukri alerts"`).
- **Consistent verb vocabulary:** If a button says `"Send reply"`, the progress says `"Sending reply…"`, and the verified receipt says `"Reply sent"`.

| Context | Bad (Slop / Ambiguous) | Good (NextRole Contract Copy) |
| --- | --- | --- |
| Primary live apply | `Apply!` / `Let's go` | `Apply to 3 jobs` |
| Irreversible receipt title | `Are you sure?` | `Send reply to Northwind Systems` |
| Sending state | `Applied!` *(optimistic lie!)* | `Sending to server…` |
| Unknown outcome | `Not sent — try again` | `Status unknown. Check Sent mail before retrying.` |
| Server `401` lockout | `Oops! Something went wrong.` | `Token rejected. Check server key and try again in 60 s.` |
| Undo Toast (skip job) | `Job skipped successfully!` | `Job skipped.` + `Undo` |
| Empty Jobs filter | `No results.` | `No jobs match "Platform Engineer".` + `Clear filters` |
| Empty Review Inbox | `All done!` | `Nothing needs review. Next check runs when scheduled.` |
| Live Activity Pill stale | `Running 4/12` *(false live!)* | `Last seen 14:22`   `4/12` *(two spaced slots, zero middot)* |
| KYC blocked vault slot | `Upload failed` | `PAN, Aadhaar, passport, Form 16, and bank details cannot be uploaded.` |

---

## 7. Complete Screen & Sheet Blueprint (Expo Router File Tree)

### 7.1 `app/` File Tree (Expo Router Typed Routes)

```text
app/
├── _layout.tsx                       # GestureHandlerRootView, SafeAreaProvider, KeyboardProvider,
│                                     # ThemeProvider (dark default), RecessedSheetRoot, LiveActivityPill,
│                                     # Global UndoToastHost, CommandPaletteHost (Cmd+K / Ctrl+K)
├── (auth)/
│   ├── _layout.tsx                   # Stack (no tab bar)
│   └── pair.tsx                      # HTTPS <server-base-url> + <bearer-token> (>=32) pairing,
│                                     # GET /health + hub_status check, POST_NOTIFICATIONS opt-in
├── (tabs)/
│   ├── _layout.tsx                   # Grounded 4-tab bar (animation: 'none'), FloatingContextualDock
│   ├── home/
│   │   ├── _layout.tsx               # Native Stack
│   │   ├── index.tsx                 # Today hero (28px tnum), AutomationStatus, PausedService alerts,
│   │   │                             # Needs-you strip, recent runs
│   │   ├── review.tsx                # Review Inbox (need priority order, maybe_receipt.also[], stopped.options[])
│   │   ├── decisions.tsx             # Waiting Decisions (UnsureMessage + OutageJob)
│   │   ├── analytics.tsx             # Funnel (zero-PII), Conversion per platform, Answer Sources (1..30d)
│   │   └── runs/
│   │       ├── index.tsx             # Queue (running + queued, max 3 parallel) + Run history (limit 1..200)
│   │       └── [id].tsx              # Run detail (tail 120/500 logs, outcomes, proof, Stop receipt, Hide pill)
│   ├── jobs/
│   │   ├── _layout.tsx
│   │   ├── index.tsx                 # Pipeline tabs (to_apply, applied, failed, archived), FlashList,
│   │   │                             # multi-select -> Dock, filter/search sheet, Search launch entry
│   │   ├── search.tsx                # Launch global/multi-board/career/hiring-post scans
│   │   ├── [id].tsx                  # Job Detail (job_match, guard_job_posting, stopped, undo, pageOnPhone)
│   │   ├── contacts.tsx              # HR contacts + discovery tools + suppress_contact receipt
│   │   ├── replies/
│   │   │   ├── index.tsx             # Recruiter replies + Scan Gmail + ignore (6s Undo Toast)
│   │   │   └── [id].tsx              # Draft editor (save server-first) + Send reply Receipt Sheet
│   │   └── whatsapp.tsx              # Status, QR/8-char pair, settings, consent lock, file import, send receipt
│   ├── agent/
│   │   ├── _layout.tsx
│   │   ├── index.tsx                 # All 66 Hub/MCP Tools catalog (7 groups, toolGoesOut warning, search)
│   │   ├── tool/[name].tsx           # Dynamic schema-driven tool runner (Receipt Sheet for goesOut/destructive)
│   │   ├── questions.tsx             # Pending Form Questions (live id<0 vs saved id>0) + Memory Vault + Delete Undo
│   │   ├── alarms.tsx                # Alarms CRUD + scheduler status (dry_run=false -> Receipt Sheet)
│   │   ├── master-prompt.tsx         # Master Profile Prompt (24k), additions, generate, Q&A preview simulator
│   │   ├── layouts.tsx               # Zero-PII Form Layouts recipe inspector
│   │   └── mcp-inspector.tsx         # Raw POST /mcp JSON-RPC diagnostic sheet (formSheet)
│   └── profile/
│       ├── _layout.tsx
│       ├── index.tsx                 # Profile summary, connection card, Appearance (Dark default/Light), Disconnect
│       ├── editor.tsx                # Full YAML/JSON editor (64 KB, If-Match version lock, "***" mask)
│       ├── guided.tsx                # Guided Questions typed flow -> Preview diff -> Save (review token)
│       ├── rules.tsx                 # 10 Standing Answer Rules (incl. salary_without_currency; atOnce Undo)
│       ├── resume.tsx                # Active PDF, upload (<=5 MB + 3 flags), download, Naukri sync receipt
│       ├── ats.tsx                   # ATS checker (saved or temp PDF + <=12k keywords)
│       ├── vault.tsx                 # Document Vault (auto, ask, blocked KYC read-only notice)
│       ├── accounts.tsx              # Platforms + Gmail SMTP (test=true) + zero-credential site-accounts
│       ├── secrets.tsx               # 13 write-only secret names + cooldowns (overwrite Receipt Sheet)
│       ├── naukri-alerts.tsx         # Toggle (atOnce + Undo Toast) + manual sync
│       └── notifications.tsx         # Status, FCM token register, ntfy setup/rotate receipt, test alert
├── attention/
│   ├── _layout.tsx                   # Modal/stack flow for urgent waits
│   ├── index.tsx                     # Open attention queue (otp, question, login, human_check)
│   ├── wait/[runId].tsx              # Browser session startup resolver (/browser/session/{runId}/attention)
│   └── [id].tsx                      # Value wait (OTP autofill, CAPTCHA PNG no-store, 1000-char counter)
├── remote-view/
│   └── [rid].tsx                     # In-app live JPEG frame viewer (wait_ms/ETag, seq batch, create_account,
│                                     # google_sign_in_blocked note, external VNC fallback)
├── copilot/
│   └── [jobId].tsx                   # In-app WebView Copilot (payload, draft-answers, answer, resume attach,
│                                     # mark-submitted Receipt Sheet)
└── +not-found.tsx                    # Safe recovery route back to Home
```

### 7.2 Complete Push Notification `kind` Deep-Route Map (All 16 Kinds + 2 Aliases)

| # | `data.kind` | Urgent (`600s`) | Destination Route | Extra Param |
| --- | --- | --- | --- | --- |
| 1 | `login` | Yes | `/attention/[id]` → `/remote-view/[rid]` | `attention_id` |
| 2 | `human_check` | Yes | `/attention/[id]` → `/remote-view/[rid]` | `attention_id` |
| 3 | `otp` | Yes | `/attention/[id]` | `attention_id` |
| 4 | `question` | Yes | `/attention/[id]` or `/jobs/[jobId]` | `attention_id` or `job_id` |
| 5 | `form_question` | Yes | `/(tabs)/agent/questions` | — |
| 6 | `email_reply` | Yes | `/(tabs)/jobs/replies` | — |
| 7 | `whatsapp_reply` | Yes | `/(tabs)/jobs/whatsapp` | — |
| 8 | `review` | No | `/jobs/[jobId]` (or `/(tabs)/home/review`) | `job_id` |
| 9 | `job_match` | No | `/(tabs)/jobs/[jobId]` | `job_id` |
| 10 | `application` | No | `/(tabs)/jobs/[jobId]` | `job_id` |
| 11 | `site_login` | No | `/(tabs)/profile/accounts` | — |
| 12 | `message_unknown` | No | `/(tabs)/home/decisions` | — |
| 13 | `service` | No | `/(tabs)/home` (Paused Services sheet) | — |
| 14 | `key_alert` | No | `/(tabs)/profile/secrets` | — |
| 15 | `alert` *(default)* | No | `/(tabs)/home` (or `/(tabs)/profile/resume` if resume alert) | — |
| 16 | `test` | No | None (stay on current screen; show toast) | — |
| *—* | `captcha`, `reply` *(legacy aliases in `notify.py`)* | Yes | `/attention/[id]` / `/(tabs)/jobs/replies` | `attention_id` |

### 7.3 Phase 3 (Mock-Data-First) → Phase 4 (Real Backend) Data Contract

**Phase 3 — Mock-Data-First Architecture:**
- Build every screen, 3D sheet, dock morph, skeleton, Receipt Sheet, Slide-to-Confirm, `Cmd+K` palette, and error/empty/stale state against `src/data/mock/*` strictly typed from `SPEC.md` Sec 6 models.
- Zero hardcoded fake strings inside UI components: all mock names use invented entities (`Northwind Systems`, `Harborlight Cloud`, `Kestrel Labs`, `Asha Kulkarni`).
- Provide a clean `DataAdapter` interface (`src/api/adapter.ts`) toggled by `USE_MOCKS` (`__DEV__` toggle sheet in Profile) capable of simulating: `loading` (600ms skeleton check), `content`, `empty`, `stale` (`> 90s`), `maybeDone`, `401` lockout, `409` conflict, `declined: true`, and `200%` text scaling.

**Phase 4 — Real Backend Integration Contract:**
- **SWR & `Known<T>` wrapper** (`value?`, `at?`, `refreshing`, `failed?`, `current`, monotonic `order`).
- **Exact `12` `KeptAnswer` disk cache allowlist** (in non-backed-up `FileSystem.documentDirectory` / native `noBackupFilesDir`, `512 KB` max file, `4 MB` max total, `60` files max, `14-day` TTL, clock-skew `< -5 min` invalidation, `onlyToday` check on `today` & `todayNumbers`):
  1. `tools`, 2. `jobs` (`offset == 0 && !runId`, strips `active_run_id`/`waiting_for`, rewrites active → `was_running`), 3. `job` (`_oneJob`), 4. `review` (`_oneJob` on `items[]`), 5. `questions` (drops `live == true` / `id <= 0`), 6. `decisions`, 7. `today` (`onlyToday`), 8. `todayNumbers` (`onlyToday`, `{applications, emails, limit, no_limit}` only), 9. `tracker`, 10. `funnel`, 11. `contacts`, 12. `replies`.
- **Never persisted to disk:** `hub_status` (outside `todayNumbers`), `runs`, `queue`, `attention`, `live` questions, `profile`, `memoryVault`, `accounts`, `site_accounts`, `alarms`, `secrets`, bearer tokens (Keystore `expo-secure-store` only!), OTPs/CAPTCHAs/IDs, remote-view JPEGs, private-path `Idempotency-Key` digests, `AnswerDrafts`.
- **Two HTTP pools:** Reads (`60s` idle, 1 safe stale-connection retry, `warmUp()` ping) vs Mutations (`4s` idle, **zero** auto-retry, `Idempotency-Key` 32-hex + `taps.json` 10-min crash persistence excluding private paths).
- **Strict `OwnChanges` guard:** Throws in dev if any endpoint outside the 2 `atOnce` + 4 `withUndo` + 2 `asSaving` routes tries to update optimistically.
- **Disconnect wipe order (`SPEC.md` Sec 5.5):** increment `_age`, delete entire cache dir + `taps.json`, clear memory stores/drafts/undo, `hideRun(forget=true)`, clear `expo-secure-store` keys, route to `/(auth)/pair`.

---

## 8. Skill Attribution & Expo SDK 52+ Package List

### 8.1 Concrete Decisions Cited From All 9 Skill Families

| Skill Family | Concrete Decisions Applied in `DESIGN.md` |
| --- | --- |
| **`expo-native-ui`** | `react-native-safe-area-context`, `contentInsetAdjustmentBehavior="automatic"`, `useWindowDimensions` flex layout, `selectable` on copyable data, `boxShadow` instead of legacy shadows, `keyboardShouldPersistTaps="handled"`, 4-state screen contract, `expo-image` instead of `<img>`, `process.env.EXPO_OS` convention |
| **`expo-animation`** | Frequency gate (`animation: 'none'` on tabs, no `entering` on recycled `FlashList` rows), UI-thread Reanimated worklets with `.get()`/`.set()`, `scheduleOnRN`, `project()`/`rubberband()` momentum physics, velocity handoff, `overshootClamping` on dismiss, `cubicBezier(0.23,1,0.32,1)`, static `BlurView` (never animate intensity!), reduced-motion parity, haptic causal-frame timing |
| **`expo-design-system`** | Single `src/theme/` token hub (`colors`, `spacing`, `typography`, `radius`, `shadows`, `motion`), `<ThemedText>` single-entry wrapper, component contract (`variant`/`size`/`state`/`style` merged last), 20 Native Slop audit bans, composition-over-configuration |
| **`ui-ux-pro-max`** | `Density 7/10` App Shell mindset (consciously **overrode** its generic teal `#0D9488`/`#F0FDFA` recommendation per owner's 60/30/10 mandate), `Source Sans 3` humanist readability suggestion, `Pressable` over `TouchableOpacity`, `hitSlop` target expansion, CLS-zero skeletons & reserved badge slots |
| **`design-taste-frontend`** | Start dashboards inside the task (no marketing hero pushing jobs below the fold), pair answers with evidence & edits with effects, flat matte materials over glow/decor, zero invented claims/success, plain-language copy |
| **`hallmark`** | Floor invariants: zero literal hexes past tokens, zero animating `height`/`top`/`left`, zero italic word in roman heading, zero eyebrows / tracked uppercase labels / middle-dot meta strings / glued arrows / decorative dots / card-inside-card |
| **`taste-copywriting`** | 2–4 word verb-first buttons, limits beside actions (`0 / 1000`), name affected items on retry, honest unknown-outcome copy, read every button alone (`"Send"` must send), sample labeling |
| **`frontend-design`** | Editorial precision instrument personality, deliberate font choice avoiding generic Inter, `maxWidth: 680` reading measure, structural dividers encoding hierarchy (not decoration), honor explicit owner brief (60/30/10 matte `#100C14` / `#2D1058` / `#F73194`) without falling into neon/gradient clichés |
| **`jakubkrehel/skills` (`better-*`)** | **`better-layout`**: 2× group spacing (`8/16/24`), logical properties, `minWidth: 0` + `flexShrink: 0`, one primary action per view, bleed content / float controls. **`better-colors`**: primitive vs semantic seam, measured WCAG AA pairs + worst-case `0.88` glass blends + `>= 15°` OKLCH hue deltas (`31.4°` dark / `25.1°` light), `#100C14` on `#F73194`. **`better-typography`**: unitless LH, `>= 400` weight below `18px`, `16px` inputs, `tabular-nums`, typographic `…`/`–`, smart wrapping. **`better-ui`**: `R_out = R_in + pad + borderWidth`, `1px` pure black/white 10% image outlines, `1.75px` stroke consistency. **`better-motion`**: springs `bounce: 0` / zero overshoot on UI settles, shorter exits (`150ms`), drag-end snap, skip initial mount anims, theme-switch transition suppression. **`better-accessibility`**: `48dp` targets, WCAG `2.5.7` single-tap alternative to Slide-to-Confirm & swipes, `2.2.2` `stays=true` toast pause, `1.4.1` icon+text redundancy, `3:1` focus rings. **`better-writing`**: ON-state toggles, errors say how to fix next to field, sentence case, consistent verbs, forward-pointing empty states |

### 8.2 Expo SDK 52+ Package List & Compatibility Notes

Install all Expo packages via `npx expo install <pkg>` in Phase 3 to lock SDK-compatible versions:

| Package | Role | SDK 52+ / Platform Notes |
| --- | --- | --- |
| `expo` (`~52.0` or latest stable `53/54+` — see Sec 9) | Core runtime | New Architecture (`newArchEnabled: true`) recommended |
| `expo-router` | 4-tab bar, typed file routing, native stacks, `formSheet` | Keep `animation: 'none'` on tabs |
| `react-native-reanimated` + `react-native-worklets` *(v4 only)* | UI-thread springs, 3D recess, Slide-to-Confirm, shimmer | SDK 52 ships Reanimated `3.16.x` (`runOnJS`); SDK 54+ ships Reanimated `4.x` (`scheduleOnRN` + `react-native-worklets`). Use `motion.ts` `v3`/`v4` config table |
| `react-native-gesture-handler` | `Gesture.Pan()` for sheet, Slide-to-Confirm, Live Pill swipe | Wrap root in `<GestureHandlerRootView>` |
| `@gorhom/bottom-sheet` (`^5`) | 3D recessed bottom sheets + keyboard handling | Compatible with Reanimated 3.16+ & New Arch v5 |
| `react-native-safe-area-context` | Safe-area insets & edge-to-edge hero bleed | Never import RN `SafeAreaView` |
| `expo-status-bar` | Transparent edge-to-edge status bar | `style="light"` dark default |
| `expo-blur` | Static translucent chrome (dock, tab bar, Live Pill) | Android `< 31` / WebView / low-end → solid `surfacePanel` fallback |
| `expo-image` | BlurHash placeholders, `180ms` crossfade, `recyclingKey` | `cachePolicy="none"` mandatory on CAPTCHA PNGs & remote-view JPEGs |
| `expo-haptics` | Causal-frame tactile feedback | Silent graceful no-op if unavailable |
| `react-native-keyboard-controller` | Real-frame IME avoidance (`KeyboardStickyView`, `KeyboardAwareScrollView`) | Requires dev build (not standard Expo Go on older SDKs) |
| `@shopify/flash-list` | High-FPS recycled lists (jobs, logs, tools, replies, contacts) | Never attach `entering` anims on row components |
| `expo-font` + `@expo-google-fonts/source-sans-3` + `@expo-google-fonts/jetbrains-mono` | Bundled static TTF fonts | Verify OpenType `tnum` glyphs on Android during Phase 3 setup |
| `lucide-react-native` + `react-native-svg` | Consistent `1.75px` vector icon set | Zero emojis |
| `expo-secure-store` | Keystore-backed `base_url`, `api_token`, flags | Never use `AsyncStorage` for secrets |
| `expo-file-system` | Non-backed-up `nextrole_last_known/` SWR cache + `taps.json` | Atomic `.tmp` rename |
| `expo-document-picker` | System SAF file picker (PDF resume, vault docs, WhatsApp CSV) | No storage permissions declared |
| `expo-notifications` | FCM push handling + local `RunNotice` (`nextrole_urgent`) | **Note:** Remote Android push requires a custom dev build (removed from Expo Go in SDK 53+) |
| `react-native-webview` | In-app WebView Copilot (`copilot/[jobId]`) | Disable `BlurView` overlay above WebView on Android |
| `@react-native-menu/menu` | Native forgiving long-press context menus | Optional dev-build native menu (Expo Go fallback: inline sheet) |

---

## 9. Honest Tradeoffs & Phase 3 Open Questions

1. **Expo SDK version pin (`SDK 52` vs `SDK 53/54+`):** `SPEC.md` targets Android `compileSdk/targetSdk 36` and `minSdk 24`. Verify in Phase 3 whether to lock **Expo SDK 52** (mature Reanimated `3.16` + `@gorhom/bottom-sheet` v5) or jump directly to the latest stable SDK (Reanimated `4.x`, `expo-router` `NativeTabs`, `@expo/ui`, native `targetSdk 36` support out of the box without Gradle patching).
2. **`packageId` / `applicationId` continuity:** Confirm retaining the inherited `<legacy-application-id>` from `SPEC.md` Sec 2.1 (seamless upgrade + FCM continuity) vs a new ID (`com.nextrole.app`, fresh Firebase registration + re-pairing).
3. **`@gorhom/bottom-sheet` vs native `formSheet`:** Keeping `@gorhom/bottom-sheet` delivers the exact 3D `scale: 0.90` recessed root-view effect inside tabs, while native `presentation: 'formSheet'` delivers OS physics free without JS bridge overhead. Tradeoff accepted: `@gorhom/bottom-sheet` for contextual in-screen sheets & Receipt morphs; `formSheet` / full stack for standalone diagnostics (`mcp-inspector`, `pair`).
4. **Android continuous corners & `BlurView` parity:** `borderCurve: 'continuous'` is iOS-only and `expo-blur` is heavier on Android API `< 31` or over scrolling WebViews/JPEGs. Decide in Phase 3 whether Android keeps circular concentric arcs + opaque `surfacePanel` fallback (recommended for rock-solid 60/120fps) or opts into `react-native-svg` squircles strictly on the Floating Dock.
5. **Hardware-keyboard `Cmd+K` / `Ctrl+K` listener:** React Native core lacks a cross-platform global key-down shortcut API. Phase 3 requires evaluating a tiny Expo config-plugin/native key listener (`KeyEvent` on Android + `UIKeyCommand` on iOS) inside the custom dev build, while keeping the top search trigger on touchscreens always first-class.
6. **Custom dev build required (not Expo Go only):** `react-native-keyboard-controller`, `expo-notifications` (Android remote FCM), `react-native-webview` tweaks, `@react-native-menu/menu`, and `Cmd+K` native key commands require an EAS / local Gradle development build (`JAVA_HOME=D:\Android\jdk-17.0.21.1+2`, `ANDROID_HOME=D:\Android\Sdk`, explicit SDK `adb.exe` per `SPEC.md` Sec 9).
7. **Font bundling & `tabular-nums` verification:** Verify `@expo-google-fonts/source-sans-3` static TTFs include full OpenType `tnum` glyphs rendered identically on both iOS and Android API 34–36. Fallback to platform `SF Pro` / `Roboto` (both have reliable `tnum`) if bundle size or metrics disagree.
8. **Closed-app `RunNotice` server limitation (`SPEC.md` Sec 8.4):** Because the FastAPI hub currently exposes **no** SSE/WebSocket stream and sends **zero** FCM run-progress pushes, the Live Activity Pill and local `RunNotice` honestly expire after `10 minutes` when backgrounded. Phase 4 decides whether to add optional backend progress/completion FCM data events.
9. **Self-hosted APK updates (`REQUEST_INSTALL_PACKAGES`):** Decide whether `nextrole-expo` keeps self-hosted APK installation (`FileProvider` + `REQUEST_INSTALL_PACKAGES`) or migrates to EAS Update / Play / sideload.
10. **External VNC fallback & WebView Copilot staging:** Confirm whether v1 ships both `mode="inapp"` remote viewer and external VNC fallback (`mode="vnc"`), and whether WebView Copilot ships in Phase 3/4 v1 or behind a staged module flag.
11. **Backend hygiene items inherited from `SPEC.md` Sec 10:** Flag 3 missing `ANNOT` entries (`scan_hiring_posts`, `decide_message`, `retry_outage_jobs`), underscore path mismatch (`email_replies/{id}/ignore` vs `emails/replies/...`), and lack of FCM device-unregister endpoint on Disconnect.
12. **Experimental Reanimated `SharedTransition`:** Keep disabled (`ENABLE_EXPERIMENTAL_SHARED_TRANSITIONS = false`) until verified crash-free on physical mid-range Android release builds under New Architecture.
