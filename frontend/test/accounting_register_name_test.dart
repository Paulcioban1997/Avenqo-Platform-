import 'package:avenqo/app/avenqo_colors.dart';
import 'package:avenqo/core/api_client.dart';
import 'package:avenqo/core/token_store.dart';
import 'package:avenqo/i18n/locale_controller.dart';
import 'package:avenqo/i18n/locale_scope.dart';
import 'package:avenqo/pages/accounting_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _Tokens implements TokenStore {
  @override
  Future<void> clear() async {}
  @override
  Future<String?> readAccessToken() async => 'tok';
  @override
  Future<String?> readRefreshToken() async => 'ref';
  @override
  Future<void> writeTokens(String accessToken, String refreshToken) async {}
}

class _LocaleStore implements LocalePreferenceStore {
  @override
  Future<String?> read() async => 'fr';
  @override
  Future<void> write(String code) async {}
}

void main() {
  testWidgets('accounting register is named Transactions & Reçus', (tester) async {
    final locale = LocaleController(store: _LocaleStore());
    await locale.initialize();
    final api = ApiClient(
      tokenStore: _Tokens(),
      baseUrl: 'https://avenqo.test/api/v1',
      httpClient: MockClient((request) async {
        final path = request.url.path;
        if (path.endsWith('/accounting/transactions')) {
          return http.Response('[]', 200, headers: {'content-type': 'application/json'});
        }
        return http.Response('{"currency":"CAD"}', 200, headers: {'content-type': 'application/json'});
      }),
    );

    tester.view.physicalSize = const Size(1600, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      AvenqoLocaleScope(
        controller: locale,
        child: MaterialApp(
          theme: ThemeData(extensions: [AvenqoColors.light]),
          home: AccountingPage(api: api),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Transactions & Reçus'), findsWidgets);
  });
}
