import 'package:flutter/material.dart';

/// Professional slate surfaces, restrained blue accents and semantic statuses.
class AppTheme {
  AppTheme._();

  static const primary = Color(0xFF315FC4);
  static const nextRoleSky = Color(0xFF0EA5E9);
  static const nextRoleBlue = Color(0xFF2563EB);
  static const nextRoleIndigo = Color(0xFF4F46E5);
  static const lightBackground = Color(0xFFF5F8FC);
  static const lightSurface = Color(0xFFFFFFFF);
  static const lightSurfaceSoft = Color(0xFFF0F4FA);
  static const lightBorder = Color(0xFFCBD5E1);
  static const lightTextPrimary = Color(0xFF0F172A);
  static const lightTextSecondary = Color(0xFF334155);
  static const lightTextMuted = Color(0xFF475569);

  static const primaryLight = Color(0xFF9BB8F5);
  static const primaryContainer = Color(0xFF233653);
  static const heroGradientStart = Color(0xFF1A263A);
  static const secondary = Color(0xFFB0BDCF);
  static const secondaryLight = Color(0xFFD3DDEB);
  static const secondaryContainer = Color(0xFF2B3545);
  static const success = Color(0xFF73BE9A);
  static const successLight = Color(0xFFACE0C6);
  static const successContainer = Color(0xFF203B31);
  static const warning = Color(0xFFE4B365);
  static const warningLight = Color(0xFFF2D29D);
  static const warningContainer = Color(0xFF463722);
  static const error = Color(0xFFF18F94);
  static const errorLight = Color(0xFFFFB8BA);
  static const errorContainer = Color(0xFF4C292F);
  static const info = Color(0xFFA9C8ED);
  static const infoContainer = Color(0xFF263D53);

  static const space4 = 4.0;
  static const space8 = 8.0;
  static const space12 = 12.0;
  static const space16 = 16.0;
  static const space20 = 20.0;
  static const space24 = 24.0;
  static const space32 = 32.0;

  static const background = Color(0xFF10141C);
  static const surface = Color(0xFF171D27);
  static const card = Color(0xFF1D2531);
  static const cardElevated = Color(0xFF293344);
  static const border = Color(0xFF66758B);
  // Raised for >= 3.0:1 non-text contrast against card (#1D2531) and surface (#171D27).
  static const borderSubtle = Color(0xFF5B7090);
  static const textPrimary = Color(0xFFF1F5F9);
  static const textSecondary = Color(0xFFC1CBD9);
  static const textMuted = Color(0xFFA3B0C3);

  static ThemeData get darkTheme {
    final scheme = ColorScheme.dark(
      primary: primaryLight,
      onPrimary: const Color(0xFF14243F),
      primaryContainer: primaryContainer,
      onPrimaryContainer: primaryLight,
      secondary: secondary,
      onSecondary: const Color(0xFF202C3D),
      secondaryContainer: secondaryContainer,
      onSecondaryContainer: secondaryLight,
      tertiary: info,
      onTertiary: const Color(0xFF172A40),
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
      inversePrimary: primary,
      error: error,
      onError: const Color(0xFF3E141D),
      errorContainer: errorContainer,
      onErrorContainer: errorLight,
    );
    final base = ThemeData(
      useMaterial3: true,
      colorScheme: scheme,
      fontFamily: 'Roboto',
    );
    return base.copyWith(
      materialTapTargetSize: MaterialTapTargetSize.padded,
      scaffoldBackgroundColor: background,
      canvasColor: background,
      textTheme: base.textTheme
          .copyWith(
            displaySmall: const TextStyle(
              fontSize: 36,
              height: 1.12,
              fontWeight: FontWeight.w700,
              letterSpacing: -1.2,
              color: textPrimary,
            ),
            headlineMedium: const TextStyle(
              fontSize: 28,
              height: 1.2,
              fontWeight: FontWeight.w700,
              letterSpacing: -0.8,
              color: textPrimary,
            ),
            headlineSmall: const TextStyle(
              fontSize: 24,
              height: 1.25,
              fontWeight: FontWeight.w700,
              letterSpacing: -0.6,
              color: textPrimary,
            ),
            titleLarge: const TextStyle(
              fontSize: 20,
              height: 1.3,
              fontWeight: FontWeight.w700,
              letterSpacing: -0.3,
              color: textPrimary,
            ),
            titleMedium: const TextStyle(
              fontSize: 16,
              height: 1.4,
              fontWeight: FontWeight.w600,
              color: textPrimary,
            ),
            bodyLarge: const TextStyle(
              fontSize: 16,
              height: 1.5,
              color: textPrimary,
            ),
            bodyMedium: const TextStyle(
              fontSize: 14,
              height: 1.5,
              color: textSecondary,
            ),
            bodySmall: const TextStyle(
              fontSize: 12,
              height: 1.5,
              color: textMuted,
            ),
            labelLarge: const TextStyle(
              fontSize: 14,
              height: 1.3,
              fontWeight: FontWeight.w600,
              color: textPrimary,
            ),
          )
          .apply(fontFamily: 'Roboto'),
      appBarTheme: const AppBarTheme(
        backgroundColor: background,
        foregroundColor: textPrimary,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        scrolledUnderElevation: 0,
        centerTitle: false,
        titleTextStyle: TextStyle(
          fontFamily: 'Roboto',
          fontSize: 20,
          fontWeight: FontWeight.w700,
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
          borderRadius: BorderRadius.circular(16),
          side: const BorderSide(color: borderSubtle),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: surface,
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 18,
          vertical: 18,
        ),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: border),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: border),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: primaryLight, width: 2),
        ),
        errorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: error),
        ),
        labelStyle: const TextStyle(color: textSecondary),
        hintStyle: const TextStyle(color: textMuted),
        prefixIconColor: textSecondary,
        suffixIconColor: textSecondary,
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          minimumSize: const Size(48, 48),
          tapTargetSize: MaterialTapTargetSize.padded,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
          padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 15),
          textStyle: const TextStyle(
            fontFamily: 'Roboto',
            fontSize: 14,
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: textPrimary,
          minimumSize: const Size(48, 48),
          tapTargetSize: MaterialTapTargetSize.padded,
          side: const BorderSide(color: border),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 14),
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: TextButton.styleFrom(
          foregroundColor: primaryLight,
          minimumSize: const Size(48, 48),
          tapTargetSize: MaterialTapTargetSize.padded,
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
          textStyle: const TextStyle(
            fontFamily: 'Roboto',
            fontSize: 14,
            fontWeight: FontWeight.w600,
          ),
        ),
      ),
      iconButtonTheme: IconButtonThemeData(
        style: IconButton.styleFrom(
          tapTargetSize: MaterialTapTargetSize.padded,
        ),
      ),
      chipTheme: ChipThemeData(
        backgroundColor: surface,
        selectedColor: primaryContainer,
        secondarySelectedColor: primaryContainer,
        labelStyle: const TextStyle(
          fontFamily: 'Roboto',
          color: textSecondary,
          fontSize: 13,
        ),
        secondaryLabelStyle: const TextStyle(
          fontFamily: 'Roboto',
          color: primaryLight,
          fontSize: 13,
        ),
        labelPadding: const EdgeInsets.symmetric(horizontal: 4),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(12),
          side: const BorderSide(color: borderSubtle),
        ),
      ),
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: surface,
        elevation: 0,
        height: 80,
        indicatorColor: primaryContainer,
        labelTextStyle: WidgetStateProperty.resolveWith(
          (states) => TextStyle(
            color: states.contains(WidgetState.selected)
                ? primaryLight
                : textSecondary,
            fontSize: 11,
            fontWeight: states.contains(WidgetState.selected)
                ? FontWeight.w700
                : FontWeight.w500,
          ),
        ),
        iconTheme: WidgetStateProperty.resolveWith(
          (states) => IconThemeData(
            color: states.contains(WidgetState.selected)
                ? primaryLight
                : textSecondary,
            size: 23,
          ),
        ),
      ),
      navigationRailTheme: const NavigationRailThemeData(
        backgroundColor: surface,
        indicatorColor: primaryContainer,
        selectedIconTheme: IconThemeData(color: primaryLight),
        unselectedIconTheme: IconThemeData(color: textSecondary),
        selectedLabelTextStyle: TextStyle(
          color: primaryLight,
          fontWeight: FontWeight.w700,
        ),
        unselectedLabelTextStyle: TextStyle(color: textSecondary),
      ),
      dividerTheme: const DividerThemeData(
        color: borderSubtle,
        thickness: 1,
        space: 1,
      ),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: cardElevated,
        contentTextStyle: const TextStyle(color: textPrimary),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: const BorderSide(color: border),
        ),
        behavior: SnackBarBehavior.floating,
      ),
      dialogTheme: DialogThemeData(
        backgroundColor: cardElevated,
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

  /// NextRole crisp light theme with WCAG-friendly slate/sky-blue contrast.
  static ThemeData get lightTheme {
    final scheme = ColorScheme.light(
      primary: nextRoleBlue,
      onPrimary: Colors.white,
      primaryContainer: const Color(0xFFE0F2FE),
      onPrimaryContainer: const Color(0xFF0369A1),
      secondary: const Color(0xFF475569),
      onSecondary: Colors.white,
      secondaryContainer: lightSurfaceSoft,
      onSecondaryContainer: lightTextPrimary,
      tertiary: nextRoleSky,
      onTertiary: Colors.white,
      tertiaryContainer: const Color(0xFFE0F2FE),
      onTertiaryContainer: const Color(0xFF0369A1),
      surface: lightSurface,
      onSurface: lightTextPrimary,
      onSurfaceVariant: lightTextSecondary,
      surfaceContainerLowest: lightBackground,
      surfaceContainerLow: lightSurface,
      surfaceContainer: lightSurface,
      surfaceContainerHigh: lightSurfaceSoft,
      surfaceContainerHighest: lightSurfaceSoft,
      surfaceTint: Colors.transparent,
      outline: lightBorder,
      outlineVariant: const Color(0xFFE5EBF3),
      error: const Color(0xFFB91C1C),
      onError: Colors.white,
      errorContainer: const Color(0xFFFEE2E2),
      onErrorContainer: const Color(0xFF7F1D1D),
    );
    final base = ThemeData(
      useMaterial3: true,
      colorScheme: scheme,
      fontFamily: 'Roboto',
    );
    return base.copyWith(
      materialTapTargetSize: MaterialTapTargetSize.padded,
      scaffoldBackgroundColor: lightBackground,
      canvasColor: lightBackground,
      appBarTheme: const AppBarTheme(
        backgroundColor: lightBackground,
        foregroundColor: lightTextPrimary,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        scrolledUnderElevation: 0,
        centerTitle: false,
      ),
      cardTheme: CardThemeData(
        color: lightSurface,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(20),
          side: const BorderSide(color: Color(0xFFE5EBF3)),
        ),
      ),
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: lightSurface,
        elevation: 0,
        height: 80,
        indicatorColor: const Color(0xFFE0F2FE),
        labelTextStyle: WidgetStateProperty.resolveWith(
          (states) => TextStyle(
            color: states.contains(WidgetState.selected)
                ? nextRoleBlue
                : lightTextMuted,
            fontSize: 11,
            fontWeight: states.contains(WidgetState.selected)
                ? FontWeight.w700
                : FontWeight.w600,
          ),
        ),
        iconTheme: WidgetStateProperty.resolveWith(
          (states) => IconThemeData(
            color: states.contains(WidgetState.selected)
                ? nextRoleBlue
                : lightTextMuted,
            size: 23,
          ),
        ),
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
