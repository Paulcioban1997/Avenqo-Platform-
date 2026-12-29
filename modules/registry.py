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
    BusinessModuleDefinition("retail", "Commerce", "Retail sales, products and customer intelligence.", ModuleAvailability.AVAILABLE, "commerce"),
    BusinessModuleDefinition("crm", "CRM", "Customer relationship intelligence and actions.", ModuleAvailability.AVAILABLE, "customer"),
    BusinessModuleDefinition("marketing", "Marketing", "Campaign copy generated from your authorized business context.", ModuleAvailability.AVAILABLE, "growth"),
    BusinessModuleDefinition("appointments", "Appointments", "Standalone booking product. Scheduling is available today inside CRM.", ModuleAvailability.COMING_SOON, "operations"),
    BusinessModuleDefinition("accounting", "Finance", "Accounting, ledger, taxes and financial intelligence.", ModuleAvailability.AVAILABLE, "finance"),
    BusinessModuleDefinition("procurement", "Procurement", "Suppliers, purchase orders, goods receipts and reorder alerts.", ModuleAvailability.AVAILABLE, "operations"),
    BusinessModuleDefinition("projects", "Projects", "Projects, tasks, timelines, time tracking and budget control.", ModuleAvailability.AVAILABLE, "operations"),
    BusinessModuleDefinition("manufacturing", "Manufacturing", "Bills of materials, work orders, production output and quality checks.", ModuleAvailability.AVAILABLE, "operations"),
    BusinessModuleDefinition("ocr", "Documents", "Secure upload, text extraction, classification and export.", ModuleAvailability.AVAILABLE, "documents"),
    BusinessModuleDefinition("hr", "Human Resources", "Team hierarchy, job profiles, skills, leave and coaching.", ModuleAvailability.AVAILABLE, "people"),
    BusinessModuleDefinition("voice", "Customer Service", "Voice interaction and customer support automation.", ModuleAvailability.AVAILABLE, "communication", premium=True, credit_multiplier=2.0),
    BusinessModuleDefinition("media", "Content Creation", "Legacy module retired from public 11-module commercial catalog.", ModuleAvailability.UNAVAILABLE, "content", premium=True, credit_multiplier=2.0),
    BusinessModuleDefinition("legal", "Legal", "Legacy module retired from public 11-module commercial catalog.", ModuleAvailability.UNAVAILABLE, "legal"),
    BusinessModuleDefinition("workflow", "Workflow Automation", "Internal engine integrated transversally (retired from billable catalog).", ModuleAvailability.UNAVAILABLE, "operations"),
    BusinessModuleDefinition("ai_agents", "AI Agents", "Transversal Avenqo AI capability (not a separate billable module).", ModuleAvailability.UNAVAILABLE, "automation"),
    BusinessModuleDefinition("trading", "Trading", "Optional module. Public market data and study tools. No brokerage and no buy or sell advice.", ModuleAvailability.AVAILABLE, "markets"),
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