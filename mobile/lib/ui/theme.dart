import 'package:flutter/material.dart';

/// Shared colour roles and controls for all NextRole surfaces.
///
/// Light sits on clean white, dark on neutral graphite. Cobalt is the one
/// dominant colour; apricot always means "needs you"; green is confirmed
/// success; red is failure.
class AppTheme {
  AppTheme._();

  /// Bundled Plus Jakarta Sans (assets/fonts), the NextRole design typeface.
  static const fontFamily = 'PlusJakartaSans';

  // Brand cobalt. White text on it is 6:1.
  static const primary = Color(0xFF2B4BF2);
  static const nextRoleBlue = primary;
  static const nextRoleSky = Color(0xFF2340D9);
  static const nextRoleIndigo = Color(0xFF1B2FA8);
  static const nextRoleSkyDeep = Color(0xFF1B2FA8);

  /// Darker cobalt for wells drawn on a cobalt field (switch tracks, tiles).
  static const primaryPressed = Color(0xFF1F39C8);

  // Light tokens
  static const lightBackground = Color(0xFFFFFFFF);
  static const lightSurface = Color(0xFFFFFFFF);
  static const lightSurfaceSoft = Color(0xFFF3F4F6);
  static const lightBorder = Color(0xFFE4E6EA);
  // Non-text boundary for form controls (>= 3:1 on white and on the soft fill).
  static const lightFieldBorder = Color(0xFF7F8591);
  static const lightOutline = Color(0xFFCDD1D8);
  static const lightTextPrimary = Color(0xFF0F1115);
  static const lightTextSecondary = Color(0xFF3D424C);
  static const lightTextMuted = Color(0xFF5C626E);
  static const lightPrimarySoft = Color(0xFFE9EDFF);
  static const lightPrimaryText = Color(0xFF2340D9);
  static const lightSuccess = Color(0xFF04704E);
  static const lightSuccessSoft = Color(0xFFDDF5EA);
  static const lightWarning = Color(0xFF944000);
  static const lightWarningSoft = Color(0xFFFFEAD6);
  static const lightError = Color(0xFFB91C1C);
  static const lightErrorSoft = Color(0xFFFDE7E7);
  static const lightLavender = lightPrimaryText;
  static const lightLavenderSoft = lightPrimarySoft;

  // Dark tokens
  static const primaryLight = Color(0xFFA9B8FF);
  static const primaryContainer = Color(0xFF1E2747);
  static const heroGradientStart = primary;
  static const secondary = Color(0xFFA3A9B5);
  static const secondaryLight = Color(0xFFC9CDD5);
  static const secondaryContainer = Color(0xFF22252B);
  static const success = Color(0xFF4ED8A0);
  static const successLight = Color(0xFF7BE7BC);
  static const successContainer = Color(0xFF14302A);
  static const warning = Color(0xFFFFB169);
  static const warningLight = Color(0xFFFFCB99);
  static const warningContainer = Color(0xFF3A2614);
  static const error = Color(0xFFFF8A8A);
  static const errorLight = Color(0xFFFFBDBD);
  static const errorContainer = Color(0xFF3C1D20);
  static const info = primaryLight;
  static const infoContainer = primaryContainer;
  static const darkLavender = primaryLight;
  static const darkLavenderSoft = primaryContainer;

  static const space4 = 4.0;
  static const space8 = 8.0;
  static const space12 = 12.0;
  static const space16 = 16.0;
  static const space20 = 20.0;
  static const space24 = 24.0;
  static const space32 = 32.0;

  /// Objects: cards, inputs, grouped rows.
  static const radiusObject = 16.0;

  /// Large fields and sheets.
  static const radiusField = 24.0;

  static const background = Color(0xFF0C0D10);
  static const surface = Color(0xFF15171B);
  static const card = Color(0xFF15171B);
  static const cardElevated = Color(0xFF1E2126);
  static const border = Color(0xFF4A4F5A);
  // Non-text boundary for form controls, >= 3:1 against the dark card.
  static const borderSubtle = Color(0xFF747A87);
  static const darkCardBorder = Color(0xFF2A2D34);
  static const textPrimary = Color(0xFFF5F6F8);
  static const textSecondary = Color(0xFFC9CDD5);
  static const textMuted = Color(0xFFA3A9B5);

  // Brightness-aware semantic helpers
  static bool isDark(BuildContext context) =>
      Theme.of(context).brightness == Brightness.dark;

  static Color _of(BuildContext context, Color light, Color dark) =>
      isDark(context) ? dark : light;

  static Color bgOf(BuildContext context) =>
      _of(context, lightBackground, background);

  static Color surfaceOf(BuildContext context) =>
      _of(context, lightSurface, surface);

  /// Tonal fill that separates a group from the ground without a border.
  static Color softOf(BuildContext context) =>
      _of(context, lightSurfaceSoft, cardElevated);

  /// Card outline and hairline divider.
  static Color borderOf(BuildContext context) =>
      _of(context, lightBorder, darkCardBorder);

  /// Form-field outline: >= 3:1 boundary contrast in both modes.
  static Color fieldBorderOf(BuildContext context) =>
      _of(context, lightFieldBorder, borderSubtle);

  static Color textOf(BuildContext context) =>
      _of(context, lightTextPrimary, textPrimary);

  static Color textSecondaryOf(BuildContext context) =>
      _of(context, lightTextSecondary, textSecondary);

  static Color textMutedOf(BuildContext context) =>
      _of(context, lightTextMuted, textMuted);

  static Color primaryOf(BuildContext context) =>
      _of(context, primary, primaryLight);

  static Color primarySoftOf(BuildContext context) =>
      _of(context, lightPrimarySoft, primaryContainer);

  static Color primaryTextOf(BuildContext context) =>
      _of(context, lightPrimaryText, primaryLight);

  static Color successOf(BuildContext context) =>
      _of(context, lightSuccess, success);

  static Color successSoftOf(BuildContext context) =>
      _of(context, lightSuccessSoft, successContainer);

  static Color warnOf(BuildContext context) =>
      _of(context, lightWarning, warning);

  static Color warnSoftOf(BuildContext context) =>
      _of(context, lightWarningSoft, warningContainer);

  static Color errorOf(BuildContext context) => _of(context, lightError, error);

  static Color errorSoftOf(BuildContext context) =>
      _of(context, lightErrorSoft, errorContainer);

  static Color primaryDeepOf(BuildContext context) => primaryOf(context);

  static Color primarySkyOf(BuildContext context) => primaryOf(context);

  static Color navActiveOf(BuildContext context) => primaryOf(context);

  /// Floating navigation pill.
  static Color navBgOf(BuildContext context) =>
      _of(context, lightSurface, const Color(0xFF23262C));

  static Color warnAccentOf(BuildContext context) => warnOf(context);

  /// Solid apricot, the "needs you" signal: dots, counts and the one button
  /// inside a needs-you block. Pair with [onNeedsYou] text (>= 7:1).
  static const needsYou = Color(0xFFFFA352);
  static const onNeedsYou = Color(0xFF2B1400);

  static Color lavenderOf(BuildContext context) => primaryTextOf(context);

  static Color lavenderSoftOf(BuildContext context) => primarySoftOf(context);

  /// Cards are flat; only the floating navigation and sheets cast a shadow.
  static List<BoxShadow> cardShadowOf(BuildContext context) => const [];

  static List<BoxShadow> floatShadowOf(BuildContext context) => [
    BoxShadow(
      color: _of(context, const Color(0x240F1115), const Color(0x99000000)),
      offset: const Offset(0, 8),
      blurRadius: 24,
    ),
    BoxShadow(
      color: _of(context, const Color(0x0F0F1115), const Color(0x66000000)),
      offset: const Offset(0, 1),
      blurRadius: 3,
    ),
  ];

  static BoxDecoration cardDecoration(
    BuildContext context, {
    double radius = radiusObject,
    Color? color,
    Border? border,
  }) => BoxDecoration(
    color: color ?? surfaceOf(context),
    borderRadius: BorderRadius.circular(radius),
    border: border ?? Border.all(color: borderOf(context)),
  );

  /// The confident cobalt field.
  static BoxDecoration heroDecoration({double radius = radiusField}) =>
      BoxDecoration(
        borderRadius: BorderRadius.circular(radius),
        color: primary,
      );

  static BoxDecoration heroHighlight({double radius = radiusField}) =>
      BoxDecoration(borderRadius: BorderRadius.circular(radius));

  /// Flat on purpose: the name stays for callers that need a Gradient.
  static const LinearGradient buttonGradient = LinearGradient(
    colors: [primary, primary],
  );

  static final ThemeData darkTheme = _build(
    const ColorScheme.dark(
      primary: primaryLight,
      onPrimary: Color(0xFF0B1440),
      primaryContainer: primaryContainer,
      onPrimaryContainer: primaryLight,
      secondary: secondary,
      onSecondary: Color(0xFF15171B),
      secondaryContainer: secondaryContainer,
      onSecondaryContainer: secondaryLight,
      tertiary: info,
      onTertiary: Color(0xFF0B1440),
      tertiaryContainer: infoContainer,
      onTertiaryContainer: info,
      surface: surface,
      onSurface: textPrimary,
      onSurfaceVariant: textSecondary,
      surfaceContainerLowest: background,
      surfaceContainerLow: surface,
      surfaceContainer: card,
      surfaceContainerHigh: cardElevated,
      surfaceContainerHighest: cardElevated,
      surfaceTint: Colors.transparent,
      outline: border,
      outlineVariant: darkCardBorder,
      inverseSurface: textPrimary,
      onInverseSurface: background,
      inversePrimary: primary,
      error: error,
      onError: Color(0xFF3C1D20),
      errorContainer: errorContainer,
      onErrorContainer: errorLight,
    ),
    ground: background,
    soft: cardElevated,
    hairline: darkCardBorder,
    fieldBorder: borderSubtle,
    fieldFill: surface,
    muted: textMuted,
    link: primaryLight,
    offTrack: const Color(0xFF4A4F5A),
    toast: const Color(0xFF2E323A),
  );

  static final ThemeData lightTheme = _build(
    const ColorScheme.light(
      primary: primary,
      onPrimary: Colors.white,
      primaryContainer: lightPrimarySoft,
      onPrimaryContainer: lightPrimaryText,
      secondary: lightTextSecondary,
      onSecondary: Colors.white,
      secondaryContainer: lightSurfaceSoft,
      onSecondaryContainer: lightTextPrimary,
      tertiary: nextRoleSky,
      onTertiary: Colors.white,
      tertiaryContainer: lightPrimarySoft,
      onTertiaryContainer: lightPrimaryText,
      surface: lightSurface,
      onSurface: lightTextPrimary,
      onSurfaceVariant: lightTextSecondary,
      surfaceContainerLowest: lightBackground,
      surfaceContainerLow: lightSurface,
      surfaceContainer: lightSurface,
      surfaceContainerHigh: lightSurfaceSoft,
      surfaceContainerHighest: lightSurfaceSoft,
      surfaceTint: Colors.transparent,
      outline: lightOutline,
      outlineVariant: lightBorder,
      inverseSurface: lightTextPrimary,
      onInverseSurface: Colors.white,
      inversePrimary: primaryLight,
      error: lightError,
      onError: Colors.white,
      errorContainer: lightErrorSoft,
      onErrorContainer: Color(0xFF7F1D1D),
    ),
    ground: lightBackground,
    soft: lightSurfaceSoft,
    hairline: lightBorder,
    fieldBorder: lightFieldBorder,
    fieldFill: lightSurface,
    muted: lightTextMuted,
    link: lightPrimaryText,
    offTrack: const Color(0xFFB9BEC8),
    toast: lightTextPrimary,
  );

  static ThemeData _build(
    ColorScheme scheme, {
    required Color ground,
    required Color soft,
    required Color hairline,
    required Color fieldBorder,
    required Color fieldFill,
    required Color muted,
    required Color link,
    required Color offTrack,
    required Color toast,
  }) {
    final text = scheme.onSurface;
    final text2 = scheme.onSurfaceVariant;
    TextStyle style(
      double size,
      FontWeight weight, {
      Color? color,
      double height = 1.4,
      double spacing = 0,
    }) => TextStyle(
      fontFamily: fontFamily,
      fontSize: size,
      fontWeight: weight,
      height: height,
      letterSpacing: spacing,
      color: color ?? text,
    );
    OutlineInputBorder field(Color color, [double width = 1]) =>
        OutlineInputBorder(
          borderRadius: BorderRadius.circular(radiusObject),
          borderSide: BorderSide(color: color, width: width),
        );
    ButtonStyle button(
      ButtonStyle base, {
      required double height,
      double size = 14.5,
    }) => base.copyWith(
      minimumSize: WidgetStatePropertyAll(Size(48, height)),
      tapTargetSize: MaterialTapTargetSize.padded,
      shape: const WidgetStatePropertyAll(StadiumBorder()),
      textStyle: WidgetStatePropertyAll(
        TextStyle(
          fontFamily: fontFamily,
          fontSize: size,
          height: 1.25,
          fontWeight: FontWeight.w700,
        ),
      ),
    );
    final base = ThemeData(
      useMaterial3: true,
      colorScheme: scheme,
      fontFamily: fontFamily,
    );
    return base.copyWith(
      materialTapTargetSize: MaterialTapTargetSize.padded,
      scaffoldBackgroundColor: ground,
      canvasColor: ground,
      textTheme: base.textTheme.copyWith(
        displaySmall: style(40, FontWeight.w800, height: 1.1, spacing: -1.2),
        headlineMedium: style(28, FontWeight.w800, height: 1.2, spacing: -.7),
        headlineSmall: style(22, FontWeight.w800, height: 1.25, spacing: -.4),
        titleLarge: style(18, FontWeight.w700, height: 1.3, spacing: -.2),
        titleMedium: style(16, FontWeight.w700, height: 1.35, spacing: -.1),
        titleSmall: style(14, FontWeight.w700, height: 1.35),
        bodyLarge: style(15, FontWeight.w500, height: 1.45),
        bodyMedium: style(14.5, FontWeight.w400, height: 1.45, color: text2),
        bodySmall: style(13, FontWeight.w400, color: muted),
        labelLarge: style(14.5, FontWeight.w700, height: 1.3),
        labelMedium: style(13, FontWeight.w600, height: 1.3),
        labelSmall: style(12, FontWeight.w600, height: 1.3),
      ),
      appBarTheme: AppBarTheme(
        titleSpacing: 8,
        backgroundColor: ground,
        foregroundColor: text,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        scrolledUnderElevation: 0,
        centerTitle: false,
        titleTextStyle: style(20, FontWeight.w800, height: 1.25, spacing: -.4),
      ),
      cardTheme: CardThemeData(
        color: scheme.surface,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(radiusObject),
          side: BorderSide(color: hairline),
        ),
      ),
      listTileTheme: ListTileThemeData(
        iconColor: muted,
        titleTextStyle: style(15, FontWeight.w600),
        subtitleTextStyle: style(13, FontWeight.w400, color: muted),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(radiusObject),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: fieldFill,
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 16,
          vertical: 15,
        ),
        border: field(fieldBorder),
        enabledBorder: field(fieldBorder),
        focusedBorder: field(scheme.primary, 2),
        errorBorder: field(scheme.error),
        focusedErrorBorder: field(scheme.error, 2),
        labelStyle: TextStyle(color: text2),
        hintStyle: TextStyle(color: muted),
        helperStyle: TextStyle(color: muted, fontSize: 13, height: 1.35),
        errorStyle: TextStyle(color: scheme.error, fontSize: 13, height: 1.35),
        prefixIconColor: muted,
        suffixIconColor: muted,
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: button(
          FilledButton.styleFrom(
            backgroundColor: primary,
            foregroundColor: Colors.white,
            padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 12),
          ),
          height: 52,
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: button(
          // The second action beside a primary: a cobalt tint, like
          // NrButtonKind.tonal, so every pill on a screen is one family.
          OutlinedButton.styleFrom(
            backgroundColor: scheme.primaryContainer,
            foregroundColor: link,
            disabledBackgroundColor: soft,
            disabledForegroundColor: muted,
            side: BorderSide.none,
            padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 12),
          ),
          height: 48,
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: button(
          TextButton.styleFrom(
            foregroundColor: link,
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
          ),
          height: 48,
          size: 14,
        ),
      ),
      iconButtonTheme: IconButtonThemeData(
        style: IconButton.styleFrom(
          minimumSize: const Size.square(48),
          tapTargetSize: MaterialTapTargetSize.padded,
        ),
      ),
      floatingActionButtonTheme: const FloatingActionButtonThemeData(
        backgroundColor: primary,
        foregroundColor: Colors.white,
        elevation: 2,
        highlightElevation: 2,
        shape: StadiumBorder(),
        extendedTextStyle: TextStyle(
          fontFamily: fontFamily,
          fontSize: 14.5,
          fontWeight: FontWeight.w700,
        ),
      ),
      chipTheme: ChipThemeData(
        backgroundColor: soft,
        // Chosen is solid cobalt everywhere, the same as NrChip.
        selectedColor: primary,
        secondarySelectedColor: primary,
        checkmarkColor: Colors.white,
        labelStyle: style(
          13.5,
          FontWeight.w600,
          color: WidgetStateColor.resolveWith(
            (s) => s.contains(WidgetState.selected) ? Colors.white : text2,
          ),
          height: 1.3,
        ),
        secondaryLabelStyle: style(
          13.5,
          FontWeight.w600,
          color: Colors.white,
          height: 1.3,
        ),
        labelPadding: const EdgeInsets.symmetric(horizontal: 4),
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
        side: BorderSide.none,
        shape: const StadiumBorder(),
      ),
      switchTheme: SwitchThemeData(
        thumbColor: const WidgetStatePropertyAll(Colors.white),
        trackOutlineColor: const WidgetStatePropertyAll(Colors.transparent),
        trackColor: WidgetStateProperty.resolveWith(
          (s) => s.contains(WidgetState.selected) ? primary : offTrack,
        ),
      ),
      checkboxTheme: CheckboxThemeData(
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(6)),
        side: BorderSide(color: fieldBorder, width: 1.6),
      ),
      progressIndicatorTheme: ProgressIndicatorThemeData(
        color: scheme.primary,
        linearTrackColor: soft,
        linearMinHeight: 6,
        borderRadius: BorderRadius.circular(999),
      ),
      navigationRailTheme: NavigationRailThemeData(
        backgroundColor: ground,
        indicatorColor: primary,
        selectedIconTheme: const IconThemeData(color: Colors.white),
        unselectedIconTheme: IconThemeData(color: muted),
        selectedLabelTextStyle: style(13, FontWeight.w700, color: link),
        unselectedLabelTextStyle: style(13, FontWeight.w600, color: muted),
      ),
      dividerTheme: DividerThemeData(color: hairline, thickness: 1, space: 1),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: toast,
        contentTextStyle: style(14, FontWeight.w600, color: Colors.white),
        actionTextColor: primaryLight,
        closeIconColor: Colors.white,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(radiusObject),
        ),
        behavior: SnackBarBehavior.floating,
      ),
      dialogTheme: DialogThemeData(
        backgroundColor: scheme.surface,
        titleTextStyle: style(20, FontWeight.w800, height: 1.3, spacing: -.3),
        contentTextStyle: style(
          15,
          FontWeight.w400,
          color: text2,
          height: 1.45,
        ),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(radiusField),
        ),
      ),
      bottomSheetTheme: BottomSheetThemeData(
        backgroundColor: scheme.surface,
        surfaceTintColor: Colors.transparent,
        dragHandleColor: fieldBorder.withValues(alpha: .5),
        shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(
            top: Radius.circular(radiusField),
          ),
        ),
      ),
    );
  }
}
