import 'package:flutter/material.dart';
import 'package:avenqo/core/api_client.dart';
import 'package:avenqo/i18n/locale_scope.dart';

/// This console only consumes the server's allowlisted SaaS metadata projection.
class AdminDashboardPage extends StatefulWidget {
  const AdminDashboardPage({super.key, required this.api});
  final ApiClient api;
  @override
  State<AdminDashboardPage> createState() => _AdminDashboardPageState();
}

class _AdminDashboardPageState extends State<AdminDashboardPage> {
  late Future<dynamic> _overview;
  @override
  void initState() {
    super.initState();
    _overview = widget.api.get('/platform/overview');
  }

  @override
  Widget build(BuildContext context) {
    final fr = AvenqoLocaleScope.of(context).code.startsWith('fr');
    String t(String french, String english) => fr ? french : english;
    return FutureBuilder<dynamic>(
      future: _overview,
      builder: (context, snapshot) => ListView(
        padding: const EdgeInsets.all(24),
        children: [
          Text('PMC Solutions AI Inc.', style: Theme.of(context).textTheme.headlineMedium),
          const SizedBox(height: 12),
          Text(t('Administration SaaS uniquement. Les données métier des clients sont privées. Aucune usurpation de session.', 'SaaS administration only. Customer business data is private. No impersonation.')),
          const SizedBox(height: 20),
          if (snapshot.connectionState != ConnectionState.done)
            const LinearProgressIndicator()
          else if (snapshot.hasError)
            Text(t('Données indisponibles.', 'Data unavailable.'), semanticsLabel: t('Erreur', 'Error'))
          else if (snapshot.data is Map<String, dynamic>) ...[
            for (final metric in <String, String>{
              'companies_count': t('Entreprises abonnées', 'Subscriber companies'),
              'active_subscriptions': t('Abonnements actifs et essais', 'Active subscriptions and trials'),
              'ai_credits_used': t('Allocation IA incluse utilisée ce mois', 'Included AI allocation used this month'),
            }.entries)
              Card(child: ListTile(title: Text(metric.value), trailing: Text('${snapshot.data[metric.key]}'))),
            const SizedBox(height: 20),
            Text(t('Comptes entreprises', 'Company accounts'), style: Theme.of(context).textTheme.titleLarge),
            for (final company in (snapshot.data['companies'] as List<dynamic>))
              ListTile(title: Text('${company['name']}'), subtitle: Text('${company['country']} · ${company['sector']} · ${company['plan']}')),
            const SizedBox(height: 12),
            Text(t('Fournisseurs IA et Voice : disponibilité non mesurée.', 'AI and Voice providers: availability not measured.')),
          ],
          const SizedBox(height: 16),
          OutlinedButton.icon(onPressed: () => setState(() { _overview = widget.api.get('/platform/overview'); }), icon: const Icon(Icons.refresh), label: Text(t('Actualiser', 'Refresh'))),
        ],
      ),
    );
  }
}
