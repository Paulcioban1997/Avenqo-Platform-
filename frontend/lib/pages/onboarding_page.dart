import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:avenqo/app/avenqo_colors.dart';
import 'package:avenqo/auth/auth_controller.dart';
import 'package:avenqo/core/api_client.dart';
import 'package:avenqo/i18n/locale_scope.dart';
import 'package:avenqo/i18n/translations.dart';
import 'package:avenqo/sectors/company_sectors.dart';
import 'package:avenqo/widgets/language_selector.dart';
import 'package:avenqo/widgets/theme_toggle_button.dart';

class _Brand {
  const _Brand._();
  static const blue = Color(0xFF087CF0);
  static const ink = Color(0xFF080B12);
}

/// Questionnaire d'onboarding affiché après la première connexion (statut
/// `pending`). Persiste directement via `auth.api` (comme `AdminDashboardPage`)
/// plutôt que via des méthodes dédiées sur `AuthController`, puisqu'il s'agit
/// d'un écran isolé et ponctuel.
class OnboardingPage extends StatefulWidget {
  const OnboardingPage({super.key, required this.auth});

  final AuthController auth;

  @override
  State<OnboardingPage> createState() => _OnboardingPageState();
}

class _OnboardingPageState extends State<OnboardingPage> {
  final Set<String> _selectedGoals = {};
  final Set<String> _selectedTools = {};
  String? _teamSize;
  String? _sectorCode;
  String? _subsectorCode;
  bool _submitting = false;
  String? _error;

  List<(String, String)> _goals(OnboardingStrings t) => [
        ('increase_sales', t.goalIncreaseSales),
        ('reduce_churn', t.goalReduceChurn),
        ('optimize_pricing', t.goalOptimizePricing),
        ('improve_inventory', t.goalImproveInventory),
        ('understand_customers', t.goalUnderstandCustomers),
        ('automate_reports', t.goalAutomateReports),
      ];

  List<(String, String)> _tools(OnboardingStrings t) => [
        ('pos', t.toolPos),
        ('ecommerce', t.toolEcommerce),
        ('spreadsheets', t.toolSpreadsheets),
        ('accounting', t.toolAccounting),
        ('crm', t.toolCrm),
        ('none', t.toolNone),
      ];

  List<(String, String)> _teamSizes(OnboardingStrings t) => [
        ('solo', t.teamSizeSolo),
        ('2_10', t.teamSizeSmall),
        ('11_50', t.teamSizeMedium),
        ('50_plus', t.teamSizeLarge),
      ];

  Future<void> _submit(OnboardingStrings t, {String destination = '/dashboard'}) async {
    if (_selectedGoals.isEmpty) {
      setState(() => _error = t.goalsRequired);
      return;
    }
    if (_teamSize == null) {
      setState(() => _error = t.teamSizeRequired);
      return;
    }
    if (!isCompanySectorCode(_sectorCode) || (_subsectorCode != null && !isCompanySubsectorCode(_subsectorCode, _sectorCode))) {
      setState(() => _error = AvenqoLocaleScope.of(context).code.startsWith('fr')
          ? 'Choisissez le secteur de l’entreprise.'
          : 'Choose the company sector.');
      return;
    }
    setState(() {
      _submitting = true;
      _error = null;
    });
    try {
      await widget.auth.api.post(
        '/onboarding/complete',
        body: {
          'business_goals': _selectedGoals.toList(),
          'current_tools': _selectedTools.toList(),
          'team_size': _teamSize,
          if (isCompanySectorCode(_sectorCode)) 'sector_code': _sectorCode,
          if (isCompanySubsectorCode(_subsectorCode, _sectorCode)) 'subsector_code': _subsectorCode,
          if (isCompanySectorCode(_sectorCode))
            'refined_industry': companySectorLabel(_sectorCode, AvenqoLocaleScope.of(context).code),
        },
      );
      await widget.auth.refreshAccount();
      if (mounted) context.go(destination);
    } on ApiException {
      if (mounted) setState(() => _error = t.genericError);
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  Future<void> _skip(OnboardingStrings t) async {
    setState(() {
      _submitting = true;
      _error = null;
    });
    try {
      await widget.auth.api.post('/onboarding/skip');
      await widget.auth.refreshAccount();
      if (mounted) context.go('/dashboard');
    } on ApiException {
      if (mounted) setState(() => _error = t.genericError);
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final translations = AvenqoLocaleScope.translationsOf(context);
    final t = translations.onboarding;
    final colors = AvenqoColors.of(context);
    final wide = MediaQuery.sizeOf(context).width >= 900;

    final form = ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 640),
      child: SingleChildScrollView(
        padding: EdgeInsets.all(wide ? 40 : 20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.end,
              children: [
                ThemeToggleButton(foregroundColor: colors.muted),
                LanguageSelector(foregroundColor: colors.muted),
              ],
            ),
            const SizedBox(height: 8),
            _StepProgress(
              colors: colors,
              labels: [
                translations.auth.organisation,
                translations.company.settingsTitle,
                translations.company.navConnectionsLabel,
                translations.dashboardHome.connectionsReadyLabel,
              ],
            ),
            const SizedBox(height: 20),
            Text(
              t.title,
              style: TextStyle(fontSize: 26, fontWeight: FontWeight.w800, color: colors.ink),
            ),
            const SizedBox(height: 8),
            Text(t.subtitle, style: TextStyle(color: colors.muted, fontSize: 15)),
            const SizedBox(height: 28),
            Text(t.goalsLabel, style: TextStyle(fontWeight: FontWeight.w700, color: colors.ink)),
            const SizedBox(height: 10),
            Wrap(
              spacing: 10,
              runSpacing: 10,
              children: [
                for (final (code, label) in _goals(t))
                  FilterChip(
                    label: Text(label),
                    selected: _selectedGoals.contains(code),
                    onSelected: _submitting
                        ? null
                        : (selected) => setState(() {
                              if (selected) {
                                _selectedGoals.add(code);
                              } else {
                                _selectedGoals.remove(code);
                              }
                            }),
                  ),
              ],
            ),
            const SizedBox(height: 24),
            Text(t.toolsLabel, style: TextStyle(fontWeight: FontWeight.w700, color: colors.ink)),
            const SizedBox(height: 10),
            Wrap(
              spacing: 10,
              runSpacing: 10,
              children: [
                for (final (code, label) in _tools(t))
                  FilterChip(
                    label: Text(label),
                    selected: _selectedTools.contains(code),
                    onSelected: _submitting
                        ? null
                        : (selected) => setState(() {
                              if (selected) {
                                _selectedTools.add(code);
                              } else {
                                _selectedTools.remove(code);
                              }
                            }),
                  ),
              ],
            ),
            const SizedBox(height: 24),
            Text(t.teamSizeLabel, style: TextStyle(fontWeight: FontWeight.w700, color: colors.ink)),
            const SizedBox(height: 10),
            Wrap(
              spacing: 10,
              runSpacing: 10,
              children: [
                for (final (code, label) in _teamSizes(t))
                  ChoiceChip(
                    label: Text(label),
                    selected: _teamSize == code,
                    onSelected: _submitting ? null : (_) => setState(() => _teamSize = code),
                  ),
              ],
            ),
            const SizedBox(height: 24),
            Text(t.refineIndustryLabel, style: TextStyle(fontWeight: FontWeight.w700, color: colors.ink)),
            const SizedBox(height: 10),
            DropdownButtonFormField<String>(
              key: const ValueKey('onboarding-sector'),
              initialValue: _sectorCode,
              isExpanded: true,
              decoration: InputDecoration(
                hintText: t.refineIndustryHint,
                filled: true,
                fillColor: colors.surface,
                border: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(10),
                  borderSide: BorderSide(color: colors.line),
                ),
              ),
              items: companySectorsFor(AvenqoLocaleScope.of(context).code)
                  .map((sector) => DropdownMenuItem(
                        value: sector.code,
                        child: Text('${sector.icon} ${sector.label(AvenqoLocaleScope.of(context).code)}', overflow: TextOverflow.ellipsis),
                      ))
                  .toList(),
              onChanged: _submitting
                  ? null
                  : (value) => setState(() {
                        _sectorCode = isCompanySectorCode(value) ? value : null;
                        _subsectorCode = null;
                      }),
            ),
            if (isCompanySectorCode(_sectorCode)) ...[
              const SizedBox(height: 10),
              DropdownButtonFormField<String>(
                key: ValueKey('onboarding-subsector-${_sectorCode ?? 'none'}'),
                initialValue: _subsectorCode,
                isExpanded: true,
                decoration: InputDecoration(
                  hintText: AvenqoLocaleScope.of(context).code.startsWith('fr')
                      ? 'Sous-secteur (facultatif)'
                      : 'Subsector (optional)',
                  filled: true,
                  fillColor: colors.surface,
                  border: OutlineInputBorder(
                    borderRadius: BorderRadius.circular(10),
                    borderSide: BorderSide(color: colors.line),
                  ),
                ),
                items: [
                  DropdownMenuItem(value: "", child: Text(AvenqoLocaleScope.of(context).code.startsWith("fr") ? "Aucun sous-secteur" : "No subsector")),
                  ...companySubsectorsFor(_sectorCode, AvenqoLocaleScope.of(context).code)
                    .map((item) => DropdownMenuItem(
                          value: item.code,
                          child: Text(item.label(AvenqoLocaleScope.of(context).code), overflow: TextOverflow.ellipsis),
                        ))
                    .toList(),
                ],
                onChanged: _submitting
                    ? null
                    : (value) => setState(
                          () => _subsectorCode = isCompanySubsectorCode(value, _sectorCode) ? value : null,
                        ),
              ),
            ],
            if (_error != null) ...[
              const SizedBox(height: 16),
              Text(_error!, style: const TextStyle(color: Colors.redAccent)),
            ],
            const SizedBox(height: 32),
            Wrap(
              spacing: 12,
              runSpacing: 12,
              children: [
                FilledButton(
                  onPressed: _submitting ? null : () => _submit(t),
                  style: FilledButton.styleFrom(backgroundColor: _Brand.blue),
                  child: _submitting
                      ? const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                        )
                      : Text(t.continueCta),
                ),
                OutlinedButton.icon(
                  onPressed: _submitting ? null : () => _submit(t, destination: '/connections'),
                  icon: const Icon(Icons.upload_file, size: 18),
                  label: Text(translations.dashboardHome.connectionsEmptyCta),
                ),
                TextButton(
                  onPressed: _submitting ? null : () => _skip(t),
                  child: Text(t.skipCta, style: const TextStyle(color: _Brand.ink)),
                ),
              ],
            ),
          ],
        ),
      ),
    );

    return Scaffold(
      backgroundColor: colors.canvas,
      body: SafeArea(
        child: wide
            ? Row(
                children: [
                  Expanded(flex: 3, child: Center(child: form)),
                  Expanded(
                    flex: 2,
                    child: _OnboardingValuePanel(translations: translations),
                  ),
                ],
              )
            : Center(child: form),
      ),
    );
  }
}

class _StepProgress extends StatelessWidget {
  const _StepProgress({required this.colors, required this.labels});

  final AvenqoColors colors;
  final List<String> labels;

  @override
  Widget build(BuildContext context) {
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          for (var i = 0; i < labels.length; i++) ...[
            Container(
              width: 22,
              height: 22,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                color: i <= 1 ? _Brand.blue : colors.line,
                shape: BoxShape.circle,
              ),
              child: Text(
                '${i + 1}',
                style: TextStyle(color: i <= 1 ? Colors.white : colors.muted, fontSize: 11, fontWeight: FontWeight.w700),
              ),
            ),
            const SizedBox(width: 6),
            Text(
              labels[i],
              style: TextStyle(
                color: i <= 1 ? colors.ink : colors.muted,
                fontWeight: i == 1 ? FontWeight.w700 : FontWeight.w500,
                fontSize: 12.5,
              ),
            ),
            if (i != labels.length - 1) ...[
              const SizedBox(width: 8),
              Container(width: 16, height: 1, color: colors.line),
              const SizedBox(width: 8),
            ],
          ],
        ],
      ),
    );
  }
}

class _OnboardingValuePanel extends StatelessWidget {
  const _OnboardingValuePanel({required this.translations});

  final Translations translations;

  @override
  Widget build(BuildContext context) {
    final items = [
      (translations.company.navAssistantLabel, Icons.auto_awesome),
      (translations.common.isolatedData, Icons.lock_outline),
      (translations.nav.modules, Icons.extension_outlined),
      (translations.company.navRecommendationsLabel, Icons.insights_outlined),
      (translations.phase4e.creditsTitle, Icons.speed_outlined),
      (translations.company.navTeamLabel, Icons.group_outlined),
      (translations.company.navConnectionsLabel, Icons.sync_alt),
    ];
    return Container(
      color: _Brand.ink,
      padding: const EdgeInsets.all(40),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Text(
            translations.modulesSection.kicker,
            style: const TextStyle(color: Colors.white, fontSize: 20, fontWeight: FontWeight.w800),
          ),
          const SizedBox(height: 24),
          for (final (label, icon) in items)
            Padding(
              padding: const EdgeInsets.only(bottom: 16),
              child: Row(
                children: [
                  Container(
                    width: 32,
                    height: 32,
                    decoration: BoxDecoration(color: _Brand.blue.withValues(alpha: 0.18), borderRadius: BorderRadius.circular(9)),
                    child: Icon(icon, color: _Brand.blue, size: 16),
                  ),
                  const SizedBox(width: 12),
                  Expanded(child: Text(label, style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w600, fontSize: 13.5))),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

