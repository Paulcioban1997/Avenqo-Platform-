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
}
