"""Contratos entre agentes: tipos, puertos (Protocols), fakes y registro.

    from core.contracts import Lead, LeadStatus, LeadRepository
    from core.contracts.registry import get_lead_repository

Ver `docs/CONTRATOS.md`.
"""

from .ports import (
    BatchNotReady,
    BudgetExceeded,
    CalendarPort,
    CallLog,
    ContractError,
    LeadNotFound,
    LeadRepository,
    LLMClient,
    ModelAlias,
    Notifier,
    PersonalContext,
    PersonalWriter,
    ServiceBuilder,
)
from .types import (
    Button,
    ButtonRows,
    Call,
    Deliverable,
    DeliverableStatus,
    GeneratedContent,
    Interaction,
    InteractionKind,
    Item,
    Lead,
    LeadScore,
    LeadSource,
    LeadStatus,
    PlaceData,
    SentMessage,
    ServiceKind,
    ensure_aware,
    normalize_phone,
)

__all__ = [
    "BatchNotReady",
    "BudgetExceeded",
    "Button",
    "ButtonRows",
    "CalendarPort",
    "Call",
    "CallLog",
    "ContractError",
    "Deliverable",
    "DeliverableStatus",
    "GeneratedContent",
    "Interaction",
    "InteractionKind",
    "Item",
    "LLMClient",
    "Lead",
    "LeadNotFound",
    "LeadRepository",
    "LeadScore",
    "LeadSource",
    "LeadStatus",
    "ModelAlias",
    "Notifier",
    "PersonalContext",
    "PersonalWriter",
    "PlaceData",
    "SentMessage",
    "ServiceBuilder",
    "ServiceKind",
    "ensure_aware",
    "normalize_phone",
]
