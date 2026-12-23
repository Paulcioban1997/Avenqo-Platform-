import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:avenqo/auth/auth_controller.dart';
import 'package:avenqo/app/theme_controller.dart';
import 'package:avenqo/app/theme_scope.dart';
import 'package:avenqo/core/api_client.dart';
import 'package:avenqo/core/token_store.dart';
import 'package:avenqo/i18n/locale_controller.dart';
import 'package:avenqo/i18n/locale_scope.dart';
import 'package:avenqo/pages/connections_page.dart';
import 'package:avenqo/pages/onboarding_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _TestTokenStore implements TokenStore {
  @override
  Future<void> clear() async {}
  @override
  Future<String?> readAccessToken() async => null;
  @override
  Future<String?> readRefreshToken() async => null;
  @override
  Future<void> writeTokens(String accessToken, String refreshToken) async {}
}

class _MemoryLocalePreferenceStore implements LocalePreferenceStore {
  @override
  Future<String?> read() async => null;
  @override
  Future<void> write(String code) async {}
}

class _HangingHttpClient extends http.BaseClient {
  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) =>
      Completer<http.StreamedResponse>().future;
}

ApiClient _api(http.Client client) => ApiClient(
  tokenStore: _TestTokenStore(),
  httpClient: client,
  baseUrl: 'https://avenqo.test/api/v1',
);

Future<Widget> _wrapWithLocale(Widget child) async {
  final locale = LocaleController(store: _MemoryLocalePreferenceStore());
  await locale.initialize();
  await locale.setLocale('fr');
  return AvenqoLocaleScope(
    controller: locale,
    child: MaterialApp(home: Scaffold(body: child)),
  );
}

void main() {
  testWidgets('Connections shows the no-data state with an Add files CTA', (
    tester,
  ) async {
    final client = MockClient((request) async => http.Response('[]', 200));
    await tester.pumpWidget(
      await _wrapWithLocale(ConnectionsPage(api: _api(client))),
    );
    await tester.pumpAndSettle();

    expect(
      find.text(
        "Connectez vos données pour activer les analyses et l'IA Avenqo.",
      ),
      findsOneWidget,
    );
    expect(find.text('Ajouter des fichiers'), findsOneWidget);
  });

  test(
    'ApiClient converts a stalled request into a timeout ApiException',
    () async {
      final api = ApiClient(
        tokenStore: _TestTokenStore(),
        httpClient: _HangingHttpClient(),
        baseUrl: 'https://avenqo.test/api/v1',
        requestTimeout: const Duration(milliseconds: 10),
      );

      await expectLater(
        api.get('/datasets'),
        throwsA(
          isA<ApiException>().having(
            (error) => error.isTimeout,
            'isTimeout',
            true,
          ),
        ),
      );
    },
  );

  testWidgets(
    'Connections keeps a ready dataset usable even if AI training must be retried',
    (tester) async {
      final client = MockClient((request) async {
        return http.Response(
          '[{"id":"11111111-1111-1111-1111-111111111111","name":"sales.csv","status":"ready","pipeline_status":"ready","training_status":"training_failed","training_retryable":true,"rows_count":42,"columns_count":5,"uploaded_at":"2026-08-20T10:00:00Z"}]',
          200,
        );
      });
      await tester.pumpWidget(
        await _wrapWithLocale(ConnectionsPage(api: _api(client))),
      );
      await tester.pumpAndSettle();

      expect(find.text('Données connectées'), findsOneWidget);
      await tester.tap(find.text('Données connectées'));
      await tester.pumpAndSettle();

      expect(find.text('sales.csv'), findsOneWidget);
      expect(find.textContaining('42'), findsOneWidget);
      expect(find.text('Données prêtes'), findsOneWidget);
      expect(
        find.text('Le traitement avancé doit être relancé'),
        findsOneWidget,
      );
      expect(find.text('Voir les données nettoyées'), findsOneWidget);
      // The Add files CTA must remain available even once data already exists.
      expect(find.text('Ajouter des fichiers'), findsOneWidget);
    },
  );

  testWidgets('dataset source switch persists enabled state through the API', (
    tester,
  ) async {
    var enabled = false;
    Map<String, dynamic> sourceState() => {
      'source_type': 'dataset',
      'source_id': '11111111-1111-1111-1111-111111111111',
      'dataset_id': '11111111-1111-1111-1111-111111111111',
      'connection_id': null,
      'display_name': 'sales.csv',
      'provider': null,
      'status': 'ready',
      'last_synchronized_at': '2026-08-20T10:00:00Z',
      'active': false,
      'enabled': enabled,
    };
    Map<String, dynamic>? mutation;
    final client = MockClient((request) async {
      if (request.method == 'GET' && request.url.path.endsWith('/datasets')) {
        return http.Response(
          '[{"id":"11111111-1111-1111-1111-111111111111","name":"sales.csv","status":"ready","pipeline_status":"ready","rows_count":42,"columns_count":5,"uploaded_at":"2026-08-20T10:00:00Z"}]',
          200,
        );
      }
      if (request.method == 'GET' && request.url.path.endsWith('/retail/sources')) {
        return http.Response(jsonEncode([sourceState()]), 200);
      }
      if (request.method == 'PUT' &&
          request.url.path.endsWith('/retail/sources/enabled')) {
        mutation = jsonDecode(request.body) as Map<String, dynamic>;
        enabled = mutation!['enabled'] as bool;
        return http.Response(jsonEncode(sourceState()), 200);
      }
      return http.Response('[]', 200);
    });

    await tester.pumpWidget(
      await _wrapWithLocale(ConnectionsPage(api: _api(client))),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Données connectées'));
    await tester.pumpAndSettle();

    final sourceSwitch = find.byKey(
      const ValueKey('active-source-dataset-11111111-1111-1111-1111-111111111111'),
    );
    expect(sourceSwitch, findsOneWidget);
    await tester.tap(sourceSwitch);
    await tester.pumpAndSettle();

    expect(mutation, {
      'source_type': 'dataset',
      'source_id': '11111111-1111-1111-1111-111111111111',
      'enabled': true,
    });
    expect(tester.widget<Switch>(sourceSwitch).value, isTrue);
  });

  testWidgets('active sources let the user select another enabled dataset', (
    tester,
  ) async {
    const firstId = '11111111-1111-1111-1111-111111111111';
    const secondId = '22222222-2222-2222-2222-222222222222';
    var activeId = firstId;
    Map<String, dynamic> source(String id, String name) => {
      'source_type': 'dataset',
      'source_id': id,
      'dataset_id': id,
      'connection_id': null,
      'display_name': name,
      'provider': null,
      'status': 'ready',
      'active': activeId == id,
      'enabled': true,
    };
    Map<String, dynamic>? selection;
    final client = MockClient((request) async {
      if (request.method == 'GET' && request.url.path.endsWith('/datasets')) {
        return http.Response(
          '[{"id":"$firstId","name":"sales-a.csv","status":"ready","pipeline_status":"ready"},{"id":"$secondId","name":"sales-b.csv","status":"ready","pipeline_status":"ready"}]',
          200,
        );
      }
      if (request.method == 'GET' && request.url.path.endsWith('/retail/sources')) {
        return http.Response(jsonEncode([source(firstId, 'sales-a.csv'), source(secondId, 'sales-b.csv')]), 200);
      }
      if (request.method == 'PUT' && request.url.path.endsWith('/retail/sources/active')) {
        selection = jsonDecode(request.body) as Map<String, dynamic>;
        activeId = selection!['source_id'] as String;
        return http.Response(jsonEncode(source(activeId, 'sales-b.csv')), 200);
      }
      return http.Response('[]', 200);
    });

    await tester.pumpWidget(
      await _wrapWithLocale(ConnectionsPage(api: _api(client))),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('active-retail-sources-section')), findsOneWidget);
    expect(find.text('sales-a.csv'), findsOneWidget);
    expect(find.text('sales-b.csv'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('select-source-dataset:$secondId')));
    await tester.pumpAndSettle();

    expect(selection, {'source_type': 'dataset', 'source_id': secondId});
    expect(tester.widget<Switch>(find.byKey(const ValueKey('active-source-dataset-$firstId'))).value, isTrue);
    expect(tester.widget<Switch>(find.byKey(const ValueKey('active-source-dataset-$secondId'))).value, isTrue);
    expect(
      tester.widget<IconButton>(
        find.byKey(const ValueKey('select-source-dataset:$secondId')),
      ).icon is Icon,
      isTrue,
    );
    expect(
      (tester.widget<IconButton>(
        find.byKey(const ValueKey('select-source-dataset:$secondId')),
      ).icon as Icon).icon,
      Icons.radio_button_checked,
    );
  });

  testWidgets('A ready dataset exposes its cleaning detail dialog', (
    tester,
  ) async {
    final client = MockClient((request) async {
      if (request.url.path.endsWith('/datasets')) {
        return http.Response(
          '[{"id":"11111111-1111-1111-1111-111111111111","name":"sales.csv","status":"ready","pipeline_status":"ready","training_status":"training_failed","training_retryable":true,"rows_count":2,"columns_count":2,"uploaded_at":"2026-08-20T10:00:00Z"}]',
          200,
        );
      }
      if (request.url.path.endsWith(
        '/datasets/11111111-1111-1111-1111-111111111111/cleaning',
      )) {
        return http.Response(
          '{"dataset_id":"11111111-1111-1111-1111-111111111111","name":"sales.csv","status":"ready","cleaning_status":"warning","quality_reasons":["A few duplicate rows were removed."],"version":1,"timestamp":"2026-08-20T10:00:00Z","summary":{"original_row_count":3,"cleaned_row_count":2,"column_count":2,"duplicate_rows_removed":1,"missing_values_detected":0,"invalid_values_corrected":1,"quality_score_before":82,"quality_score_after":98},"cleaned_preview":[{"amount":12.5,"date":"2026-01-01"}],"column_strategies":[{"column_name":"amount","mapped_field":"total_amount","inferred_type":"number","suggested_missing_strategy":"mean","applied_strategies":["normalize_numeric"],"numeric_conversions":1,"date_conversions":0,"boolean_conversions":0,"invalid_values_corrected":1}],"export_formats":["csv","xlsx"]}',
          200,
        );
      }
      return http.Response('{}', 404);
    });
    await tester.pumpWidget(
      await _wrapWithLocale(ConnectionsPage(api: _api(client))),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Données connectées'));
    await tester.pumpAndSettle();

    // The "Voir les données nettoyées" button opens the cleaning detail dialog.
    expect(find.text('Voir les données nettoyées'), findsOneWidget);
    await tester.tap(find.text('Voir les données nettoyées'));
    await tester.pumpAndSettle();

    // The dialog uses five tabs and includes the cleaned business-data preview.
    expect(find.text('APERÇU MÉTIER (2)'), findsOneWidget);
    expect(
      find.textContaining('Qualité du nettoyage (98', skipOffstage: false),
      findsOneWidget,
    );

    // Export buttons are visible in the header (CSV and XLSX, not DOCX).
    expect(find.text('CSV'), findsOneWidget);
    expect(find.text('XLSX'), findsOneWidget);
    expect(find.text('DOCX'), findsNothing);

    // The dataset name is shown in the header (also appears in the list behind the dialog).
    expect(find.text('sales.csv'), findsWidgets);
  });

  testWidgets('Connections lists a dataset still being processed', (
    tester,
  ) async {
    final client = MockClient((request) async {
      return http.Response(
        '[{"id":"22222222-2222-2222-2222-222222222222","name":"sales.csv","status":"parsing"}]',
        200,
      );
    });
    await tester.pumpWidget(
      await _wrapWithLocale(ConnectionsPage(api: _api(client))),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Données connectées'));
    await tester.pumpAndSettle();
    expect(find.text('sales.csv'), findsOneWidget);
  });

  testWidgets(
    'attention-required dataset is non-blocking: exposes cleaned detail and exports',
    (tester) async {
      final client = MockClient((request) async {
        if (request.url.path.endsWith('/datasets')) {
          return http.Response(
            '[{"id":"22222222-2222-2222-2222-222222222222","name":"needs-mapping.csv","status":"attention_required","pipeline_status":"attention_required","rows_count":2,"columns_count":2}]',
            200,
          );
        }
        if (request.url.path.endsWith(
          '/datasets/22222222-2222-2222-2222-222222222222/cleaning',
        )) {
          return http.Response(
            '{"dataset_id":"22222222-2222-2222-2222-222222222222","name":"needs-mapping.csv","status":"attention_required","cleaning_status":"good","quality_reasons":[],"version":1,"timestamp":"2026-08-20T10:00:00Z","summary":{"original_row_count":2,"cleaned_row_count":2,"column_count":2,"duplicate_rows_removed":0,"missing_values_detected":0,"invalid_values_corrected":0},"cleaned_preview":[{"buyer":"C1","paid":"12.50"}],"column_strategies":[{"column_name":"paid","mapped_field":null,"inferred_type":"number","suggested_missing_strategy":"median","applied_strategies":["normalize_numeric"],"numeric_conversions":1,"date_conversions":0,"boolean_conversions":0,"invalid_values_corrected":0}],"export_formats":["csv","xlsx","pdf","docx"]}',
            200,
          );
        }
        return http.Response('{}', 404);
      });
      await tester.pumpWidget(
        await _wrapWithLocale(ConnectionsPage(api: _api(client))),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Données connectées'));
      await tester.pumpAndSettle();

      // attention_required is now treated as READY — no blocking modal, directly shows cleaned data.
      // The dataset should show as ready (green icon, not a blocking "Action requise" badge).
      expect(find.byIcon(Icons.check_circle), findsOneWidget);

      // The "Voir les données nettoyées" button should be available without any confirmation.
      expect(find.text('Voir les données nettoyées'), findsOneWidget);
      await tester.tap(find.text('Voir les données nettoyées'));
      await tester.pumpAndSettle();

      // The new non-blocking dialog opens directly with tabs — no "Action requise" or manual confirmation.
      expect(find.text('APERÇU MÉTIER (2)'), findsOneWidget);
      // Export buttons are available in the new tabbed cleaning dialog.
      expect(find.text('CSV'), findsOneWidget);
      expect(find.text('DOCX'), findsOneWidget);
    },
  );

  testWidgets(
    'mapping review dialog can be opened via tune icon and mapping confirmed',
    (tester) async {
      var ready = false;
      Map<String, dynamic>? submittedMapping;
      final client = MockClient((request) async {
        if (request.method == 'POST' &&
            request.url.path.endsWith('/reconcile')) {
          return http.Response(
            '{"reviewed":1,"promoted_to_ready":0,"attention_required":1}',
            200,
          );
        }
        if (request.method == 'GET' &&
            request.url.path.endsWith('/datasets')) {
          // Start with 'ready' so the tune icon (mapping review) is visible.
          return http.Response(
            '[{"id":"44444444-4444-4444-4444-444444444444","name":"transactions.csv","status":"${ready ? 'ready' : 'attention_required'}","pipeline_status":"${ready ? 'ready' : 'attention_required'}"}]',
            200,
          );
        }
        if (request.method == 'GET' &&
            request.url.path.endsWith('/profile')) {
          return http.Response(
            '{"accepted_mapping":{"transaction_total":"total_amount","gross_amount":"total_amount"},"required_confirmation":[{"canonical_field":"total_amount","columns":["gross_amount","transaction_total"]}],"mapping_suggestions":[{"original_column":"transaction_total","suggested_field":"total_amount","alternatives":["unit_price"],"reason":"Exact total"},{"original_column":"gross_amount","suggested_field":"total_amount","alternatives":["unit_price"],"reason":"Exact gross amount"}]}',
            200,
          );
        }
        if (request.method == 'POST' &&
            request.url.path.endsWith('/mapping')) {
          submittedMapping =
              jsonDecode(request.body) as Map<String, dynamic>;
          ready = true;
          return http.Response(
            '{"dataset_id":"44444444-4444-4444-4444-444444444444","status":"ready","mapping":{"gross_amount":"total_amount"},"approved":true}',
            200,
          );
        }
        return http.Response('{}', 404);
      });
      await tester.pumpWidget(
        await _wrapWithLocale(ConnectionsPage(api: _api(client))),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Données connectées'));
      await tester.pumpAndSettle();

      // The tune icon (mapping review) is visible for ready/attention_required datasets.
      expect(find.byIcon(Icons.tune), findsOneWidget);
      await tester.tap(find.byIcon(Icons.tune));
      await tester.pumpAndSettle();
      expect(find.text('transaction_total'), findsOneWidget);
      expect(find.text('gross_amount'), findsOneWidget);

      // The dropdowns are in the advanced section — scroll to and expand it first.
      final advancedToggle = find.textContaining('Param');
      await tester.ensureVisible(advancedToggle);
      await tester.pumpAndSettle();
      await tester.tap(advancedToggle);
      await tester.pumpAndSettle();

      // There are 2 columns with dropdowns (transaction_total, gross_amount).
      final dropdowns = find.byType(DropdownButtonFormField<String?>);
      expect(dropdowns, findsWidgets);
      await tester.ensureVisible(dropdowns.at(1));
      await tester.pumpAndSettle();
      await tester.tap(dropdowns.at(1));
      await tester.pumpAndSettle();
      await tester.tap(find.text('total_amount').last);
      await tester.pumpAndSettle();
      await tester.tap(find.byType(FilledButton).last);
      await tester.pumpAndSettle();

      expect(submittedMapping, {
        'mapping': {'gross_amount': 'total_amount'},
      });
    },
  );

  testWidgets('Connections polls until automatic training is ready', (
    tester,
  ) async {
    var datasetRequests = 0;
    final client = MockClient((request) async {
      if (request.method == 'GET' && request.url.path.endsWith('/datasets')) {
        datasetRequests += 1;
        final trainingStatus = datasetRequests == 1 ? 'training_ai' : 'ready';
        return http.Response(
          '[{"id":"22222222-2222-2222-2222-222222222222","name":"sales.csv","status":"ready","pipeline_status":"ready","training_status":"$trainingStatus"}]',
          200,
        );
      }
      if (request.method == 'GET' && request.url.path.contains('/connectors')) {
        return http.Response('[]', 200);
      }
      return http.Response('{}', 200);
    });
    await tester.pumpWidget(
      await _wrapWithLocale(
        ConnectionsPage(
          api: _api(client),
          pollInterval: const Duration(milliseconds: 50),
        ),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 60));
    await tester.pump();

    expect(datasetRequests, 2);
    await tester.tap(find.text('Données connectées'));
    await tester.pump();
    expect(find.byIcon(Icons.check_circle), findsOneWidget);
    expect(find.textContaining('Mapping required'), findsNothing);
    expect(find.textContaining('Mappage requis'), findsNothing);
  });

  testWidgets('A connected dataset can be deleted from the dropdown', (
    tester,
  ) async {
    var deleteCalled = false;
    var deleted = false;
    final client = MockClient((request) async {
      if (request.method == 'GET' && request.url.path.endsWith('/datasets')) {
        return http.Response(
          deleted
              ? '[]'
              : '[{"id":"33333333-3333-3333-3333-333333333333","name":"obsolete.csv","status":"ready","rows_count":8,"columns_count":2,"uploaded_at":"2026-08-27T00:00:00Z"}]',
          200,
        );
      }
      if (request.method == 'POST' &&
          request.url.path.endsWith('/datasets/delete-selection')) {
        deleteCalled = true;
        deleted = true;
        expect(jsonDecode(request.body), {
          'dataset_ids': ['33333333-3333-3333-3333-333333333333'],
        });
        return http.Response(
          '{"deleted_ids":["33333333-3333-3333-3333-333333333333"],"deleted_count":1}',
          200,
        );
      }
      return http.Response('{}', 404);
    });

    await tester.pumpWidget(
      await _wrapWithLocale(ConnectionsPage(api: _api(client))),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Données connectées'));
    await tester.pumpAndSettle();

    expect(find.text('obsolete.csv'), findsOneWidget);
    await tester.tap(find.byIcon(Icons.delete_outline).first);
    await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsOneWidget);

    await tester.tap(find.widgetWithIcon(FilledButton, Icons.delete_outline));
    await tester.pumpAndSettle();

    expect(deleteCalled, isTrue);
    expect(find.text('obsolete.csv'), findsNothing);
  });

  testWidgets('A failed deletion keeps the selected dataset visible', (
    tester,
  ) async {
    final client = MockClient((request) async {
      if (request.method == 'GET' && request.url.path.endsWith('/datasets')) {
        return http.Response(
          '[{"id":"44444444-4444-4444-4444-444444444444","name":"keep.csv","status":"ready","rows_count":8,"columns_count":2,"uploaded_at":"2026-08-27T00:00:00Z"}]',
          200,
        );
      }
      if (request.method == 'POST' &&
          request.url.path.endsWith('/datasets/delete-selection')) {
        return http.Response('{"detail":"failed"}', 500);
      }
      return http.Response('[]', 200);
    });

    await tester.pumpWidget(
      await _wrapWithLocale(ConnectionsPage(api: _api(client))),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Données connectées'));
    await tester.pumpAndSettle();
    await tester.tap(find.byIcon(Icons.delete_outline).first);
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithIcon(FilledButton, Icons.delete_outline));
    await tester.pumpAndSettle();

    expect(find.text('keep.csv'), findsOneWidget);
    expect(find.byType(SnackBar), findsOneWidget);
  });

  testWidgets('Selected datasets are deleted in one confirmed request', (
    tester,
  ) async {
    var deleted = false;
    final requestedIds = <dynamic>[];
    final client = MockClient((request) async {
      if (request.method == 'GET' && request.url.path.endsWith('/datasets')) {
        return http.Response(
          deleted
              ? '[]'
              : '[{"id":"55555555-5555-5555-5555-555555555555","name":"sales.csv","status":"ready"},{"id":"66666666-6666-6666-6666-666666666666","name":"customers.csv","status":"ready"}]',
          200,
        );
      }
      if (request.method == 'POST' &&
          request.url.path.endsWith('/datasets/delete-selection')) {
        requestedIds.addAll(
          (jsonDecode(request.body) as Map<String, dynamic>)['dataset_ids']
              as List<dynamic>,
        );
        deleted = true;
        return http.Response(
          '{"deleted_ids":["55555555-5555-5555-5555-555555555555","66666666-6666-6666-6666-666666666666"],"deleted_count":2}',
          200,
        );
      }
      return http.Response('[]', 200);
    });

    await tester.pumpWidget(
      await _wrapWithLocale(ConnectionsPage(api: _api(client))),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Données connectées'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byType(Checkbox).at(0));
    await tester.tap(find.byType(Checkbox).at(0));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byType(Checkbox).at(1));
    await tester.tap(find.byType(Checkbox).at(1));
    await tester.pumpAndSettle();

    expect(find.text('2 sélectionné(s)'), findsOneWidget);
    await tester.tap(find.text('Supprimer la sélection'));
    await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsOneWidget);
    await tester.tap(find.text('Supprimer définitivement'));
    await tester.pumpAndSettle();

    expect(requestedIds, hasLength(2));
    expect(find.text('sales.csv'), findsNothing);
    expect(find.text('customers.csv'), findsNothing);
  });

  testWidgets('Connections shows a safe error state and allows retry', (
    tester,
  ) async {
    final client = MockClient((request) async {
      return http.Response('{"detail":"Erreur serveur interne"}', 500);
    });
    await tester.pumpWidget(
      await _wrapWithLocale(ConnectionsPage(api: _api(client))),
    );
    await tester.pumpAndSettle();

    expect(find.byIcon(Icons.error_outline), findsOneWidget);
    expect(find.text('Réessayer'), findsOneWidget);
  });

  testWidgets('Selecting multiple files stages them for review before upload', (
    tester,
  ) async {
    final client = MockClient((request) async => http.Response('[]', 200));
    final queue = [
      [
        PickedFile('sales.csv', Uint8List.fromList([1, 2, 3])),
        PickedFile('customers.xlsx', Uint8List.fromList([1, 2])),
      ],
    ];
    await tester.pumpWidget(
      await _wrapWithLocale(
        ConnectionsPage(
          api: _api(client),
          pickFiles: () async => queue.removeAt(0),
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Ajouter des fichiers'));
    await tester.pumpAndSettle();

    expect(find.text('sales.csv'), findsOneWidget);
    expect(find.text('customers.xlsx'), findsOneWidget);
    expect(find.text('Importer 2 fichiers'), findsOneWidget);
    // No network call should have happened yet: upload only starts on explicit click.
  });

  testWidgets(
    'Add more files appends to the pending selection instead of replacing it',
    (tester) async {
      final client = MockClient((request) async => http.Response('[]', 200));
      final queue = [
        [
          PickedFile('sales.csv', Uint8List.fromList([1, 2, 3])),
        ],
        [
          PickedFile('products.csv', Uint8List.fromList([4, 5])),
        ],
      ];
      await tester.pumpWidget(
        await _wrapWithLocale(
          ConnectionsPage(
            api: _api(client),
            pickFiles: () async => queue.removeAt(0),
          ),
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.text('Ajouter des fichiers'));
      await tester.pumpAndSettle();
      await tester.tap(find.text("Ajouter d'autres fichiers"));
      await tester.pumpAndSettle();

      expect(find.text('sales.csv'), findsOneWidget);
      expect(find.text('products.csv'), findsOneWidget);
      expect(find.text('Importer 2 fichiers'), findsOneWidget);
    },
  );

  testWidgets('A pending file can be removed before upload', (tester) async {
    final client = MockClient((request) async => http.Response('[]', 200));
    final queue = [
      [
        PickedFile('sales.csv', Uint8List.fromList([1, 2, 3])),
        PickedFile('customers.xlsx', Uint8List.fromList([1, 2])),
      ],
    ];
    await tester.pumpWidget(
      await _wrapWithLocale(
        ConnectionsPage(
          api: _api(client),
          pickFiles: () async => queue.removeAt(0),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Ajouter des fichiers'));
    await tester.pumpAndSettle();

    await tester.tap(find.byIcon(Icons.close).first);
    await tester.pumpAndSettle();

    expect(find.text('customers.xlsx'), findsOneWidget);
    expect(find.text('Importer 1 fichier'), findsOneWidget);
  });

  testWidgets(
    'Selecting the same file twice shows a duplicate notice and does not duplicate it',
    (tester) async {
      final client = MockClient((request) async => http.Response('[]', 200));
      final queue = [
        [
          PickedFile('sales.csv', Uint8List.fromList([1, 2, 3])),
        ],
        [
          PickedFile('sales.csv', Uint8List.fromList([1, 2, 3])),
        ],
      ];
      await tester.pumpWidget(
        await _wrapWithLocale(
          ConnectionsPage(
            api: _api(client),
            pickFiles: () async => queue.removeAt(0),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Ajouter des fichiers'));
      await tester.pumpAndSettle();
      await tester.tap(find.text("Ajouter d'autres fichiers"));
      await tester.pumpAndSettle();

      expect(find.text('sales.csv'), findsOneWidget);
      expect(find.text('Importer 1 fichier'), findsOneWidget);
    },
  );

  testWidgets(
    'Uploading files shows per-file progress then a success summary and refreshes the dataset list',
    (tester) async {
      var listCallCount = 0;
      final client = MockClient((request) async {
        if (request.method == 'GET' && request.url.path.endsWith('/datasets')) {
          listCallCount += 1;
          if (listCallCount == 1) return http.Response('[]', 200);
          return http.Response(
            '[{"id":"1","name":"sales.csv","status":"ready","rows_count":10,"columns_count":3,"uploaded_at":"2026-08-25T00:00:00Z"}]',
            200,
          );
        }
        if (request.url.path.endsWith('/datasets/upload')) {
          return http.Response('{"dataset_id":"1","status":"ready"}', 200);
        }
        return http.Response('{}', 404);
      });
      final queue = [
        [
          PickedFile('sales.csv', Uint8List.fromList([1, 2, 3])),
        ],
      ];
      await tester.pumpWidget(
        await _wrapWithLocale(
          ConnectionsPage(
            api: _api(client),
            pickFiles: () async => queue.removeAt(0),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Ajouter des fichiers'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Importer 1 fichier'));
      for (var i = 0; i < 10; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }

      expect(find.text('Import terminé'), findsOneWidget);
      expect(find.text('1 fichier importé avec succès.'), findsOneWidget);

      await tester.tap(find.text('Continuer'));
      await tester.pumpAndSettle();

      expect(find.text('Données connectées'), findsOneWidget);
      await tester.tap(find.text('Données connectées'));
      await tester.pumpAndSettle();
      expect(find.text('sales.csv'), findsOneWidget);
    },
  );

  testWidgets(
    'A failing file does not prevent other files in the same batch from succeeding',
    (tester) async {
      final client = MockClient((request) async {
        if (request.method == 'GET' && request.url.path.endsWith('/datasets')) {
          return http.Response('[]', 200);
        }
        if (request.url.path.endsWith('/datasets/upload')) {
          final body = utf8.decode(request.bodyBytes);
          if (body.contains('bad.csv')) {
            return http.Response('{"detail":"Format non pris en charge"}', 422);
          }
          return http.Response('{"dataset_id":"1","status":"ready"}', 200);
        }
        return http.Response('{}', 404);
      });
      final queue = [
        [
          PickedFile('sales.csv', Uint8List.fromList([1, 2, 3])),
          PickedFile('bad.csv', Uint8List.fromList([1])),
        ],
      ];
      await tester.pumpWidget(
        await _wrapWithLocale(
          ConnectionsPage(
            api: _api(client),
            pickFiles: () async => queue.removeAt(0),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Ajouter des fichiers'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Importer 2 fichiers'));
      for (var i = 0; i < 10; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }

      expect(find.text('Import terminé'), findsOneWidget);
      expect(find.text('1 fichier importé avec succès.'), findsOneWidget);
      expect(find.text('1 fichier en erreur.'), findsOneWidget);
    },
  );

  testWidgets(
    'Onboarding "Charger mes données" persists answers then opens Connections',
    (tester) async {
      final client = MockClient((request) async {
        if (request.url.path.endsWith('/onboarding/complete')) {
          return http.Response(
            '{"status":"completed","business_goals":["increase_sales"],"current_tools":[],"team_size":"solo","refined_industry":null,"completed_at":"2026-08-24T00:00:00Z","activated_modules":[],"unavailable_modules":[]}',
            200,
          );
        }
        if (request.url.path.endsWith('/auth/me')) {
          return http.Response(
            '{"user":{},"company":{"onboarding_status":"completed"}}',
            200,
          );
        }
        return http.Response('{}', 404);
      });
      final auth = AuthController(_api(client));
      final locale = LocaleController(store: _MemoryLocalePreferenceStore());
      await locale.initialize();
      await locale.setLocale('fr');

      final router = GoRouter(
        initialLocation: '/',
        routes: [
          GoRoute(
            path: '/',
            builder: (context, state) => OnboardingPage(auth: auth),
          ),
          GoRoute(
            path: '/connections',
            builder: (context, state) => const Text('Connections Reached'),
          ),
        ],
      );
      await tester.pumpWidget(
        AvenqoLocaleScope(
          controller: locale,
          child: AvenqoThemeScope(
            controller: ThemeController(),
            child: MaterialApp.router(routerConfig: router),
          ),
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.text('Augmenter les ventes').hitTestable());
      await tester.pump();
      await tester.ensureVisible(find.text('Juste moi'));
      await tester.tap(find.text('Juste moi'));
      await tester.pump();
      final sectorField = find.byKey(const ValueKey('onboarding-sector'));
      await tester.ensureVisible(sectorField);
      tester.state<FormFieldState<String>>(sectorField).didChange('retail');
      await tester.pump();
      final subsectorField = find.byKey(const ValueKey('onboarding-subsector-retail'));
      await tester.ensureVisible(subsectorField);
      tester.state<FormFieldState<String>>(subsectorField).didChange('retail.store');
      await tester.pump();

      await tester.tap(find.text('Charger mes données'));
      await tester.pumpAndSettle();

      expect(find.text('Connections Reached'), findsOneWidget);
    },
  );
}
