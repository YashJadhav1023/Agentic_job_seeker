import 'package:flutter/material.dart';

/// NextRole design system: crisp sky-blue/indigo light theme by default with a
/// matched dark theme and brightness-aware helpers so every screen stays high
/// contrast in both modes.
class AppTheme {
  AppTheme._();

  /// Bundled Plus Jakarta Sans (assets/fonts), the NextRole design typeface.
  static const fontFamily = 'PlusJakartaSans';

  // Brand & NextRole palette (UI/UX Pro Max: Flat Design, trust blue + emerald + slate)
  static const primary = Color(0xFF1D4ED8);
  static const nextRoleSky = Color(0xFF0369A1);
  static const nextRoleBlue = Color(0xFF1D4ED8);
  static const nextRoleIndigo = Color(0xFF1E3A8A);
  static const nextRoleSkyDeep = Color(0xFF0C4A6E);

  // Light tokens (crisp high-contrast mineral slate)
  static const lightBackground = Color(0xFFF4F7FA);
  static const lightSurface = Color(0xFFFFFFFF);
  static const lightSurfaceSoft = Color(0xFFEEF2F6);
  static const lightBorder = Color(0xFFDCE4EE);
  // Non-text boundary for light-mode form controls (>= 3.0:1 on white and #EEF2F6).
  static const lightFieldBorder = Color(0xFF748499);
  static const lightOutline = Color(0xFFCBD5E1);
  static const lightTextPrimary = Color(0xFF0F172A);
  static const lightTextSecondary = Color(0xFF3E4C5E);
  static const lightTextMuted = Color(0xFF526071);
  static const lightPrimarySoft = Color(0xFFE8F1FD);
  static const lightPrimaryText = Color(0xFF1E40AF);
  static const lightSuccess = Color(0xFF047857);
  static const lightSuccessSoft = Color(0xFFE7F7F0);
  static const lightWarning = Color(0xFF9A3F06);
  static const lightWarningSoft = Color(0xFFFEF3E4);
  static const lightError = Color(0xFFB91C1C);
  static const lightErrorSoft = Color(0xFFFEE2E2);
  // Harmonized slate accent (keeps getter name stable; removes jarring purple).
  static const lightLavender = Color(0xFF1E40AF);
  static const lightLavenderSoft = Color(0xFFEDF2FA);

  // Dark tokens (high-contrast slate dark with visible card borders)
  static const primaryLight = Color(0xFF93C5FD);
  static const primaryContainer = Color(0xFF172B47);
  static const heroGradientStart = Color(0xFF0F1F3A);
  static const secondary = Color(0xFF9FB0C3);
  static const secondaryLight = Color(0xFFCBD5E1);
  static const secondaryContainer = Color(0xFF182433);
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
  static const infoContainer = Color(0xFF162C42);
  static const darkLavender = Color(0xFF93C5FD);
  static const darkLavenderSoft = Color(0x201D4ED8);

  static const space4 = 4.0;
  static const space8 = 8.0;
  static const space12 = 12.0;
  static const space16 = 16.0;
  static const space20 = 20.0;
  static const space24 = 24.0;
  static const space32 = 32.0;

  static const background = Color(0xFF0B1218);
  static const surface = Color(0xFF111A24);
  static const card = Color(0xFF111A24);
  static const cardElevated = Color(0xFF182433);
  static const border = Color(0xFF475569);
  // Non-text boundary for form controls, kept >= 3.0:1 against the dark card (#111A24).
  static const borderSubtle = Color(0xFF5B7090);

  // Crisp visible dark-mode card/divider border (UI/UX Pro Max: border parity).
  static const darkCardBorder = Color(0xFF253244);
  static const textPrimary = Color(0xFFF8FAFC);
  static const textSecondary = Color(0xFFCBD5E1);
  static const textMuted = Color(0xFF9FB0C3);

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

  /// Form-field outline: >= 3:1 boundary contrast in both Light and Dark modes.
  static Color fieldBorderOf(BuildContext context) =>
      isDark(context) ? borderSubtle : lightFieldBorder;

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

  /// Warning accent used for borders and icons (>= 4.5:1 on soft warning fills).
  static Color warnAccentOf(BuildContext context) =>
      isDark(context) ? warning : lightWarning;

  static Color lavenderOf(BuildContext context) =>
      isDark(context) ? darkLavender : lightLavender;

  static Color lavenderSoftOf(BuildContext context) =>
      isDark(context) ? darkLavenderSoft : lightLavenderSoft;

  static List<BoxShadow> cardShadowOf(BuildContext context) => const [];

  static BoxDecoration cardDecoration(
    BuildContext context, {
    double radius = 18,
    Color? color,
    Border? border,
  }) => BoxDecoration(
    color: color ?? surfaceOf(context),
    borderRadius: BorderRadius.circular(radius),
    border: border ?? Border.all(color: borderOf(context)),
    boxShadow: cardShadowOf(context),
  );

  static BoxDecoration heroDecoration({double radius = 18}) => BoxDecoration(
    borderRadius: BorderRadius.circular(radius),
    gradient: const LinearGradient(
      colors: [Color(0xFF0F1F3A), Color(0xFF163A70), Color(0xFF1D4ED8)],
      stops: [0, 0.58, 1],
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
  );

  /// Kept flat to avoid decorative radial glow while preserving the hero API.
  static BoxDecoration heroHighlight({double radius = 18}) =>
      BoxDecoration(borderRadius: BorderRadius.circular(radius));

  static const LinearGradient buttonGradient = LinearGradient(
    colors: [Color(0xFF1E40AF), Color(0xFF1D4ED8)],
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
          borderRadius: BorderRadius.circular(18),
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
        focusedErrorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: error, width: 1.8),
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
          borderRadius: BorderRadius.circular(18),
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
          borderSide: const BorderSide(color: lightFieldBorder),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: lightFieldBorder),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: nextRoleSky, width: 1.8),
        ),
        errorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: lightError),
        ),
        focusedErrorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: lightError, width: 1.8),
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
          side: const BorderSide(color: lightFieldBorder),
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
