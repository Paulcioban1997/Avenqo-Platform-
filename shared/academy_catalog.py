"""AVENQO Academy & Contextual AI Guide Catalog (no 12th ERP module; included in all 3 plans)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

ACADEMY_VERSION = "2026.12"
LAST_UPDATED = "2026-12-30"


@dataclass(frozen=True, slots=True)
class AcademyGuide:
    slug: str
    title_fr: str
    title_en: str
    summary_fr: str
    summary_en: str
    target_route: str
    category: str
    steps_fr: tuple[str, ...]
    steps_en: tuple[str, ...]
    applicable_modules: tuple[str, ...] = ()
    status: str = "operational"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["steps_fr"] = list(self.steps_fr)
        d["steps_en"] = list(self.steps_en)
        d["applicable_modules"] = list(self.applicable_modules)
        d["version"] = ACADEMY_VERSION
        d["updated_at"] = LAST_UPDATED
        return d


ACADEMY_GUIDES: tuple[AcademyGuide, ...] = (
    AcademyGuide("premiers-pas", "Premiers pas avec AVENQO", "Getting started with AVENQO", "Comprendre votre espace, votre tableau de bord et votre essai gratuit de 7 jours.", "Understand your workspace, dashboard and 7-day free trial.", "/dashboard", "basics", ("Vérifiez votre adresse courriel.", "Consultez et signez vos contrats applicables.", "Explorez votre tableau de bord adapté à votre secteur."), ("Verify your email address.", "Review and sign applicable agreements.", "Explore your sector-adapted dashboard.")),
    AcademyGuide("navigation", "Navigation générale", "General navigation", "Maîtrisez la barre latérale, la recherche rapide Ctrl+K et la sélection de langue/devise.", "Master the sidebar, Ctrl+K quick search and language/currency selector.", "/home", "basics", ("Utilisez Ctrl+K pour trouver un client ou une page.", "Changez de langue ou de thème en haut à droite.", "Ouvrez l'Assistant IA à tout moment."), ("Use Ctrl+K to find a customer or page.", "Switch language or theme top-right.", "Open the AI Assistant anytime.")),
    AcademyGuide("configuration-entreprise", "Configuration de l'entreprise", "Company configuration", "Mettez à jour votre profil légal, vos établissements, vos préférences et vos équipes.", "Update legal profile, sites, preferences and teams.", "/settings", "basics", ("Ouvrez Paramètres.", "Modifiez votre logo et vos informations légales.", "Enregistrez vos changements."), ("Open Settings.", "Update logo and legal profile.", "Save changes.")),
    AcademyGuide("connexions", "Connexion des fournisseurs", "Connecting providers", "Reliez vos systèmes POS, e-commerce, comptabilité ou télématique en lecture seule.", "Connect POS, e-commerce, accounting or telematics systems in read-only mode.", "/connections", "data", ("Choisissez un connecteur compatible avec votre secteur.", "Autorisez la connexion sécurisée (OAuth ou clé API).", "Surveillez la synchronisation dans Connexions."), ("Pick a connector matching your sector.", "Authorize secure connection (OAuth or API key).", "Monitor sync inside Connections.")),
    AcademyGuide("import-donnees", "Importation CSV, Excel, PDF et JSON", "CSV, Excel, PDF & JSON import", "Importez vos fichiers en streaming avec isolation multi-tenant.", "Stream-import files with multi-tenant isolation.", "/data", "data", ("Déposez votre fichier.", "Confirmez la devise et les colonnes.", "Validez l'importation et consultez les KPI."), ("Drop your file.", "Confirm currency and columns.", "Approve import and view KPIs.")),
    AcademyGuide("modules-erp", "Les 11 modules ERP d'AVENQO", "AVENQO's 11 ERP modules", "Commerce, CRM, Finance, Marketing, Documents, RH, Service client, Approvisionnement, Projets, Fabrication et Trading.", "Retail, CRM, Finance, Marketing, Documents, HR, Support, Procurement, Projects, Manufacturing and Trading.", "/modules", "modules", ("Activez uniquement les modules inclus dans votre forfait.", "Accédez aux modules depuis la barre latérale.", "Gérez les droits d'accès par employé."), ("Enable modules included in your plan.", "Access modules from the sidebar.", "Manage per-employee permissions.")),
    AcademyGuide("global-intelligence", "Global Intelligence & Globe 3D", "Global Intelligence & 3D Globe", "Visualisez vos transactions, paiements et livraisons sur le globe 3D et en vue satellite 2D/3D.", "Visualize transactions, payments and deliveries on the 3D globe and 2D/3D satellite view.", "/dashboard?mode=global", "intelligence", ("Basculez entre Historique et Temps réel.", "Cliquez sur une ville ou un pays pour zoomer.", "Passez en vue satellite urbaine."), ("Switch between History and Live.", "Click a city or country to zoom in.", "Open urban satellite view.")),
    AcademyGuide("donnees-historiques-live", "Données historiques et temps réel", "Historical and real-time data", "Distinguez clairement les archives vérifiées des événements en direct.", "Clearly distinguish verified archives from live events.", "/dashboard", "intelligence", ("Sélectionnez votre source active.", "Choisissez la période.", "Ne confondez jamais simulation et données réelles."), ("Select active source.", "Pick date range.", "Never mix simulations with live data.")),
    AcademyGuide("transactions-recus", "Transactions, factures et reçus", "Transactions, invoices & receipts", "Consultez et téléchargez vos reçus A4, 58 mm et 80 mm en marque blanche.", "View and download white-label A4, 58 mm and 80 mm receipts.", "/transactions", "finance", ("Filtrez par source ou statut.", "Ouvrez le panneau latéral du reçu.", "Téléchargez le PDF."), ("Filter by source or status.", "Open receipt side panel.", "Download PDF."), ("accounting",)),
    AcademyGuide("equipe-permissions", "Employés, rôles et permissions", "Employees, roles & permissions", "Invitez vos employés sans plafond commercial et définissez leurs accès précis.", "Invite unlimited employees and define exact server-side permissions.", "/team", "hr", ("Cliquez sur Inviter un employé.", "Choisissez son poste et son département.", "Le courriel d'invitation est envoyé automatiquement."), ("Click Invite employee.", "Pick job title and department.", "Invitation email is sent automatically."), ("hr",)),
    AcademyGuide("agents-ia", "Utilisation des agents IA", "Using AI agents", "Exploitez l'Assistant IA et les agents autonomes supervisés sans jamais perdre le contrôle humain.", "Use the AI Assistant and supervised autonomous agents with human approval gates.", "/agents", "ai", ("Posez votre question métier.", "Vérifiez les chiffres cités.", "Approuvez explicitement toute action sensible."), ("Ask your business question.", "Verify cited figures.", "Explicitly approve sensitive actions.")),
    AcademyGuide("abonnements-credits", "Abonnements, essai 7 j et crédits IA", "Plans, 7-day trial & AI credits", "Aucun prélèvement automatique à la fin de l'essai sans confirmation explicite.", "No automatic charge at trial end without explicit confirmation.", "/billing", "billing", ("Suivez votre compte à rebours d'essai.", "Confirmez ou refusez la poursuite avant expiration.", "Téléchargez vos factures Stripe."), ("Track your trial countdown.", "Confirm or decline continuation before expiry.", "Download Stripe invoices.")),
    AcademyGuide("securite-confidentialite", "Sécurité et confidentialité (Loi 25)", "Security & privacy (Law 25)", "Isolation PostgreSQL FORCE RLS, chiffrement TLS, RBAC serveur et centre de confiance.", "PostgreSQL FORCE RLS isolation, TLS encryption, server RBAC and Trust Center.", "/trust", "trust", ("Consultez nos sous-traitants et politiques.", "Gérez vos consentements.", "Signalez tout incident via nos contacts dédiés."), ("Review subprocessors and policies.", "Manage consents.", "Report incidents via dedicated contacts.")),
    AcademyGuide("export-suppression", "Exportation et suppression des données", "Data export & deletion", "Exportez vos fichiers et enregistrements avant toute fermeture de compte.", "Export files and records before any account closure.", "/data", "trust", ("Ouvrez Documents & Données.", "Lancez l'exportation complète.", "Demandez la suppression dans Paramètres si nécessaire."), ("Open Documents & Data.", "Start full export.", "Request deletion inside Settings if needed.")),
    AcademyGuide("contrats-signatures", "Contrats et signature électronique OTP", "Contracts & OTP e-signature", "Consultez, téléchargez et signez NDA, MSA, DPA et Licence privée avec code OTP.", "Review, download and sign NDA, MSA, DPA and Private License with OTP code.", "/settings/contracts", "trust", ("Vérifiez le profil juridique prérempli.", "Demandez votre code OTP par courriel.", "Saisissez le code puis signez chaque document."), ("Check prefilled legal profile.", "Request OTP code by email.", "Enter code and sign each document.")),
    AcademyGuide("depannage", "Résolution des problèmes courants", "Troubleshooting common issues", "Courriel OTP manquant, reconnexion d'un fournisseur ou export PDF.", "Missing OTP email, provider reconnect or PDF export.", "/docs", "basics", ("Vérifiez vos courriels indésirables.", "Utilisez le renvoi sécurisé après 60 secondes.", "Contactez info@avenqo.ca si besoin."), ("Check spam folder.", "Use safe resend after 60 seconds.", "Contact info@avenqo.ca if needed.")),
)

ROLE_TOURS: dict[str, dict[str, Any]] = {
    "owner": {"title_fr": "Parcours Propriétaire", "title_en": "Owner Tour", "steps": [{"target": "/dashboard", "title_fr": "Tableau de bord", "title_en": "Dashboard", "body_fr": "Pilotez vos ventes, indicateurs et alertes en temps réel."}, {"target": "/connections", "title_fr": "Connexions", "title_en": "Connections", "body_fr": "Connectez vos systèmes recommandés pour votre secteur."}, {"target": "/team", "title_fr": "Équipe", "title_en": "Team", "body_fr": "Invitez vos employés sans plafond commercial."}, {"target": "/billing", "title_fr": "Facturation", "title_en": "Billing", "body_fr": "Suivez votre essai gratuit (zéro prélèvement automatique)."}, {"target": "/trust", "title_fr": "Confiance & Contrats", "title_en": "Trust & Contracts", "body_fr": "Consultez vos contrats signés et la politique Loi 25."}]},
    "director": {"title_fr": "Parcours Directeur", "title_en": "Director Tour", "steps": [{"target": "/dashboard", "title_fr": "KPI & Opérations", "title_en": "KPIs & Ops", "body_fr": "Suivez la performance globale et par établissement."}, {"target": "/dashboard?mode=global", "title_fr": "Global Intelligence", "title_en": "Global Intelligence", "body_fr": "Explorez vos sites et flux géographiques."}]},
    "accountant": {"title_fr": "Parcours Comptable", "title_en": "Accountant Tour", "steps": [{"target": "/accounting", "title_fr": "Vue d'ensemble Finance", "title_en": "Finance Overview", "body_fr": "Consultez revenus, dépenses et trésorerie disponible."}, {"target": "/transactions", "title_fr": "Ventes & Factures", "title_en": "Sales & Invoices", "body_fr": "Téléchargez vos reçus et rapprochements."}, {"target": "/data", "title_fr": "Exports", "title_en": "Exports", "body_fr": "Exportez vos écritures vers QuickBooks ou Excel."}]},
    "dispatcher": {"title_fr": "Parcours Répartiteur Transport", "title_en": "Dispatcher Tour", "steps": [{"target": "/sector/transport/dispatch", "title_fr": "Centre de répartition", "title_en": "Dispatch Center", "body_fr": "Suivez livraisons, chauffeurs et retards."}, {"target": "/connections", "title_fr": "Télématique (ISAAC, Geotab, Samsara)", "title_en": "Telematics", "body_fr": "Connectez vos équipements selon la disponibilité API."}, {"target": "/dashboard?mode=global", "title_fr": "Globe & Satellite", "title_en": "Globe & Satellite", "body_fr": "Visualisez vos trajets et régions."}]},
    "driver": {"title_fr": "Parcours Chauffeur", "title_en": "Driver Tour", "steps": [{"target": "/sector/transport/driver", "title_fr": "Mes missions", "title_en": "My missions", "body_fr": "Consultez uniquement vos trajets et documents autorisés."}]},
    "server": {"title_fr": "Parcours Serveur / POS", "title_en": "Server / POS Tour", "steps": [{"target": "/restaurant", "title_fr": "Espace Restaurant", "title_en": "Restaurant Workspace", "body_fr": "Consultez commandes et reçus autorisés."}]},
    "cashier": {"title_fr": "Parcours Caissier", "title_en": "Cashier Tour", "steps": [{"target": "/transactions", "title_fr": "Transactions & Reçus", "title_en": "Transactions & Receipts", "body_fr": "Consultez les paiements et reçus thermiques 58/80 mm."}]},
    "receptionist": {"title_fr": "Parcours Réceptionniste", "title_en": "Receptionist Tour", "steps": [{"target": "/crm", "title_fr": "Clients & Rendez-vous", "title_en": "Clients & Bookings", "body_fr": "Enregistrez un client et gérez les rendez-vous."}]},
    "clinic": {"title_fr": "Parcours Clinique / Dentaire", "title_en": "Clinic Admin Tour", "steps": [{"target": "/crm", "title_fr": "Rendez-vous", "title_en": "Appointments", "body_fr": "Organisez l'agenda administratif sans données cliniques non autorisées."}, {"target": "/data", "title_fr": "Documents autorisés", "title_en": "Authorized docs", "body_fr": "Consultez vos documents protégés."}]},
    "mechanic": {"title_fr": "Parcours Mécanicien / Atelier", "title_en": "Mechanic Tour", "steps": [{"target": "/crm", "title_fr": "Interventions", "title_en": "Work orders", "body_fr": "Suivez les rendez-vous atelier et véhicules."}]},
    "technician": {"title_fr": "Parcours Technicien", "title_en": "Technician Tour", "steps": [{"target": "/my-day", "title_fr": "Ma journée", "title_en": "My Day", "body_fr": "Consultez vos tâches quotidiennes assignées."}]},
    "hr": {"title_fr": "Parcours Responsable RH", "title_en": "HR Manager Tour", "steps": [{"target": "/hr", "title_fr": "Ressources humaines", "title_en": "Human Resources", "body_fr": "Gérez dossiers, compétences et congés."}, {"target": "/team", "title_fr": "Invitations & Rôles", "title_en": "Invitations & Roles", "body_fr": "Attribuez des permissions minimales par poste."}]},
    "marketing": {"title_fr": "Parcours Marketing", "title_en": "Marketing Tour", "steps": [{"target": "/marketing", "title_fr": "Campagnes", "title_en": "Campaigns", "body_fr": "Suivez Google Ads, Meta Ads et conversions."}]},
}

PRACTICE_EXERCISES: tuple[dict[str, str], ...] = (
    {"id": "sim-booking", "title_fr": "Simuler un rendez-vous (données fictives)", "title_en": "Simulate an appointment (demo data)", "route": "/crm", "badge": "SIMULATION"},
    {"id": "sim-invoice", "title_fr": "Comprendre une facture (données fictives)", "title_en": "Understand an invoice (demo data)", "route": "/transactions", "badge": "SIMULATION"},
    {"id": "sim-delivery", "title_fr": "Explorer une livraison sur le globe (données fictives)", "title_en": "Explore a delivery on the globe (demo data)", "route": "/dashboard?mode=global", "badge": "SIMULATION"},
    {"id": "sim-import", "title_fr": "Découvrir l'importation CSV/Excel", "title_en": "Explore CSV/Excel import", "route": "/data", "badge": "SIMULATION"},
)


def resolve_contextual_guide(page_path: str, question: str) -> dict[str, Any]:
    """Deterministic zero-AI-credit contextual help lookup using ONLY verified AVENQO routes."""
    q = (question or "").lower()
    p = (page_path or "").lower()
    if any(k in q for k in ("otp", "contrat", "nda", "sign")):
        g = next(x for x in ACADEMY_GUIDES if x.slug == "contrats-signatures")
    elif any(k in q for k in ("quickbooks", "export", "écrit", "comptab", "facture", "reçu", "recu")):
        g = next(x for x in ACADEMY_GUIDES if x.slug == "transactions-recus")
    elif any(k in q for k in ("isaac", "geotab", "samsara", "square", "connect")):
        g = next(x for x in ACADEMY_GUIDES if x.slug == "connexions")
    elif any(k in q for k in ("employ", "invit", "rôle", "role", "permis")):
        g = next(x for x in ACADEMY_GUIDES if x.slug == "equipe-permissions")
    elif any(k in q for k in ("globe", "satellite", "livraison", "carte")):
        g = next(x for x in ACADEMY_GUIDES if x.slug == "global-intelligence")
    elif any(k in q for k in ("essai", "abonn", "prix", "paiement", "carte", "crédit")):
        g = next(x for x in ACADEMY_GUIDES if x.slug == "abonnements-credits")
    elif any(k in q for k in ("import", "csv", "excel", "pdf")):
        g = next(x for x in ACADEMY_GUIDES if x.slug == "import-donnees")
    elif "/billing" in p:
        g = next(x for x in ACADEMY_GUIDES if x.slug == "abonnements-credits")
    elif "/connect" in p:
        g = next(x for x in ACADEMY_GUIDES if x.slug == "connexions")
    elif "/contract" in p:
        g = next(x for x in ACADEMY_GUIDES if x.slug == "contrats-signatures")
    else:
        g = ACADEMY_GUIDES[0]
    return {
        "mode": "deterministic_guide_zero_credits",
        "credits_consumed": 0,
        "guide": g.to_dict(),
        "suggested_route": g.target_route,
    }
