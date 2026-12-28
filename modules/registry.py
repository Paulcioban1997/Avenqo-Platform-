"""Central registry of optional Avenqo business modules."""

from dataclasses import dataclass
from enum import StrEnum


RETAIL_MODULE_CODE = "retail"


class ModuleAvailability(StrEnum):
    AVAILABLE = "available"
    COMING_SOON = "coming_soon"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class BusinessModuleDefinition:
    key: str
    display_name: str
    description: str
    availability: ModuleAvailability
    category: str
    premium: bool = False
    credit_multiplier: float = 1.0
    included: bool = False

    @property
    def is_available(self) -> bool:
        return self.availability == ModuleAvailability.AVAILABLE


BUSINESS_MODULE_REGISTRY: tuple[BusinessModuleDefinition, ...] = (
    BusinessModuleDefinition("retail", "Sales & Commerce", "Retail sales, products and customer intelligence.", ModuleAvailability.AVAILABLE, "commerce"),
    BusinessModuleDefinition("crm", "Customers & Appointments", "Customer relationship intelligence and actions.", ModuleAvailability.AVAILABLE, "customer"),
    BusinessModuleDefinition("marketing", "Marketing", "Campaign copy generated from your authorized business context.", ModuleAvailability.AVAILABLE, "growth"),
    BusinessModuleDefinition("appointments", "Appointments AI", "Standalone booking product. Scheduling is available today inside Customers & Appointments.", ModuleAvailability.COMING_SOON, "operations"),
    BusinessModuleDefinition("accounting", "Accounting", "Accounting workflow intelligence.", ModuleAvailability.AVAILABLE, "finance"),
    BusinessModuleDefinition("ocr", "Documents", "Secure upload, text extraction, classification and export.", ModuleAvailability.AVAILABLE, "documents"),
    BusinessModuleDefinition("hr", "Human Resources", "Gestion de la hiérarchie d'équipe, SOPs métiers, compétences, congés et coaching vocal.", ModuleAvailability.AVAILABLE, "people"),
    BusinessModuleDefinition("voice", "Voice Assistant", "Voice interaction automation.", ModuleAvailability.AVAILABLE, "communication", premium=True, credit_multiplier=2.0),
    BusinessModuleDefinition("media", "Content Creation", "Authorized text generation with credit tracking and history.", ModuleAvailability.AVAILABLE, "content", premium=True, credit_multiplier=2.0),
    BusinessModuleDefinition("legal", "Legal", "Document analysis with explicit non-advice limits.", ModuleAvailability.AVAILABLE, "legal"),
    BusinessModuleDefinition("workflow", "Workflow Automation", "Internal engine integrated transversally (retired from billable catalog).", ModuleAvailability.UNAVAILABLE, "operations"),
    BusinessModuleDefinition("ai_agents", "AI Agents", "Transversal Avenqo AI capability (not a separate billable module).", ModuleAvailability.UNAVAILABLE, "automation"),
    BusinessModuleDefinition("trading", "Financial Markets", "Optional module. Public crypto prices from Binance and Coinbase. No brokerage and no buy or sell advice.", ModuleAvailability.AVAILABLE, "markets"),
)

BUSINESS_MODULES_BY_KEY = {module.key: module for module in BUSINESS_MODULE_REGISTRY}


def get_business_module(key: str) -> BusinessModuleDefinition | None:
    return BUSINESS_MODULES_BY_KEY.get(key)


__all__ = [
    "BUSINESS_MODULE_REGISTRY",
    "BUSINESS_MODULES_BY_KEY",
    "BusinessModuleDefinition",
    "ModuleAvailability",
    "get_business_module",
]