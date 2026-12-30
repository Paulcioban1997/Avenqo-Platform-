import 'package:flutter/material.dart';

import 'package:avenqo/app/avenqo_colors.dart';
import 'package:avenqo/core/country_catalog.dart';
import 'package:avenqo/i18n/locale_controller.dart';
import 'package:avenqo/i18n/locale_info.dart';
import 'package:avenqo/i18n/locale_scope.dart';

/// Sélecteur international unifié Flutter (249 pays/territoires par continent + 44 langues).
/// Miroir strict de web/src/components/region-language-selector.tsx.
class LanguageSelector extends StatelessWidget {
  const LanguageSelector({super.key, this.foregroundColor});

  final Color? foregroundColor;

  static const _regionOrder = [
    'americas',
    'europe',
    'middle-east',
    'africa',
    'asia',
  ];

  @override
  Widget build(BuildContext context) {
    final controller = AvenqoLocaleScope.of(context);
    final effectiveForeground = foregroundColor ?? AvenqoColors.of(context).muted;
    return AnimatedBuilder(
      animation: controller,
      builder: (context, _) {
        final current = controller.currentLocaleInfo;
        return InkWell(
          borderRadius: BorderRadius.circular(10),
          onTap: () => _openUnifiedSelector(context, controller),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(current?.flag ?? '🌐', style: const TextStyle(fontSize: 16)),
                const SizedBox(width: 6),
                ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 150),
                  child: Text(
                    current?.nativeName ?? current?.code.toUpperCase() ?? '',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      color: effectiveForeground,
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
                const SizedBox(width: 2),
                Icon(Icons.expand_more, size: 16, color: effectiveForeground),
              ],
            ),
          ),
        );
      },
    );
  }

  Future<void> _openUnifiedSelector(BuildContext context, LocaleController controller) async {
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: AvenqoColors.of(context).surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (sheetCtx) => _UnifiedInternationalSheet(
        controller: controller,
        regionOrder: _regionOrder,
      ),
    );
  }
}

class _UnifiedInternationalSheet extends StatefulWidget {
  const _UnifiedInternationalSheet({
    required this.controller,
    required this.regionOrder,
  });

  final LocaleController controller;
  final List<String> regionOrder;

  @override
  State<_UnifiedInternationalSheet> createState() => _UnifiedInternationalSheetState();
}

class _UnifiedInternationalSheetState extends State<_UnifiedInternationalSheet> {
  String _tab = 'languages';
  String _query = '';

  String _isoToFlag(String code) {
    final cc = code.trim().toUpperCase();
    if (cc.length != 2) return '🌐';
    final base = 0x1F1E6;
    final a = cc.codeUnitAt(0) - 65;
    final b = cc.codeUnitAt(1) - 65;
    if (a < 0 || a > 25 || b < 0 || b > 25) return '🌐';
    return String.fromCharCodes([base + a, base + b]);
  }

  @override
  Widget build(BuildContext context) {
    final q = _query.trim().toLowerCase();
    final isFr = (widget.controller.currentLocaleInfo?.code ?? 'fr').startsWith('fr');
    final countries = countryCatalog.where((c) {
      if (q.isEmpty) return true;
      return c.countryName.toLowerCase().contains(q) ||
          c.countryCode.toLowerCase().contains(q) ||
          c.currencyCode.toLowerCase().contains(q);
    }).toList();

    final locales = widget.controller.availableLocales.where((l) {
      if (q.isEmpty) return true;
      return l.nativeName.toLowerCase().contains(q) || l.code.toLowerCase().contains(q);
    }).toList();

    return DraggableScrollableSheet(
      expand: false,
      initialChildSize: 0.72,
      maxChildSize: 0.92,
      minChildSize: 0.45,
      builder: (_, scrollCtrl) => Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
            child: Column(
              children: [
                Row(
                  children: [
                    Expanded(
                      child: SegmentedButton<String>(
                        segments: [
                          ButtonSegment(value: 'countries', label: Text(isFr ? 'Pays (249)' : 'Countries (249)')),
                          ButtonSegment(value: 'languages', label: Text(isFr ? 'Langues (44)' : 'Languages (44)')),
                        ],
                        selected: {_tab},
                        onSelectionChanged: (s) => setState(() {
                          _tab = s.first;
                          _query = '';
                        }),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 10),
                TextField(
                  decoration: InputDecoration(
                    prefixIcon: const Icon(Icons.search, size: 18),
                    hintText: _tab == 'countries'
                        ? (isFr ? 'Rechercher pays ou devise...' : 'Search country or currency...')
                        : (isFr ? 'Rechercher une langue...' : 'Search language...'),
                    isDense: true,
                    border: OutlineInputBorder(borderRadius: BorderRadius.circular(12)),
                  ),
                  onChanged: (v) => setState(() => _query = v),
                ),
              ],
            ),
          ),
          const Divider(height: 1),
          Expanded(
            child: _tab == 'countries'
                ? ListView.builder(
                    controller: scrollCtrl,
                    itemCount: countries.length,
                    itemBuilder: (_, idx) {
                      final c = countries[idx];
                      return ListTile(
                        leading: Text(_isoToFlag(c.countryCode), style: const TextStyle(fontSize: 20)),
                        title: Text(c.countryName, maxLines: 1, overflow: TextOverflow.ellipsis),
                        trailing: Text(c.currencyCode == 'XXX' ? '—' : c.currencyCode,
                            style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 12)),
                        onTap: () => Navigator.of(context).pop(),
                      );
                    },
                  )
                : ListView.builder(
                    controller: scrollCtrl,
                    itemCount: locales.length,
                    itemBuilder: (_, idx) {
                      final LocaleInfo l = locales[idx];
                      final selected = l.code == widget.controller.currentLocaleInfo?.code;
                      return ListTile(
                        leading: Text(l.flag, style: const TextStyle(fontSize: 20)),
                        title: Text(l.nativeName),
                        trailing: selected ? const Icon(Icons.check, color: Color(0xFF0076FF)) : null,
                        onTap: () {
                          widget.controller.setLocale(l.code);
                          Navigator.of(context).pop();
                        },
                      );
                    },
                  ),
          ),
        ],
      ),
    );
  }
}
