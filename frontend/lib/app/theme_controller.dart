import 'dart:convert';

import 'package:flutter/material.dart';

import 'package:avenqo/app/premium_theme_builder.dart';
import 'package:avenqo/app/premium_theme_catalog.dart';
import 'package:avenqo/core/token_store.dart';

/// Source of truth for light/dark/system chrome + premium catalog selection.
class ThemeController extends ChangeNotifier {
  ThemeController({
    ThemeMode initialMode = ThemeMode.light,
    ThemePreferenceStore? store,
    String initialPremiumThemeId = kDefaultPremiumThemeId,
  })  : _mode = initialMode,
        _store = store ?? const SecureThemePreferenceStore(),
        _premiumThemeId = initialPremiumThemeId;

  final ThemePreferenceStore _store;
  ThemeMode _mode;
  String _premiumThemeId;
  List<String> _favoriteThemeIds = const [];
  bool _explicitPremiumTheme = false;

  ThemeMode get mode => _mode;
  String get premiumThemeId => _premiumThemeId;
  /// True once the user picked a catalog theme: the light/dark quick switch is then
  /// inert because the catalog theme itself defines the brightness.
  bool get hasExplicitPremiumTheme => _explicitPremiumTheme;
  List<String> get favoriteThemeIds => List.unmodifiable(_favoriteThemeIds);
  PremiumThemeDefinition get premiumTheme => premiumThemeById(_premiumThemeId);
  ThemeData get lightTheme => buildPremiumThemeData(
        _explicitPremiumTheme || !premiumTheme.isDark ? premiumTheme : premiumThemeById('titanium_minimal'),
      );
  ThemeData get darkTheme => buildPremiumThemeData(
        _explicitPremiumTheme || premiumTheme.isDark ? premiumTheme : premiumThemeById('avenqo_obsidian'),
      );

  Future<void> initialize() async {
    try {
      final stored = await _store.read().timeout(const Duration(seconds: 2));
      final resolved = _decode(stored);
      if (resolved != null) {
        _mode = resolved;
        notifyListeners();
      }
      final premiumRaw = await _store.readPremium().timeout(const Duration(seconds: 2));
      if (premiumRaw != null && premiumRaw.isNotEmpty) {
        final decoded = jsonDecode(premiumRaw);
        if (decoded is Map<String, dynamic>) {
          final themeId = decoded['theme_id']?.toString();
          if (themeId != null && themeId.isNotEmpty) {
            _premiumThemeId = themeId;
          }
          _explicitPremiumTheme = decoded['explicit'] == true;
          final favorites = decoded['favorite_theme_ids'];
          if (favorites is List) {
            _favoriteThemeIds = favorites.map((item) => item.toString()).where((id) => id.isNotEmpty).toList(growable: false);
          }
          notifyListeners();
        }
      }
    } catch (_) {
      // Best-effort restore only.
    }
  }

  Future<void> hydrateFromApi(Map<String, dynamic> payload) async {
    final themeId = payload['theme_id']?.toString();
    final hasExplicitTheme = payload['has_explicit_theme'] == true;
    if (hasExplicitTheme && themeId != null && themeId.isNotEmpty) {
      final theme = premiumThemeById(themeId);
      _premiumThemeId = theme.id;
      _explicitPremiumTheme = true;
      final nextMode = theme.isDark ? ThemeMode.dark : ThemeMode.light;
      _mode = nextMode;
    }
    final favorites = payload['favorite_theme_ids'];
    if (favorites is List) {
      _favoriteThemeIds = favorites.map((item) => item.toString()).where((id) => id.isNotEmpty).toList(growable: false);
    }
    notifyListeners();
    await _persistPremium();
    if (hasExplicitTheme) {
      try {
        await _store.write(_encode(_mode)).timeout(const Duration(seconds: 2));
      } catch (_) {}
    }
  }

  Future<void> setMode(ThemeMode mode) async {
    if (_mode == mode) return;
    _mode = mode;
    notifyListeners();
    try {
      await _store.write(_encode(mode)).timeout(const Duration(seconds: 2));
    } catch (_) {}
  }

  Future<void> setPremiumTheme(
    String themeId, {
    Future<void> Function(Map<String, dynamic> payload)? sync,
  }) async {
    final theme = premiumThemeById(themeId);
    final changed = _premiumThemeId != theme.id || !_explicitPremiumTheme;
    if (changed) {
      _premiumThemeId = theme.id;
      _explicitPremiumTheme = true;
      _mode = theme.isDark ? ThemeMode.dark : ThemeMode.light;
      notifyListeners();
      await _persistPremium();
      try {
        await _store.write(_encode(_mode)).timeout(const Duration(seconds: 2));
      } catch (_) {}
    }
    if (sync != null) {
      try {
        await sync({'theme_id': theme.id});
      } catch (_) {}
    }
  }

  Future<void> toggleFavorite(
    String themeId, {
    Future<void> Function(Map<String, dynamic> payload)? sync,
  }) async {
    final next = [..._favoriteThemeIds];
    if (next.contains(themeId)) {
      next.remove(themeId);
    } else {
      next.add(themeId);
    }
    _favoriteThemeIds = next;
    notifyListeners();
    await _persistPremium();
    if (sync != null) {
      try {
        await sync({'toggle_favorite': themeId});
      } catch (_) {}
    }
  }

  Future<void> _persistPremium() async {
    try {
      await _store.writePremium(jsonEncode({
        'theme_id': _premiumThemeId,
        'favorite_theme_ids': _favoriteThemeIds,
        'explicit': _explicitPremiumTheme,
      })).timeout(const Duration(seconds: 2));
    } catch (_) {}
  }

  ThemeMode? _decode(String? raw) => switch (raw) {
        'light' => ThemeMode.light,
        'dark' => ThemeMode.dark,
        'system' => ThemeMode.system,
        _ => null,
      };

  String _encode(ThemeMode mode) => switch (mode) {
        ThemeMode.light => 'light',
        ThemeMode.dark => 'dark',
        ThemeMode.system => 'system',
      };
}
