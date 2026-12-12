import 'package:flutter/material.dart';

const Color kPremiumDarkText = Color(0xFF0F172A);
const Color kPremiumLightText = Color(0xFFF8FAFC);

/// WCAG 2.x contrast ratio between two opaque colors.
double premiumContrastRatio(Color a, Color b) {
  final la = a.computeLuminance();
  final lb = b.computeLuminance();
  final lighter = la > lb ? la : lb;
  final darker = la > lb ? lb : la;
  return (lighter + 0.05) / (darker + 0.05);
}

/// The better of the two Avenqo text colors on [background].
Color premiumReadableOn(Color background) =>
    premiumContrastRatio(kPremiumDarkText, background) >= premiumContrastRatio(kPremiumLightText, background)
        ? kPremiumDarkText
        : kPremiumLightText;

/// Darkens or lightens a brand color until readable text on it reaches WCAG AA (4.5:1).
Color premiumAccessibleSurface(Color color) {
  final text = premiumReadableOn(color);
  if (premiumContrastRatio(text, color) >= 4.5) return color;
  final target = text == kPremiumLightText ? Colors.black : Colors.white;
  var current = color;
  for (var step = 0; step < 24; step += 1) {
    current = Color.lerp(current, target, 0.08)!;
    if (premiumContrastRatio(text, current) >= 4.5) return current;
  }
  return text == kPremiumLightText ? kPremiumDarkText : kPremiumLightText;
}

/// Shifts [color] toward white or black until it reaches [minimum] on every background.
Color premiumEnsureContrast(Color color, List<Color> backgrounds, double minimum, {required bool lighten}) {
  final target = lighten ? Colors.white : Colors.black;
  bool passes(Color candidate) => backgrounds.every((background) => premiumContrastRatio(candidate, background) >= minimum);
  var current = color;
  for (var step = 0; step < 40 && !passes(current); step += 1) {
    current = Color.lerp(current, target, 0.06)!;
  }
  return current;
}

/// First or last `#RRGGBB` stop of a catalog preview gradient (CSS string), nudged so
/// the text drawn over it always reaches WCAG AA.
Color premiumGradientStop(String css, {required bool first}) {
  final stops = RegExp(r'#([0-9a-fA-F]{6})').allMatches(css).map((m) => m.group(1)!).toList();
  if (stops.isEmpty) return const Color(0xFF0B132B);
  return premiumAccessibleSurface(Color(0xFF000000 | int.parse(first ? stops.first : stops.last, radix: 16)));
}
