import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import 'package:avenqo/app/avenqo_colors.dart';
import 'package:avenqo/auth/auth_controller.dart';
import 'package:avenqo/core/api_client.dart';
import 'package:avenqo/i18n/locale_scope.dart';
import 'package:avenqo/i18n/translations.dart';
import 'package:avenqo/pages/command_center_page.dart';
import 'package:avenqo/pages/live_operations_page.dart';

/// Technical ids shared with the web client and the `?mode=` query parameter.
const dataModeIds = <String>['global', 'live', 'history'];

String normalizeDataMode(String? mode) =>
    dataModeIds.contains(mode) ? mode! : 'history';

String dataModeRoute(String mode) => '/dashboard?mode=$mode';

IconData dataModeIcon(String mode) => switch (mode) {
      'global' => Icons.public,
      'live' => Icons.sensors,
      _ => Icons.history,
    };

/// Company space: one switcher above the global, real-time and historical views.
class DataModeWorkspace extends StatelessWidget {
  const DataModeWorkspace({super.key, required this.auth, this.mode});

  final AuthController auth;
  final String? mode;

  @override
  Widget build(BuildContext context) {
    final current = normalizeDataMode(mode);
    final companyId = auth.company?['id'];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        DataModeSwitcher(current: current, onSelect: (next) => context.go(dataModeRoute(next))),
        Expanded(
          child: switch (current) {
            'global' => CompanySitesPanel(
                key: ValueKey('global-$companyId'),
                api: auth.api,
                onOpenMode: (next) => context.go(dataModeRoute(next)),
              ),
            'live' => LiveOperationsPage(key: ValueKey('live-$companyId'), api: auth.api),
            _ => Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const _SnapshotNotice(),
                  Expanded(child: CommandCenterPage(key: ValueKey('history-$companyId'), auth: auth)),
                ],
              ),
          },
        ),
      ],
    );
  }
}

class DataModeSwitcher extends StatelessWidget {
  const DataModeSwitcher({super.key, required this.current, required this.onSelect});

  final String current;
  final ValueChanged<String> onSelect;

  @override
  Widget build(BuildContext context) {
    final strings = AvenqoLocaleScope.translationsOf(context).dataModes;
    final colors = AvenqoColors.of(context);
    final narrow = MediaQuery.sizeOf(context).width < 600;
    return Semantics(
      container: true,
      label: strings.value('modesLabel'),
      child: Container(
        padding: EdgeInsets.fromLTRB(narrow ? 8 : 16, 8, narrow ? 8 : 16, 8),
        decoration: BoxDecoration(
          color: colors.surface,
          border: Border(bottom: BorderSide(color: colors.line)),
        ),
        child: Row(
          children: [
            for (final mode in dataModeIds) ...[
              if (mode != dataModeIds.first) const SizedBox(width: 6),
              Expanded(
                child: _ModeButton(
                  mode: mode,
                  label: strings.label(mode),
                  selected: mode == current,
                  compact: narrow,
                  onTap: () => onSelect(mode),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _ModeButton extends StatelessWidget {
  const _ModeButton({
    required this.mode,
    required this.label,
    required this.selected,
    required this.compact,
    required this.onTap,
  });

  final String mode;
  final String label;
  final bool selected;
  final bool compact;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final colors = AvenqoColors.of(context);
    final accent = switch (mode) {
      'global' => const Color(0xFF0E7490),
      'live' => const Color(0xFF047857),
      _ => const Color(0xFF2563EB),
    };
    final foreground = selected ? Colors.white : colors.ink;
    return Semantics(
      button: true,
      selected: selected,
      label: label,
      excludeSemantics: true,
      child: Material(
        color: selected ? accent : Colors.transparent,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(12),
          side: BorderSide(color: selected ? accent : colors.line),
        ),
        child: InkWell(
          key: ValueKey('data-mode-$mode'),
          borderRadius: BorderRadius.circular(12),
          onTap: onTap,
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 48),
            child: Padding(
              padding: EdgeInsets.symmetric(horizontal: compact ? 4 : 12, vertical: 6),
              child: compact
                  ? Column(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        Icon(dataModeIcon(mode), size: 18, color: foreground),
                        const SizedBox(height: 2),
                        Text(
                          label,
                          textAlign: TextAlign.center,
                          maxLines: 2,
                          softWrap: true,
                          style: TextStyle(fontSize: 11.5, height: 1.15, fontWeight: FontWeight.w700, color: foreground),
                        ),
                      ],
                    )
                  : Row(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        Icon(dataModeIcon(mode), size: 18, color: foreground),
                        const SizedBox(width: 8),
                        Flexible(
                          child: Text(
                            label,
                            textAlign: TextAlign.center,
                            maxLines: 2,
                            style: TextStyle(fontSize: 13.5, fontWeight: FontWeight.w700, color: foreground),
                          ),
                        ),
                      ],
                    ),
            ),
          ),
        ),
      ),
    );
  }
}

class _SnapshotNotice extends StatelessWidget {
  const _SnapshotNotice();

  @override
  Widget build(BuildContext context) {
    final strings = AvenqoLocaleScope.translationsOf(context).dataModes;
    return Container(
      margin: const EdgeInsets.fromLTRB(12, 10, 12, 0),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
      decoration: BoxDecoration(
        color: const Color(0xFF2563EB).withValues(alpha: 0.08),
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: const Color(0xFF2563EB).withValues(alpha: 0.25)),
      ),
      child: Row(
        children: [
          const Icon(Icons.info_outline, size: 16, color: Color(0xFF2563EB)),
          const SizedBox(width: 8),
          Expanded(child: Text(strings.value('snapshotNotice'), style: const TextStyle(fontSize: 12.5))),
        ],
      ),
    );
  }
}

/// Same subsolar point as the web globe: daylight when the sun is above the site's horizon.
bool isDaylightAt(DateTime instant, double latitude, double longitude) {
  final now = instant.toUtc();
  final day = now.difference(DateTime.utc(now.year, 1, 1)).inDays + 1;
  const toRad = math.pi / 180;
  final declination = toRad * 23.44 * math.sin(toRad * (360 / 365) * (day - 81));
  final utcHours = now.hour + now.minute / 60;
  final subsolarLongitude = toRad * (12 - utcHours) * 15;
  final lat = latitude * toRad;
  final hourAngle = longitude * toRad - subsolarLongitude;
  final elevation = math.sin(lat) * math.sin(declination) +
      math.cos(lat) * math.cos(declination) * math.cos(hourAngle);
  return elevation > 0;
}

class CompanySite {
  const CompanySite({
    required this.id,
    required this.name,
    required this.latitude,
    required this.longitude,
    this.city,
    this.country,
    this.timezone,
  });

  final String id;
  final String name;
  final double latitude;
  final double longitude;
  final String? city;
  final String? country;
  final String? timezone;

  static CompanySite? fromJson(Map<String, dynamic> json) {
    final latitude = (json['latitude'] as num?)?.toDouble();
    final longitude = (json['longitude'] as num?)?.toDouble();
    if (latitude == null || longitude == null) return null;
    return CompanySite(
      id: json['id']?.toString() ?? '',
      name: json['name']?.toString() ?? '',
      latitude: latitude,
      longitude: longitude,
      city: json['city'] as String?,
      country: json['country'] as String?,
      timezone: json['timezone'] as String?,
    );
  }
}

/// Global data: the company's stored sites only. No coordinate is inferred.
class CompanySitesPanel extends StatefulWidget {
  const CompanySitesPanel({super.key, required this.api, required this.onOpenMode, this.clock});

  final ApiClient api;
  final ValueChanged<String> onOpenMode;
  final DateTime Function()? clock;

  @override
  State<CompanySitesPanel> createState() => _CompanySitesPanelState();
}

class _CompanySitesPanelState extends State<CompanySitesPanel> {
  bool _loading = true;
  bool _failed = false;
  String? _industry;
  List<CompanySite> _sites = const [];

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _failed = false;
    });
    try {
      final payload = await widget.api.get('/crm/global-intelligence/markers');
      if (payload is! Map || payload['scope'] != 'tenant_company_sites') throw StateError('invalid_scope');
      final markers = (payload['markers'] as List? ?? const [])
          .whereType<Map>()
          .map((item) => CompanySite.fromJson(Map<String, dynamic>.from(item)))
          .whereType<CompanySite>()
          .toList(growable: false);
      final workspace = payload['workspace'];
      if (!mounted) return;
      setState(() {
        _sites = markers;
        _industry = workspace is Map ? workspace['industry'] as String? : null;
        _loading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _failed = true;
        _loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final strings = AvenqoLocaleScope.translationsOf(context).dataModes;
    final colors = AvenqoColors.of(context);
    final now = (widget.clock ?? DateTime.now)();
    final narrow = MediaQuery.sizeOf(context).width < 600;
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        padding: EdgeInsets.symmetric(horizontal: narrow ? 12 : 24, vertical: narrow ? 14 : 24),
        children: [
          Text(
            strings.label('global'),
            style: TextStyle(fontSize: narrow ? 22 : 28, fontWeight: FontWeight.w800, color: colors.ink),
          ),
          const SizedBox(height: 6),
          Text(
            '${strings.value('globalDescription')} ${strings.value('noInventedCoordinates')}',
            style: TextStyle(color: colors.muted, fontSize: 13.5),
          ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Chip(label: Text('${strings.value('industry')}: ${_industry ?? strings.value('notProvided')}')),
              Chip(label: Text('${strings.value('storedSites')}: ${_loading ? '—' : _sites.length}')),
              TextButton.icon(
                onPressed: _loading ? null : _load,
                icon: const Icon(Icons.refresh, size: 18),
                label: Text(strings.value('refresh')),
              ),
            ],
          ),
          const SizedBox(height: 16),
          if (_loading)
            const Padding(padding: EdgeInsets.all(32), child: Center(child: CircularProgressIndicator()))
          else if (_failed)
            Text(strings.value('mapUnavailable'), style: const TextStyle(color: Color(0xFFB91C1C)))
          else if (_sites.isEmpty)
            _EmptySites(strings: strings)
          else
            for (final site in _sites) ...[
              _SiteCard(site: site, now: now, strings: strings, onOpenMode: widget.onOpenMode),
              const SizedBox(height: 12),
            ],
        ],
      ),
    );
  }
}

class _EmptySites extends StatelessWidget {
  const _EmptySites({required this.strings});

  final DataModeStrings strings;

  @override
  Widget build(BuildContext context) {
    final colors = AvenqoColors.of(context);
    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: colors.surface,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: colors.line),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(strings.value('noSites'), style: TextStyle(color: colors.ink)),
          const SizedBox(height: 12),
          FilledButton(
            onPressed: () => context.go('/settings'),
            child: Text(strings.value('enterCity')),
          ),
        ],
      ),
    );
  }
}

class _SiteCard extends StatelessWidget {
  const _SiteCard({required this.site, required this.now, required this.strings, required this.onOpenMode});

  final CompanySite site;
  final DateTime now;
  final DataModeStrings strings;
  final ValueChanged<String> onOpenMode;

  @override
  Widget build(BuildContext context) {
    final colors = AvenqoColors.of(context);
    final daylight = isDaylightAt(now, site.latitude, site.longitude);
    final utc = now.toUtc();
    final utcClock = '${utc.hour.toString().padLeft(2, '0')}:${utc.minute.toString().padLeft(2, '0')} UTC';
    Widget detail(String label, String value) => Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              SizedBox(width: 120, child: Text(label, style: TextStyle(color: colors.muted, fontSize: 12.5))),
              Expanded(child: Text(value, style: TextStyle(color: colors.ink, fontWeight: FontWeight.w600))),
            ],
          ),
        );
    return Container(
      key: ValueKey('company-site-${site.id}'),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: colors.surface,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: const Color(0xFF22D3EE).withValues(alpha: 0.35)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(Icons.apartment, color: Color(0xFF0891B2)),
              const SizedBox(width: 10),
              Expanded(
                child: Text(site.name, style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: colors.ink)),
              ),
              Icon(daylight ? Icons.wb_sunny_outlined : Icons.nightlight_round,
                  color: daylight ? const Color(0xFFF59E0B) : const Color(0xFF6366F1), size: 20),
            ],
          ),
          const SizedBox(height: 12),
          detail(strings.value('country'), site.country ?? strings.value('notProvided')),
          detail(strings.value('city'), site.city ?? strings.value('notProvided')),
          detail(strings.value('timezone'), site.timezone == null ? strings.value('notProvided') : '${site.timezone} · $utcClock'),
          detail(strings.value('dayNight'), daylight ? strings.value('daytime') : strings.value('nightTime')),
          const SizedBox(height: 6),
          Text(strings.value('siteData'), style: TextStyle(color: colors.muted, fontSize: 12, fontWeight: FontWeight.w700)),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              FilledButton.icon(
                key: const ValueKey('site-open-live'),
                style: FilledButton.styleFrom(backgroundColor: const Color(0xFF047857), minimumSize: const Size(48, 44)),
                onPressed: () => onOpenMode('live'),
                icon: const Icon(Icons.sensors, size: 18),
                label: Text(strings.value('openLive')),
              ),
              FilledButton.icon(
                key: const ValueKey('site-open-history'),
                style: FilledButton.styleFrom(backgroundColor: const Color(0xFF2563EB), minimumSize: const Size(48, 44)),
                onPressed: () => onOpenMode('history'),
                icon: const Icon(Icons.history, size: 18),
                label: Text(strings.value('openHistory')),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
