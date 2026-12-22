"""Importing this package registers every model on Base.metadata."""

from database.models.agent import (
    AgentExecution,
    AIAgent,
    WorkflowExecution,
)
from database.models.background_job import BackgroundJob
from database.models.conversation import Conversation, Message
from database.models.crm import Contact, Lead, Opportunity, Task
from database.models.facilities import (
    FacilitiesAssessment,
    FacilitiesGrant,
    FacilitiesIncident,
    FacilitiesIncidentRevision,
    FacilitiesLocation,
    FacilitiesWorkOrder,
)
from database.models.facilities_repair import FacilitiesRepair
from database.models.facilities_repair_evidence import FacilitiesRepairEvidence
from database.models.governance import ApprovalRequestRecord, AuditLog
from database.models.identity import Organization, Role, User, UserRole
from database.models.integration import (
    ExternalSyncRecord,
    IntegrationConnection,
)
from database.models.job_outbox import JobOutbox
from database.models.job_recovery_operation import JobRecoveryOperation
from database.models.knowledge import (
    ChunkEmbedding,
    KnowledgeChunk,
    KnowledgeDocument,
)
from database.models.organization_membership import OrganizationInvitation, OrganizationMembership
from database.models.property import (
    PaymentPlan,
    Project,
    Property,
    PropertyUnit,
)
from database.models.tool_execution import ToolExecutionLedger

__all__ = [
    "AIAgent",
    "AgentExecution",
    "ApprovalRequestRecord",
    "AuditLog",
    "BackgroundJob",
    "ChunkEmbedding",
    "Contact",
    "Conversation",
    "ExternalSyncRecord",
    "FacilitiesAssessment",
    "FacilitiesGrant",
    "FacilitiesIncident",
    "FacilitiesIncidentRevision",
    "FacilitiesLocation",
    "FacilitiesRepair",
    "FacilitiesRepairEvidence",
    "FacilitiesWorkOrder",
    "IntegrationConnection",
    "JobOutbox",
    "JobRecoveryOperation",
    "KnowledgeChunk",
    "KnowledgeDocument",
    "Lead",
    "Message",
    "Opportunity",
    "Organization",
    "OrganizationInvitation",
    "OrganizationMembership",
    "PaymentPlan",
    "Project",
    "Property",
    "PropertyUnit",
    "Role",
    "Task",
    "ToolExecutionLedger",
    "User",
    "UserRole",
    "WorkflowExecution",
]
