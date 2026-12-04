import 'package:flutter_test/flutter_test.dart';
import 'package:avenqo/auth/subscription_route_guard.dart';

void main() {
  test('platform identity cannot reach a tenant or legacy support URL', () {
    for (final path in ['/retail', '/accounting', '/voice', '/admin/agents/retail', '/admin/companies/other', '/admin/support']) {
      expect(subscriptionRedirect(path: path, isAuthenticated: true, isPlatformAdmin: true, hasActiveSubscription: true), '/admin');
    }
    expect(subscriptionRedirect(path: '/admin', isAuthenticated: true, isPlatformAdmin: true, hasActiveSubscription: true), isNull);
  });
  test('company owner cannot enter the platform console', () {
    expect(subscriptionRedirect(path: '/admin', isAuthenticated: true, isPlatformAdmin: false, hasActiveSubscription: true), '/retail');
  });
}
