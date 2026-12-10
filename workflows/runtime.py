"""Composition root for the Dubai Real Estate AI Platform.

Wires:
    settings -> integrations -> tools -> knowledge -> agents -> workflows

Shared by the FastAPI application and background worker.

Lead storage is configurable:
    memory   - InMemoryLeadStore for demos and unit tests
    postgres - PostgresLeadStore for persistent lead records

Workflow execution history is configurable:
    memory   - InMemoryWorkflowRunStore
    postgres - PostgresWorkflowRunStore

When either PostgreSQL backend is selected, the runtime creates
one shared SQLAlchemy AsyncEngine and session factory.

Conversation memory can use a separate SQLite file via AGENT_MEMORY_PATH.
Other foundation stores remain in-memory until their persistent
implementations are ready.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncEngine

from agents.base.context import (
    AgentDependencies,
    InMemoryExecutionRecorder,
)
from agents.registry import AgentRegistry
from core.cache.redis import ping_redis
from core.config.settings import (
    LeadStoreBackend,
    Settings,
    WorkflowStoreBackend,
)
from core.events.audit import InMemoryAuditSink
from core.events.bus import InMemoryEventBus
from core.exceptions.errors import ConfigurationError
from core.llm.factory import build_model_router
from core.memory.base import InMemoryConversationMemory
from core.observability.logging import get_logger
from core.observability.tracing import build_tracer
from core.policies.actions import ApprovalPolicy
from core.policies.approvals import ApprovalStore, InMemoryApprovalStore
from core.resilience.idempotency import InMemoryIdempotencyStore
from database.repositories.postgres_lead_store import (
    PostgresLeadStore,
)
from database.repositories.postgres_workflow_run_store import (
    PostgresWorkflowRunStore,
)
from database.repositories.sqlite_actions import ActionDatabase
from database.repositories.sqlite_conversation_memory import SqliteConversationMemory
from database.sessions.engine import (
    create_engine,
    create_session_factory,
    ping_database,
)
from integrations.factory import (
    IntegrationSet,
    build_integrations,
)
from knowledge.agent_data.catalogue import agent_documents
from knowledge.assigned_sources import AssignedSources
from knowledge.documents.demo_corpus import demo_documents
from knowledge.embeddings.base import HashingEmbeddingProvider
from knowledge.ingestion.pipeline import IngestionPipeline
from knowledge.retrieval.retriever import Retriever
from knowledge.vectorstores.base import InMemoryVectorStore
from tools.analytics.tools import (
    LeadScoringTool,
    SalesAnalyticsTool,
)
from tools.base import ToolGateway, ToolRegistry
from tools.calendar.tools import CalendarCreateEventTool
from tools.crm.tools import (
    CRMAddNoteTool,
    CRMCreateLeadTool,
    CRMFindLeadsTool,
    CRMUpdateLeadTool,
)
from tools.documents.tools import DocumentSearchTool
from tools.email.sender import MockEmailSender
from tools.email.tools import (
    EmailRenderTemplateTool,
    EmailSendTool,
)
from tools.property.catalog import InMemoryPropertyCatalog
from tools.property.tools import (
    PropertyMatchTool,
    PropertySearchTool,
)
from tools.search.lead_store import (
    InMemoryLeadStore,
    LeadStore,
)
from tools.search.tools import (
    LeadDuplicateSearchTool,
    LeadSaveTool,
)
from tools.whatsapp.tools import WhatsAppSendTool
from workflows.engine.core import (
    InMemoryWorkflowRunStore,
    WorkflowRunner,
)
from workflows.followup_tasks import FollowUpTasks

logger = get_logger(__name__)


@dataclass
class PlatformRuntime:
    """Shared application runtime for API and worker processes."""

    settings: Settings
    integrations: IntegrationSet
    tools: ToolRegistry
    gateway: ToolGateway
    deps: AgentDependencies
    agents: AgentRegistry
    runner: WorkflowRunner

    # Lead storage can use memory or PostgreSQL.
    lead_store: LeadStore

    ingestion: IngestionPipeline
    retriever: Retriever
    audit: InMemoryAuditSink
    approvals: ApprovalStore
    email_sender: MockEmailSender
    assigned_sources: AssignedSources | None = None
    followup_tasks: FollowUpTasks | None = None
    action_store: ActionDatabase | None = None

    # Shared runtime-owned PostgreSQL engine.
    # None when both storage backends use memory.
    _db_engine: AsyncEngine | None = field(
        default=None,
        repr=False,
    )

    _initialized: bool = field(
        default=False,
        repr=False,
    )

    async def initialize(self) -> None:
        """Initialize resources and fictional development knowledge."""

        if self._initialized:
            return

        if not self.settings.is_dev_like:
            # Engine creation is lazy. Refuse work before accepting traffic or
            # reserving jobs when required services cannot be reached.
            engine = self._db_engine
            if engine is None:
                raise ConfigurationError("Required PostgreSQL storage is not configured")
            probes: tuple[tuple[str, Callable[[], Awaitable[bool]]], ...] = (
                ("PostgreSQL", lambda: ping_database(engine)),
                ("Redis", lambda: ping_redis(self.settings)),
            )
            for name, probe in probes:
                try:
                    healthy = await asyncio.wait_for(
                        probe(), timeout=self.settings.readiness_probe_timeout_seconds
                    )
                except Exception:
                    healthy = False
                if not healthy:
                    raise ConfigurationError(f"Required {name} dependency is unavailable") from None

        if isinstance(self.deps.memory, SqliteConversationMemory):
            await self.deps.memory.initialize()

        if self.settings.is_dev_like and self.assigned_sources is None:
            for doc in [
                *demo_documents(self.settings.default_tenant_id),
                *agent_documents(self.settings.default_tenant_id),
            ]:
                await self.ingestion.ingest(doc)

            logger.info("demo knowledge corpus ingested (fictional)")

        self._initialized = True

    async def shutdown(self) -> None:
        """Release resources owned by this runtime."""

        try:
            await self.integrations.aclose()
        finally:
            try:
                if self._db_engine is not None:
                    await self._db_engine.dispose()
                    self._db_engine = None
            finally:
                self._initialized = False

        logger.info("platform runtime shut down")


def build_runtime(settings: Settings) -> PlatformRuntime:
    """Build the application's tools, agents and workflow runtime."""

    # Applies equally to API, worker and direct composition callers. Validate
    # before constructing adapters, private stores or connection pools.
    problems = settings.validate_for_runtime()
    if problems:
        raise ConfigurationError("unsafe configuration: " + "; ".join(problems))

    action_store = None
    if settings.action_store_path:
        if settings.integrations_mode != "mock":
            raise ConfigurationError(
                "Durable action tracking currently supports mock integrations only."
            )
        if settings.action_store_encryption_key is None:
            raise ConfigurationError(
                "Set a private ACTION_STORE_ENCRYPTION_KEY for durable actions."
            )
        action_store = ActionDatabase(
            settings.action_store_path, settings.action_store_encryption_key.get_secret_value()
        )

    # ---------------------------------------------------------------
    # 1. External integrations
    # ---------------------------------------------------------------

    integrations = build_integrations(settings)

    # ---------------------------------------------------------------
    # 2. Shared PostgreSQL database engine
    # ---------------------------------------------------------------

    db_engine: AsyncEngine | None = None
    db_session_factory = None

    postgres_required = (
        settings.lead_store_backend == LeadStoreBackend.POSTGRES
        or settings.workflow_store_backend == WorkflowStoreBackend.POSTGRES
    )

    if postgres_required:
        db_engine = create_engine(settings)
        db_session_factory = create_session_factory(db_engine)

        logger.info("Shared PostgreSQL database engine initialized")

    # ---------------------------------------------------------------
    # 3. Lead storage backend
    # ---------------------------------------------------------------

    if settings.lead_store_backend == LeadStoreBackend.POSTGRES:
        assert db_session_factory is not None

        lead_store: LeadStore = PostgresLeadStore(db_session_factory)

        logger.info("PostgreSQL LeadStore backend selected")

    else:
        lead_store = InMemoryLeadStore()

        logger.info("In-memory LeadStore backend selected")

    # ---------------------------------------------------------------
    # 4. Email sender and knowledge components
    # ---------------------------------------------------------------

    email_sender = MockEmailSender()

    embedder = HashingEmbeddingProvider(settings.embedding_dimension)

    vector_store = InMemoryVectorStore()

    retriever = Retriever(
        embedder,
        vector_store,
    )

    ingestion = IngestionPipeline(
        embedder,
        vector_store,
        chunk_size=settings.knowledge_chunk_size,
        chunk_overlap=settings.knowledge_chunk_overlap,
    )

    # ---------------------------------------------------------------
    # 5. Property catalog
    # ---------------------------------------------------------------

    # Supplied-source workspaces must not recommend records from the demo seed.
    catalog = (
        InMemoryPropertyCatalog(()) if settings.agent_knowledge_path else InMemoryPropertyCatalog()
    )

    # ---------------------------------------------------------------
    # 6. Tool registration
    # ---------------------------------------------------------------

    tools = ToolRegistry()
    assigned_sources = (
        AssignedSources(settings.agent_knowledge_path) if settings.agent_knowledge_path else None
    )
    memory = (
        SqliteConversationMemory(settings.agent_memory_path)
        if settings.agent_memory_path
        else InMemoryConversationMemory()
    )

    for tool in (
        CRMFindLeadsTool(integrations.crm, tenant_id=settings.default_tenant_id),
        CRMCreateLeadTool(integrations.crm, tenant_id=settings.default_tenant_id),
        CRMUpdateLeadTool(integrations.crm, tenant_id=settings.default_tenant_id),
        CRMAddNoteTool(integrations.crm, tenant_id=settings.default_tenant_id),
        WhatsAppSendTool(integrations.whatsapp, assigned_sources, memory),
        EmailRenderTemplateTool(),
        EmailSendTool(email_sender, assigned_sources),
        CalendarCreateEventTool(integrations.calendar, tenant_id=settings.default_tenant_id),
        PropertySearchTool(catalog),
        PropertyMatchTool(catalog),
        DocumentSearchTool(retriever, assigned_sources),
        LeadDuplicateSearchTool(lead_store),
        LeadSaveTool(lead_store),
        LeadScoringTool(),
        SalesAnalyticsTool(),
    ):
        tools.register(tool)

    # ---------------------------------------------------------------
    # 7. Audit, approvals and tracing
    # ---------------------------------------------------------------

    audit = InMemoryAuditSink()

    approvals: ApprovalStore = action_store.approvals if action_store else InMemoryApprovalStore()

    tracer = build_tracer()

    gateway = ToolGateway(
        tools,
        approval_policy=ApprovalPolicy.from_settings(settings),
        approvals=approvals,
        idempotency=action_store.executions if action_store else InMemoryIdempotencyStore(),
        execution_tracker=action_store.executions if action_store else None,
        audit=audit,
        tracer=tracer,
    )

    # ---------------------------------------------------------------
    # 8. Agent dependencies
    # ---------------------------------------------------------------

    deps = AgentDependencies(
        supplied_knowledge_only=assigned_sources is not None,
        gateway=gateway,
        llm=build_model_router(settings),
        memory=memory,
        events=InMemoryEventBus(),
        tracer=tracer,
        executions=InMemoryExecutionRecorder(),
    )

    # ---------------------------------------------------------------
    # 9. Agent registry
    # ---------------------------------------------------------------

    agents = AgentRegistry(
        deps,
        default_timeout=settings.agent_default_timeout_seconds,
    )

    # ---------------------------------------------------------------
    # 10. Workflow execution history backend
    # ---------------------------------------------------------------

    if settings.workflow_store_backend == WorkflowStoreBackend.POSTGRES:
        assert db_session_factory is not None

        workflow_store: PostgresWorkflowRunStore | InMemoryWorkflowRunStore = (
            PostgresWorkflowRunStore(db_session_factory)
        )

        logger.info("PostgreSQL WorkflowRunStore backend selected")

    else:
        workflow_store = InMemoryWorkflowRunStore()

        logger.info("In-memory WorkflowRunStore backend selected")

    # ---------------------------------------------------------------
    # 11. Workflow runner
    # ---------------------------------------------------------------

    runner = WorkflowRunner(
        agents,
        workflow_store,
    )

    # ---------------------------------------------------------------
    # 12. Return complete platform runtime
    # ---------------------------------------------------------------

    return PlatformRuntime(
        settings=settings,
        integrations=integrations,
        tools=tools,
        gateway=gateway,
        deps=deps,
        agents=agents,
        runner=runner,
        lead_store=lead_store,
        ingestion=ingestion,
        retriever=retriever,
        audit=audit,
        approvals=approvals,
        email_sender=email_sender,
        assigned_sources=assigned_sources,
        action_store=action_store,
        followup_tasks=FollowUpTasks(settings.followup_task_path)
        if settings.followup_task_path
        else None,
        _db_engine=db_engine,
    )
