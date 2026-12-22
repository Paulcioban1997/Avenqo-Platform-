import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:avenqo/core/api_client.dart';
import 'package:avenqo/core/token_store.dart';
import 'package:avenqo/pages/live_operations_page.dart';

class _MemTokens implements TokenStore {
  @override
  Future<void> clear() async {}
  @override
  Future<String?> readAccessToken() async => 'tok';
  @override
  Future<String?> readRefreshToken() async => 'ref';
  @override
  Future<void> writeTokens(String accessToken, String refreshToken) async {}
}

void main() {
  testWidgets('LiveOperationsPage submits event and queues idempotently when offline', (tester) async {
    FlutterSecureStorage.setMockInitialValues({});
    var shouldFailPost = false;
    final recorded = <Map<String, dynamic>>[];

    final mock = MockClient((req) async {
      if (req.url.path.endsWith('/live/dashboard')) {
        return http.Response(
          jsonEncode({
            'company_id': 'company-a',
            'actor_user_id': 'user-a',
            'kpis': [
              {'key': 'deliveries_completed', 'label_fr': 'Livraisons complétées', 'value': recorded.length},
            ],
            'recent_events': recorded,
          }),
          200,
          headers: {'content-type': 'application/json'},
        );
      }
      if (req.url.path.endsWith('/live/events')) {
        if (shouldFailPost) {
          return http.Response(jsonEncode({'detail': 'offline'}), 503);
        }
        final decoded = jsonDecode(req.body) as Map<String, dynamic>;
        recorded.add({'seq_id': recorded.length + 1, ...decoded, 'occurred_at': '2026-12-02T10:00:00Z'});
        return http.Response(jsonEncode({'duplicate': false, 'event': recorded.last}), 201);
      }
      return http.Response('{}', 200);
    });

    final api = ApiClient(tokenStore: _MemTokens(), httpClient: mock, baseUrl: 'https://sandbox.avenqo.ca/api/v1');
    await api.initialize();

    // Desktop-width surface so the offline sync CTA keeps the "Sync (n)" label
    // (narrow layouts show only the count).
    await tester.binding.setSurfaceSize(const Size(800, 1200));
    addTearDown(() => tester.binding.setSurfaceSize(null));

    await tester.pumpWidget(MaterialApp(home: Scaffold(body: LiveOperationsPage(api: api))));
    await tester.pumpAndSettle();

    expect(find.text('Données en temps réel'), findsOneWidget);
    expect(find.text('Livraisons complétées'), findsOneWidget);

    await tester.tap(find.text("Enregistrer l'opération"));
    await tester.pumpAndSettle();
    expect(recorded.length, 1);

    shouldFailPost = true;
    await tester.tap(find.text("Enregistrer l'opération"));
    await tester.pumpAndSettle();
    expect(find.text('Sync (1)'), findsOneWidget);

    // The queue survives disposal and reloads only for this authenticated identity.
    await tester.pumpWidget(const MaterialApp(home: SizedBox()));
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: LiveOperationsPage(api: api))));
    await tester.pumpAndSettle();
    expect(find.text('Sync (1)'), findsOneWidget);

    shouldFailPost = false;
    await tester.tap(find.text('Sync (1)'));
    await tester.pumpAndSettle();
    expect(recorded.length, 2);
    expect(recorded.last['expected_company_id'], 'company-a');
    expect(recorded.last['expected_user_id'], 'user-a');
    expect(find.text('Sync (1)'), findsNothing);
  });

  group('LiveOperationsPage real-time extension', () {
    Future<ApiClient> buildApi(
      http.Client client,
    ) async {
      FlutterSecureStorage.setMockInitialValues({});
      final api = ApiClient(tokenStore: _MemTokens(), httpClient: client, baseUrl: 'https://sandbox.avenqo.ca/api/v1');
      await api.initialize();
      return api;
    }

    Map<String, dynamic> dashboard({bool empty = false}) => {
          'company_id': 'company-a',
          'actor_user_id': 'user-a',
          'empty': empty,
          'is_live': !empty,
          'kpis': empty ? [] : [
            {'key': 'deliveries_completed', 'label_fr': 'Livraisons complétées', 'value': 3},
          ],
          'recent_events': [],
          'hourly_activity': empty ? [] : [
            {'period': '2026-12-02T10:00:00+00:00', 'events': 2},
            {'period': '2026-12-02T11:00:00+00:00', 'events': 1},
          ],
          'comparisons': {
            'day': {'events': 3, 'previous_events': 2, 'events_delta_percent': 50.0, 'revenue': 30.0, 'previous_revenue': 0.0, 'revenue_delta_percent': null},
            'week': {'events': 5, 'previous_events': 5, 'events_delta_percent': 0.0, 'revenue': 50.0, 'previous_revenue': 50.0, 'revenue_delta_percent': 0.0},
          },
          'distributions': {
            'by_event_type': empty ? [] : [{'key': 'DeliveryCompleted', 'value': 3.0}],
          },
          'filter_options': {
            'products': [{'key': 'Colis A', 'count': 2}],
            'sources': [{'id': 'src-1', 'name': 'Webhook caisse', 'mode': 'webhook_api'}],
          },
        };

    testWidgets('shows connection, last refresh, comparison, empty state and refreshes automatically', (tester) async {
      var dashboardCalls = 0;
      var returnEmpty = true;
      final api = await buildApi(MockClient((req) async {
        if (req.url.path.endsWith('/live/dashboard')) {
          dashboardCalls++;
          return http.Response(jsonEncode(dashboard(empty: returnEmpty)), 200, headers: {'content-type': 'application/json'});
        }
        return http.Response('{}', 200);
      }));
      await tester.binding.setSurfaceSize(const Size(800, 2400));
      addTearDown(() => tester.binding.setSurfaceSize(null));

      await tester.pumpWidget(MaterialApp(home: Scaffold(body: LiveOperationsPage(api: api))));
      await tester.pumpAndSettle();

      expect(find.text('Aucune opération réelle pour le moment'), findsOneWidget);
      expect(find.textContaining('Dernière actualisation : '), findsOneWidget);
      expect(find.textContaining('en attente'), findsNothing);
      expect(find.text('Comparaison de périodes'), findsNothing);
      final callsBefore = dashboardCalls;

      returnEmpty = false;
      await tester.pump(const Duration(seconds: 31));
      await tester.pumpAndSettle();
      expect(dashboardCalls, greaterThan(callsBefore));
      expect(find.text('Aucune opération réelle pour le moment'), findsNothing);
      expect(find.text('Comparaison de périodes'), findsOneWidget);
      expect(find.textContaining('Opérations : 3 vs 2 (+50.0 %)'), findsOneWidget);

      await tester.tap(find.text('Semaine'));
      await tester.pumpAndSettle();
      expect(find.textContaining('Opérations : 5 vs 5 (0.0 %)'), findsOneWidget);
    });

    testWidgets('does not claim an active live feed unless the dashboard proves is_live', (tester) async {
      final api = await buildApi(MockClient((req) async {
        if (req.url.path.endsWith('/live/dashboard')) {
          return http.Response(jsonEncode(dashboard(empty: true)), 200, headers: {'content-type': 'application/json'});
        }
        return http.Response('{}', 200);
      }));
      await tester.binding.setSurfaceSize(const Size(800, 2400));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpWidget(MaterialApp(home: Scaffold(body: LiveOperationsPage(api: api))));
      await tester.pumpAndSettle();
      expect(find.text('Connecté · flux actif'), findsNothing);
      expect(find.text('Connecté · pas de flux temps réel'), findsOneWidget);
    });

    testWidgets('flags a lost connection instead of showing stale data as live', (tester) async {
      var fail = false;
      final api = await buildApi(MockClient((req) async {
        if (req.url.path.endsWith('/live/dashboard')) {
          if (fail) return http.Response('{"detail":"down"}', 503);
          return http.Response(jsonEncode(dashboard()), 200, headers: {'content-type': 'application/json'});
        }
        return http.Response('{}', 200);
      }));
      await tester.binding.setSurfaceSize(const Size(800, 2400));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpWidget(MaterialApp(home: Scaffold(body: LiveOperationsPage(api: api))));
      await tester.pumpAndSettle();
      expect(find.text('Connecté · flux actif'), findsOneWidget);

      fail = true;
      await tester.tap(find.byTooltip('Rafraîchir maintenant'));
      await tester.pumpAndSettle();
      expect(find.text('Connexion perdue'), findsOneWidget);
    });

    testWidgets('filters by product and drills down from a histogram bar', (tester) async {
      final dashboardQueries = <String>[];
      final drillQueries = <Map<String, String>>[];
      final api = await buildApi(MockClient((req) async {
        if (req.url.path.endsWith('/live/dashboard')) {
          dashboardQueries.add(req.url.query);
          return http.Response(jsonEncode(dashboard()), 200, headers: {'content-type': 'application/json'});
        }
        if (req.url.path.endsWith('/live/drilldown')) {
          drillQueries.add(req.url.queryParameters);
          return http.Response(
            jsonEncode({
              'dimension': 'hour',
              'total_events': 2,
              'revenue': 20.0,
              'currency': 'CAD',
              'events': [
                {'event_type': 'DeliveryCompleted', 'product_or_service': 'Colis A', 'occurred_at': '2026-12-02T10:05:00Z', 'amount': 10},
              ],
            }),
            200,
            headers: {'content-type': 'application/json'},
          );
        }
        return http.Response('{}', 200);
      }));
      await tester.binding.setSurfaceSize(const Size(800, 2400));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpWidget(MaterialApp(home: Scaffold(body: LiveOperationsPage(api: api))));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const ValueKey('hour-bar-2026-12-02T10:00:00+00:00')));
      await tester.pumpAndSettle();
      expect(drillQueries.single['dimension'], 'hour');
      expect(drillQueries.single['value'], '2026-12-02T10:00:00+00:00');
      expect(find.byKey(const ValueKey('live-drilldown')), findsOneWidget);
      expect(find.textContaining('2 opérations · 20.0 CAD'), findsOneWidget);

      await tester.tap(find.byKey(const ValueKey('type-bar-DeliveryCompleted')));
      await tester.pumpAndSettle();
      expect(drillQueries.last['dimension'], 'event_type');

      await tester.tap(find.widgetWithText(DropdownButtonFormField<String?>, 'Tous'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Colis A (2)').last);
      await tester.pumpAndSettle();
      expect(dashboardQueries.last, contains('product_or_service=Colis+A'));
      expect(find.text('Réinitialiser les filtres'), findsOneWidget);
    });
  });
}
