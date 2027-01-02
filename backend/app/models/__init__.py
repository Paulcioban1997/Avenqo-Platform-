from backend.app.models.academy import UserAcademyProgress
from backend.app.models.pos_connector import (
    PosConnection,
    PosLocation,
    PosOrder,
    PosPayment,
    PosStaffMapping,
    PosSyncLog,
)
from backend.app.models.erp_modules import (
    ErpAgentApproval,
    ErpAgentAuditLog,
    ErpAgentPolicy,
    ErpBom,
    ErpBomComponent,
    ErpGoodsReceipt,
    ErpProject,
    ErpProjectTask,
    ErpProjectTimeEntry,
    ErpPurchaseOrder,
    ErpPurchaseOrderLine,
    ErpQualityCheck,
    ErpSupplier,
    ErpWorkOrder,
)
from backend.app.models.commercial_documents import (
    CommercialSale,
    CommercialSalePayment,
    CompanyVaultDocument,
)
from backend.app.models.workforce_v2 import HrSkillAssessment, WorkforceTask
from backend.app.models.company_contract import CompanyContract, ContractLifecycleStatus, ContractExecutionPartyState
from backend.app.models.contract_signing_challenge import ContractSigningChallenge
from backend.app.models.company_legal_profile import CompanyLegalProfile
from backend.app.models.account_token import AccountToken
from backend.app.models.accounting import AccountingInvoice, AccountingTransaction
from backend.app.models.finance_journal import FinanceBankReview, FinanceJournalAccount, FinanceJournalEntry, FinanceJournalLine, FinanceJournalPeriod
from backend.app.models.live_intelligence import (
    CompanySectorEvidence,
    LiveAlertRule,
    LiveBusinessEvent,
    LiveDataSource,
    LiveEventDeadLetter,
    LiveEventOutbox,
    LiveIndustryProfile,
)
from backend.app.models.tax_intelligence import TaxAuditEvent, TaxEstablishment, TaxPreparation
from backend.app.models.ai_job import AIJob
from backend.app.models.ai_chat import AIConversation, AIMessage, AIMessageRole, AIMessageSource
from backend.app.models.ai_memory import AIEnterpriseMemory, MemoryScope, MemoryType
from backend.app.models.ai_support_chat import AISupportConversation, AISupportMessage, AISupportMessageSource
from backend.app.models.ai_tool_execution import AIToolConfirmationChallenge, AIToolExecutionRecord
from backend.app.models.ai_usage import (
    TenantAICreditAlertSettings,
    TenantAICreditBalance,
    TenantAICreditInternalLimit,
    TenantAICreditLedgerEntry,
    TenantAICreditReservation,
    TenantAIProviderAttempt,
    TenantAIUsage,
)
from backend.app.models.audit_log import AuditLogEntry
from backend.app.models.auth_session import AuthSession
from backend.app.models.base import (
    AccountTokenPurpose,
    Base,
    CompanyModuleStatus,
    CompanyStatus,
    DatasetStatus,
    DatasetEvaluationStatus,
    DatasetVersionStatus,
    JobStatus,
    OnboardingStatus,
    TimestampMixin,
    UserRole,
)
from backend.app.models.billing import AICreditPackOffer, AICreditPurchase, BillingAccount, BillingInvoice, BillingTestDocument, EnterpriseQuote, StripeWebhookEvent
from backend.app.models.billing_addon import BillingAddon
from backend.app.models.sector_engine import (
    CompanyEnterpriseConfigAudit,
    CompanyEnterpriseConfiguration,
    CompanyOrgPosition,
    CompanySectorConfiguration,
    CompanyWorkspaceConfig,
    PharmacyInventoryItem,
    PharmacyPrepTask,
    TransportDispatch,
    TransportDocument,
    TransportEldSnapshot,
)
from backend.app.models.platform_company_classification import (
    PlatformCompanyClassification,
    PlatformCompanyClassificationEvent,
)
from backend.app.models.platform_infrastructure_cost import PlatformInfrastructureCost
from backend.app.models.platform_metrics import (
    PlatformAICreditSnapshot,
    PlatformHealthProbe,
    PlatformIncident,
    PlatformMrrSnapshot,
)
from backend.app.models.platform_notification import PlatformNotification
from backend.app.models.company import Company
from backend.app.models.company_locale_profile import CompanyLocaleProfile
from backend.app.models.user_source_selection import UserSourceSelection
from backend.app.models.company_membership import CompanyMembership
from backend.app.models.company_module import CompanyModule
from backend.app.models.company_onboarding import CompanyOnboarding
from backend.app.models.company_scheduler_opt_in import CompanySchedulerOptIn
from backend.app.models.commerce_connection import (
    CommerceConnection,
    CommerceRawSnapshot,
    CommerceConnectionStatus,
    CommerceOAuthState,
    CommerceWebhookReceipt,
    NormalizedCommerceRecord,
)
from backend.app.models.crm import (
    CRMActivity,
    CRMActivityLog,
    CRMAddress,
    CRMAppointment,
    CRMAutomation,
    CRMCalendarConnection,
    CRMClient,
    CRMCommunication,
    CRMContact,
    CRMEmployee,
    CRMLead,
    CRMNote,
    CRMOpportunity,
    CRMPipeline,
    CRMPipelineStage,
    CRMReminder,
    CRMService,
)
from backend.app.models.connector_dataset_evaluation import ConnectorDatasetEvaluation
from backend.app.models.data_quality_report import DataQualityReport
from backend.app.models.dataset import Dataset
from backend.app.models.dataset_profile import DatasetProfile
from backend.app.models.dataset_relationship import DatasetRelationship
from backend.app.models.dataset_version import DatasetVersion
from backend.app.models.enterprise_override import EnterpriseOverride
from backend.app.models.mapping import Mapping
from backend.app.models.model_registry import ModelRegistry
from backend.app.models.module import Module
from backend.app.models.prediction import Prediction
from backend.app.models.product_reservation import ProductReservation, ReservationStatus
from backend.app.models.retail_active_source import RetailActiveSource
from backend.app.models.retail_source_state import RetailSourceState
from backend.app.models.trading import TradingWatchItem
from backend.app.models.training_job import TrainingJob
from backend.app.models.user import User
from backend.app.models.voice_provisioning import VoiceNumberTariff, VoiceProvisioningOrder, VoiceProvisioningClaim
from backend.app.models.voice import (
    CompanyRoutingNip, VoiceCallerCredential, VoiceAuthSession, VoiceBusinessConfig, VoiceCall,
    VoiceCentralSession, VoiceModulePermission, VoicePhoneNumber, VoiceToolAction,
)
from backend.app.models.workspace import (
    AutomationRun, AutomationWorkflow, EmployeeEmailCorrection, EmployeeInvitation, EmployeeResponsibility,
    EmployeeTask, LoginEvent, MediaGeneration, SandboxMailboxMessage, TenantDocument,
)
from backend.app.models.secure_download_nonce import SecureDownloadNonce

__all__ = [
    "SecureDownloadNonce",
    "VoiceCallerCredential",
    "VoiceAuthSession",
    "FinanceJournalAccount",
    "FinanceJournalEntry",
    "FinanceJournalLine",
    "FinanceJournalPeriod",
    "AccountingInvoice",
    "AccountingTransaction",
    "LiveAlertRule",
    "LiveBusinessEvent",
    "LiveDataSource",
    "LiveEventDeadLetter",
    "LiveEventOutbox",
    "LiveIndustryProfile",
    "CompanySectorEvidence",
    "TaxAuditEvent",
    "TaxEstablishment",
    "TaxPreparation",
    "AccountToken",
    "AccountTokenPurpose",
    "AIJob",
    "AIConversation",
    "AIEnterpriseMemory",
    "MemoryScope",
    "MemoryType",
    "AIMessage",
    "AIMessageRole",
    "AIMessageSource",
    "AIToolExecutionRecord",
    "AICreditPackOffer",
    "AICreditPurchase",
    "AISupportConversation",
    "AISupportMessage",
    "AISupportMessageSource",
    "AuditLogEntry",
    "AuthSession",
    "Base",
    "BillingAccount",
    "BillingAddon",
    "BillingInvoice",
    "PlatformCompanyClassification",
    "PlatformCompanyClassificationEvent",
    "PlatformAICreditSnapshot",
    "PlatformHealthProbe",
    "PlatformIncident",
    "PlatformInfrastructureCost",
    "PlatformMrrSnapshot",
    "PlatformNotification",
    "Company",
    "CompanyContract",
    "CompanyLegalProfile",
    "ContractLifecycleStatus",
    "ContractExecutionPartyState",
    "CompanyLocaleProfile",
    "CompanyModule",
    "CompanyModuleStatus",
    "CompanyOnboarding",
    "CompanyStatus",
    "CommerceConnection",
    "CompanySchedulerOptIn",
    "CommerceRawSnapshot",
    "CommerceConnectionStatus",
    "CommerceOAuthState",
    "CommerceWebhookReceipt",
    "CRMActivity",
    "CRMActivityLog",
    "CRMAddress",
    "CRMAppointment",
    "CRMAutomation",
    "CRMCalendarConnection",
    "CRMClient",
    "CRMCommunication",
    "CRMContact",
    "CRMEmployee",
    "CRMLead",
    "CRMNote",
    "CRMOpportunity",
    "CRMPipeline",
    "CRMPipelineStage",
    "CRMReminder",
    "CRMService",
    "ConnectorDatasetEvaluation",
    "DataQualityReport",
    "Dataset",
    "DatasetProfile",
    "DatasetRelationship",
    "DatasetEvaluationStatus",
    "DatasetStatus",
    "DatasetVersion",
    "DatasetVersionStatus",
    "EnterpriseOverride",
    "JobStatus",
    "Mapping",
    "ModelRegistry",
    "Module",
    "NormalizedCommerceRecord",
    "OnboardingStatus",
    "Prediction",
    "ProductReservation",
    "ReservationStatus",
    "RetailActiveSource",
    "RetailSourceState",
    "TimestampMixin",
    "StripeWebhookEvent",
    "TenantAICreditAlertSettings",
    "TenantAICreditBalance",
    "TenantAICreditInternalLimit",
    "TenantAICreditLedgerEntry",
    "TenantAICreditReservation",
    "TenantAIProviderAttempt",
    "TenantAIUsage",
    "TrainingJob",
    "User",
    "UserRole",
    "LoginEvent",
    "EmployeeEmailCorrection",
    "EmployeeInvitation",
    "SandboxMailboxMessage",
    "EmployeeResponsibility",
    "EmployeeTask",
    "TenantDocument",
    "MediaGeneration",
    "AutomationWorkflow",
    "AutomationRun",
    "CompanyRoutingNip",
    "VoiceBusinessConfig",
    "VoiceCall",
    "VoiceModulePermission",
    "VoicePhoneNumber",
    "VoiceToolAction",
    "ErpSupplier",
    "ErpPurchaseOrder",
    "ErpPurchaseOrderLine",
    "ErpGoodsReceipt",
    "ErpProject",
    "ErpProjectTask",
    "ErpProjectTimeEntry",
    "ErpBom",
    "ErpBomComponent",
    "ErpWorkOrder",
    "ErpQualityCheck",
    "ErpAgentPolicy",
    "ErpAgentApproval",
    "ErpAgentAuditLog",
    "PosConnection",
    "PosLocation",
    "PosStaffMapping",
    "PosOrder",
    "PosPayment",
    "PosSyncLog",
]
