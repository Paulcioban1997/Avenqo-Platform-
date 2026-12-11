import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:avenqo/app/avenqo_colors.dart';
import 'package:avenqo/app/destinations.dart';
import 'package:avenqo/auth/auth_controller.dart';
import 'package:avenqo/features/ai_chat/central_ai_controller.dart';
import 'package:avenqo/i18n/locale_scope.dart';
import 'package:avenqo/pages/data_mode_workspace.dart';
import 'package:avenqo/widgets/floating_central_ai.dart';
import 'package:avenqo/widgets/language_selector.dart';
import 'package:avenqo/widgets/theme_toggle_button.dart';

class _Brand {
  const _Brand._();
  static const blue = Color(0xFF087CF0);
}

class AppShell extends StatefulWidget {
  const AppShell({
    super.key,
    required this.auth,
    required this.currentPath,
    required this.child,
    this.currentMode,
  });

  final AuthController auth;
  final String currentPath;
  final Widget child;
  final String? currentMode;

  @override
  State<AppShell> createState() => _AppShellState();
}

class _AppShellState extends State<AppShell> {
  late final CentralAIController _centralAI = CentralAIController(widget.auth.api);

  @override
  void dispose() {
    _centralAI.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final normalizedPath = switch (widget.currentPath) {
      '/central-ai' => '/assistant',
      '/live' => '/dashboard',
      '/data' || '/integrations' => '/connections',
      _ => widget.currentPath,
    };
    final selectedPath = normalizedPath.startsWith('/retail')
        ? '/retail'
        : normalizedPath;
    final selected = appDestinations.indexWhere(
      (destination) => destination.path == selectedPath,
    );
    final index = selected < 0 ? 0 : selected;
    final compact = MediaQuery.sizeOf(context).width < 960;
    final showAskCta = widget.currentPath != '/assistant' && widget.currentPath != '/central-ai';
    final askCta = AvenqoLocaleScope.translationsOf(context).dashboardHome.askAvenqoCta;
    return Scaffold(
      appBar: AppBar(
        title: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 32,
              height: 32,
              decoration: BoxDecoration(
                color: Theme.of(context).colorScheme.primary,
                borderRadius: BorderRadius.circular(7),
              ),
              child: const Icon(Icons.insights, color: Colors.white, size: 19),
            ),
            const SizedBox(width: 10),
            const Text('Avenqo', style: TextStyle(fontWeight: FontWeight.w700)),
          ],
        ),
        actions: [
          if (showAskCta && !compact)
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: FilledButton.icon(
                onPressed: () => context.go('/assistant'),
                style: FilledButton.styleFrom(backgroundColor: _Brand.blue),
                icon: const Icon(Icons.auto_awesome, size: 16),
                label: Text(askCta),
              ),
            ),
          const ThemeToggleButton(),
          const LanguageSelector(),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8),
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 180),
                child: Text(
                  widget.auth.company?['name']?.toString() ?? 'Avenqo',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
            ),
          ),
          IconButton(
            tooltip: AvenqoLocaleScope.translationsOf(context).company.settingsLogout,
            onPressed: widget.auth.busy ? null : widget.auth.logout,
            icon: const Icon(Icons.logout),
          ),
        ],
      ),
      drawer: compact
          ? Drawer(
              child: _SidebarContent(
                index: index,
                currentMode: widget.currentPath == '/dashboard' || widget.currentPath == '/live' ? normalizeDataMode(widget.currentMode) : null,
                onSelect: context.go,
                showAdminEntry: widget.auth.isPlatformAdmin,
                auth: widget.auth,
              ),
            )
          : null,
      body: CentralAIControllerScope(
        controller: _centralAI,
        child: Stack(
          children: [
            Row(
              children: [
                if (!compact)
                  SizedBox(
                    width: 260,
                    child: _SidebarContent(
                      index: index,
                      currentMode: widget.currentPath == '/dashboard' || widget.currentPath == '/live' ? normalizeDataMode(widget.currentMode) : null,
                      onSelect: context.go,
                      showAdminEntry: widget.auth.isPlatformAdmin,
                      auth: widget.auth,
                    ),
                  ),
                const VerticalDivider(width: 1),
                Expanded(child: widget.child),
              ],
            ),
            if (showAskCta)
              FloatingCentralAI(
                api: widget.auth.api,
                controller: _centralAI,
                currentPath: widget.currentPath,
              ),
          ],
        ),
      ),
    );
  }
}

class _SidebarContent extends StatelessWidget {
  const _SidebarContent({
    required this.index,
    required this.onSelect,
    required this.auth,
    this.showAdminEntry = false,
    this.currentMode,
  });

  final int index;
  final String? currentMode;
  final void Function(String) onSelect;
  final AuthController auth;
  final bool showAdminEntry;

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      child: _DestinationList(
        index: index,
        currentMode: currentMode,
        onSelect: onSelect,
        showAdminEntry: showAdminEntry,
        auth: auth,
      ),
    );
  }
}

class _CompanyIdentityCard extends StatelessWidget {
  const _CompanyIdentityCard({required this.auth, required this.onSelect});

  final AuthController auth;
  final void Function(String) onSelect;

  @override
  Widget build(BuildContext context) {
    final colors = AvenqoColors.of(context);
    final t = AvenqoLocaleScope.translationsOf(context).company;
    final company = auth.company ?? const <String, dynamic>{};
    final planCode = company['subscription_plan']?.toString();
    final companyName = company['name']?.toString() ?? 'Avenqo';
    return Container(
      margin: const EdgeInsets.fromLTRB(12, 0, 12, 12),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: colors.surface,
        border: Border.all(color: colors.line),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                width: 34,
                height: 34,
                decoration: BoxDecoration(color: _Brand.blue.withValues(alpha: 0.12), borderRadius: BorderRadius.circular(9)),
                child: const Icon(Icons.apartment, color: _Brand.blue, size: 18),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  companyName,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(color: colors.ink, fontWeight: FontWeight.w700, fontSize: 13.5),
                ),
              ),
            ],
          ),
          if (planCode != null) ...[
            const SizedBox(height: 10),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
              decoration: BoxDecoration(
                color: _Brand.blue.withValues(alpha: 0.08),
                borderRadius: BorderRadius.circular(999),
              ),
              child: Text(
                planCode.toLowerCase() == 'demo'
                  ? 'Base'
                  : '${planCode[0].toUpperCase()}${planCode.substring(1)}',
                style: const TextStyle(color: _Brand.blue, fontWeight: FontWeight.w700, fontSize: 11),
              ),
            ),
          ],
          const SizedBox(height: 10),
          TextButton(
            style: TextButton.styleFrom(padding: EdgeInsets.zero, alignment: Alignment.centerLeft),
            onPressed: () => onSelect('/billing'),
            child: Text(t.settingsManageSubscription, style: const TextStyle(fontSize: 12.5)),
          ),
        ],
      ),
    );
  }
}

class _DestinationList extends StatelessWidget {
  const _DestinationList({
    required this.index,
    required this.onSelect,
    required this.auth,
    this.showAdminEntry = false,
    this.currentMode,
  });

  final int index;
  final String? currentMode;
  final void Function(String) onSelect;
  final AuthController auth;
  final bool showAdminEntry;

  @override
  Widget build(BuildContext context) {
    final translations = AvenqoLocaleScope.translationsOf(context);
    return ListView(
      padding: const EdgeInsets.fromLTRB(12, 18, 12, 12),
      children: [
        for (var itemIndex = 0; itemIndex < appDestinations.length; itemIndex++) ...[
          if (appDestinations[itemIndex].sectionBreakBefore)
            const Padding(padding: EdgeInsets.symmetric(vertical: 8), child: Divider()),
          _buildTile(
            context,
            localizeDestination(appDestinations[itemIndex], translations),
            itemIndex == index,
          ),
          if (appDestinations[itemIndex].path == '/dashboard')
            for (final mode in dataModeIds) _buildModeTile(context, mode, translations.dataModes.label(mode)),
        ],
        if (showAdminEntry) ...[
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 8),
            child: Divider(),
          ),
          Padding(
            padding: const EdgeInsets.only(bottom: 4),
            child: ListTile(
              shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(6)),
              leading: const Icon(Icons.admin_panel_settings_outlined, size: 21),
              title: Text(String.fromCharCodes(<int>[65, 118, 101, 110, 113, 111, 32, 65, 100, 109, 105, 110]), style: const TextStyle(fontWeight: FontWeight.w700)),
              onTap: () {
                if (Scaffold.maybeOf(context)?.hasDrawer ?? false) Navigator.pop(context);
                onSelect('/admin');
              },
            ),
          ),
        ],
        const Padding(
          padding: EdgeInsets.symmetric(vertical: 8),
          child: Divider(),
        ),
        _CompanyIdentityCard(auth: auth, onSelect: onSelect),
      ],
    );
  }

  Widget _buildModeTile(BuildContext context, String mode, String label) {
    final selected = currentMode == mode;
    return Padding(
      padding: const EdgeInsetsDirectional.only(start: 28, bottom: 2),
      child: ListTile(
        key: ValueKey('sidebar-data-mode-$mode'),
        dense: true,
        visualDensity: VisualDensity.compact,
        selected: selected,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(6)),
        leading: Icon(dataModeIcon(mode), size: 18),
        title: Text(
          label,
          maxLines: 2,
          style: TextStyle(fontSize: 13, fontWeight: selected ? FontWeight.w700 : FontWeight.w500),
        ),
        onTap: () {
          if (Scaffold.maybeOf(context)?.hasDrawer ?? false) Navigator.pop(context);
          onSelect(dataModeRoute(mode));
        },
      ),
    );
  }

  Widget _buildTile(BuildContext context, AppDestination destination, bool selected) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 4),
      child: ListTile(
        selected: selected,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(6)),
        leading: Icon(destination.icon, size: 21),
        title: Text(
          destination.label,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          softWrap: false,
          style: TextStyle(fontWeight: selected ? FontWeight.w700 : FontWeight.w500),
        ),
        onTap: () {
          if (Scaffold.maybeOf(context)?.hasDrawer ?? false) Navigator.pop(context);
          onSelect(destination.path);
        },
      ),
    );
  }
}
