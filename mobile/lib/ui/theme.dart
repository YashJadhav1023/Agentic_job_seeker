import 'package:flutter/material.dart';

/// NextRole design system: crisp sky-blue/indigo light theme by default with a
/// matched dark theme and brightness-aware helpers so every screen stays high
/// contrast in both modes.
class AppTheme {
  AppTheme._();

  /// Bundled Plus Jakarta Sans (assets/fonts), the NextRole design typeface.
  static const fontFamily = 'PlusJakartaSans';

  // Brand & NextRole palette
  static const primary = Color(0xFF315FC4);
  static const nextRoleSky = Color(0xFF0EA5E9);
  static const nextRoleBlue = Color(0xFF2563EB);
  static const nextRoleIndigo = Color(0xFF4F46E5);
  static const nextRoleSkyDeep = Color(0xFF0369A1);

  // Light tokens (NextRole HTML demo)
  static const lightBackground = Color(0xFFF5F8FC);
  static const lightSurface = Color(0xFFFFFFFF);
  static const lightSurfaceSoft = Color(0xFFF0F4FA);
  static const lightBorder = Color(0xFFE5EBF3);
  static const lightOutline = Color(0xFFCBD5E1);
  static const lightTextPrimary = Color(0xFF0F172A);
  static const lightTextSecondary = Color(0xFF475569);
  static const lightTextMuted = Color(0xFF64748B);
  static const lightPrimarySoft = Color(0xFFE0F2FE);
  static const lightPrimaryText = Color(0xFF0369A1);
  static const lightSuccess = Color(0xFF059669);
  static const lightSuccessSoft = Color(0xFFECFDF5);
  static const lightWarning = Color(0xFFB45309);
  static const lightWarningSoft = Color(0xFFFFFBEB);
  static const lightError = Color(0xFFB91C1C);
  static const lightErrorSoft = Color(0xFFFEE2E2);
  static const lightLavender = Color(0xFF7C3AED);
  static const lightLavenderSoft = Color(0xFFF3E8FF);

  // Dark tokens (NextRole dark theme)
  static const primaryLight = Color(0xFF7DD3FC);
  static const primaryContainer = Color(0xFF1A2B45);
  static const heroGradientStart = Color(0xFF1A263A);
  static const secondary = Color(0xFF94A3B8);
  static const secondaryLight = Color(0xFFCBD5E1);
  static const secondaryContainer = Color(0xFF1A2335);
  static const success = Color(0xFF34D399);
  static const successLight = Color(0xFF6EE7B7);
  static const successContainer = Color(0xFF103329);
  static const warning = Color(0xFFFBBF24);
  static const warningLight = Color(0xFFFDE68A);
  static const warningContainer = Color(0xFF3A2B14);
  static const error = Color(0xFFF87171);
  static const errorLight = Color(0xFFFECACA);
  static const errorContainer = Color(0xFF3F1D24);
  static const info = Color(0xFF7DD3FC);
  static const infoContainer = Color(0xFF183047);
  static const darkLavender = Color(0xFFA78BFA);
  static const darkLavenderSoft = Color(0x24A78BFA);

  static const space4 = 4.0;
  static const space8 = 8.0;
  static const space12 = 12.0;
  static const space16 = 16.0;
  static const space20 = 20.0;
  static const space24 = 24.0;
  static const space32 = 32.0;

  static const background = Color(0xFF0B101B);
  static const surface = Color(0xFF121927);
  static const card = Color(0xFF121927);
  static const cardElevated = Color(0xFF1A2335);
  static const border = Color(0xFF475569);
  // Non-text boundary for form controls, kept >= 3.0:1 against the dark card (#121927).
  static const borderSubtle = Color(0xFF5B7090);

  // NextRole dark --border: white at 8%, for cards, dividers and navigation.
  static const darkCardBorder = Color(0x14FFFFFF);
  static const textPrimary = Color(0xFFF8FAFC);
  static const textSecondary = Color(0xFFCBD5E1);
  static const textMuted = Color(0xFF94A3B8);

  // Brightness-aware semantic helpers
  static bool isDark(BuildContext context) =>
      Theme.of(context).brightness == Brightness.dark;

  static Color bgOf(BuildContext context) =>
      isDark(context) ? background : lightBackground;

  static Color surfaceOf(BuildContext context) =>
      isDark(context) ? surface : lightSurface;

  static Color softOf(BuildContext context) =>
      isDark(context) ? cardElevated : lightSurfaceSoft;

  /// Card / divider border (HTML --border).
  static Color borderOf(BuildContext context) =>
      isDark(context) ? darkCardBorder : lightBorder;

  /// Form-field outline: HTML --border in Light, a 3:1 boundary in Dark.
  static Color fieldBorderOf(BuildContext context) =>
      isDark(context) ? borderSubtle : lightBorder;

  static Color textOf(BuildContext context) =>
      isDark(context) ? textPrimary : lightTextPrimary;

  static Color textSecondaryOf(BuildContext context) =>
      isDark(context) ? textSecondary : lightTextSecondary;

  static Color textMutedOf(BuildContext context) =>
      isDark(context) ? textMuted : lightTextMuted;

  static Color primaryOf(BuildContext context) =>
      isDark(context) ? primaryLight : nextRoleBlue;

  static Color primarySoftOf(BuildContext context) =>
      isDark(context) ? const Color(0x2438BDF8) : lightPrimarySoft;

  static Color primaryTextOf(BuildContext context) =>
      isDark(context) ? primaryLight : lightPrimaryText;

  static Color successOf(BuildContext context) =>
      isDark(context) ? success : lightSuccess;

  static Color successSoftOf(BuildContext context) =>
      isDark(context) ? const Color(0x2410B981) : lightSuccessSoft;

  static Color warnOf(BuildContext context) =>
      isDark(context) ? warning : lightWarning;

  static Color warnSoftOf(BuildContext context) =>
      isDark(context) ? const Color(0x24F59E0B) : lightWarningSoft;

  static Color errorOf(BuildContext context) =>
      isDark(context) ? error : lightError;

  static Color errorSoftOf(BuildContext context) =>
      isDark(context) ? const Color(0x24EF4444) : lightErrorSoft;

  /// HTML --primary-deep: #2563eb light, #6366f1 dark.
  static Color primaryDeepOf(BuildContext context) =>
      isDark(context) ? const Color(0xFF6366F1) : nextRoleBlue;

  /// HTML --primary: #0ea5e9 light, #38bdf8 dark.
  static Color primarySkyOf(BuildContext context) =>
      isDark(context) ? const Color(0xFF38BDF8) : nextRoleSky;

  /// Active bottom-navigation colour (HTML .nav-btn.active).
  static Color navActiveOf(BuildContext context) =>
      isDark(context) ? const Color(0xFF38BDF8) : nextRoleBlue;

  /// Translucent nav background (HTML --nav-bg).
  static Color navBgOf(BuildContext context) =>
      isDark(context) ? const Color(0xF20E1420) : const Color(0xF2FFFFFF);

  /// HTML --warn used for accents (borders, icons): #d97706 / #fbbf24.
  static Color warnAccentOf(BuildContext context) =>
      isDark(context) ? warning : const Color(0xFFD97706);

  static Color lavenderOf(BuildContext context) =>
      isDark(context) ? darkLavender : lightLavender;

  static Color lavenderSoftOf(BuildContext context) =>
      isDark(context) ? darkLavenderSoft : lightLavenderSoft;

  static List<BoxShadow> cardShadowOf(BuildContext context) => isDark(context)
      ? const [
          BoxShadow(
            color: Color(0x4D000000),
            blurRadius: 16,
            offset: Offset(0, 4),
          ),
        ]
      : const [
          BoxShadow(
            color: Color(0x0A0F172A),
            blurRadius: 2,
            offset: Offset(0, 1),
          ),
          BoxShadow(
            color: Color(0x0D0F172A),
            blurRadius: 16,
            offset: Offset(0, 6),
          ),
        ];

  static BoxDecoration cardDecoration(
    BuildContext context, {
    double radius = 22,
    Color? color,
    Border? border,
  }) => BoxDecoration(
    color: color ?? surfaceOf(context),
    borderRadius: BorderRadius.circular(radius),
    border: border ?? Border.all(color: borderOf(context)),
    boxShadow: cardShadowOf(context),
  );

  static BoxDecoration heroDecoration({double radius = 20}) => BoxDecoration(
    borderRadius: BorderRadius.circular(radius),
    gradient: const LinearGradient(
      colors: [Color(0xFF0284C7), nextRoleBlue, nextRoleIndigo],
      stops: [0, 0.56, 1],
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    boxShadow: const [
      BoxShadow(
        color: Color(0x422563EB),
        blurRadius: 28,
        offset: Offset(0, 12),
      ),
    ],
  );

  /// The soft sky highlight of `.hero-grad` (radial at 86% / 18%).
  static BoxDecoration heroHighlight({double radius = 20}) => BoxDecoration(
    borderRadius: BorderRadius.circular(radius),
    gradient: const RadialGradient(
      center: Alignment(0.72, -0.64),
      radius: 1.2,
      colors: [Color(0x737DD3FC), Color(0x007DD3FC)],
    ),
  );

  static const LinearGradient buttonGradient = LinearGradient(
    colors: [nextRoleSky, nextRoleBlue],
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
  );

  static ThemeData get darkTheme {
    final scheme = ColorScheme.dark(
      primary: primaryLight,
      onPrimary: const Color(0xFF0B192C),
      primaryContainer: primaryContainer,
      onPrimaryContainer: primaryLight,
      secondary: secondary,
      onSecondary: const Color(0xFF141D2B),
      secondaryContainer: secondaryContainer,
      onSecondaryContainer: secondaryLight,
      tertiary: info,
      onTertiary: const Color(0xFF0F2236),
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
      outlineVariant: borderSubtle,
      inverseSurface: textPrimary,
      onInverseSurface: background,
      inversePrimary: nextRoleBlue,
      error: error,
      onError: const Color(0xFF3E141D),
      errorContainer: errorContainer,
      onErrorContainer: errorLight,
    );
    final base = ThemeData(
      useMaterial3: true,
      colorScheme: scheme,
      fontFamily: fontFamily,
    );
    return base.copyWith(
      materialTapTargetSize: MaterialTapTargetSize.padded,
      scaffoldBackgroundColor: background,
      canvasColor: background,
      textTheme: base.textTheme
          .copyWith(
            displaySmall: const TextStyle(
              fontSize: 32,
              height: 1.12,
              fontWeight: FontWeight.w800,
              letterSpacing: -1.0,
              color: textPrimary,
            ),
            headlineMedium: const TextStyle(
              fontSize: 26,
              height: 1.18,
              fontWeight: FontWeight.w800,
              letterSpacing: -0.7,
              color: textPrimary,
            ),
            headlineSmall: const TextStyle(
              fontSize: 22,
              height: 1.22,
              fontWeight: FontWeight.w800,
              letterSpacing: -0.5,
              color: textPrimary,
            ),
            titleLarge: const TextStyle(
              fontSize: 19,
              height: 1.28,
              fontWeight: FontWeight.w700,
              letterSpacing: -0.3,
              color: textPrimary,
            ),
            titleMedium: const TextStyle(
              fontSize: 15.5,
              height: 1.38,
              fontWeight: FontWeight.w700,
              color: textPrimary,
            ),
            bodyLarge: const TextStyle(
              fontSize: 15,
              height: 1.48,
              color: textPrimary,
            ),
            bodyMedium: const TextStyle(
              fontSize: 13.5,
              height: 1.45,
              color: textSecondary,
            ),
            bodySmall: const TextStyle(
              fontSize: 12,
              height: 1.4,
              color: textMuted,
            ),
            labelLarge: const TextStyle(
              fontSize: 14,
              height: 1.3,
              fontWeight: FontWeight.w700,
              color: textPrimary,
            ),
          )
          .apply(fontFamily: fontFamily),
      appBarTheme: const AppBarTheme(
        backgroundColor: background,
        foregroundColor: textPrimary,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        scrolledUnderElevation: 0,
        centerTitle: false,
        titleTextStyle: TextStyle(
          fontFamily: fontFamily,
          fontSize: 21,
          fontWeight: FontWeight.w800,
          letterSpacing: -0.5,
          color: textPrimary,
        ),
      ),
      cardTheme: CardThemeData(
        color: card,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(22),
          side: const BorderSide(color: darkCardBorder),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: cardElevated,
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 14,
          vertical: 14,
        ),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: borderSubtle),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: borderSubtle),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: nextRoleSky, width: 1.8),
        ),
        errorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: error),
        ),
        labelStyle: const TextStyle(color: textSecondary),
        hintStyle: const TextStyle(color: textMuted),
        prefixIconColor: textMuted,
        suffixIconColor: textMuted,
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: nextRoleBlue,
          foregroundColor: Colors.white,
          minimumSize: const Size(48, 48),
          tapTargetSize: MaterialTapTargetSize.padded,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(14),
          ),
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 13),
          textStyle: const TextStyle(
            fontFamily: fontFamily,
            fontSize: 13.5,
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: textPrimary,
          minimumSize: const Size(48, 48),
          tapTargetSize: MaterialTapTargetSize.padded,
          side: const BorderSide(color: borderSubtle),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(14),
          ),
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          textStyle: const TextStyle(
            fontFamily: fontFamily,
            fontSize: 13.5,
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: TextButton.styleFrom(
          foregroundColor: primaryLight,
          minimumSize: const Size(48, 48),
          tapTargetSize: MaterialTapTargetSize.padded,
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
          textStyle: const TextStyle(
            fontFamily: fontFamily,
            fontSize: 13.5,
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
      iconButtonTheme: IconButtonThemeData(
        style: IconButton.styleFrom(
          tapTargetSize: MaterialTapTargetSize.padded,
        ),
      ),
      chipTheme: ChipThemeData(
        backgroundColor: cardElevated,
        selectedColor: const Color(0x2E38BDF8),
        secondarySelectedColor: const Color(0x2E38BDF8),
        labelStyle: const TextStyle(
          fontFamily: fontFamily,
          color: textSecondary,
          fontSize: 12.5,
          fontWeight: FontWeight.w600,
        ),
        secondaryLabelStyle: const TextStyle(
          fontFamily: fontFamily,
          color: primaryLight,
          fontSize: 12.5,
          fontWeight: FontWeight.w700,
        ),
        labelPadding: const EdgeInsets.symmetric(horizontal: 4),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(999),
          side: const BorderSide(color: borderSubtle),
        ),
      ),
      switchTheme: SwitchThemeData(
        thumbColor: WidgetStateProperty.all(Colors.white),
        trackColor: WidgetStateProperty.resolveWith(
          (states) => states.contains(WidgetState.selected)
              ? nextRoleBlue
              : const Color(0xFF334155),
        ),
      ),
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: const Color(0xF20E1420),
        elevation: 0,
        height: 80,
        indicatorColor: const Color(0x2438BDF8),
        indicatorShape: const StadiumBorder(),
        labelTextStyle: WidgetStateProperty.resolveWith(
          (states) => TextStyle(
            color: states.contains(WidgetState.selected)
                ? nextRoleSky
                : textMuted,
            fontSize: 11,
            fontWeight: FontWeight.w700,
          ),
        ),
        iconTheme: WidgetStateProperty.resolveWith(
          (states) => IconThemeData(
            color: states.contains(WidgetState.selected)
                ? nextRoleSky
                : textMuted,
            size: 22,
          ),
        ),
      ),
      navigationRailTheme: const NavigationRailThemeData(
        backgroundColor: surface,
        indicatorColor: primaryContainer,
        selectedIconTheme: IconThemeData(color: primaryLight),
        unselectedIconTheme: IconThemeData(color: textMuted),
        selectedLabelTextStyle: TextStyle(
          color: primaryLight,
          fontWeight: FontWeight.w700,
        ),
        unselectedLabelTextStyle: TextStyle(color: textMuted),
      ),
      dividerTheme: const DividerThemeData(
        color: darkCardBorder,
        thickness: 1,
        space: 1,
      ),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: const Color(0xFF0F172A),
        contentTextStyle: const TextStyle(color: textPrimary),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: const BorderSide(color: borderSubtle),
        ),
        behavior: SnackBarBehavior.floating,
      ),
      dialogTheme: DialogThemeData(
        backgroundColor: surface,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(24)),
      ),
      bottomSheetTheme: const BottomSheetThemeData(
        backgroundColor: surface,
        surfaceTintColor: Colors.transparent,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(28)),
        ),
      ),
    );
  }

  /// NextRole crisp light theme matching the interactive HTML demo.
  static ThemeData get lightTheme {
    final scheme = ColorScheme.light(
      primary: nextRoleBlue,
      onPrimary: Colors.white,
      primaryContainer: lightPrimarySoft,
      onPrimaryContainer: lightPrimaryText,
      secondary: const Color(0xFF475569),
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
      inversePrimary: nextRoleSky,
      error: lightError,
      onError: Colors.white,
      errorContainer: lightErrorSoft,
      onErrorContainer: const Color(0xFF7F1D1D),
    );
    final base = ThemeData(
      useMaterial3: true,
      colorScheme: scheme,
      fontFamily: fontFamily,
    );
    return base.copyWith(
      materialTapTargetSize: MaterialTapTargetSize.padded,
      scaffoldBackgroundColor: lightBackground,
      canvasColor: lightBackground,
      textTheme: base.textTheme
          .copyWith(
            displaySmall: const TextStyle(
              fontSize: 32,
              height: 1.12,
              fontWeight: FontWeight.w800,
              letterSpacing: -1.0,
              color: lightTextPrimary,
            ),
            headlineMedium: const TextStyle(
              fontSize: 26,
              height: 1.18,
              fontWeight: FontWeight.w800,
              letterSpacing: -0.7,
              color: lightTextPrimary,
            ),
            headlineSmall: const TextStyle(
              fontSize: 22,
              height: 1.22,
              fontWeight: FontWeight.w800,
              letterSpacing: -0.5,
              color: lightTextPrimary,
            ),
            titleLarge: const TextStyle(
              fontSize: 19,
              height: 1.28,
              fontWeight: FontWeight.w700,
              letterSpacing: -0.3,
              color: lightTextPrimary,
            ),
            titleMedium: const TextStyle(
              fontSize: 15.5,
              height: 1.38,
              fontWeight: FontWeight.w700,
              color: lightTextPrimary,
            ),
            bodyLarge: const TextStyle(
              fontSize: 15,
              height: 1.48,
              color: lightTextPrimary,
            ),
            bodyMedium: const TextStyle(
              fontSize: 13.5,
              height: 1.45,
              color: lightTextSecondary,
            ),
            bodySmall: const TextStyle(
              fontSize: 12,
              height: 1.4,
              color: lightTextMuted,
            ),
            labelLarge: const TextStyle(
              fontSize: 14,
              height: 1.3,
              fontWeight: FontWeight.w700,
              color: lightTextPrimary,
            ),
          )
          .apply(fontFamily: fontFamily),
      appBarTheme: const AppBarTheme(
        backgroundColor: lightBackground,
        foregroundColor: lightTextPrimary,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        scrolledUnderElevation: 0,
        centerTitle: false,
        titleTextStyle: TextStyle(
          fontFamily: fontFamily,
          fontSize: 21,
          fontWeight: FontWeight.w800,
          letterSpacing: -0.5,
          color: lightTextPrimary,
        ),
      ),
      cardTheme: CardThemeData(
        color: lightSurface,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(22),
          side: const BorderSide(color: lightBorder),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: lightSurfaceSoft,
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 14,
          vertical: 14,
        ),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: lightBorder),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: lightBorder),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: nextRoleSky, width: 1.8),
        ),
        errorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: lightError),
        ),
        labelStyle: const TextStyle(color: lightTextSecondary),
        hintStyle: const TextStyle(color: lightTextMuted),
        prefixIconColor: lightTextMuted,
        suffixIconColor: lightTextMuted,
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: nextRoleBlue,
          foregroundColor: Colors.white,
          minimumSize: const Size(48, 48),
          tapTargetSize: MaterialTapTargetSize.padded,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(14),
          ),
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 13),
          textStyle: const TextStyle(
            fontFamily: fontFamily,
            fontSize: 13.5,
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: lightTextPrimary,
          minimumSize: const Size(48, 48),
          tapTargetSize: MaterialTapTargetSize.padded,
          side: const BorderSide(color: lightBorder),
          backgroundColor: lightSurface,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(14),
          ),
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          textStyle: const TextStyle(
            fontFamily: fontFamily,
            fontSize: 13.5,
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: TextButton.styleFrom(
          foregroundColor: lightPrimaryText,
          minimumSize: const Size(48, 48),
          tapTargetSize: MaterialTapTargetSize.padded,
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
          textStyle: const TextStyle(
            fontFamily: fontFamily,
            fontSize: 13.5,
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
      iconButtonTheme: IconButtonThemeData(
        style: IconButton.styleFrom(
          tapTargetSize: MaterialTapTargetSize.padded,
        ),
      ),
      chipTheme: ChipThemeData(
        backgroundColor: lightSurface,
        selectedColor: lightPrimarySoft,
        secondarySelectedColor: lightPrimarySoft,
        labelStyle: const TextStyle(
          fontFamily: fontFamily,
          color: lightTextSecondary,
          fontSize: 12.5,
          fontWeight: FontWeight.w600,
        ),
        secondaryLabelStyle: const TextStyle(
          fontFamily: fontFamily,
          color: lightPrimaryText,
          fontSize: 12.5,
          fontWeight: FontWeight.w700,
        ),
        labelPadding: const EdgeInsets.symmetric(horizontal: 4),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(999),
          side: const BorderSide(color: lightBorder),
        ),
      ),
      switchTheme: SwitchThemeData(
        thumbColor: WidgetStateProperty.all(Colors.white),
        trackColor: WidgetStateProperty.resolveWith(
          (states) => states.contains(WidgetState.selected)
              ? nextRoleBlue
              : const Color(0xFFCBD5E1),
        ),
      ),
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: const Color(0xF2FFFFFF),
        elevation: 0,
        height: 80,
        indicatorColor: lightPrimarySoft,
        indicatorShape: const StadiumBorder(),
        labelTextStyle: WidgetStateProperty.resolveWith(
          (states) => TextStyle(
            color: states.contains(WidgetState.selected)
                ? nextRoleBlue
                : lightTextMuted,
            fontSize: 11,
            fontWeight: FontWeight.w700,
          ),
        ),
        iconTheme: WidgetStateProperty.resolveWith(
          (states) => IconThemeData(
            color: states.contains(WidgetState.selected)
                ? nextRoleBlue
                : lightTextMuted,
            size: 22,
          ),
        ),
      ),
      navigationRailTheme: const NavigationRailThemeData(
        backgroundColor: lightSurface,
        indicatorColor: lightPrimarySoft,
        selectedIconTheme: IconThemeData(color: nextRoleBlue),
        unselectedIconTheme: IconThemeData(color: lightTextMuted),
        selectedLabelTextStyle: TextStyle(
          color: nextRoleBlue,
          fontWeight: FontWeight.w700,
        ),
        unselectedLabelTextStyle: TextStyle(color: lightTextMuted),
      ),
      dividerTheme: const DividerThemeData(
        color: lightBorder,
        thickness: 1,
        space: 1,
      ),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: lightTextPrimary,
        contentTextStyle: const TextStyle(color: Colors.white),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
        behavior: SnackBarBehavior.floating,
      ),
      dialogTheme: DialogThemeData(
        backgroundColor: lightSurface,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(24)),
      ),
      bottomSheetTheme: const BottomSheetThemeData(
        backgroundColor: lightSurface,
        surfaceTintColor: Colors.transparent,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(28)),
        ),
      ),
    );
  }
}
