import 'dart:math';

import 'package:flutter/material.dart';
import 'package:avenqo/core/api_client.dart';

class OfflineLiveOperation {
  OfflineLiveOperation({
    required this.idempotencyKey,
    required this.eventType,
    required this.sectorCode,
    required this.productOrService,
    required this.amount,
    required this.occurredAt,
  });

  final String idempotencyKey;
  final String eventType;
  final String sectorCode;
  final String productOrService;
  final double? amount;
  final String occurredAt;

  Map<String, dynamic> toJson() => {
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
        setState(() {
          _dashboard = res;
          _loading = false;
        });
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
    final rawAmt = _amountController.text.trim();
    final parsedAmt = rawAmt.isEmpty ? null : double.tryParse(rawAmt.replaceAll(',', '.'));
    final op = OfflineLiveOperation(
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
    setState(() => _submitting = true);
    try {
      await widget.api.post('/live/events', body: op.toJson());
      if (mounted) {
        setState(() {
          if (removeOfflineAt != null) {
            _offlineQueue.removeAt(removeOfflineAt);
          } else {
            _itemController.clear();
            _amountController.clear();
          }
          _statusMessage = 'Opération synchronisée (${op.eventType})';
          _submitting = false;
        });
      }
      await _loadDashboard();
    } catch (_) {
      if (mounted) {
        setState(() {
          if (removeOfflineAt == null) {
            _offlineQueue.add(op);
          }
          _statusMessage = 'Hors ligne : opération mise en file idempotente (${_offlineQueue.length})';
          _submitting = false;
        });
      }
    }
  }

  Future<void> _syncOfflineQueue() async {
    for (var i = _offlineQueue.length - 1; i >= 0; i--) {
      await _dispatchOp(_offlineQueue[i], removeOfflineAt: i);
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
