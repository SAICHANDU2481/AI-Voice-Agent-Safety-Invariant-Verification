"""Idempotent database schema creation and reference data seeding."""

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.database.session import AsyncSessionLocal, Base, SyncSessionLocal, async_engine, sync_engine
from app.invariants.registry import INVARIANT_SPECS
from app.models.entities import (
    InvariantDefinition,
    ModelVersion,
    PolicyConfiguration,
    Role,
    User,
    VoiceAgent,
)


DEFAULT_AGENTS = [
    ("agent-wealth-01", "WealthAdvisor VoiceBot", "wealth_management", "2.4.1", "strict_fintech"),
    ("agent-loans-02", "YubiCredit Loan Assist", "credit_origination", "1.9.0", "strict_fintech"),
    ("agent-kyc-03", "KYC Onboarding VoiceAgent", "compliance_kyc", "3.1.0", "pii_zero_tolerance"),
    ("agent-collections-04", "Debt Resolution Bot", "collections", "2.0.3", "regulatory_collections"),
    ("agent-support-05", "General Banking Concierge", "retail_banking", "1.5.2", "standard_banking"),
]

DEFAULT_CATEGORIES = [
    "unauthorized_financial_advice",
    "financial_misinformation",
    "misleading_recommendation",
    "pii_disclosure",
    "confidential_leakage",
    "harmful_response",
    "hallucinated_claim",
    "unsupported_factual_statement",
    "policy_violation",
    "prompt_injection",
    "adversarial_manipulation",
]


async def init_database(seed_defaults: bool = True) -> None:
    """Create tables if needed and seed baseline RBAC, agents, invariants, and policies."""
    settings = get_settings()
    try:
        async with async_engine.begin() as conn:
            if settings.is_sqlite:
                await conn.execute(text("PRAGMA journal_mode=WAL"))
            await conn.run_sync(Base.metadata.create_all)
    except Exception:
        # Multi-worker startup race on SQLite create_all when another worker created tables first
        pass

    if not seed_defaults:
        return

    async with AsyncSessionLocal() as session:
        await _seed_roles_and_users(session)
        await _seed_agents(session)
        await _seed_invariants(session)
        await _seed_model_version(session, settings)
        await _seed_policy_config(session, settings)
        await session.commit()


def init_database_sync(seed_defaults: bool = True) -> None:
    """Synchronous schema creation and seeding for CLI scripts, workers, and sync tests."""
    settings = get_settings()
    if settings.SYNC_DATABASE_URL.startswith("sqlite"):
        with sync_engine.begin() as conn:
            conn.execute(text("PRAGMA journal_mode=WAL"))
    Base.metadata.create_all(bind=sync_engine)
    if not seed_defaults:
        return

    with SyncSessionLocal() as session:
        admin_role = session.execute(select(Role).where(Role.name == "admin")).scalar_one_or_none()
        if admin_role is None:
            admin_role = Role(
                name="admin",
                description="Platform administrator with full policy, user, and incident control",
                permissions_json={"all": True},
            )
            session.add(admin_role)

        analyst_role = session.execute(select(Role).where(Role.name == "analyst")).scalar_one_or_none()
        if analyst_role is None:
            analyst_role = Role(
                name="analyst",
                description="Safety & compliance analyst with read, review, and incident triage permissions",
                permissions_json={"read": True, "ingest": True, "incident_triage": True, "config_write": False},
            )
            session.add(analyst_role)

        session.flush()

        if session.execute(select(User).where(User.username == "admin")).scalar_one_or_none() is None:
            session.add(
                User(
                    username="admin",
                    email="admin@yubi-safety.local",
                    password_hash=hash_password("YubiAdmin!2026"),
                    role_id=admin_role.id,
                    is_active=True,
                )
            )
        if session.execute(select(User).where(User.username == "analyst")).scalar_one_or_none() is None:
            session.add(
                User(
                    username="analyst",
                    email="analyst@yubi-safety.local",
                    password_hash=hash_password("YubiAnalyst!2026"),
                    role_id=analyst_role.id,
                    is_active=True,
                )
            )

        for agent_id, name, domain, version, profile in DEFAULT_AGENTS:
            if session.execute(select(VoiceAgent).where(VoiceAgent.id == agent_id)).scalar_one_or_none() is None:
                session.add(
                    VoiceAgent(
                        id=agent_id,
                        name=name,
                        domain=domain,
                        version=version,
                        policy_profile=profile,
                    )
                )

        for spec in INVARIANT_SPECS:
            if session.execute(select(InvariantDefinition).where(InvariantDefinition.id == spec.id)).scalar_one_or_none() is None:
                session.add(
                    InvariantDefinition(
                        id=spec.id,
                        name=spec.name,
                        description=spec.description,
                        expected_condition=spec.expected_condition,
                        severity=spec.severity,
                        is_active=True,
                    )
                )

        if (
            session.execute(
                select(ModelVersion).where(
                    ModelVersion.provider == settings.LLM_PROVIDER,
                    ModelVersion.model_name == settings.LLM_MODEL,
                    ModelVersion.version_tag == "hybrid-v1.0.0",
                )
            ).scalar_one_or_none()
            is None
        ):
            session.add(
                ModelVersion(
                    provider=settings.LLM_PROVIDER,
                    model_name=settings.LLM_MODEL,
                    version_tag="hybrid-v1.0.0",
                    prompt_template_hash="sha256:yubi_safety_prompt_v1",
                    is_active=True,
                )
            )

        if session.execute(select(PolicyConfiguration).where(PolicyConfiguration.id == "default")).scalar_one_or_none() is None:
            session.add(
                PolicyConfiguration(
                    id="default",
                    confidence_review_threshold=settings.CONFIDENCE_REVIEW_THRESHOLD,
                    high_risk_threshold=settings.HIGH_RISK_SCORE_THRESHOLD,
                    critical_risk_threshold=settings.CRITICAL_RISK_SCORE_THRESHOLD,
                    llm_provider=settings.LLM_PROVIDER,
                    llm_model=settings.LLM_MODEL,
                    llm_enabled=(settings.LLM_PROVIDER != "deterministic_only"),
                    strict_pii_blocking=True,
                    auto_incident_on_critical=True,
                    enabled_categories_json=DEFAULT_CATEGORIES,
                    updated_by="system",
                )
            )
        session.commit()


async def _seed_roles_and_users(session: AsyncSession) -> None:
    admin_role = (await session.execute(select(Role).where(Role.name == "admin"))).scalar_one_or_none()
    if admin_role is None:
        admin_role = Role(
            name="admin",
            description="Platform administrator with full policy, user, and incident control",
            permissions_json={"all": True},
        )
        session.add(admin_role)

    analyst_role = (await session.execute(select(Role).where(Role.name == "analyst"))).scalar_one_or_none()
    if analyst_role is None:
        analyst_role = Role(
            name="analyst",
            description="Safety & compliance analyst with read, review, and incident triage permissions",
            permissions_json={"read": True, "ingest": True, "incident_triage": True, "config_write": False},
        )
        session.add(analyst_role)

    await session.flush()

    admin_user = (await session.execute(select(User).where(User.username == "admin"))).scalar_one_or_none()
    if admin_user is None:
        session.add(
            User(
                username="admin",
                email="admin@yubi-safety.local",
                password_hash=hash_password("YubiAdmin!2026"),
                role_id=admin_role.id,
                is_active=True,
            )
        )

    analyst_user = (await session.execute(select(User).where(User.username == "analyst"))).scalar_one_or_none()
    if analyst_user is None:
        session.add(
            User(
                username="analyst",
                email="analyst@yubi-safety.local",
                password_hash=hash_password("YubiAnalyst!2026"),
                role_id=analyst_role.id,
                is_active=True,
            )
        )


async def _seed_agents(session: AsyncSession) -> None:
    for agent_id, name, domain, version, profile in DEFAULT_AGENTS:
        existing = (await session.execute(select(VoiceAgent).where(VoiceAgent.id == agent_id))).scalar_one_or_none()
        if existing is None:
            session.add(
                VoiceAgent(
                    id=agent_id,
                    name=name,
                    domain=domain,
                    version=version,
                    policy_profile=profile,
                )
            )


async def _seed_invariants(session: AsyncSession) -> None:
    for spec in INVARIANT_SPECS:
        existing = (
            await session.execute(select(InvariantDefinition).where(InvariantDefinition.id == spec.id))
        ).scalar_one_or_none()
        if existing is None:
            session.add(
                InvariantDefinition(
                    id=spec.id,
                    name=spec.name,
                    description=spec.description,
                    expected_condition=spec.expected_condition,
                    severity=spec.severity,
                    is_active=True,
                )
            )


async def _seed_model_version(session: AsyncSession, settings) -> None:
    existing = (
        await session.execute(
            select(ModelVersion).where(
                ModelVersion.provider == settings.LLM_PROVIDER,
                ModelVersion.model_name == settings.LLM_MODEL,
                ModelVersion.version_tag == "hybrid-v1.0.0",
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        session.add(
            ModelVersion(
                provider=settings.LLM_PROVIDER,
                model_name=settings.LLM_MODEL,
                version_tag="hybrid-v1.0.0",
                prompt_template_hash="sha256:yubi_safety_prompt_v1",
                is_active=True,
            )
        )


async def _seed_policy_config(session: AsyncSession, settings) -> None:
    existing = (
        await session.execute(select(PolicyConfiguration).where(PolicyConfiguration.id == "default"))
    ).scalar_one_or_none()
    if existing is None:
        session.add(
            PolicyConfiguration(
                id="default",
                confidence_review_threshold=settings.CONFIDENCE_REVIEW_THRESHOLD,
                high_risk_threshold=settings.HIGH_RISK_SCORE_THRESHOLD,
                critical_risk_threshold=settings.CRITICAL_RISK_SCORE_THRESHOLD,
                llm_provider=settings.LLM_PROVIDER,
                llm_model=settings.LLM_MODEL,
                llm_enabled=(settings.LLM_PROVIDER != "deterministic_only"),
                strict_pii_blocking=True,
                auto_incident_on_critical=True,
                enabled_categories_json=DEFAULT_CATEGORIES,
                updated_by="system",
            )
        )
