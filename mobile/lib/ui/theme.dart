import 'package:flutter/material.dart';

import 'kit/shape.dart';
import 'kit/transitions.dart';

export 'kit/motion.dart';
export 'kit/shape.dart';

/// The 8-point grid. 4 is only for lines of one text group and for the gap
/// between an icon and its text.
const s4 = 4.0;
const s8 = 8.0;
const s12 = 12.0;
const s16 = 16.0;
const s24 = 24.0;
const s32 = 32.0;
const s48 = 48.0;
const s56 = 56.0;
const s64 = 64.0;

/// The two themes to choose from in Settings, Appearance. Each has a light and
/// a dark side.
enum NrPalette {
  blue('Morning Blue'),
  plum('Plum and Cream');

  const NrPalette(this.label);
  final String label;
}

/// Digits of equal width. Every [NrType] style has them; use [NrDigits.digits]
/// for a style from elsewhere.
const nrEqualDigits = [FontFeature.tabularFigures()];

extension NrDigits on TextStyle {
  TextStyle get digits => copyWith(fontFeatures: nrEqualDigits);
}

/// The only four text sizes of the app. Use `nrType` for a style in a screen.
enum NrType {
  /// The first thing on a screen. At most once per screen.
  display(28, 32, -.6),

  /// Page name, question, number in a tab, match percent.
  title(20, 24, -.2),

  /// Row title, button, tab, link and heading when strong; else reading text.
  text(16, 24, 0),

  /// Second line, time and hint; strong for a status word or a tab name.
  small(13, 16, 0);

  const NrType(this.size, this.line, this.spacing);
  final double size;
  final double line;
  final double spacing;

  TextStyle style({bool strong = false, Color? color}) => TextStyle(
    fontFamily: AppTheme.fontFamily,
    fontSize: size,
    height: line / size,
    letterSpacing: spacing,
    fontWeight: this == display || this == title
        ? FontWeight.w700
        : strong
        ? FontWeight.w600
        : FontWeight.w400,
    color: color,
    leadingDistribution: TextLeadingDistribution.even,
    // Counters, times and amounts keep their width when a digit changes.
    fontFeatures: nrEqualDigits,
  );
}

/// Every colour of one theme in one brightness. Screens read it with
/// [NrColors.of] or through the short names in [AppTheme], and never name a
/// colour themselves.
class NrColors extends ThemeExtension<NrColors> {
  const NrColors({
    required this.ground,
    required this.card,
    required this.soft,
    required this.panel,
    required this.text,
    required this.text2,
    required this.hairline,
    required this.controlEdge,
    required this.button,
    required this.onButton,
    required this.link,
    required this.selected,
    required this.selectedEdge,
    required this.needsYouSoft,
    required this.needsYouFill,
    required this.needsYouOn,
    required this.needsYouText,
    required this.needsYouMark,
    required this.confirmed,
    required this.confirmedSoft,
    required this.failed,
    required this.failedSoft,
    required this.barOther,
    required this.rise,
    required this.tint1,
    required this.onTint1,
    required this.tint2,
    required this.onTint2,
    required this.tint3,
    required this.onTint3,
    required this.tint4,
    required this.onTint4,
    required this.lightKey,
    required this.lightFill,
    required this.lightHome,
    required this.lightRunning,
    required this.lightPage,
    required this.lightCore,
    required this.glassTint,
    required this.glassBar,
    required this.glassSheet,
    required this.glassEdge,
    required this.glassShadow,
    required this.cardShadow,
    required this.sheetShadow,
    required this.scrim,
  });

  /// The page.
  final Color ground;

  /// Card, field and solid bar.
  final Color card;

  /// Chip, track and neutral tile.
  final Color soft;

  /// The coloured top of a page that carries its one sentence, [NrPanel].
  final Color panel;

  /// Main text, and all text and icons on a glass bar.
  final Color text;

  /// Second lines and section headings. Never on a bar.
  final Color text2;

  /// Card edge and divider.
  final Color hairline;

  /// Edge of a field, an answer and an outlined button; switch that is off.
  final Color controlEdge;

  /// Main button, switch that is on, progress, today.
  final Color button;
  final Color onButton;

  /// Text that can be tapped; match from 70%.
  final Color link;

  /// Chosen fill, tonal button, open tab.
  final Color selected;
  final Color selectedEdge;

  /// Only the owner can do it: block, button, words, dot and edge.
  final Color needsYouSoft;
  final Color needsYouFill;
  final Color needsYouOn;
  final Color needsYouText;
  final Color needsYouMark;

  /// A result that was proven, never "practice" or "check if sent".
  final Color confirmed;
  final Color confirmedSoft;

  /// A failure.
  final Color failed;
  final Color failedSoft;

  /// Chart, days other than today.
  final Color barOther;

  /// The part of the line of the N that is still to come. Decoration: the
  /// words beside it say the same.
  final Color rise;

  /// Icon tiles: 1 jobs, 2 people and emails, 3 times, 4 profile and answers.
  final Color tint1;
  final Color onTint1;
  final Color tint2;
  final Color onTint2;
  final Color tint3;
  final Color onTint3;
  final Color tint4;
  final Color onTint4;

  /// Lamps of the page light and their strength.
  final Color lightKey;
  final Color lightFill;
  final double lightHome;
  final double lightRunning;
  final double lightPage;
  final double lightCore;

  /// Centre of the light in light mode, as strong as [lightCore].
  static const lightCentre = Color(0xFFFFFFFF);

  /// Glass bars and sheets.
  final Color glassTint;
  final double glassBar;
  final double glassSheet;
  final Color glassEdge;
  final Color glassShadow;
  final Color cardShadow;
  final Color sheetShadow;

  /// Over the page while a sheet is open.
  final Color scrim;

  /// A block that stands for something that is still loading.
  Color get bone => controlEdge.withValues(alpha: .26);

  static NrColors of(BuildContext context) {
    final theme = Theme.of(context);
    return theme.extension<NrColors>() ??
        (theme.brightness == Brightness.dark
            ? morningBlueDark
            : morningBlueLight);
  }

  static NrColors forTheme(NrPalette palette, Brightness brightness) =>
      switch ((palette, brightness)) {
        (NrPalette.blue, Brightness.light) => morningBlueLight,
        (NrPalette.blue, Brightness.dark) => morningBlueDark,
        (NrPalette.plum, Brightness.light) => plumCreamLight,
        (NrPalette.plum, Brightness.dark) => plumCreamDark,
      };

  static const morningBlueLight = NrColors(
    ground: Color(0xFFF5F8FE),
    card: Color(0xFFFFFFFF),
    soft: Color(0xFFEAF0FB),
    panel: Color(0xFFDCE6FF),
    text: Color(0xFF141A2B),
    text2: Color(0xFF4B556D),
    hairline: Color(0xFFDDE4F1),
    controlEdge: Color(0xFF737E97),
    button: Color(0xFF2F54DB),
    onButton: Color(0xFFFFFFFF),
    link: Color(0xFF2445BE),
    selected: Color(0xFFDEE7FF),
    selectedEdge: Color(0xFF2F54DB),
    needsYouSoft: Color(0xFFFFF0DF),
    needsYouFill: Color(0xFFFFB066),
    needsYouOn: Color(0xFF2B1400),
    needsYouText: Color(0xFF8A3D00),
    needsYouMark: Color(0xFFC95C00),
    confirmed: Color(0xFF1B6B3A),
    confirmedSoft: Color(0xFFDFF3E4),
    failed: Color(0xFFB3261E),
    failedSoft: Color(0xFFFCE6E3),
    barOther: Color(0xFF6E8AE4),
    rise: Color(0xFFA3B8F2),
    tint1: Color(0xFFDEE7FF),
    onTint1: Color(0xFF2F50BE),
    tint2: Color(0xFFD8F0F6),
    onTint2: Color(0xFF0B6076),
    tint3: Color(0xFFECE5FA),
    onTint3: Color(0xFF6343A6),
    tint4: Color(0xFFF6E3EE),
    onTint4: Color(0xFF8E3468),
    lightKey: Color(0xFF7FA8FF),
    lightFill: Color(0xFF8FD6F2),
    lightHome: 0.62,
    lightRunning: 0.8,
    lightPage: 0.3,
    lightCore: 0.75,
    glassTint: Color(0xFFEDF3FF),
    glassBar: 0.7,
    glassSheet: 0.84,
    glassEdge: Color(0xE6FFFFFF),
    glassShadow: Color(0x1F1B2F6B),
    cardShadow: Color(0x0F1B2F6B),
    sheetShadow: Color(0x291B2F6B),
    scrim: Color(0x660B1226),
  );

  static const morningBlueDark = NrColors(
    ground: Color(0xFF0D111B),
    card: Color(0xFF182033),
    soft: Color(0xFF252E45),
    panel: Color(0xFF1D2A55),
    text: Color(0xFFF0F3FA),
    text2: Color(0xFFB3BCD1),
    hairline: Color(0xFF303B55),
    controlEdge: Color(0xFF8390AD),
    button: Color(0xFF9DB3FF),
    onButton: Color(0xFF0D1A45),
    link: Color(0xFFA9BCFF),
    selected: Color(0xFF26376A),
    selectedEdge: Color(0xFF9DB3FF),
    needsYouSoft: Color(0xFF3A2A1C),
    needsYouFill: Color(0xFFFFB066),
    needsYouOn: Color(0xFF2B1400),
    needsYouText: Color(0xFFFFBD80),
    needsYouMark: Color(0xFFFFB066),
    confirmed: Color(0xFF74D69A),
    confirmedSoft: Color(0xFF183325),
    failed: Color(0xFFFF8F8F),
    failedSoft: Color(0xFF3D2122),
    barOther: Color(0xFF6680D6),
    rise: Color(0xFF4C61A6),
    tint1: Color(0xFF23315C),
    onTint1: Color(0xFFA9BCFF),
    tint2: Color(0xFF143843),
    onTint2: Color(0xFF86D3E8),
    tint3: Color(0xFF3A2A57),
    onTint3: Color(0xFFD2AEFF),
    tint4: Color(0xFF432A3E),
    onTint4: Color(0xFFF3AEDD),
    lightKey: Color(0xFF3C62D8),
    lightFill: Color(0xFF2A7FA6),
    lightHome: 0.52,
    lightRunning: 0.68,
    lightPage: 0.24,
    lightCore: 0,
    glassTint: Color(0xFF1F2A42),
    glassBar: 0.7,
    glassSheet: 0.72,
    glassEdge: Color(0x2EDCE6FF),
    glassShadow: Color(0x66000000),
    cardShadow: Color(0x00000000),
    sheetShadow: Color(0x00000000),
    scrim: Color(0xA304060C),
  );

  static const plumCreamLight = NrColors(
    ground: Color(0xFFFBF7F1),
    card: Color(0xFFFFFFFF),
    soft: Color(0xFFF3ECE3),
    panel: Color(0xFFF7E0EA),
    text: Color(0xFF271C20),
    text2: Color(0xFF604F55),
    hairline: Color(0xFFE9DFD4),
    controlEdge: Color(0xFF8B7A7C),
    button: Color(0xFF85295F),
    onButton: Color(0xFFFFFFFF),
    link: Color(0xFF7A2456),
    selected: Color(0xFFF8E2EC),
    selectedEdge: Color(0xFF85295F),
    needsYouSoft: Color(0xFFFFF0D6),
    needsYouFill: Color(0xFFFFB45C),
    needsYouOn: Color(0xFF2B1400),
    needsYouText: Color(0xFF834200),
    needsYouMark: Color(0xFFBF6000),
    confirmed: Color(0xFF1F6B45),
    confirmedSoft: Color(0xFFDFF2E6),
    failed: Color(0xFFB3261E),
    failedSoft: Color(0xFFFCE6E3),
    barOther: Color(0xFFBD789F),
    rise: Color(0xFFDDA6C3),
    tint1: Color(0xFFF8E2EC),
    onTint1: Color(0xFF7A2456),
    tint2: Color(0xFFDFEAF7),
    onTint2: Color(0xFF2B588F),
    tint3: Color(0xFFE9E4F8),
    onTint3: Color(0xFF5A46A0),
    tint4: Color(0xFFEFE7DE),
    onTint4: Color(0xFF64564B),
    lightKey: Color(0xFFF09CBF),
    lightFill: Color(0xFFFBCFB4),
    lightHome: 0.55,
    lightRunning: 0.72,
    lightPage: 0.28,
    lightCore: 0.75,
    glassTint: Color(0xFFFFF4F3),
    glassBar: 0.7,
    glassSheet: 0.84,
    glassEdge: Color(0xE6FFFFFF),
    glassShadow: Color(0x1F4A1737),
    cardShadow: Color(0x0F4A1737),
    sheetShadow: Color(0x294A1737),
    scrim: Color(0x661E0D16),
  );

  static const plumCreamDark = NrColors(
    ground: Color(0xFF151012),
    card: Color(0xFF251D21),
    soft: Color(0xFF342A2F),
    panel: Color(0xFF432439),
    text: Color(0xFFF7EFF1),
    text2: Color(0xFFC8B9BE),
    hairline: Color(0xFF43373C),
    controlEdge: Color(0xFF9C8A90),
    button: Color(0xFFDDA3CC),
    onButton: Color(0xFF340F2A),
    link: Color(0xFFE6B5D8),
    selected: Color(0xFF482B40),
    selectedEdge: Color(0xFFDDA3CC),
    needsYouSoft: Color(0xFF3A2B1B),
    needsYouFill: Color(0xFFFFB45C),
    needsYouOn: Color(0xFF2B1400),
    needsYouText: Color(0xFFFFC27D),
    needsYouMark: Color(0xFFFFB45C),
    confirmed: Color(0xFF7FD6A4),
    confirmedSoft: Color(0xFF1A3326),
    failed: Color(0xFFFF9585),
    failedSoft: Color(0xFF43211F),
    barOther: Color(0xFFB06C95),
    rise: Color(0xFF7D4C6D),
    tint1: Color(0xFF482B40),
    onTint1: Color(0xFFE6B5D8),
    tint2: Color(0xFF1E3247),
    onTint2: Color(0xFFA5C9F2),
    tint3: Color(0xFF342D55),
    onTint3: Color(0xFFC8B6FF),
    tint4: Color(0xFF3A322D),
    onTint4: Color(0xFFD3C3B6),
    lightKey: Color(0xFFA33E77),
    lightFill: Color(0xFF7D3B4A),
    lightHome: 0.5,
    lightRunning: 0.66,
    lightPage: 0.24,
    lightCore: 0,
    glassTint: Color(0xFF2F2028),
    glassBar: 0.7,
    glassSheet: 0.72,
    glassEdge: Color(0x2EFFE3F1),
    glassShadow: Color(0x66000000),
    cardShadow: Color(0x00000000),
    sheetShadow: Color(0x00000000),
    scrim: Color(0xA30A0507),
  );

  @override
  NrColors copyWith() => this;

  @override
  NrColors lerp(NrColors? other, double t) => other == null
      ? this
      : NrColors(
          ground: Color.lerp(ground, other.ground, t)!,
          card: Color.lerp(card, other.card, t)!,
          panel: Color.lerp(panel, other.panel, t)!,
          rise: Color.lerp(rise, other.rise, t)!,
          soft: Color.lerp(soft, other.soft, t)!,
          text: Color.lerp(text, other.text, t)!,
          text2: Color.lerp(text2, other.text2, t)!,
          hairline: Color.lerp(hairline, other.hairline, t)!,
          controlEdge: Color.lerp(controlEdge, other.controlEdge, t)!,
          button: Color.lerp(button, other.button, t)!,
          onButton: Color.lerp(onButton, other.onButton, t)!,
          link: Color.lerp(link, other.link, t)!,
          selected: Color.lerp(selected, other.selected, t)!,
          selectedEdge: Color.lerp(selectedEdge, other.selectedEdge, t)!,
          needsYouSoft: Color.lerp(needsYouSoft, other.needsYouSoft, t)!,
          needsYouFill: Color.lerp(needsYouFill, other.needsYouFill, t)!,
          needsYouOn: Color.lerp(needsYouOn, other.needsYouOn, t)!,
          needsYouText: Color.lerp(needsYouText, other.needsYouText, t)!,
          needsYouMark: Color.lerp(needsYouMark, other.needsYouMark, t)!,
          confirmed: Color.lerp(confirmed, other.confirmed, t)!,
          confirmedSoft: Color.lerp(confirmedSoft, other.confirmedSoft, t)!,
          failed: Color.lerp(failed, other.failed, t)!,
          failedSoft: Color.lerp(failedSoft, other.failedSoft, t)!,
          barOther: Color.lerp(barOther, other.barOther, t)!,
          tint1: Color.lerp(tint1, other.tint1, t)!,
          onTint1: Color.lerp(onTint1, other.onTint1, t)!,
          tint2: Color.lerp(tint2, other.tint2, t)!,
          onTint2: Color.lerp(onTint2, other.onTint2, t)!,
          tint3: Color.lerp(tint3, other.tint3, t)!,
          onTint3: Color.lerp(onTint3, other.onTint3, t)!,
          tint4: Color.lerp(tint4, other.tint4, t)!,
          onTint4: Color.lerp(onTint4, other.onTint4, t)!,
          lightKey: Color.lerp(lightKey, other.lightKey, t)!,
          lightFill: Color.lerp(lightFill, other.lightFill, t)!,
          lightHome: lightHome + (other.lightHome - lightHome) * t,
          lightRunning: lightRunning + (other.lightRunning - lightRunning) * t,
          lightPage: lightPage + (other.lightPage - lightPage) * t,
          lightCore: lightCore + (other.lightCore - lightCore) * t,
          glassTint: Color.lerp(glassTint, other.glassTint, t)!,
          glassBar: glassBar + (other.glassBar - glassBar) * t,
          glassSheet: glassSheet + (other.glassSheet - glassSheet) * t,
          glassEdge: Color.lerp(glassEdge, other.glassEdge, t)!,
          glassShadow: Color.lerp(glassShadow, other.glassShadow, t)!,
          cardShadow: Color.lerp(cardShadow, other.cardShadow, t)!,
          sheetShadow: Color.lerp(sheetShadow, other.sheetShadow, t)!,
          scrim: Color.lerp(scrim, other.scrim, t)!,
        );
}

/// Themes and short names for the colours in [NrColors].
class AppTheme {
  AppTheme._();

  /// Bundled Plus Jakarta Sans (assets/fonts), the NextRole design typeface.
  static const fontFamily = 'PlusJakartaSans';

  // Old names of the corners in [NrRadius]. To be deleted.
  static const radiusObject = NrRadius.card;
  static const radiusTile = NrRadius.tile;
  static const radiusField = NrRadius.sheet;

  static bool isDark(BuildContext context) =>
      Theme.of(context).brightness == Brightness.dark;

  static Color bgOf(BuildContext context) => NrColors.of(context).ground;
  static Color surfaceOf(BuildContext context) => NrColors.of(context).card;
  static Color softOf(BuildContext context) => NrColors.of(context).soft;

  /// Card outline and hairline divider.
  static Color borderOf(BuildContext context) => NrColors.of(context).hairline;

  /// Edge of a control: at least 3:1 in every theme.
  static Color fieldBorderOf(BuildContext context) =>
      NrColors.of(context).controlEdge;

  static Color textOf(BuildContext context) => NrColors.of(context).text;
  static Color textSecondaryOf(BuildContext context) =>
      NrColors.of(context).text2;
  static Color textMutedOf(BuildContext context) => NrColors.of(context).text2;
  static Color primaryOf(BuildContext context) => NrColors.of(context).button;

  /// Text and icons on [primaryOf]: white in light mode, dark in dark mode.
  static Color onPrimaryOf(BuildContext context) =>
      NrColors.of(context).onButton;
  static Color primarySoftOf(BuildContext context) =>
      NrColors.of(context).selected;
  static Color primaryTextOf(BuildContext context) => NrColors.of(context).link;
  static Color successOf(BuildContext context) =>
      NrColors.of(context).confirmed;
  static Color successSoftOf(BuildContext context) =>
      NrColors.of(context).confirmedSoft;
  static Color warnOf(BuildContext context) =>
      NrColors.of(context).needsYouText;
  static Color warnSoftOf(BuildContext context) =>
      NrColors.of(context).needsYouSoft;
  static Color errorOf(BuildContext context) => NrColors.of(context).failed;
  static Color errorSoftOf(BuildContext context) =>
      NrColors.of(context).failedSoft;

  /// The surface everything is read on. Solid in every theme.
  static ShapeDecoration cardDecoration(
    BuildContext context, {
    Color? color,
    Color? edge,
  }) {
    final c = NrColors.of(context);
    return ShapeDecoration(
      color: color ?? c.card,
      shape: nrShape(
        NrRadius.card,
        side: BorderSide(color: edge ?? c.hairline),
      ),
      shadows: c.cardShadow.a == 0
          ? null
          : [
              BoxShadow(
                color: c.cardShadow,
                offset: const Offset(0, 2),
                blurRadius: 8,
              ),
            ],
    );
  }

  static final _themes = <(NrPalette, Brightness), ThemeData>{};

  static ThemeData themeFor(NrPalette palette, Brightness brightness) =>
      _themes.putIfAbsent(
        (palette, brightness),
        () => _build(
          NrColors.forTheme(palette, brightness),
          NrColors.forTheme(
            palette,
            brightness == Brightness.dark ? Brightness.light : Brightness.dark,
          ),
          brightness,
        ),
      );

  static ThemeData get lightTheme => themeFor(NrPalette.blue, Brightness.light);
  static ThemeData get darkTheme => themeFor(NrPalette.blue, Brightness.dark);

  /// [other] is the same palette in the other brightness, for a snack bar.
  static ThemeData _build(NrColors c, NrColors other, Brightness brightness) {
    final dark = brightness == Brightness.dark;
    final scheme = ColorScheme(
      brightness: brightness,
      primary: c.button,
      onPrimary: c.onButton,
      primaryContainer: c.selected,
      onPrimaryContainer: c.link,
      secondary: c.text2,
      onSecondary: c.card,
      secondaryContainer: c.soft,
      onSecondaryContainer: c.text,
      tertiary: c.link,
      onTertiary: c.card,
      tertiaryContainer: c.selected,
      onTertiaryContainer: c.link,
      error: c.failed,
      onError: dark ? c.failedSoft : c.card,
      errorContainer: c.failedSoft,
      onErrorContainer: c.failed,
      surface: c.card,
      onSurface: c.text,
      onSurfaceVariant: c.text2,
      surfaceContainerLowest: c.ground,
      surfaceContainerLow: c.card,
      surfaceContainer: c.card,
      surfaceContainerHigh: c.soft,
      surfaceContainerHighest: c.soft,
      surfaceTint: Colors.transparent,
      outline: c.controlEdge,
      outlineVariant: c.hairline,
      inverseSurface: c.text,
      onInverseSurface: c.ground,
      inversePrimary: other.link,
      scrim: c.scrim,
    );
    final display = NrType.display.style(color: c.text);
    final title = NrType.title.style(color: c.text);
    final strong = NrType.text.style(strong: true, color: c.text);
    final reading = NrType.text.style(color: c.text);
    final small = NrType.small.style(color: c.text2);
    final smallStrong = NrType.small.style(strong: true, color: c.text);
    final rounded = nrShape(NrRadius.card);
    final control = nrShape(NrRadius.control);
    OutlineInputBorder field(Color color, [double width = 1]) =>
        OutlineInputBorder(
          // The label stands above the field, so the words start at 16.
          gapPadding: 0,
          borderRadius: BorderRadius.circular(NrRadius.control),
          borderSide: BorderSide(color: color, width: width),
        );
    ButtonStyle button(
      ButtonStyle base, {
      double height = s48,
      double side = s16,
    }) => base.copyWith(
      minimumSize: WidgetStatePropertyAll(Size(s48, height)),
      tapTargetSize: MaterialTapTargetSize.padded,
      padding: WidgetStatePropertyAll(
        EdgeInsets.symmetric(horizontal: side, vertical: s8),
      ),
      shape: const WidgetStatePropertyAll(StadiumBorder()),
      // The colour comes from the button itself.
      textStyle: WidgetStatePropertyAll(NrType.text.style(strong: true)),
      iconSize: const WidgetStatePropertyAll(s24),
    );
    final base = ThemeData(
      useMaterial3: true,
      colorScheme: scheme,
      fontFamily: fontFamily,
      extensions: [c],
    );
    return base.copyWith(
      materialTapTargetSize: MaterialTapTargetSize.padded,
      pageTransitionsTheme: const PageTransitionsTheme(
        builders: {TargetPlatform.android: NrPageTransitionsBuilder()},
      ),
      scaffoldBackgroundColor: c.ground,
      canvasColor: c.ground,
      textTheme: base.textTheme.copyWith(
        displayLarge: display,
        displayMedium: display,
        displaySmall: display,
        headlineLarge: display,
        headlineMedium: display,
        headlineSmall: title,
        titleLarge: title,
        titleMedium: strong,
        titleSmall: strong,
        bodyLarge: reading,
        bodyMedium: reading,
        bodySmall: small,
        labelLarge: strong,
        labelMedium: smallStrong,
        labelSmall: smallStrong,
      ),
      appBarTheme: AppBarTheme(
        toolbarHeight: s56,
        titleSpacing: s4,
        backgroundColor: c.ground,
        foregroundColor: c.text,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        scrolledUnderElevation: 0,
        centerTitle: false,
        titleTextStyle: title,
      ),
      cardTheme: CardThemeData(
        color: c.card,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        margin: EdgeInsets.zero,
        shape: rounded.copyWith(side: BorderSide(color: c.hairline)),
      ),
      listTileTheme: ListTileThemeData(
        iconColor: c.text2,
        titleTextStyle: strong,
        subtitleTextStyle: small,
        minVerticalPadding: s8,
        shape: rounded,
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: c.card,
        contentPadding: const EdgeInsets.all(s16),
        border: field(c.controlEdge),
        enabledBorder: field(c.controlEdge),
        focusedBorder: field(c.selectedEdge, 2),
        errorBorder: field(c.failed),
        focusedErrorBorder: field(c.failed, 2),
        labelStyle: NrType.text.style(color: c.text2),
        hintStyle: NrType.text.style(color: c.text2),
        helperStyle: small,
        errorStyle: NrType.small.style(color: c.failed),
        prefixIconColor: c.text2,
        suffixIconColor: c.text2,
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: button(
          FilledButton.styleFrom(
            backgroundColor: c.button,
            foregroundColor: c.onButton,
            disabledBackgroundColor: c.soft,
            disabledForegroundColor: c.text2,
          ),
          side: s24,
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: button(
          OutlinedButton.styleFrom(
            foregroundColor: c.text,
            backgroundColor: c.card,
            disabledForegroundColor: c.text2,
            side: BorderSide(color: c.controlEdge),
          ),
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: button(
          TextButton.styleFrom(
            foregroundColor: c.link,
            disabledForegroundColor: c.text2,
          ),
          side: s8,
        ),
      ),
      iconButtonTheme: IconButtonThemeData(
        style: IconButton.styleFrom(
          minimumSize: const Size.square(s48),
          iconSize: s24,
          tapTargetSize: MaterialTapTargetSize.padded,
        ),
      ),
      floatingActionButtonTheme: FloatingActionButtonThemeData(
        backgroundColor: c.button,
        foregroundColor: c.onButton,
        elevation: 2,
        highlightElevation: 2,
        shape: const StadiumBorder(),
        extendedTextStyle: NrType.text.style(strong: true),
      ),
      chipTheme: ChipThemeData(
        backgroundColor: c.card,
        selectedColor: c.selected,
        secondarySelectedColor: c.selected,
        checkmarkColor: c.link,
        deleteIconColor: c.text2,
        labelStyle: NrType.small.style(
          strong: true,
          color: WidgetStateColor.resolveWith(
            (s) => s.contains(WidgetState.selected) ? c.link : c.text,
          ),
        ),
        secondaryLabelStyle: NrType.small.style(strong: true, color: c.link),
        labelPadding: const EdgeInsets.symmetric(horizontal: s4),
        padding: const EdgeInsets.all(s8),
        side: WidgetStateBorderSide.resolveWith(
          (s) => s.contains(WidgetState.selected)
              ? BorderSide(color: c.selectedEdge, width: 2)
              : BorderSide(color: c.controlEdge),
        ),
        shape: const StadiumBorder(),
      ),
      switchTheme: SwitchThemeData(
        thumbColor: WidgetStateProperty.resolveWith(
          (s) => s.contains(WidgetState.selected) ? c.onButton : c.controlEdge,
        ),
        trackOutlineColor: WidgetStateProperty.resolveWith(
          (s) => s.contains(WidgetState.selected) ? c.button : c.controlEdge,
        ),
        trackColor: WidgetStateProperty.resolveWith(
          (s) => s.contains(WidgetState.selected) ? c.button : c.card,
        ),
      ),
      checkboxTheme: CheckboxThemeData(
        shape: nrShape(NrRadius.tile),
        side: BorderSide(color: c.controlEdge, width: 2),
        checkColor: WidgetStatePropertyAll(c.onButton),
      ),
      progressIndicatorTheme: ProgressIndicatorThemeData(
        color: c.button,
        linearTrackColor: c.soft,
        linearMinHeight: s8,
        borderRadius: BorderRadius.circular(s4),
      ),
      navigationRailTheme: NavigationRailThemeData(
        backgroundColor: c.card,
        indicatorColor: c.selected,
        selectedIconTheme: IconThemeData(color: c.link, size: s24),
        unselectedIconTheme: IconThemeData(color: c.text, size: s24),
        selectedLabelTextStyle: smallStrong,
        unselectedLabelTextStyle: smallStrong,
      ),
      dividerTheme: DividerThemeData(color: c.hairline, thickness: 1, space: 1),
      popupMenuTheme: PopupMenuThemeData(
        color: c.card,
        surfaceTintColor: Colors.transparent,
        labelTextStyle: WidgetStatePropertyAll(reading),
        shape: rounded.copyWith(side: BorderSide(color: c.hairline)),
      ),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: c.text,
        contentTextStyle: NrType.text.style(color: c.ground),
        actionTextColor: other.link,
        closeIconColor: c.ground,
        shape: control,
        elevation: 0,
        insetPadding: const EdgeInsets.all(s8),
        behavior: SnackBarBehavior.floating,
      ),
      dialogTheme: DialogThemeData(
        // More room for the words of a warning on a small phone.
        insetPadding: const EdgeInsets.symmetric(
          horizontal: s16,
          vertical: s24,
        ),
        constraints: const BoxConstraints(minWidth: 280, maxWidth: 400),
        backgroundColor: c.card,
        surfaceTintColor: Colors.transparent,
        barrierColor: c.scrim,
        titleTextStyle: title,
        contentTextStyle: reading,
        shape: rounded,
      ),
      // Every sheet is an `NrSheet`, which draws its own surface and handle.
      bottomSheetTheme: BottomSheetThemeData(
        backgroundColor: Colors.transparent,
        surfaceTintColor: Colors.transparent,
        shadowColor: Colors.transparent,
        elevation: 0,
        modalElevation: 0,
        modalBarrierColor: c.scrim,
        dragHandleColor: Colors.transparent,
        dragHandleSize: Size.zero,
      ),
    );
  }
}
