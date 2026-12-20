import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:avenqo/app/theme_controller.dart';
import 'package:avenqo/app/theme_scope.dart';
import 'package:avenqo/auth/auth_controller.dart';
import 'package:avenqo/core/api_client.dart';
import 'package:avenqo/core/token_store.dart';
import 'package:avenqo/i18n/locale_controller.dart';
import 'package:avenqo/i18n/locale_scope.dart';
import 'package:avenqo/pages/data_mode_workspace.dart';
import 'package:avenqo/widgets/app_shell.dart';

class _MemoryLocalePreferenceStore implements LocalePreferenceStore {
  String? _code;
  @override
  Future<String?> read() async => _code;
  @override
  Future<void> write(String code) async => _code = code;
}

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

final _locale = LocaleController(store: _MemoryLocalePreferenceStore());
final _theme = ThemeController();

Widget _wrap(Widget child) => AvenqoThemeScope(
      controller: _theme,
      child: AvenqoLocaleScope(controller: _locale, child: child),
    );

Future<ApiClient> _sitesApi(Map<String, dynamic> payload) async {
  final api = ApiClient(
    tokenStore: _MemTokens(),
    httpClient: MockClient((req) async {
      if (req.url.path.endsWith('/crm/global-intelligence/markers')) {
        return http.Response(jsonEncode(payload), 200, headers: {'content-type': 'application/json'});
      }
      return http.Response('{}', 200);
    }),
    baseUrl: 'https://sandbox.avenqo.ca/api/v1',
  );
  await api.initialize();
  return api;
}

Map<String, dynamic> _readJson(String path) =>
    jsonDecode(File(path).readAsStringSync()) as Map<String, dynamic>;

Future<AuthController> _loggedInAuth() async {
  final client = MockClient((request) async => http.Response(
        '{"access_token":"a","refresh_token":"r",'
        '"user":{"id":"1","company_id":"2","first_name":"Dana","last_name":"Owner",'
        '"email":"user@example.com","role":"owner","permissions":[],"is_active":true,'
        '"is_platform_admin":false,"email_verified_at":null},'
        '"company":{"id":"2","name":"Acme"}}',
        200,
      ));
  final auth = AuthController(ApiClient(tokenStore: _MemTokens(), httpClient: client, baseUrl: 'https://avenqo.test/api/v1'));
  await auth.initialize();
  await auth.login('user@example.com', 'password');
  return auth;
}

void main() {
  setUpAll(() async {
    await _locale.initialize();
  });

  tearDown(() async {
    await _locale.setLocale('fr');
  });

  testWidgets('switcher shows the three data modes and navigates between them', (tester) async {
    await tester.runAsync(() => _locale.setLocale('fr'));
    var location = '/dashboard?mode=history';
    final router = GoRouter(
      initialLocation: location,
      routes: [
        GoRoute(
          path: '/dashboard',
          builder: (context, state) {
            location = state.uri.toString();
            final mode = normalizeDataMode(state.uri.queryParameters['mode']);
            return Scaffold(
              body: Column(children: [
                DataModeSwitcher(current: mode, onSelect: (next) => context.go(dataModeRoute(next))),
                Text('active:$mode'),
              ]),
            );
          },
        ),
      ],
    );
    await tester.pumpWidget(_wrap(MaterialApp.router(routerConfig: router)));
    await tester.pumpAndSettle();

    expect(find.text('Données globales'), findsOneWidget);
    expect(find.text('Données en temps réel'), findsOneWidget);
    expect(find.text('Données historiques'), findsOneWidget);
    expect(find.text('active:history'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('data-mode-global')));
    await tester.pumpAndSettle();
    expect(find.text('active:global'), findsOneWidget);
    expect(location, '/dashboard?mode=global');

    await tester.tap(find.byKey(const ValueKey('data-mode-live')));
    await tester.pumpAndSettle();
    expect(find.text('active:live'), findsOneWidget);
    expect(location, '/dashboard?mode=live');

    await tester.tap(find.byKey(const ValueKey('data-mode-history')));
    await tester.pumpAndSettle();
    expect(find.text('active:history'), findsOneWidget);
  });

  test('technical mode ids stay global/live/history', () {
    expect(dataModeIds, ['global', 'live', 'history']);
    expect(normalizeDataMode('global'), 'global');
    expect(normalizeDataMode('live'), 'live');
    expect(normalizeDataMode('unknown'), 'history');
    expect(normalizeDataMode(null), 'history');
  });

  for (final size in const [Size(360, 740), Size(820, 1180), Size(1440, 900)]) {
    testWidgets('switcher labels fit without overflow at ${size.width.toInt()}px', (tester) async {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      for (final code in const ['fr', 'de', 'ar', 'ja']) {
        await tester.runAsync(() => _locale.setLocale(code));
        await tester.pumpWidget(_wrap(MaterialApp(
          home: Scaffold(body: DataModeSwitcher(current: 'live', onSelect: (_) {})),
        )));
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull, reason: '$code at $size');
        final labels = _locale.translations!.dataModes;
        for (final mode in dataModeIds) {
          expect(find.text(labels.label(mode)), findsOneWidget, reason: '$code $mode');
        }
      }
    });
  }

  testWidgets('switcher follows RTL direction in Arabic', (tester) async {
    await tester.runAsync(() => _locale.setLocale('ar'));
    await tester.pumpWidget(_wrap(MaterialApp(
      home: Directionality(
        textDirection: TextDirection.rtl,
        child: Scaffold(body: DataModeSwitcher(current: 'global', onSelect: (_) {})),
      ),
    )));
    await tester.pumpAndSettle();
    final global = tester.getCenter(find.byKey(const ValueKey('data-mode-global')));
    final history = tester.getCenter(find.byKey(const ValueKey('data-mode-history')));
    expect(global.dx, greaterThan(history.dx));
    expect(find.text('Données globales'), findsNothing);
  });

  testWidgets('global data lists only stored company sites and links to their data', (tester) async {
    await tester.runAsync(() => _locale.setLocale('fr'));
    final api = await _sitesApi({
      'scope': 'tenant_company_sites',
      'workspace': {'industry': 'retail'},
      'markers': [
        {'id': 'site-1', 'name': 'Acme Montréal', 'latitude': 45.5, 'longitude': -73.57, 'city': 'Montréal', 'country': 'CA', 'timezone': 'America/Toronto'},
        {'id': 'site-2', 'name': 'Sans coordonnées'},
      ],
    });
    final opened = <String>[];
    await tester.pumpWidget(_wrap(MaterialApp(
      home: Scaffold(
        body: CompanySitesPanel(
          api: api,
          onOpenMode: opened.add,
          clock: () => DateTime.utc(2026, 6, 21, 17),
        ),
      ),
    )));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('company-site-site-1')), findsOneWidget);
    expect(find.text('Sans coordonnées'), findsNothing);
    expect(find.text('Montréal'), findsOneWidget);
    expect(find.textContaining('America/Toronto'), findsOneWidget);
    expect(find.text('Jour'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('site-open-live')));
    await tester.tap(find.byKey(const ValueKey('site-open-history')));
    expect(opened, ['live', 'history']);
  });

  testWidgets('global data rejects payloads outside the company scope', (tester) async {
    await tester.runAsync(() => _locale.setLocale('en'));
    final api = await _sitesApi({
      'scope': 'all_companies',
      'markers': [
        {'id': 'x', 'name': 'Other company', 'latitude': 1, 'longitude': 1},
      ],
    });
    await tester.pumpWidget(_wrap(MaterialApp(
      home: Scaffold(body: CompanySitesPanel(api: api, onOpenMode: (_) {})),
    )));
    await tester.pumpAndSettle();
    expect(find.text('Other company'), findsNothing);
    expect(find.text('The stored-site map is unavailable.'), findsOneWidget);
  });

  test('day/night uses the subsolar point', () {
    final noonUtc = DateTime.utc(2026, 3, 20, 12);
    expect(isDaylightAt(noonUtc, 0, 0), isTrue);
    expect(isDaylightAt(noonUtc, 0, 180), isFalse);
    expect(isDaylightAt(DateTime.utc(2026, 6, 21, 17), 45.5, -73.57), isTrue);
    expect(isDaylightAt(DateTime.utc(2026, 6, 21, 5), 45.5, -73.57), isFalse);
  });

  test('every locale carries the data-mode strings from global_v3 and a single HR name', () {
    final global = _readJson('../shared/locales/global_v3.json');
    final locales = Directory('assets/i18n')
        .listSync()
        .whereType<File>()
        .where((file) => file.path.endsWith('.json') && !file.path.endsWith('locales.json'))
        .toList();
    expect(locales.length, greaterThanOrEqualTo(44));
    for (final file in locales) {
      final catalog = jsonDecode(file.readAsStringSync()) as Map<String, dynamic>;
      final modes = catalog['dataModes'] as Map<String, dynamic>?;
      expect(modes, isNotNull, reason: file.path);
      for (final key in const ['globalLabel', 'liveLabel', 'historyLabel', 'snapshotNotice', 'openLive', 'openHistory', 'enterpriseLabel', 'predictiveLabel', 'comparativeLabel']) {
        expect((modes![key] as String?)?.trim(), isNotEmpty, reason: '${file.path} $key');
      }
      final hrName = (catalog['agents'] as Map<String, dynamic>)['hrName'] as String;
      expect(hrName, isNot(contains('HR AI')), reason: file.path);
      expect(hrName, isNot(contains('(HR)')), reason: file.path);
      expect(hrName, modes!['humanResources'], reason: file.path);
    }
    final fr = _readJson('assets/i18n/fr.json')['dataModes'] as Map<String, dynamic>;
    final en = _readJson('assets/i18n/en.json')['dataModes'] as Map<String, dynamic>;
    expect(fr['globalLabel'], 'Données globales');
    expect(fr['liveLabel'], 'Données en temps réel');
    expect(fr['historyLabel'], 'Données historiques');
    expect(fr['humanResources'], 'Ressources humaines');
    expect(en['globalLabel'], 'Global Data');
    expect(en['liveLabel'], 'Real-Time Data');
    expect(en['historyLabel'], 'Historical Data');
    expect(en['humanResources'], 'Human Resources');
    expect(global, isNotEmpty);
  });

  testWidgets('sidebar links the three data modes under the dashboard', (tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.runAsync(() => _locale.setLocale('fr'));
    final auth = await tester.runAsync(_loggedInAuth);
    await tester.pumpWidget(_wrap(MaterialApp(
      home: AppShell(auth: auth!, currentPath: '/dashboard', currentMode: 'live', child: const SizedBox()),
    )));
    await tester.pumpAndSettle();
    for (final mode in dataModeIds) {
      expect(find.byKey(ValueKey('sidebar-data-mode-$mode')), findsOneWidget);
    }
    final live = tester.widget<ListTile>(find.byKey(const ValueKey('sidebar-data-mode-live')));
    expect(live.selected, isTrue);
    final global = tester.widget<ListTile>(find.byKey(const ValueKey('sidebar-data-mode-global')));
    expect(global.selected, isFalse);
  });
}
