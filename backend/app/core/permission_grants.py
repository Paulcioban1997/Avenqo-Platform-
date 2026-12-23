"""Permissions figées par invitation.

Un titre propose un accès limité. Il ne donne jamais l'administration
complète. Les droits enregistrés sur le compte remplacent ceux du rôle.
Un compte sans liste enregistrée conserve les droits de son rôle, pour
que les propriétaires déjà en place ne perdent rien.
"""

from __future__ import annotations

import json

from backend.app.core.permissions import permissions_for
from backend.app.models.base import UserRole

_OFFICE = ("tasks:own",)
_AGENDA = ("crm:appointments:read", "crm:appointments:write", "tasks:own")
_FRONT_DESK = ("crm:appointments:read", "crm:appointments:write", "tasks:own")
_SALES = ("crm:clients:read", "crm:appointments:read", "tasks:own")
_BOOKS = ("accounting:read", "accounting:write", "tasks:own")
_BOOKS_READ = ("accounting:read", "tasks:own")
_MARKETING = ("marketing:read", "marketing:connect", "tasks:own")
_STOCK = ("retail:read", "tasks:own")

_FIELD_OPERATIONS = ("tasks:own", "live:read", "live:write_ops")

_BY_TITLE: dict[str, tuple[str, ...]] = {
    "adjoint administratif": _AGENDA,
    "administrative assistant": _AGENDA,
    "adjoint de direction": _AGENDA,
    "adjoint à la direction": _AGENDA,
    "executive assistant": _AGENDA,
    "deputy director": _AGENDA,
    "réceptionniste": _FRONT_DESK,
    "receptionist": ("crm:appointments:read", "crm:appointments:write", "tasks:own"),
    "comptable": _BOOKS,
    "bookkeeper": _BOOKS,
    "chef comptable": _BOOKS,
    "chief accountant": _BOOKS,
    "directeur financier": _BOOKS,
    "chief financial officer": _BOOKS,
    "préposé à la facturation": _BOOKS_READ,
    "billing clerk": _BOOKS_READ,
    "responsable de la paie": _BOOKS_READ,
    "payroll lead": _BOOKS_READ,
    "contrôleur de gestion": _BOOKS_READ,
    "management controller": _BOOKS_READ,
    "auditeur interne": _BOOKS_READ,
    "internal auditor": _BOOKS_READ,
    "responsable marketing": _MARKETING,
    "marketing lead": _MARKETING,
    "directeur marketing": _MARKETING,
    "marketing director": _MARKETING,
    "conseiller aux ventes": _SALES,
    "sales advisor": _SALES,
    "responsable des ventes": _SALES,
    "sales lead": _SALES,
    "représentant commercial": _SALES,
    "sales representative": _SALES,
    "chargé de grands comptes": _SALES,
    "key account manager": _SALES,
    "technicien de service": _FIELD_OPERATIONS,
    "chauffeur": _FIELD_OPERATIONS,
    "driver": _FIELD_OPERATIONS,
    "field operator": _FIELD_OPERATIONS,
    "opérateur terrain": _FIELD_OPERATIONS,
    "service technician": _FIELD_OPERATIONS,
    "technicien": _OFFICE,
    "technician": _OFFICE,
    "spécialiste au soutien": _OFFICE,
    "support specialist": _OFFICE,
    "magasinier": _STOCK,
    "warehouse clerk": _STOCK,
    "vice-président": ("tasks:own", "data:read"),
    "vice president": ("tasks:own", "data:read"),
    "membre du conseil, lecture seule": ("data:read", "tasks:own"),
    "board member, read only": ("data:read", "tasks:own"),
}

_JOB_TASKS: dict[str, tuple[str, ...]] = {
    "adjoint administratif": (
        "Tenir l'agenda et les suivis du bureau",
        "Préparer les documents demandés par la direction",
        "Classer les dossiers du service",
    ),
    "administrative assistant": (
        "Keep the office agenda and follow-ups",
        "Prepare the documents requested by management",
    ),
    "réceptionniste": (
        "Accueillir les rendez-vous du jour",
        "Confirmer les horaires autorisés",
    ),
    "receptionist": (
        "Welcome today's appointments",
        "Confirm the authorized schedule",
    ),
    "comptable": (
        "Vérifier les factures ouvertes",
        "Saisir les écritures du jour",
    ),
    "bookkeeper": (
        "Review the open invoices",
        "Record today's entries",
    ),
    "technicien de service": (
        "Traiter les tâches qui vous sont assignées",
    ),
    "service technician": (
        "Work on the tasks assigned to you",
    ),
}


# Stored FR/EN invitation titles from the international occupation registry.
# Access follows the registry post, not a free-text title alone.
_REGISTRY_ACCESS: dict[str, UserRole] = {
    "adjoint à la direction": UserRole.ADMIN,
    "deputy director": UserRole.ADMIN,
    "responsable des opérations": UserRole.MANAGER,
    "operations lead": UserRole.MANAGER,
    "responsable des ventes": UserRole.MANAGER,
    "sales lead": UserRole.MANAGER,
    "comptable": UserRole.ANALYST,
    "bookkeeper": UserRole.ANALYST,
    "conseiller aux ventes": UserRole.USER,
    "sales advisor": UserRole.USER,
    "responsable du service à la clientèle": UserRole.MANAGER,
    "customer service lead": UserRole.MANAGER,
    "réceptionniste": UserRole.USER,
    "receptionist": UserRole.USER,
    "technicien de service": UserRole.USER,
    "service technician": UserRole.USER,
    "responsable marketing": UserRole.MANAGER,
    "marketing lead": UserRole.MANAGER,
    "magasinier": UserRole.USER,
    "warehouse clerk": UserRole.USER,
    "superviseur d'équipe": UserRole.MANAGER,
    "team supervisor": UserRole.MANAGER,
    "adjoint administratif": UserRole.USER,
    "administrative assistant": UserRole.USER,
    "responsable d'atelier": UserRole.MANAGER,
    "shop supervisor": UserRole.MANAGER,
    "préposé à la facturation": UserRole.ANALYST,
    "billing clerk": UserRole.ANALYST,
    "directeur général adjoint": UserRole.ADMIN,
    "deputy general manager": UserRole.ADMIN,
    "directeur des ventes": UserRole.MANAGER,
    "sales director": UserRole.MANAGER,
    "directeur des opérations": UserRole.MANAGER,
    "operations director": UserRole.MANAGER,
    "chef comptable": UserRole.MANAGER,
    "chief accountant": UserRole.MANAGER,
    "responsable des ressources humaines": UserRole.ADMIN,
    "human resources lead": UserRole.ADMIN,
    "responsable des technologies": UserRole.ADMIN,
    "technology lead": UserRole.ADMIN,
    "chef de produit": UserRole.MANAGER,
    "product manager": UserRole.MANAGER,
    "acheteur": UserRole.ANALYST,
    "buyer": UserRole.ANALYST,
    "représentant commercial": UserRole.USER,
    "sales representative": UserRole.USER,
    "analyste d'affaires": UserRole.ANALYST,
    "business analyst": UserRole.ANALYST,
    "coordonnateur de projet": UserRole.MANAGER,
    "project coordinator": UserRole.MANAGER,
    "responsable de la paie": UserRole.ANALYST,
    "payroll lead": UserRole.ANALYST,
    "adjoint de direction": UserRole.USER,
    "executive assistant": UserRole.USER,
    "superviseur de production": UserRole.MANAGER,
    "production supervisor": UserRole.MANAGER,
    "responsable logistique": UserRole.MANAGER,
    "logistics lead": UserRole.MANAGER,
    "responsable qualité": UserRole.ANALYST,
    "quality lead": UserRole.ANALYST,
    "vice-président": UserRole.ADMIN,
    "vice president": UserRole.ADMIN,
    "directeur financier": UserRole.ADMIN,
    "chief financial officer": UserRole.ADMIN,
    "directeur des ressources humaines": UserRole.ADMIN,
    "human resources director": UserRole.ADMIN,
    "directeur des systèmes d'information": UserRole.ADMIN,
    "chief information officer": UserRole.ADMIN,
    "directeur commercial": UserRole.MANAGER,
    "commercial director": UserRole.MANAGER,
    "directeur marketing": UserRole.MANAGER,
    "marketing director": UserRole.MANAGER,
    "directeur juridique": UserRole.ANALYST,
    "general counsel": UserRole.ANALYST,
    "chef de département": UserRole.MANAGER,
    "department head": UserRole.MANAGER,
    "gestionnaire d'équipe": UserRole.MANAGER,
    "team manager": UserRole.MANAGER,
    "contrôleur de gestion": UserRole.ANALYST,
    "management controller": UserRole.ANALYST,
    "auditeur interne": UserRole.VIEWER,
    "internal auditor": UserRole.VIEWER,
    "responsable conformité": UserRole.ANALYST,
    "compliance lead": UserRole.ANALYST,
    "chargé de grands comptes": UserRole.USER,
    "key account manager": UserRole.USER,
    "spécialiste au soutien": UserRole.USER,
    "support specialist": UserRole.USER,
    "membre du conseil, lecture seule": UserRole.VIEWER,
    "board member, read only": UserRole.VIEWER,
    "directeur de l'approvisionnement": UserRole.MANAGER,
    "procurement director": UserRole.MANAGER,
    "responsable de la sécurité de l'information": UserRole.ANALYST,
    "information security lead": UserRole.ANALYST,
}


def registry_role_for_title(job_title: str) -> UserRole | None:
    """Return the registry access for a stored occupation title, if known."""

    return _REGISTRY_ACCESS.get(job_title.strip().casefold())


def _functional_grants(job_title: str) -> tuple[str, ...]:
    key = job_title.strip().casefold()
    preset = _BY_TITLE.get(key)
    if preset is not None:
        return preset
    if any(word in key for word in ("comptable", "finance", "paie", "facturation")):
        return _BOOKS_READ
    if "marketing" in key:
        return ("marketing:read", "tasks:own")
    if "réception" in key or "reception" in key:
        return _FRONT_DESK
    if any(word in key for word in ("vente", "commercial", "sales")):
        return _SALES
    if any(word in key for word in ("magasin", "entrepôt", "warehouse")):
        return _STOCK
    return _OFFICE


_ACCESS_GRANTS: dict[UserRole, tuple[str, ...]] = {
    UserRole.ADMIN: ("users:manage", "modules:manage", "data:read", "data:manage", "ai:use"),
    UserRole.MANAGER: (
        "data:read",
        "crm:clients:read",
        "crm:clients:write",
        "crm:appointments:read",
        "crm:appointments:write",
        "live:read",
        "live:write_ops",
        "ai:use",
        "tasks:own",
    ),
    UserRole.ANALYST: ("data:read", "ai:use", "live:read", "tasks:own"),
    UserRole.VIEWER: ("data:read", "live:read", "tasks:own"),
}


def grants_for_responsibility(job_title: str, role: UserRole | str) -> tuple[str, ...]:
    """Le poste ouvre ses tâches, jamais tout l'espace de l'entreprise.

    Registry posts add the access attached to that post. A free-text title
    keeps the functional preset and does not inherit a caller role.
    Company and billing administration stay with the owner.
    """

    functional = _functional_grants(job_title)
    access_role = registry_role_for_title(job_title)
    extras = _ACCESS_GRANTS.get(access_role, ()) if access_role is not None else ()
    merged: list[str] = []
    for item in (*functional, *extras):
        if item not in merged and item not in {"company:manage", "billing:manage"}:
            merged.append(item)
    return tuple(merged)


def tasks_for_responsibility(job_title: str) -> tuple[str, ...]:
    """Tâches concrètes du poste. Un titre inconnu n'en invente pas."""

    return _JOB_TASKS.get(job_title.strip().casefold(), ())


def cap_grants(requested: tuple[str, ...] | list[str], actor_permissions: tuple[str, ...] | set[str]) -> tuple[str, ...]:
    """Retire tout droit que l'auteur de l'invitation ne possède pas lui-même."""

    allowed = set(actor_permissions)
    return tuple(item for item in requested if item in allowed)


def encode_grants(grants: tuple[str, ...] | list[str]) -> str:
    return json.dumps(list(grants), ensure_ascii=False)


def decode_grants(raw: str | None) -> tuple[str, ...] | None:
    if raw is None or not str(raw).strip():
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, list):
        return None
    return tuple(str(item) for item in data if isinstance(item, str))


def effective_permissions(user: object) -> tuple[str, ...]:
    """Droits réellement appliqués. Une liste vide enregistrée n'accorde rien."""

    from backend.app.core.platform_privacy import is_platform_operator
    if is_platform_operator(user):
        return ()
    stored = decode_grants(getattr(user, "permission_grants", None))
    if stored is None:
        role = getattr(user, "role", None)
        return permissions_for(role) if role is not None else ()
    return stored
