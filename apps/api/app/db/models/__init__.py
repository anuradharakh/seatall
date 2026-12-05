"""All SeatAll tables. Importing this package registers every table on Base.metadata
(Alembic's env.py relies on that). Source of truth: docs/DATA_MODEL.md v2."""

from app.db.models.people import (  # noqa: F401
    CalendarConnection,
    Consent,
    Friend,
    Mood,
    PasswordResetToken,
    User,
    UserPreferences,
    UserSession,
)
from app.db.models.groups import Group, GroupMember  # noqa: F401
from app.db.models.guests import Guest, PlanInvite  # noqa: F401
from app.db.models.plans import (  # noqa: F401
    AgentTrigger,
    AvailabilitySlot,
    Booking,
    PendingAction,
    EventRegistration,
    Plan,
    PlanOption,
    PlanParticipant,
    PlanRecap,
    PlanRecapCandidate,
    PlanRecapVideo,
    PlanSuggestion,
    PlanSummary,
    PlanVote,
)
from app.db.models.chat import Conversation, ConversationRead, Message  # noqa: F401
from app.db.models.learning import MemorySuggestion, UserSignal, VenueFeedback  # noqa: F401
from app.db.models.system import ActivityEvent, Notification  # noqa: F401
