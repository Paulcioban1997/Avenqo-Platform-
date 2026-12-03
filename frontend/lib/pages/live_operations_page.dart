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
  }

  @override
  void dispose() {
    _itemController.dispose();
    _amountController.dispose();
    super.dispose();
  }

  Future<void> _loadDashboard() async {
    setState(() => _loading = true);
    try {
      final res = await widget.api.get('/live/dashboard?window_days=30&sector_code=$_sectorCode');
      if (mounted && res is Map<String, dynamic>) {
        final nextCompany = res['company_id'] as String?;
        final nextUser = res['actor_user_id'] as String?;
        final changed = nextCompany != _companyId || nextUser != _userId;
        setState(() {
          _companyId = nextCompany;
          _userId = nextUser;
          _dashboard = res;
          _loading = false;
        });
        if (changed) await _loadQueue();
      }
    } catch (_) {
      if (mounted) {
        setState(() => _loading = false);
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

  @override
  Widget build(BuildContext context) {
    final kpis = (_dashboard?['kpis'] as List<dynamic>?) ?? const [];
    final events = (_dashboard?['recent_events'] as List<dynamic>?) ?? const [];
    final eventChoices = _sectorEvents[_sectorCode] ?? const ['CustomBusinessEvent'];
    if (!eventChoices.contains(_eventType)) {
      _eventType = eventChoices.first;
    }

    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        Row(
          children: [
            const Icon(Icons.bolt, color: Colors.green),
            const SizedBox(width: 8),
            const Expanded(
              child: Text(
                'AVENQO Live Operations',
                style: TextStyle(fontSize: 20, fontWeight: FontWeight.bold),
              ),
            ),
            if (_offlineQueue.isNotEmpty)
              FilledButton.tonalIcon(
                onPressed: _submitting ? null : _syncOfflineQueue,
                icon: const Icon(Icons.sync),
                label: Text('Sync (${_offlineQueue.length})'),
              ),
          ],
        ),
        const SizedBox(height: 16),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                DropdownButtonFormField<String>(
                  value: _sectorCode,
                  decoration: const InputDecoration(labelText: 'Secteur d\'activité'),
                  items: [
                    for (final s in _sectorOptions)
                      DropdownMenuItem(value: s['code'], child: Text(s['label']!)),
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
                  decoration: const InputDecoration(labelText: 'Opération terrain'),
                  items: [
                    for (final e in eventChoices) DropdownMenuItem(value: e, child: Text(e)),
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
                FilledButton.icon(
                  onPressed: _submitting ? null : _submitEvent,
                  icon: const Icon(Icons.send),
                  label: Text(_submitting ? 'Envoi...' : 'Enregistrer opération Live'),
                ),
                if (_statusMessage != null) ...[
                  const SizedBox(height: 10),
                  Text(_statusMessage!, style: const TextStyle(fontWeight: FontWeight.w600)),
                ],
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        if (_loading)
          const Center(child: Padding(padding: EdgeInsets.all(16), child: CircularProgressIndicator()))
        else ...[
          if (kpis.isNotEmpty)
            Wrap(
              spacing: 12,
              runSpacing: 12,
              children: [
                for (final k in kpis.whereType<Map<String, dynamic>>())
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(14),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(k['label_fr']?.toString() ?? k['key'].toString(), style: const TextStyle(fontSize: 12)),
                          const SizedBox(height: 4),
                          Text('${k['value'] ?? 0}', style: const TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
                        ],
                      ),
                    ),
                  ),
              ],
            ),
          const SizedBox(height: 16),
          for (final ev in events.take(10).whereType<Map<String, dynamic>>())
            ListTile(
              leading: const Icon(Icons.check_circle_outline, color: Colors.green),
              title: Text('${ev['event_type']} · ${ev['product_or_service'] ?? ev['sector_code']}'),
              subtitle: Text('#${ev['seq_id']} · ${ev['occurred_at']}'),
              trailing: ev['amount'] != null ? Text('${ev['amount']} ${ev['currency'] ?? ''}') : null,
            ),
        ],
      ],
    );
  }
}
