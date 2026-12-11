import 'package:flutter/material.dart';
import 'package:avenqo/app/avenqo_colors.dart';
import 'package:avenqo/app/premium_theme_catalog.dart';

Color _parseHex(String hex, {Color fallback = const Color(0xFF087CF0)}) {
  final cleaned = hex.trim().replaceFirst('#', '');
  if (cleaned.length != 6 && cleaned.length != 8) return fallback;
  final value = int.tryParse(cleaned, radix: 16);
  if (value == null) return fallback;
  return Color(cleaned.length == 6 ? (0xFF000000 | value) : value);
}

/// Builds Material3 ThemeData from an official premium catalog entry.
ThemeData buildPremiumThemeData(PremiumThemeDefinition theme) {
  final primary = _parseHex(theme.primaryColor);
  final secondary = _parseHex(theme.secondaryColor);
  final accent = _parseHex(theme.accentColor);
  final isDark = theme.isDark;
  final onSecondary = isDark ? const Color(0xFFF8FAFC) : const Color(0xFF0F172A);
  final surface = Color.lerp(secondary, isDark ? Colors.white : Colors.black, isDark ? 0.08 : 0.04)!;
  final canvas = secondary;
  final scheme = ColorScheme(
    brightness: isDark ? Brightness.dark : Brightness.light,
    primary: primary,
    onPrimary: isDark ? const Color(0xFFF8FAFC) : const Color(0xFF0F172A),
    secondary: accent,
    onSecondary: onSecondary,
    error: const Color(0xFFEF4444),
    onError: Colors.white,
    surface: surface,
    onSurface: onSecondary,
  );
  final avenqoColors = AvenqoColors(
    ink: onSecondary,
    muted: isDark ? const Color(0xFF94A3B8) : const Color(0xFF64748B),
    line: isDark ? const Color(0xFF25313F) : const Color(0xFFE4E8ED),
    canvas: canvas,
    surface: surface,
  );
  return ThemeData(
    useMaterial3: true,
    brightness: scheme.brightness,
    colorScheme: scheme,
    scaffoldBackgroundColor: canvas,
    fontFamily: 'Aptos',
    appBarTheme: AppBarTheme(backgroundColor: surface, foregroundColor: onSecondary),
    cardTheme: CardThemeData(
      elevation: 0,
      margin: EdgeInsets.zero,
      color: surface,
      shape: RoundedRectangleBorder(
        borderRadius: const BorderRadius.all(Radius.circular(8)),
        side: BorderSide(color: avenqoColors.line),
      ),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: surface,
      border: const OutlineInputBorder(borderRadius: BorderRadius.all(Radius.circular(6))),
    ),
    navigationRailTheme: NavigationRailThemeData(
      backgroundColor: surface,
      indicatorShape: const RoundedRectangleBorder(borderRadius: BorderRadius.all(Radius.circular(6))),
    ),
    extensions: [avenqoColors],
  );
}
