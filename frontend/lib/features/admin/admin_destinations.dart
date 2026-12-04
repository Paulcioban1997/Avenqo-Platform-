import 'package:flutter/material.dart';
import 'package:avenqo/i18n/translations.dart';

class AdminDestination {
  const AdminDestination({
    required this.path,
    required this.label,
    required this.icon,
  });

  final String path;
  final String label;
  final IconData icon;
}

const adminDestinations = <AdminDestination>[
  AdminDestination(path: '/admin', label: 'Overview', icon: Icons.dashboard_outlined),
];

/// Localized labels for [adminDestinations], in the same order — used by
/// [AdminShell] instead of the hardcoded English [AdminDestination.label].
List<String> adminNavLabels(Translations translations) {
  final s = translations.admin;
  return [
      s.navOverview,
    ];
}

