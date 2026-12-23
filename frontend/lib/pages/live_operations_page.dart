import 'dart:async';
import 'dart:math';
import 'dart:convert';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'package:flutter/material.dart';
import 'package:avenqo/core/api_client.dart';

class OfflineLiveOperation {
  OfflineLiveOperation({
    required this.companyId,
    required this.userId,
    required this.idempotencyKey,
    required this.eventType,
    required this.sectorCode,
    required this.productOrService,
    required this.amount,
    required this.occurredAt,
  });

  final String companyId;
  final String userId;
  final String idempotencyKey;
  final String eventType;
  final String sectorCode;
  final String productOrService;
  final double? amount;
  final String occurredAt;

  factory OfflineLiveOperation.fromJson(Map<String, dynamic> json) => OfflineLiveOperation(
    companyId: json['expected_company_id'] as String,
    userId: json['expected_user_id'] as String,
    idempotencyKey: json['idempotency_key'] as String,
    eventType: json['event_type'] as String,
    sectorCode: json['sector_code'] as String,
    productOrService: json['product_or_service'] as String,
    amount: (json['amount'] as num?)?.toDouble(),
    occurredAt: json['occurred_at'] as String,
  );

  Map<String, dynamic> toJson() => {
        'expected_company_id': companyId,
        'expected_user_id': userId,
        'event_type': eventType,
        'sector_code': sectorCode,
        'source_mode': 'direct_entry',
        'idempotency_key': idempotencyKey,
        'product_or_service': productOrService,
        if (amount != null) 'amount': amount,
        'occurred_at': occurredAt,
        'provenance': 'flutter_field_ops',
      };
}

class LiveOperationsPage extends StatefulWidget {
  const LiveOperationsPage({super.key, required this.api});

  final ApiClient api;

  @override
  State<LiveOperationsPage> createState() => _LiveOperationsPageState();
}

class _LiveOperationsPageState extends State<LiveOperationsPage> {
  final TextEditingController _itemController = TextEditingController();
  final TextEditingController _amountController = TextEditingController();
  final List<OfflineLiveOperation> _offlineQueue = <OfflineLiveOperation>[];

  static const _queueStorage = FlutterSecureStorage();
  String? _companyId;
  String? _userId;
  String? get _queueKey => _companyId == null || _userId == null ? null : 'avenqo_live_queue_v2:$_companyId:$_userId';

  Future<void> _loadQueue() async {
    final key = _queueKey;
    if (key == null) return;
    final raw = await _queueStorage.read(key: key);
    final decoded = raw == null ? <dynamic>[] : jsonDecode(raw) as List<dynamic>;
    if (!mounted || key != _queueKey) return;
    setState(() {
      _offlineQueue.clear();
      _offlineQueue.addAll(decoded.map((item) => OfflineLiveOperation.fromJson(Map<String, dynamic>.from(item as Map)))
        .where((op) => op.companyId == _companyId && op.userId == _userId));
    });
  }

  Future<void> _saveQueue(List<OfflineLiveOperation> next, String key) async {
    await _queueStorage.write(key: key, value: jsonEncode(next.map((op) => op.toJson()).toList()));
    if (mounted && key == _queueKey) setState(() { _offlineQueue.clear(); _offlineQueue.addAll(next); });
  }

  String _sectorCode = 'transport_logistics';
  String _eventType = 'DeliveryCompleted';
  bool _loading = true;
  bool _submitting = false;
  String? _statusMessage;
  Map<String, dynamic>? _dashboard;

  static const Duration _autoRefreshInterval = Duration(seconds: 30);
  Timer? _refreshTimer;
  bool _autoRefresh = true;
  bool _connectionLost = false;
  DateTime? _lastRefreshedAt;
  String _period = 'day';
  String? _productFilter;
  String? _sourceFilter;
  Map<String, dynamic>? _drilldown;
  String? _drillTitle;
  bool _drillLoading = false;
  String? _drillError;

  static const List<Map<String, String>> _sectorOptions = [
    {'code': 'transport_logistics', 'label': 'Transport & Logistique'},
    {'code': 'hair_barbershop', 'label': 'Coiffure & Barbershop'},
    {'code': 'retail', 'label': 'Commerce de détail'},
    {'code': 'wellness_beauty', 'label': 'Bien-être & Esthétique'},
    {'code': 'restaurant_hospitality', 'label': 'Restauration'},
    {'code': 'custom', 'label': 'Autre secteur'},
  ];

  static const Map<String, List<String>> _sectorEvents = {
    'transport_logistics': ['DeliveryCompleted', 'ShipmentDispatched', 'EmployeeShiftCompleted', 'ExpenseRecorded', 'PaymentSettled'],
    'hair_barbershop': ['AppointmentCompleted', 'AppointmentBooked', 'SaleCreated', 'PaymentReceived', 'PaymentSettled'],
    'retail': ['SaleCreated', 'InventoryUpdated', 'PaymentReceived', 'PaymentSettled', 'PaymentRefunded'],
    'wellness_beauty': ['AppointmentCompleted', 'SubscriptionRenewed', 'SaleCreated', 'PaymentSettled'],
    'restaurant_hospitality': ['SaleCreated', 'InventoryUpdated', 'EmployeeShiftCompleted', 'PaymentSettled'],
    'custom': ['CustomBusinessEvent', 'SaleCreated', 'InvoiceCreated', 'PaymentSettled'],
  };

  @override
  void initState() {
    super.initState();
    _loadDashboard();
    _startRefreshTimer();
  }

  void _startRefreshTimer() {
    _refreshTimer?.cancel();
    if (!_autoRefresh) return;
    _refreshTimer = Timer.periodic(_autoRefreshInterval, (_) {
      if (mounted && !_submitting && !_loading) _loadDashboard(silent: true);
    });
  }

  @override
  void dispose() {
    _refreshTimer?.cancel();
    _itemController.dispose();
    _amountController.dispose();
    super.dispose();
  }

  String _filterQuery() {
    final parts = <String>[];
    final product = _productFilter;
    final source = _sourceFilter;
    if (product != null) parts.add('product_or_service=${Uri.encodeQueryComponent(product)}');
    if (source != null) parts.add('source_id=${Uri.encodeQueryComponent(source)}');
    return parts.isEmpty ? '' : '&${parts.join('&')}';
  }

  Future<void> _loadDashboard({bool silent = false}) async {
    if (!silent) setState(() => _loading = true);
    try {
      final res = await widget.api.get('/live/dashboard?window_days=30&sector_code=$_sectorCode${_filterQuery()}');
      if (mounted && res is Map<String, dynamic>) {
        final nextCompany = res['company_id'] as String?;
        final nextUser = res['actor_user_id'] as String?;
        final changed = nextCompany != _companyId || nextUser != _userId;
        setState(() {
          _companyId = nextCompany;
          _userId = nextUser;
          _dashboard = res;
          _loading = false;
          _connectionLost = false;
          _lastRefreshedAt = DateTime.now();
        });
        if (changed) await _loadQueue();
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          _loading = false;
          _connectionLost = true;
        });
      }
    }
  }

  Future<void> _openDrilldown(String dimension, String value, String title) async {
    setState(() {
      _drillTitle = title;
      _drilldown = null;
      _drillError = null;
      _drillLoading = true;
    });
    try {
      final res = await widget.api.get(
        '/live/drilldown?dimension=$dimension&value=${Uri.encodeQueryComponent(value)}'
        '&window_days=30&sector_code=$_sectorCode${_filterQuery()}',
      );
      if (!mounted) return;
      setState(() {
        _drilldown = res is Map<String, dynamic> ? res : null;
        _drillLoading = false;
      });
    } catch (_) {
      if (mounted) {
        setState(() {
          _drillLoading = false;
          _drillError = 'Détail indisponible pour le moment';
        });
      }
    }
  }

  String _newIdemKey() {
    final r = Random().nextInt(999999);
    return 'flt-${DateTime.now().millisecondsSinceEpoch}-$r';
  }

  Future<void> _submitEvent() async {
    if (_companyId == null || _userId == null) return;
    final rawAmt = _amountController.text.trim();
    final parsedAmt = rawAmt.isEmpty ? null : double.tryParse(rawAmt.replaceAll(',', '.'));
    final op = OfflineLiveOperation(
      companyId: _companyId!,
      userId: _userId!,
      idempotencyKey: _newIdemKey(),
      eventType: _eventType,
      sectorCode: _sectorCode,
      productOrService: _itemController.text.trim().isEmpty ? _eventType : _itemController.text.trim(),
      amount: parsedAmt,
      occurredAt: DateTime.now().toUtc().toIso8601String(),
    );
    await _dispatchOp(op);
  }

  Future<void> _dispatchOp(OfflineLiveOperation op, {int? removeOfflineAt}) async {
    final key = _queueKey;
    if (key == null || op.companyId != _companyId || op.userId != _userId) return;
    setState(() => _submitting = true);
    final pending = removeOfflineAt == null ? [..._offlineQueue, op] : [..._offlineQueue];
    // Persist BEFORE sending: an interrupted request is replayed with the same idempotency key.
    try {
      if (removeOfflineAt == null) await _saveQueue(pending, key);
    } catch (_) {
      if (mounted) setState(() { _statusMessage = 'Stockage indisponible : opération non enregistrée'; _submitting = false; });
      return;
    }
    try {
      await widget.api.post('/live/events', body: op.toJson());
      await _saveQueue(pending.where((item) => item.idempotencyKey != op.idempotencyKey).toList(), key);
      if (mounted && key == _queueKey) setState(() {
        _itemController.clear();
        _amountController.clear();
        _statusMessage = 'Opération synchronisée (${op.eventType})';
      });
      if (mounted) {
        await _loadDashboard();
      }
    } catch (_) {
      if (mounted) setState(() { _statusMessage = 'Synchronisation en attente (${_offlineQueue.length})'; });
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  Future<void> _syncOfflineQueue() async {
    for (final op in [..._offlineQueue].reversed) {
      await _dispatchOp(op, removeOfflineAt: 0);
    }
  }

  static const Map<String, String> _eventLabelsFr = {
    'SaleCreated': 'Vente enregistrée',
    'PaymentAuthorized': 'Paiement autorisé',
    'PaymentReceived': 'Paiement reçu',
    'PaymentSettled': 'Encaissement confirmé',
    'PaymentRefunded': 'Remboursement',
    'DeliveryCompleted': 'Livraison terminée',
    'ShipmentDispatched': 'Expédition envoyée',
    'AppointmentBooked': 'Rendez-vous réservé',
    'AppointmentCompleted': 'Rendez-vous terminé',
    'InventoryUpdated': 'Inventaire mis à jour',
    'EmployeeShiftCompleted': 'Quart terminé',
    'InvoiceCreated': 'Facture émise',
    'ExpenseRecorded': 'Dépense enregistrée',
    'SubscriptionRenewed': 'Abonnement renouvelé',
    'CustomBusinessEvent': 'Opération personnalisée',
  };

  String _labelEvent(String code) => _eventLabelsFr[code] ?? code;

  bool _isHistoricalEvent(Map<String, dynamic> ev) {
    final mode = (ev['source_mode'] ?? '').toString();
    final provenance = (ev['provenance'] ?? '').toString().toLowerCase();
    return mode == 'file_import' || provenance.contains('historical_import') || provenance.startsWith('dataset:');
  }

  @override
  Widget build(BuildContext context) {
    final width = MediaQuery.sizeOf(context).width;
    final isNarrow = width < 640;
    final kpis = (_dashboard?['kpis'] as List<dynamic>?) ?? const [];
    final events = ((_dashboard?['recent_events'] as List<dynamic>?) ?? const [])
        .whereType<Map<String, dynamic>>()
        .where((ev) => !_isHistoricalEvent(ev))
        .toList();
    final profile = _dashboard?['company_sector_profile'] as Map<String, dynamic>?;
    final primaryCode = (profile?['primary'] as Map<String, dynamic>?)?['code']?.toString();
    final eventChoices = _sectorEvents[_sectorCode] ?? const ['CustomBusinessEvent'];
    if (!eventChoices.contains(_eventType)) {
      _eventType = eventChoices.first;
    }

    return ListView(
      padding: EdgeInsets.fromLTRB(isNarrow ? 12 : 20, 16, isNarrow ? 12 : 20, 24),
      children: [
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Icon(Icons.bolt, color: Colors.green),
            const SizedBox(width: 8),
            const Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Données en temps réel',
                    style: TextStyle(fontSize: 20, fontWeight: FontWeight.bold),
                  ),
                  SizedBox(height: 2),
                  Text(
                    'Opérations live et indicateurs sectoriels',
                    style: TextStyle(fontSize: 12, color: Colors.black54),
                  ),
                ],
              ),
            ),
            if (_offlineQueue.isNotEmpty)
              FilledButton.tonalIcon(
                onPressed: _submitting ? null : _syncOfflineQueue,
                icon: const Icon(Icons.sync),
                label: Text(isNarrow ? '${_offlineQueue.length}' : 'Sync (${_offlineQueue.length})'),
              ),
          ],
        ),
        const SizedBox(height: 10),
        _buildStatusRow(),
        if (primaryCode != null) ...[
          const SizedBox(height: 10),
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: Chip(
              avatar: const Icon(Icons.category_outlined, size: 16),
              label: Text('Secteur: $primaryCode'),
            ),
          ),
        ],
        const SizedBox(height: 12),
        DecoratedBox(
          decoration: BoxDecoration(
            color: Theme.of(context).colorScheme.surface,
            borderRadius: BorderRadius.circular(16),
            border: Border.all(color: Theme.of(context).dividerColor.withValues(alpha: 0.4)),
          ),
          child: Padding(
            padding: EdgeInsets.all(isNarrow ? 12 : 16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                DropdownButtonFormField<String>(
                  value: _sectorCode,
                  isExpanded: true,
                  decoration: const InputDecoration(labelText: 'Secteur d\'activité'),
                  items: [
                    for (final s in _sectorOptions)
                      DropdownMenuItem(value: s['code'], child: Text(s['label']!, overflow: TextOverflow.ellipsis)),
                  ],
                  onChanged: (v) {
                    if (v != null) {
                      setState(() {
                        _sectorCode = v;
                        _eventType = (_sectorEvents[v] ?? const ['CustomBusinessEvent']).first;
                      });
                      _loadDashboard();
                    }
                  },
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  value: _eventType,
                  isExpanded: true,
                  decoration: const InputDecoration(labelText: 'Opération terrain'),
                  items: [
                    for (final e in eventChoices)
                      DropdownMenuItem(value: e, child: Text(_labelEvent(e), overflow: TextOverflow.ellipsis)),
                  ],
                  onChanged: (v) {
                    if (v != null) setState(() => _eventType = v);
                  },
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: _itemController,
                  decoration: const InputDecoration(labelText: 'Mission / Prestation / Produit'),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: _amountController,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: const InputDecoration(labelText: 'Montant (optionnel)'),
                ),
                const SizedBox(height: 14),
                SizedBox(
                  width: double.infinity,
                  child: FilledButton.icon(
                    onPressed: _submitting ? null : _submitEvent,
                    icon: const Icon(Icons.send),
                    label: Text(_submitting ? 'Envoi...' : 'Enregistrer l\'opération'),
                  ),
                ),
                if (_statusMessage != null) ...[
                  const SizedBox(height: 10),
                  Text(_statusMessage!, style: const TextStyle(fontWeight: FontWeight.w600)),
                ],
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        _buildFilters(),
        const SizedBox(height: 16),
        if (_loading)
          const Center(child: Padding(padding: EdgeInsets.all(16), child: CircularProgressIndicator()))
        else ...[
          if (kpis.isNotEmpty)
            LayoutBuilder(
              builder: (context, constraints) {
                final cols = constraints.maxWidth < 420 ? 1 : 2;
                final itemWidth = (constraints.maxWidth - (cols - 1) * 12) / cols;
                return Wrap(
                  spacing: 12,
                  runSpacing: 12,
                  children: [
                    for (final k in kpis.whereType<Map<String, dynamic>>())
                      SizedBox(
                        width: itemWidth,
                        child: DecoratedBox(
                          decoration: BoxDecoration(
                            borderRadius: BorderRadius.circular(14),
                            border: Border.all(color: Theme.of(context).dividerColor.withValues(alpha: 0.35)),
                          ),
                          child: Padding(
                            padding: const EdgeInsets.all(14),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  k['label_fr']?.toString() ?? k['key'].toString(),
                                  style: const TextStyle(fontSize: 12),
                                ),
                                const SizedBox(height: 4),
                                Text(
                                  '${k['value'] ?? 0}',
                                  style: const TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
                                ),
                              ],
                            ),
                          ),
                        ),
                      ),
                  ],
                );
              },
            ),
          const SizedBox(height: 16),
          if (events.isEmpty && (_dashboard?['empty'] == true)) _buildEmptyState(),
          if (_dashboard?['empty'] != true) ..._buildAnalytics(),
          if (_drillTitle != null) _buildDrilldown(),
          for (final ev in events.take(10))
            ListTile(
              contentPadding: EdgeInsets.symmetric(horizontal: isNarrow ? 4 : 8),
              leading: const Icon(Icons.check_circle_outline, color: Colors.green),
              title: Text('${_labelEvent(ev['event_type']?.toString() ?? '')} · ${ev['product_or_service'] ?? ev['sector_code']}'),
              subtitle: Text('${ev['occurred_at']}'),
              trailing: ev['amount'] != null ? Text('${ev['amount']} ${ev['currency'] ?? ''}') : null,
            ),
        ],
      ],
    );
  }

  String _two(int n) => n.toString().padLeft(2, '0');

  Widget _buildStatusRow() {
    final last = _lastRefreshedAt;
    final lost = _connectionLost;
    final serverLive = _dashboard?['is_live'] == true;
    final syncText = last == null
        ? 'Dernière actualisation : en attente'
        : 'Dernière actualisation : ${_two(last.hour)}:${_two(last.minute)}:${_two(last.second)}';
    return Wrap(
      spacing: 8,
      runSpacing: 6,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        Chip(
          avatar: Icon(lost ? Icons.cloud_off : Icons.cloud_done_outlined, size: 16, color: lost ? Colors.red : (serverLive ? Colors.green : Colors.orange)),
          label: Text(lost ? 'Connexion perdue' : (serverLive ? 'Connecté · flux actif' : 'Connecté · pas de flux temps réel')),
        ),
        Text(syncText, style: const TextStyle(fontSize: 12, color: Colors.black54)),
        Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Switch(
              value: _autoRefresh,
              onChanged: (v) {
                setState(() => _autoRefresh = v);
                _startRefreshTimer();
              },
            ),
            const Text('Actualisation auto (30 s)', style: TextStyle(fontSize: 12)),
          ],
        ),
        IconButton(
          tooltip: 'Rafraîchir maintenant',
          onPressed: _loading ? null : () => _loadDashboard(silent: true),
          icon: const Icon(Icons.refresh),
        ),
      ],
    );
  }

  Widget _buildFilters() {
    final options = _dashboard?['filter_options'] as Map<String, dynamic>?;
    final products = ((options?['products'] as List<dynamic>?) ?? const []).whereType<Map<String, dynamic>>().toList();
    final sources = ((options?['sources'] as List<dynamic>?) ?? const []).whereType<Map<String, dynamic>>().toList();
    if (products.isEmpty && sources.isEmpty && _productFilter == null && _sourceFilter == null) {
      return const SizedBox.shrink();
    }
    final hasFilter = _productFilter != null || _sourceFilter != null;
    return Wrap(
      spacing: 12,
      runSpacing: 8,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        if (products.isNotEmpty || _productFilter != null)
          SizedBox(
            width: 240,
            child: DropdownButtonFormField<String?>(
              key: ValueKey('product-filter-$_productFilter'),
              value: _productFilter,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Produit / service'),
              items: [
                const DropdownMenuItem<String?>(value: null, child: Text('Tous')),
                for (final p in products)
                  DropdownMenuItem<String?>(
                    value: p['key']?.toString(),
                    child: Text('${p['key']} (${p['count']})', overflow: TextOverflow.ellipsis),
                  ),
              ],
              onChanged: (v) {
                setState(() => _productFilter = v);
                _loadDashboard();
              },
            ),
          ),
        if (sources.isNotEmpty || _sourceFilter != null)
          SizedBox(
            width: 240,
            child: DropdownButtonFormField<String?>(
              key: ValueKey('source-filter-$_sourceFilter'),
              value: _sourceFilter,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Source de données'),
              items: [
                const DropdownMenuItem<String?>(value: null, child: Text('Toutes')),
                for (final src in sources)
                  DropdownMenuItem<String?>(
                    value: src['id']?.toString(),
                    child: Text(src['name']?.toString() ?? '', overflow: TextOverflow.ellipsis),
                  ),
              ],
              onChanged: (v) {
                setState(() => _sourceFilter = v);
                _loadDashboard();
              },
            ),
          ),
        if (hasFilter)
          TextButton.icon(
            onPressed: () {
              setState(() {
                _productFilter = null;
                _sourceFilter = null;
              });
              _loadDashboard();
            },
            icon: const Icon(Icons.filter_alt_off),
            label: const Text('Réinitialiser les filtres'),
          ),
      ],
    );
  }

  Widget _buildEmptyState() {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: const [
            Text('Aucune opération réelle pour le moment', style: TextStyle(fontWeight: FontWeight.bold)),
            SizedBox(height: 6),
            Text(
              'Les graphiques apparaissent dès la première opération réelle. Alimentez ce tableau '
              'par saisie directe ci-dessus, par webhook / API ou par connecteur depuis le web. '
              'Aucune donnée fictive n\'est jamais mélangée aux données réelles.',
              style: TextStyle(fontSize: 12),
            ),
          ],
        ),
      ),
    );
  }

  static const Map<String, String> _periodLabels = {'hour': 'Heure', 'day': 'Jour', 'week': 'Semaine', 'month': 'Mois'};

  String _delta(dynamic value) {
    if (value is! num) return 'n/d';
    final sign = value > 0 ? '+' : '';
    return '$sign${value.toStringAsFixed(1)} %';
  }

  List<Widget> _buildAnalytics() {
    final comparisons = _dashboard?['comparisons'] as Map<String, dynamic>?;
    final current = comparisons?[_period] as Map<String, dynamic>?;
    final hourly = ((_dashboard?['hourly_activity'] as List<dynamic>?) ?? const []).whereType<Map<String, dynamic>>().toList();
    final distributions = _dashboard?['distributions'] as Map<String, dynamic>?;
    final byType = ((distributions?['by_event_type'] as List<dynamic>?) ?? const []).whereType<Map<String, dynamic>>().toList();
    return [
      if (current != null)
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text('Comparaison de périodes', style: TextStyle(fontWeight: FontWeight.bold)),
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  children: [
                    for (final e in _periodLabels.entries)
                      ChoiceChip(
                        label: Text(e.value),
                        selected: _period == e.key,
                        onSelected: (_) => setState(() => _period = e.key),
                      ),
                  ],
                ),
                const SizedBox(height: 10),
                Text('Opérations : ${current['events']} vs ${current['previous_events']} (${_delta(current['events_delta_percent'])})'),
                Text('Chiffre d\'affaires : ${current['revenue']} vs ${current['previous_revenue']} (${_delta(current['revenue_delta_percent'])})'),
              ],
            ),
          ),
        ),
      if (hourly.isNotEmpty) _buildHourlyHistogram(hourly),
      if (byType.isNotEmpty) _buildDistribution(byType),
    ];
  }

  Widget _buildHourlyHistogram(List<Map<String, dynamic>> hourly) {
    final recent = hourly.length > 24 ? hourly.sublist(hourly.length - 24) : hourly;
    final maxEvents = recent.map((h) => (h['events'] as num?) ?? 0).fold<num>(1, (a, b) => max(a, b));
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Activité par heure (touchez une barre pour le détail)', style: TextStyle(fontWeight: FontWeight.bold)),
            const SizedBox(height: 10),
            SizedBox(
              height: 96,
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  for (final h in recent)
                    Expanded(
                      child: Semantics(
                        button: true,
                        label: 'Heure ${h['period']}: ${h['events']} opérations',
                        child: GestureDetector(
                          key: ValueKey('hour-bar-${h['period']}'),
                          behavior: HitTestBehavior.opaque,
                          onTap: () => _openDrilldown('hour', h['period'].toString(), 'Heure ${_shortHour(h['period'].toString())}'),
                          child: Padding(
                            padding: const EdgeInsets.symmetric(horizontal: 1),
                            child: Align(
                              alignment: Alignment.bottomCenter,
                              child: FractionallySizedBox(
                                heightFactor: max(0.04, ((h['events'] as num?) ?? 0) / maxEvents).toDouble(),
                                child: DecoratedBox(
                                  decoration: BoxDecoration(
                                    color: Theme.of(context).colorScheme.primary,
                                    borderRadius: BorderRadius.circular(3),
                                  ),
                                ),
                              ),
                            ),
                          ),
                        ),
                      ),
                    ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  String _shortHour(String iso) {
    final parsed = DateTime.tryParse(iso)?.toLocal();
    return parsed == null ? iso : '${_two(parsed.hour)}h';
  }

  Widget _buildDistribution(List<Map<String, dynamic>> rows) {
    final maxValue = rows.map((r) => (r['value'] as num?) ?? 0).fold<num>(1, (a, b) => max(a, b));
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Répartition par type d\'opération', style: TextStyle(fontWeight: FontWeight.bold)),
            const SizedBox(height: 8),
            for (final r in rows)
              InkWell(
                key: ValueKey('type-bar-${r['key']}'),
                onTap: () => _openDrilldown('event_type', r['key'].toString(), _labelEvent(r['key'].toString())),
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 4),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('${_labelEvent(r['key'].toString())} · ${r['value']}', style: const TextStyle(fontSize: 12)),
                      const SizedBox(height: 2),
                      LinearProgressIndicator(value: (((r['value'] as num?) ?? 0) / maxValue).toDouble()),
                    ],
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }

  Widget _buildDrilldown() {
    final data = _drilldown;
    final events = ((data?['events'] as List<dynamic>?) ?? const []).whereType<Map<String, dynamic>>().toList();
    return Card(
      key: const ValueKey('live-drilldown'),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(child: Text('Détail : $_drillTitle', style: const TextStyle(fontWeight: FontWeight.bold))),
                IconButton(
                  tooltip: 'Fermer le détail',
                  onPressed: () => setState(() {
                    _drillTitle = null;
                    _drilldown = null;
                  }),
                  icon: const Icon(Icons.close),
                ),
              ],
            ),
            if (_drillLoading) const LinearProgressIndicator(),
            if (_drillError != null) Text(_drillError!),
            if (data != null) ...[
              Text('${data['total_events']} opérations · ${data['revenue']} ${data['currency'] ?? ''}'),
              for (final ev in events.take(10))
                ListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  title: Text('${_labelEvent(ev['event_type']?.toString() ?? '')} · ${ev['product_or_service'] ?? ''}'),
                  subtitle: Text('${ev['occurred_at']}'),
                  trailing: ev['amount'] != null ? Text('${ev['amount']}') : null,
                ),
            ],
          ],
        ),
      ),
    );
  }
}
