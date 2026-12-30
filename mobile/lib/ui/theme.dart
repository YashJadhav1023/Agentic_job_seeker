import 'package:flutter/material.dart';

/// Shared color roles and controls for all NextRole surfaces.
class AppTheme {
  AppTheme._();

  /// Bundled Plus Jakarta Sans (assets/fonts), the NextRole design typeface.
  static const fontFamily = 'PlusJakartaSans';

  // Brand & NextRole palette (UI/UX Pro Max: Flat Design, trust blue + emerald + slate)
  static const primary = Color(0xFF284DDE);
  static const nextRoleSky = Color(0xFF095AB6);
  static const nextRoleBlue = Color(0xFF284DDE);
  static const nextRoleIndigo = Color(0xFF1A3384);
  static const nextRoleSkyDeep = Color(0xFF163277);

  // Light tokens (crisp high-contrast mineral slate)
  static const lightBackground = Color(0xFFF3F5FB);
  static const lightSurface = Color(0xFFFFFFFF);
  static const lightSurfaceSoft = Color(0xFFEFF2F9);
  static const lightBorder = Color(0xFFDCE2F0);
  // Non-text boundary for light-mode form controls (>= 3.0:1 on white and #EFF2F9).
  static const lightFieldBorder = Color(0xFF74809A);
  static const lightOutline = Color(0xFFCBD5E1);
  static const lightTextPrimary = Color(0xFF101831);
  static const lightTextSecondary = Color(0xFF384661);
  static const lightTextMuted = Color(0xFF52617C);
  static const lightPrimarySoft = Color(0xFFE6EDFF);
  static const lightPrimaryText = Color(0xFF2344BC);
  static const lightSuccess = Color(0xFF007459);
  static const lightSuccessSoft = Color(0xFFD9F7ED);
  static const lightWarning = Color(0xFF944104);
  static const lightWarningSoft = Color(0xFFFFF1D8);
  static const lightError = Color(0xFFB91C1C);
  static const lightErrorSoft = Color(0xFFFEE2E2);
  // Harmonized slate accent (keeps getter name stable; removes jarring purple).
  static const lightLavender = Color(0xFF2344BC);
  static const lightLavenderSoft = Color(0xFFEFEDFF);

  // Dark tokens (high-contrast slate dark with visible card borders)
  static const primaryLight = Color(0xFFA6C0FF);
  static const primaryContainer = Color(0xFF1A305C);
  static const heroGradientStart = Color(0xFF0F1F3A);
  static const secondary = Color(0xFFAABAD4);
  static const secondaryLight = Color(0xFFCBD5E1);
  static const secondaryContainer = Color(0xFF1B2843);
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
  static const darkLavender = Color(0xFFA6C0FF);
  static const darkLavenderSoft = Color(0x20284DDE);

  static const space4 = 4.0;
  static const space8 = 8.0;
  static const space12 = 12.0;
  static const space16 = 16.0;
  static const space20 = 20.0;
  static const space24 = 24.0;
  static const space32 = 32.0;

  static const background = Color(0xFF0A1122);
  static const surface = Color(0xFF121D34);
  static const card = Color(0xFF121D34);
  static const cardElevated = Color(0xFF1B2843);
  static const border = Color(0xFF475569);
  // Non-text boundary for form controls, kept >= 3.0:1 against the dark card (#121D34).
  static const borderSubtle = Color(0xFF7286A9);

  // Crisp visible dark-mode card/divider border (UI/UX Pro Max: border parity).
  static const darkCardBorder = Color(0xFF2C3B58);
  static const textPrimary = Color(0xFFF8FAFC);
  static const textSecondary = Color(0xFFCBD5E1);
  static const textMuted = Color(0xFFAABAD4);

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
      isDark(context) ? const Color(0x24A6C0FF) : lightPrimarySoft;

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

  /// Strong on-surface accent in each theme.
  static Color primaryDeepOf(BuildContext context) =>
      isDark(context) ? const Color(0xFFACC3FF) : nextRoleBlue;

  /// Secondary blue for inline controls.
  static Color primarySkyOf(BuildContext context) =>
      isDark(context) ? const Color(0xFFA6C0FF) : nextRoleSky;

  /// Active bottom-navigation colour (HTML .nav-btn.active).
  static Color navActiveOf(BuildContext context) =>
      isDark(context) ? const Color(0xFFA6C0FF) : nextRoleBlue;

  /// Translucent nav background (HTML --nav-bg).
  static Color navBgOf(BuildContext context) =>
      isDark(context) ? const Color(0xF2101B32) : const Color(0xF2FFFFFF);

  /// Warning accent used for borders and icons (>= 4.5:1 on soft warning fills).
  static Color warnAccentOf(BuildContext context) =>
      isDark(context) ? warning : lightWarning;

  static Color lavenderOf(BuildContext context) =>
      isDark(context) ? darkLavender : lightLavender;

  static Color lavenderSoftOf(BuildContext context) =>
      isDark(context) ? darkLavenderSoft : lightLavenderSoft;

  static List<BoxShadow> cardShadowOf(BuildContext context) => isDark(context)
      ? const []
      : const [
          BoxShadow(
            color: Color(0x080F2456),
            offset: Offset(0, 3),
            blurRadius: 9,
          ),
        ];

  static BoxDecoration cardDecoration(
    BuildContext context, {
    double radius = 20,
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
      colors: [Color(0xFF102761), Color(0xFF2145BD), Color(0xFF506FED)],
      stops: [0, 0.58, 1],
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
  );

  /// Kept flat to avoid decorative radial glow while preserving the hero API.
  static BoxDecoration heroHighlight({double radius = 20}) =>
      BoxDecoration(borderRadius: BorderRadius.circular(radius));

  static const LinearGradient buttonGradient = LinearGradient(
    colors: [Color(0xFF2857EA), Color(0xFF343BC7)],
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
              letterSpacing: -0.75,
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
        titleSpacing: 10,
        shape: Border(bottom: BorderSide(color: darkCardBorder)),
        backgroundColor: surface,
        foregroundColor: textPrimary,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        scrolledUnderElevation: 0,
        centerTitle: false,
        titleTextStyle: TextStyle(
          fontFamily: fontFamily,
          fontSize: 20,
          fontWeight: FontWeight.w800,
          letterSpacing: -0.75,
          color: textPrimary,
        ),
      ),
      cardTheme: CardThemeData(
        color: card,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(20),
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
          borderRadius: BorderRadius.circular(13),
          borderSide: const BorderSide(color: borderSubtle),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(13),
          borderSide: const BorderSide(color: borderSubtle),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(13),
          borderSide: const BorderSide(color: nextRoleSky, width: 1.8),
        ),
        errorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(13),
          borderSide: const BorderSide(color: error),
        ),
        focusedErrorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(13),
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
            borderRadius: BorderRadius.circular(13),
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
            borderRadius: BorderRadius.circular(13),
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
        selectedColor: const Color(0x2EA6C0FF),
        secondarySelectedColor: const Color(0x2EA6C0FF),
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
        backgroundColor: const Color(0xF2101B32),
        elevation: 0,
        height: 80,
        indicatorColor: const Color(0x24A6C0FF),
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
        backgroundColor: const Color(0xFF101831),
        contentTextStyle: const TextStyle(color: textPrimary),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(13),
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
              letterSpacing: -0.75,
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
        titleSpacing: 10,
        shape: Border(bottom: BorderSide(color: lightBorder)),
        backgroundColor: lightSurface,
        foregroundColor: lightTextPrimary,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        scrolledUnderElevation: 0,
        centerTitle: false,
        titleTextStyle: TextStyle(
          fontFamily: fontFamily,
          fontSize: 20,
          fontWeight: FontWeight.w800,
          letterSpacing: -0.75,
          color: lightTextPrimary,
        ),
      ),
      cardTheme: CardThemeData(
        color: lightSurface,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(20),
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
          borderRadius: BorderRadius.circular(13),
          borderSide: const BorderSide(color: lightFieldBorder),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(13),
          borderSide: const BorderSide(color: lightFieldBorder),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(13),
          borderSide: const BorderSide(color: nextRoleSky, width: 1.8),
        ),
        errorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(13),
          borderSide: const BorderSide(color: lightError),
        ),
        focusedErrorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(13),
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
            borderRadius: BorderRadius.circular(13),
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
            borderRadius: BorderRadius.circular(13),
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
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(13)),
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
