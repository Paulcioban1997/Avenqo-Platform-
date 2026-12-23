import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:avenqo/app/avenqo_colors.dart';
import 'package:avenqo/app/premium_theme_builder.dart';
import 'package:avenqo/app/premium_theme_catalog.dart';
import 'package:avenqo/app/premium_theme_contrast.dart';
import 'package:avenqo/app/theme_controller.dart';
import 'package:avenqo/core/token_store.dart';

class _MemoryThemeStore implements ThemePreferenceStore {
  String? mode;
  String? premium;

  @override
  Future<String?> read() async => mode;

  @override
  Future<void> write(String value) async => mode = value;

  @override
  Future<String?> readPremium() async => premium;

  @override
  Future<void> writePremium(String payload) async => premium = payload;
}

double _contrast(Color a, Color b) {
  final la = a.computeLuminance();
  final lb = b.computeLuminance();
  final hi = la > lb ? la : lb;
  final lo = la > lb ? lb : la;
  return (hi + 0.05) / (lo + 0.05);
}

void main() {
  test('catalog exposes the 30 official themes with unique ids', () {
    expect(kAllPremiumThemes, hasLength(30));
    expect(kAllPremiumThemes.map((t) => t.id).toSet(), hasLength(30));
    expect(kAllPremiumThemes.map((t) => t.number).toSet(), hasLength(30));
    expect(kAllPremiumThemes.any((t) => t.isDark), isTrue);
    expect(kAllPremiumThemes.any((t) => !t.isDark), isTrue);
  });

  for (final theme in kAllPremiumThemes) {
    test('${theme.id} builds a readable Material theme', () {
      final data = buildPremiumThemeData(theme);
      final colors = data.extension<AvenqoColors>()!;
      expect(data.brightness, theme.isDark ? Brightness.dark : Brightness.light);
      expect(_contrast(colors.ink, colors.canvas), greaterThanOrEqualTo(4.5), reason: 'ink on canvas');
      expect(_contrast(colors.ink, colors.surface), greaterThanOrEqualTo(4.5), reason: 'ink on surface');
      expect(_contrast(colors.muted, colors.canvas), greaterThanOrEqualTo(4.5), reason: 'muted on canvas');
      expect(_contrast(colors.muted, colors.surface), greaterThanOrEqualTo(4.5), reason: 'muted on surface');
      expect(_contrast(data.colorScheme.onPrimary, data.colorScheme.primary), greaterThanOrEqualTo(4.5), reason: 'text on primary');
      expect(_contrast(data.colorScheme.onSecondary, data.colorScheme.secondary), greaterThanOrEqualTo(4.5), reason: 'text on accent');
    });
  }

  for (final theme in kAllPremiumThemes) {
    test('${theme.id} preview card text stays readable on both gradient ends', () {
      for (final first in [true, false]) {
        final stop = premiumGradientStop(theme.previewGradient, first: first);
        expect(premiumContrastRatio(premiumReadableOn(stop), stop), greaterThanOrEqualTo(4.5));
      }
    });
  }

  test('selecting a theme applies it immediately, persists locally and syncs to the API', () async {
    final store = _MemoryThemeStore();
    final controller = ThemeController(store: store);
    final synced = <Map<String, dynamic>>[];

    await controller.setPremiumTheme('emerald_enterprise', sync: (payload) async => synced.add(payload));

    expect(controller.premiumThemeId, 'emerald_enterprise');
    expect(controller.hasExplicitPremiumTheme, isTrue);
    expect(synced, [
      {'theme_id': 'emerald_enterprise'},
    ]);
    expect(controller.lightTheme.colorScheme.primary, controller.darkTheme.colorScheme.primary,
        reason: 'an explicit catalog theme must not be swapped for a fallback by the light/dark mode');

    final restored = ThemeController(store: store);
    await restored.initialize();
    expect(restored.premiumThemeId, 'emerald_enterprise');
    expect(restored.hasExplicitPremiumTheme, isTrue);
  });

  test('selecting the default theme is still persisted as an explicit choice', () async {
    final controller = ThemeController(store: _MemoryThemeStore());
    final synced = <Map<String, dynamic>>[];
    await controller.setPremiumTheme(kDefaultPremiumThemeId, sync: (payload) async => synced.add(payload));
    expect(controller.hasExplicitPremiumTheme, isTrue);
    expect(synced, hasLength(1));
  });

  test('server preference hydrates theme, brightness and favorites on a fresh device', () async {
    final store = _MemoryThemeStore()..mode = 'dark';
    final controller = ThemeController(store: store);

    await controller.hydrateFromApi({
      'theme_id': 'aurora_light',
      'has_explicit_theme': true,
      'favorite_theme_ids': ['aurora_light', 'deep_ocean'],
    });

    expect(controller.premiumThemeId, 'aurora_light');
    expect(controller.mode, ThemeMode.light);
    expect(controller.favoriteThemeIds, ['aurora_light', 'deep_ocean']);
    expect(store.mode, 'light');
  });

  test('a default server answer never overrides a local explicit choice', () async {
    final controller = ThemeController(store: _MemoryThemeStore());
    await controller.setPremiumTheme('midnight_gold');

    await controller.hydrateFromApi({
      'theme_id': kDefaultPremiumThemeId,
      'has_explicit_theme': false,
      'favorite_theme_ids': <String>[],
    });

    expect(controller.premiumThemeId, 'midnight_gold');
  });

  test('favorites toggle locally and sync the toggle', () async {
    final controller = ThemeController(store: _MemoryThemeStore());
    final synced = <Map<String, dynamic>>[];
    await controller.toggleFavorite('deep_ocean', sync: (payload) async => synced.add(payload));
    expect(controller.favoriteThemeIds, ['deep_ocean']);
    await controller.toggleFavorite('deep_ocean', sync: (payload) async => synced.add(payload));
    expect(controller.favoriteThemeIds, isEmpty);
    expect(synced, [
      {'toggle_favorite': 'deep_ocean'},
      {'toggle_favorite': 'deep_ocean'},
    ]);
  });
}
