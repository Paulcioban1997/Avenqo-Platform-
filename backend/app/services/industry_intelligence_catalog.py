"""Extensible 15-Sector Industry Intelligence Catalog for AVENQO Live BI Engine."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class IndustrySectorDef:
    sector_code: str
    name_fr: str
    name_en: str
    icon: str
    recommended_modules: tuple[str, ...]
    default_event_types: tuple[str, ...]
    kpi_definitions: tuple[dict[str, str], ...]
    operational_fields: tuple[dict[str, Any], ...]
    workflow_templates: tuple[str, ...]


INDUSTRY_SECTORS: tuple[IndustrySectorDef, ...] = (
    IndustrySectorDef(
        "transport_logistics",
        "Transport et logistique",
        "Transport & Logistics",
        "Truck",
        ("crm", "accounting", "hr", "voice"),
        ("DeliveryCompleted", "ShipmentDispatched", "EmployeeShiftCompleted", "PaymentSettled", "ExpenseRecorded"),
        (
            {"key": "deliveries_completed", "label_fr": "Livraisons complétées", "label_en": "Completed Deliveries", "unit": "count"},
            {"key": "shipments_dispatched", "label_fr": "Expéditions en cours", "label_en": "Dispatched Shipments", "unit": "count"},
            {"key": "active_drivers", "label_fr": "Chauffeurs actifs", "label_en": "Active Drivers", "unit": "count"},
            {"key": "live_revenue", "label_fr": "Facturation / Revenus op.", "label_en": "Operational Revenue", "unit": "currency"},
        ),
        (
            {"name": "route_or_mission", "label_fr": "Mission / Trajet", "label_en": "Mission / Route", "type": "text", "required": True},
            {"name": "proof_ref", "label_fr": "Preuve POD / Signature", "label_en": "POD Proof / Signature", "type": "text", "required": False},
            {"name": "amount", "label_fr": "Montant transport", "label_en": "Freight Amount", "type": "number", "required": False},
        ),
        ("pod_invoice_proposal", "driver_shift_closing", "fleet_expense_capture"),
    ),
    IndustrySectorDef(
        "hair_barbershop",
        "Coiffure et barbershop",
        "Hair Salon & Barbershop",
        "Scissors",
        ("crm", "voice", "accounting", "hr"),
        ("AppointmentBooked", "AppointmentCompleted", "SaleCreated", "PaymentReceived", "PaymentSettled"),
        (
            {"key": "appointments_completed", "label_fr": "Coupes & rendez-vous terminés", "label_en": "Completed Appointments", "unit": "count"},
            {"key": "appointments_booked", "label_fr": "Rendez-vous réservés", "label_en": "Booked Appointments", "unit": "count"},
            {"key": "live_revenue", "label_fr": "Ventes salon", "label_en": "Salon Sales", "unit": "currency"},
            {"key": "payment_received", "label_fr": "Paiements reçus", "label_en": "Payments Received", "unit": "currency"},
            {"key": "confirmed_cash", "label_fr": "Encaissements confirmés", "label_en": "Confirmed Settlements", "unit": "currency"},
        ),
        (
            {"name": "product_or_service", "label_fr": "Prestation / Coupe", "label_en": "Service / Cut", "type": "text", "required": True},
            {"name": "amount", "label_fr": "Montant prestation", "label_en": "Service Price", "type": "number", "required": True},
        ),
        ("chair_closing_receipt", "voice_booking_sync", "stylist_commission_log"),
    ),
    IndustrySectorDef(
        "wellness_beauty",
        "Bien-être et esthétique",
        "Wellness & Beauty Spa",
        "Sparkles",
        ("crm", "voice", "accounting", "marketing"),
        ("AppointmentBooked", "AppointmentCompleted", "SubscriptionRenewed", "SaleCreated", "PaymentSettled"),
        (
            {"key": "appointments_completed", "label_fr": "Soins réalisés", "label_en": "Completed Treatments", "unit": "count"},
            {"key": "subscriptions_renewed", "label_fr": "Abonnements renouvelés", "label_en": "Renewed Memberships", "unit": "count"},
            {"key": "live_revenue", "label_fr": "Chiffre d'affaires soins", "label_en": "Spa Revenue", "unit": "currency"},
            {"key": "confirmed_cash", "label_fr": "Paiements réglés", "label_en": "Settled Payments", "unit": "currency"},
        ),
        (
            {"name": "product_or_service", "label_fr": "Soin / Forfait", "label_en": "Treatment / Plan", "type": "text", "required": True},
            {"name": "amount", "label_fr": "Montant", "label_en": "Amount", "type": "number", "required": True},
        ),
        ("spa_treatment_checkout", "membership_renewal_alert"),
    ),
    IndustrySectorDef(
        "retail",
        "Commerce de détail",
        "Retail Stores",
        "Store",
        ("retail", "accounting", "crm", "marketing"),
        ("SaleCreated", "InventoryUpdated", "PaymentReceived", "PaymentSettled", "PaymentRefunded"),
        (
            {"key": "sales_count", "label_fr": "Ventes comptoir", "label_en": "Store Sales", "unit": "count"},
            {"key": "live_revenue", "label_fr": "Ventes brutes", "label_en": "Gross Sales", "unit": "currency"},
            {"key": "payment_received", "label_fr": "Paiements reçus", "label_en": "Payments Received", "unit": "currency"},
            {"key": "inventory_updates", "label_fr": "Mouvements stock", "label_en": "Inventory Updates", "unit": "count"},
            {"key": "refund_amount", "label_fr": "Remboursements / Retours", "label_en": "Refunds / Returns", "unit": "currency"},
        ),
        (
            {"name": "product_or_service", "label_fr": "Article / SKU", "label_en": "Item / SKU", "type": "text", "required": True},
            {"name": "amount", "label_fr": "Montant TTC", "label_en": "Sale Amount", "type": "number", "required": True},
        ),
        ("pos_close_proposal", "low_stock_trigger"),
    ),
    IndustrySectorDef(
        "ecommerce",
        "E-commerce",
        "E-commerce",
        "ShoppingBag",
        ("retail", "accounting", "marketing", "crm"),
        ("SaleCreated", "ShipmentDispatched", "DeliveryCompleted", "PaymentAuthorized", "PaymentSettled", "PaymentRefunded"),
        (
            {"key": "sales_count", "label_fr": "Commandes en ligne", "label_en": "Online Orders", "unit": "count"},
            {"key": "live_revenue", "label_fr": "Volume commandes", "label_en": "Order Volume", "unit": "currency"},
            {"key": "confirmed_cash", "label_fr": "Captures / Virements confirmés", "label_en": "Confirmed Payouts", "unit": "currency"},
            {"key": "refund_amount", "label_fr": "Remboursements", "label_en": "Refunds", "unit": "currency"},
        ),
        (
            {"name": "product_or_service", "label_fr": "SKU / Commande", "label_en": "SKU / Order", "type": "text", "required": True},
            {"name": "amount", "label_fr": "Montant commande", "label_en": "Order Total", "type": "number", "required": True},
        ),
        ("shopify_woo_live_sync", "payout_reconciliation"),
    ),
    IndustrySectorDef(
        "restaurant_hospitality",
        "Restauration et hôtellerie",
        "Restaurants & Hospitality",
        "Utensils",
        ("retail", "accounting", "hr", "voice"),
        ("SaleCreated", "InventoryUpdated", "EmployeeShiftCompleted", "PaymentSettled", "ExpenseRecorded"),
        (
            {"key": "sales_count", "label_fr": "Tables / Commandes", "label_en": "Checks / Orders", "unit": "count"},
            {"key": "live_revenue", "label_fr": "Ventes service", "label_en": "Service Revenue", "unit": "currency"},
            {"key": "confirmed_cash", "label_fr": "Encaissements TPE", "label_en": "Settled Card/Cash", "unit": "currency"},
            {"key": "expenses_total", "label_fr": "Achats / Intrants", "label_en": "Food & Beverage Costs", "unit": "currency"},
        ),
        (
            {"name": "product_or_service", "label_fr": "Menu / Salle", "label_en": "Menu / Dining", "type": "text", "required": True},
            {"name": "amount", "label_fr": "Montant", "label_en": "Amount", "type": "number", "required": True},
        ),
        ("z_report_daily", "kitchen_inventory_watch"),
    ),
    IndustrySectorDef(
        "construction",
        "Construction",
        "Construction & Trades",
        "HardHat",
        ("accounting", "hr", "ocr", "crm"),
        ("InvoiceCreated", "ExpenseRecorded", "EmployeeShiftCompleted", "DeliveryCompleted", "PaymentSettled"),
        (
            {"key": "invoiced_amount", "label_fr": "Décomptes / Factures émises", "label_en": "Progress Billings", "unit": "currency"},
            {"key": "expenses_total", "label_fr": "Coûts matériaux & sous-traitance", "label_en": "Material & Subcontractor Costs", "unit": "currency"},
            {"key": "confirmed_cash", "label_fr": "Encaissements chantiers", "label_en": "Settled Progress Payments", "unit": "currency"},
            {"key": "total_events", "label_fr": "Événements chantiers", "label_en": "Site Events", "unit": "count"},
        ),
        (
            {"name": "product_or_service", "label_fr": "Chantier / Lot", "label_en": "Jobsite / Phase", "type": "text", "required": True},
            {"name": "amount", "label_fr": "Montant", "label_en": "Amount", "type": "number", "required": True},
        ),
        ("t5018_subcontractor_track", "jobsite_cost_entry"),
    ),
    IndustrySectorDef(
        "manufacturing_industry",
        "Industrie et production",
        "Manufacturing & Production",
        "Factory",
        ("retail", "accounting", "hr", "ocr"),
        ("InventoryUpdated", "ShipmentDispatched", "ExpenseRecorded", "InvoiceCreated", "EmployeeShiftCompleted"),
        (
            {"key": "inventory_updates", "label_fr": "Lots produits / Mouvements", "label_en": "Production & Stock Moves", "unit": "count"},
            {"key": "shipments_dispatched", "label_fr": "Expéditions usine", "label_en": "Plant Shipments", "unit": "count"},
            {"key": "invoiced_amount", "label_fr": "Facturation clients", "label_en": "Billed Output", "unit": "currency"},
            {"key": "expenses_total", "label_fr": "Coûts matières", "label_en": "Material Costs", "unit": "currency"},
        ),
        (
            {"name": "product_or_service", "label_fr": "Ligne / Lot produit", "label_en": "Production Line / SKU", "type": "text", "required": True},
            {"name": "amount", "label_fr": "Valeur", "label_en": "Value", "type": "number", "required": False},
        ),
        ("production_batch_log", "raw_material_reorder"),
    ),
    IndustrySectorDef(
        "healthcare_services",
        "Services de santé",
        "Healthcare Services",
        "HeartPulse",
        ("crm", "voice", "accounting", "documents"),
        ("AppointmentBooked", "AppointmentCompleted", "InvoiceCreated", "PaymentSettled"),
        (
            {"key": "appointments_completed", "label_fr": "Consultations terminées", "label_en": "Completed Visits", "unit": "count"},
            {"key": "appointments_booked", "label_fr": "Rendez-vous planifiés", "label_en": "Scheduled Visits", "unit": "count"},
            {"key": "invoiced_amount", "label_fr": "Actes facturés", "label_en": "Billed Services", "unit": "currency"},
            {"key": "confirmed_cash", "label_fr": "Règlements confirmés", "label_en": "Confirmed Payments", "unit": "currency"},
        ),
        (
            {"name": "product_or_service", "label_fr": "Acte administratif", "label_en": "Visit Type", "type": "text", "required": True},
            {"name": "amount", "label_fr": "Honoraires", "label_en": "Fee", "type": "number", "required": True},
        ),
        ("patient_intake_non_phi", "insurance_claim_log"),
    ),
    IndustrySectorDef(
        "tech_saas",
        "Technologies et SaaS",
        "Technology & SaaS",
        "Cpu",
        ("accounting", "crm", "marketing", "documents"),
        ("SubscriptionRenewed", "InvoiceCreated", "PaymentAuthorized", "PaymentSettled", "PaymentRefunded"),
        (
            {"key": "subscriptions_renewed", "label_fr": "Renouvellements SaaS", "label_en": "Subscription Renewals", "unit": "count"},
            {"key": "live_revenue", "label_fr": "MRR / Revenus récurrents", "label_en": "Recurring Revenue (MRR)", "unit": "currency"},
            {"key": "confirmed_cash", "label_fr": "Encaissements Stripe", "label_en": "Settled Payouts", "unit": "currency"},
            {"key": "refund_amount", "label_fr": "Remboursements / Churn", "label_en": "Refunds / Churn", "unit": "currency"},
        ),
        (
            {"name": "product_or_service", "label_fr": "Plan / Abonnement", "label_en": "Plan / Tier", "type": "text", "required": True},
            {"name": "amount", "label_fr": "Montant MRR/ARR", "label_en": "Subscription Amount", "type": "number", "required": True},
        ),
        ("stripe_mrr_sync", "saas_churn_alert"),
    ),
    IndustrySectorDef(
        "professional_services",
        "Services professionnels",
        "Professional Services",
        "Briefcase",
        ("crm", "accounting", "contracts", "documents"),
        ("InvoiceCreated", "AppointmentCompleted", "PaymentReceived", "PaymentSettled", "ExpenseRecorded"),
        (
            {"key": "invoiced_amount", "label_fr": "Honoraires facturés", "label_en": "Billed Fees", "unit": "currency"},
            {"key": "payment_received", "label_fr": "Paiements reçus", "label_en": "Payments Received", "unit": "currency"},
            {"key": "confirmed_cash", "label_fr": "Honoraires encaissés", "label_en": "Collected Fees", "unit": "currency"},
            {"key": "appointments_completed", "label_fr": "Mandats / Séances", "label_en": "Completed Sessions", "unit": "count"},
            {"key": "expenses_total", "label_fr": "Déboursés", "label_en": "Disbursements", "unit": "currency"},
        ),
        (
            {"name": "product_or_service", "label_fr": "Mandat / Dossier", "label_en": "Matter / Engagement", "type": "text", "required": True},
            {"name": "amount", "label_fr": "Honoraires", "label_en": "Fee Amount", "type": "number", "required": True},
        ),
        ("retainer_billing", "mandate_time_capture"),
    ),
    IndustrySectorDef(
        "real_estate",
        "Immobilier",
        "Real Estate",
        "Building2",
        ("accounting", "contracts", "crm", "documents"),
        ("InvoiceCreated", "PaymentReceived", "PaymentSettled", "ExpenseRecorded", "SubscriptionRenewed"),
        (
            {"key": "invoiced_amount", "label_fr": "Loyers / Loyers facturés", "label_en": "Billed Rent / Leases", "unit": "currency"},
            {"key": "payment_received", "label_fr": "Paiements reçus", "label_en": "Payments Received", "unit": "currency"},
            {"key": "confirmed_cash", "label_fr": "Loyers encaissés", "label_en": "Collected Rent", "unit": "currency"},
            {"key": "expenses_total", "label_fr": "Entretien & charges", "label_en": "Maintenance & Costs", "unit": "currency"},
            {"key": "total_events", "label_fr": "Opérations immeubles", "label_en": "Property Events", "unit": "count"},
        ),
        (
            {"name": "product_or_service", "label_fr": "Immeuble / Unité", "label_en": "Property / Unit", "type": "text", "required": True},
            {"name": "amount", "label_fr": "Montant loyer/frais", "label_en": "Rent / Cost", "type": "number", "required": True},
        ),
        ("rl31_rent_ledger", "lease_payment_track"),
    ),
    IndustrySectorDef(
        "agriculture",
        "Agriculture",
        "Agriculture & Agribusiness",
        "Sprout",
        ("retail", "accounting", "ocr", "hr"),
        ("SaleCreated", "InventoryUpdated", "DeliveryCompleted", "ExpenseRecorded", "PaymentSettled"),
        (
            {"key": "live_revenue", "label_fr": "Ventes récoltes / lots", "label_en": "Harvest / Lot Sales", "unit": "currency"},
            {"key": "deliveries_completed", "label_fr": "Livraisons coopératives", "label_en": "Deliveries Completed", "unit": "count"},
            {"key": "inventory_updates", "label_fr": "Mouvements stocks/intrants", "label_en": "Stock / Input Updates", "unit": "count"},
            {"key": "expenses_total", "label_fr": "Intrants & carburant", "label_en": "Inputs & Fuel", "unit": "currency"},
        ),
        (
            {"name": "product_or_service", "label_fr": "Culture / Lot", "label_en": "Crop / Lot", "type": "text", "required": True},
            {"name": "amount", "label_fr": "Montant", "label_en": "Amount", "type": "number", "required": True},
        ),
        ("harvest_lot_dispatch", "ag_input_expense"),
    ),
    IndustrySectorDef(
        "education",
        "Éducation",
        "Education & Training",
        "GraduationCap",
        ("crm", "accounting", "documents", "voice"),
        ("AppointmentBooked", "AppointmentCompleted", "SubscriptionRenewed", "InvoiceCreated", "PaymentSettled"),
        (
            {"key": "appointments_completed", "label_fr": "Cours / Formations dispensés", "label_en": "Sessions Delivered", "unit": "count"},
            {"key": "subscriptions_renewed", "label_fr": "Inscriptions / Renouvellements", "label_en": "Enrollments", "unit": "count"},
            {"key": "invoiced_amount", "label_fr": "Frais facturés", "label_en": "Tuition Billed", "unit": "currency"},
            {"key": "confirmed_cash", "label_fr": "Frais réglés", "label_en": "Tuition Collected", "unit": "currency"},
        ),
        (
            {"name": "product_or_service", "label_fr": "Cours / Cohorte", "label_en": "Course / Cohort", "type": "text", "required": True},
            {"name": "amount", "label_fr": "Montant", "label_en": "Amount", "type": "number", "required": True},
        ),
        ("cohort_enrollment_billing", "attendance_session_log"),
    ),
    IndustrySectorDef(
        "custom",
        "Autres secteurs personnalisables",
        "Custom Sector",
        "Sliders",
        ("accounting", "crm", "retail", "documents"),
        ("CustomBusinessEvent", "SaleCreated", "InvoiceCreated", "PaymentSettled", "ExpenseRecorded"),
        (
            {"key": "total_events", "label_fr": "Opérations enregistrées", "label_en": "Recorded Events", "unit": "count"},
            {"key": "live_revenue", "label_fr": "Revenus déclarés", "label_en": "Reported Revenue", "unit": "currency"},
            {"key": "confirmed_cash", "label_fr": "Encaissements confirmés", "label_en": "Confirmed Settlements", "unit": "currency"},
            {"key": "expenses_total", "label_fr": "Dépenses enregistrées", "label_en": "Recorded Expenses", "unit": "currency"},
        ),
        (
            {"name": "product_or_service", "label_fr": "Opération / Objet", "label_en": "Operation / Item", "type": "text", "required": True},
            {"name": "amount", "label_fr": "Montant", "label_en": "Amount", "type": "number", "required": False},
        ),
        ("custom_event_workflow",),
    ),
)

INDUSTRY_SECTOR_MAP: dict[str, IndustrySectorDef] = {s.sector_code: s for s in INDUSTRY_SECTORS}


def serialize_sector(sector: IndustrySectorDef) -> dict[str, Any]:
    return {
        "sector_code": sector.sector_code,
        "name_fr": sector.name_fr,
        "name_en": sector.name_en,
        "icon": sector.icon,
        "recommended_modules": list(sector.recommended_modules),
        "default_event_types": list(sector.default_event_types),
        "kpi_definitions": list(sector.kpi_definitions),
        "operational_fields": list(sector.operational_fields),
        "workflow_templates": list(sector.workflow_templates),
    }


_ENGINE_ALIASES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("coiff", "barber", "hair", "salon$"), "hair_barbershop"),
    (("ecommerce", "e commerce", "shopify", "woocommerce", "online$"), "ecommerce"),
)


def resolve_sector_from_text(label: str | None) -> IndustrySectorDef:
    """Map any stored sector value to an engine sector on word boundaries.

    Matching goes through the canonical company taxonomy, so short tokens such
    as "it" never match inside words like "fitness" or "hospitality".
    """
    from shared.company_sectors import alias_matches, company_sector, normalize_sector_text, resolve_company_sector_code

    raw = (label or "").strip().lower()
    if raw in INDUSTRY_SECTOR_MAP:
        return INDUSTRY_SECTOR_MAP[raw]
    normalized = normalize_sector_text(label)
    for aliases, code in _ENGINE_ALIASES:
        if any(alias_matches(alias, normalized) for alias in aliases):
            return INDUSTRY_SECTOR_MAP[code]
    code, _method = resolve_company_sector_code(label)
    return INDUSTRY_SECTOR_MAP[company_sector(code).engine_sector]
