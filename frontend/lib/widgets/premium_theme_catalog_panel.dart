import 'package:flutter/material.dart';
import 'package:avenqo/app/avenqo_colors.dart';
import 'package:avenqo/app/premium_theme_catalog.dart';
import 'package:avenqo/app/premium_theme_contrast.dart';
import 'package:avenqo/app/theme_controller.dart';
import 'package:avenqo/app/theme_scope.dart';
import 'package:avenqo/auth/auth_controller.dart';
import 'package:avenqo/i18n/locale_scope.dart';

/// Visual catalog: search, favorites, categories, instant preview + select.
class PremiumThemeCatalogPanel extends StatefulWidget {
  const PremiumThemeCatalogPanel({super.key, required this.auth});

  final AuthController auth;

  @override
  State<PremiumThemeCatalogPanel> createState() => _PremiumThemeCatalogPanelState();
}

class _PremiumThemeCatalogPanelState extends State<PremiumThemeCatalogPanel> {
  String _query = '';
  String _mode = 'all';
  String _category = 'all';
  bool _favoritesOnly = false;
  String? _previewId;
  bool _hydrated = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _hydrate());
  }

  Future<void> _hydrate() async {
    if (_hydrated) return;
    _hydrated = true;
    try {
      final data = await widget.auth.api.get('/api/v1/theme-preferences');
      if (data is Map<String, dynamic> && mounted) {
        await AvenqoThemeScope.of(context).hydrateFromApi(data);
      }
    } catch (_) {
      // Local catalog still works offline.
    }
  }

  Future<void> Function(Map<String, dynamic>) _sync(ThemeController controller) {
    return (payload) async {
      try {
        final data = await widget.auth.api.put('/api/v1/theme-preferences', body: payload);
        if (data is Map<String, dynamic>) {
          await controller.hydrateFromApi(data);
        }
      } catch (_) {}
    };
  }

  @override
  Widget build(BuildContext context) {
    final colors = AvenqoColors.of(context);
    final t = AvenqoLocaleScope.translationsOf(context).company;
    final themeController = AvenqoThemeScope.of(context);

    return ListenableBuilder(
      listenable: themeController,
      builder: (context, _) {
        final selectedId = themeController.premiumThemeId;
        final favorites = themeController.favoriteThemeIds;
        final preview = premiumThemeById(_previewId ?? selectedId);
        final previewStart = premiumReadableOn(premiumGradientStop(preview.previewGradient, first: true));
        final previewEnd = premiumReadableOn(premiumGradientStop(preview.previewGradient, first: false));
        final filtered = kAllPremiumThemes.where((theme) {
          final q = _query.trim().toLowerCase();
          final matchesQuery = q.isEmpty ||
              theme.name.toLowerCase().contains(q) ||
              theme.description.toLowerCase().contains(q) ||
              '#${theme.number}'.contains(q) ||
              '${theme.number}' == q;
          final matchesMode = _mode == 'all' || theme.mode == _mode;
          final matchesCategory = _category == 'all' || theme.category == _category;
          final matchesFavorite = !_favoritesOnly || favorites.contains(theme.id);
          return matchesQuery && matchesMode && matchesCategory && matchesFavorite;
        }).toList(growable: false);

        return Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(t.themeCatalogTitle, style: TextStyle(fontWeight: FontWeight.w700, fontSize: 15, color: colors.ink)),
            const SizedBox(height: 4),
            Text(t.themeCatalogSubtitle, style: TextStyle(color: colors.muted, fontSize: 12)),
            const SizedBox(height: 12),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(14),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(12),
                gradient: _cssLikeGradient(preview.previewGradient),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(t.themeCatalogPreview, style: TextStyle(color: previewStart, fontSize: 11, fontWeight: FontWeight.w700)),
                  const SizedBox(height: 4),
                  Text(preview.name, style: TextStyle(color: previewStart, fontWeight: FontWeight.w700, fontSize: 16)),
                  const SizedBox(height: 8),
                  Row(
                    children: [
                      _swatch(preview.primaryColor),
                      const SizedBox(width: 6),
                      _swatch(preview.secondaryColor),
                      const SizedBox(width: 6),
                      _swatch(preview.accentColor),
                      const Spacer(),
                      Text(t.themeCatalogContrastOk, style: TextStyle(color: previewEnd, fontSize: 11)),
                    ],
                  ),
                ],
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              onChanged: (value) => setState(() => _query = value),
              decoration: InputDecoration(
                prefixIcon: const Icon(Icons.search, size: 18),
                hintText: t.themeCatalogSearchPlaceholder,
                isDense: true,
              ),
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                _chip(t.themeCatalogAll, _mode == 'all', () => setState(() => _mode = 'all')),
                _chip(t.themeCatalogDark, _mode == 'dark', () => setState(() => _mode = 'dark')),
                _chip(t.themeCatalogLight, _mode == 'light', () => setState(() => _mode = 'light')),
                _chip(t.themeCatalogFavorites, _favoritesOnly, () => setState(() => _favoritesOnly = !_favoritesOnly)),
              ],
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                _chip(t.themeCatalogCategoryAll, _category == 'all', () => setState(() => _category = 'all')),
                _chip(t.themeCatalogCatCorporate, _category == 'corporate', () => setState(() => _category = 'corporate')),
                _chip(t.themeCatalogCatLuxury, _category == 'luxury', () => setState(() => _category = 'luxury')),
                _chip(t.themeCatalogCatTech, _category == 'tech', () => setState(() => _category = 'tech')),
                _chip(t.themeCatalogCatCreative, _category == 'creative', () => setState(() => _category = 'creative')),
                _chip(t.themeCatalogCatNature, _category == 'nature', () => setState(() => _category = 'nature')),
              ],
            ),
            const SizedBox(height: 12),
            Text(t.themeCatalogRecommended, style: TextStyle(fontWeight: FontWeight.w700, color: colors.ink, fontSize: 13)),
            const SizedBox(height: 8),
            SizedBox(
              height: 128,
              child: ListView(
                scrollDirection: Axis.horizontal,
                children: [
                  for (final theme in recommendedPremiumThemes())
                    _ThemeTile(
                      theme: theme,
                      selected: theme.id == selectedId,
                      favorite: favorites.contains(theme.id),
                      onPreview: () => setState(() => _previewId = theme.id),
                      onSelect: () => themeController.setPremiumTheme(theme.id, sync: _sync(themeController)),
                      onFavorite: () => themeController.toggleFavorite(theme.id, sync: _sync(themeController)),
                    ),
                ],
              ),
            ),
            const SizedBox(height: 12),
            Text(t.themeCatalogExplorer, style: TextStyle(fontWeight: FontWeight.w700, color: colors.ink, fontSize: 13)),
            const SizedBox(height: 8),
            if (filtered.isEmpty)
              Text(t.themeCatalogNoResults, style: TextStyle(color: colors.muted, fontSize: 12))
            else
              GridView.builder(
                shrinkWrap: true,
                physics: const NeverScrollableScrollPhysics(),
                itemCount: filtered.length,
                gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
                  crossAxisCount: 2,
                  mainAxisSpacing: 8,
                  crossAxisSpacing: 8,
                  childAspectRatio: 1.15,
                ),
                itemBuilder: (context, index) {
                  final theme = filtered[index];
                  return _ThemeTile(
                    theme: theme,
                    selected: theme.id == selectedId,
                    favorite: favorites.contains(theme.id),
                    onPreview: () => setState(() => _previewId = theme.id),
                    onSelect: () => themeController.setPremiumTheme(theme.id, sync: _sync(themeController)),
                    onFavorite: () => themeController.toggleFavorite(theme.id, sync: _sync(themeController)),
                  );
                },
              ),
          ],
        );
      },
    );
  }

  Widget _chip(String label, bool selected, VoidCallback onTap) {
    return ChoiceChip(label: Text(label), selected: selected, onSelected: (_) => onTap());
  }

  Widget _swatch(String hex) {
    final cleaned = hex.replaceFirst('#', '');
    return Container(
      width: 18,
      height: 18,
      decoration: BoxDecoration(
        color: Color(int.parse('FF$cleaned', radix: 16)),
        shape: BoxShape.circle,
        border: Border.all(color: Colors.white54),
      ),
    );
  }
}

class _ThemeTile extends StatelessWidget {
  const _ThemeTile({
    required this.theme,
    required this.selected,
    required this.favorite,
    required this.onPreview,
    required this.onSelect,
    required this.onFavorite,
  });

  final PremiumThemeDefinition theme;
  final bool selected;
  final bool favorite;
  final VoidCallback onPreview;
  final VoidCallback onSelect;
  final VoidCallback onFavorite;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      onTap: onSelect,
      onHover: (_) => onPreview(),
      borderRadius: BorderRadius.circular(12),
      child: Container(
        width: 170,
        margin: const EdgeInsets.only(right: 8),
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: selected ? const Color(0xFF0076FF) : const Color(0x33888888), width: selected ? 2 : 1),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              child: Container(
                width: double.infinity,
                padding: const EdgeInsets.all(6),
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(8),
                  gradient: _cssLikeGradient(theme.previewGradient),
                ),
                child: Row(
                  children: [
                    Text('#${theme.number}', style: TextStyle(color: premiumReadableOn(premiumGradientStop(theme.previewGradient, first: true)), fontSize: 10, fontWeight: FontWeight.w700)),
                    const Spacer(),
                    IconButton(
                      visualDensity: VisualDensity.compact,
                      padding: EdgeInsets.zero,
                      constraints: const BoxConstraints.tightFor(width: 28, height: 28),
                      onPressed: onFavorite,
                      icon: Icon(favorite ? Icons.favorite : Icons.favorite_border, color: premiumReadableOn(premiumGradientStop(theme.previewGradient, first: false)), size: 16),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 6),
            Text(theme.name, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 12)),
            Text('${theme.mode} • ${theme.category}', maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 10, color: AvenqoColors.of(context).muted)),
          ],
        ),
      ),
    );
  }
}

LinearGradient _cssLikeGradient(String css) {
  if (RegExp(r'#([0-9a-fA-F]{6})').allMatches(css).length >= 2) {
    return LinearGradient(
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
      colors: [premiumGradientStop(css, first: true), premiumGradientStop(css, first: false)],
    );
  }
  return const LinearGradient(colors: [Color(0xFF0B132B), Color(0xFF0076FF)]);
}
