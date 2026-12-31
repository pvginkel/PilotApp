"""SQLAlchemy models.

Import all models here so Alembic can detect them for migration auto-generation.
"""

import app.agents.models
from app.models.app_page import AppPage
from app.models.attachment import Attachment, ItemAttachment
from app.models.block import Block, BlockOption
from app.models.call import (
    Call,
    ContextPart,
    ContextPartKind,
    DenialKind,
    Event,
    EventKind,
    MissCause,
    Model,
    Price,
    StopReason,
    Tool,
    ToolCall,
)
from app.models.chat import Chat, ChatRead
from app.models.commit import Commit, File, FileChange, FileEdit
from app.models.conversation import Conversation
from app.models.dashboard import (
    CustomRatio,
    DimensionFavourite,
    QuickFilter,
    SavedView,
    ViewStar,
)
from app.models.document import Document, DocumentVersion
from app.models.environment import Environment
from app.models.followed_app import FOLLOWED_APPS
from app.models.item import Item
from app.models.item_sighting import ItemSighting
from app.models.label import (
    CIBuild,
    CIWait,
    RuleBreach,
    Segment,
    Test,
    TestFailure,
    TestRun,
    TestSuite,
    WorkUnit,
    WorkUnitMeasure,
)
from app.models.lease_registration import LEASE_LIST_NUMBERS, LeaseRegistration
from app.models.pilot_note import PilotNote, SendAlert
from app.models.plan import PlanNote, PlanNoteReference, PlanTask
from app.models.project import Project, ProjectMember, ProjectTransition
from app.models.push_subscription import PushSubscription
from app.models.quota_overrule import QuotaOverrule
from app.models.reference import (
    ConfirmationReason,
    DoneCause,
    ItemKind,
    SessionKind,
    TokenKind,
)
from app.models.save_error import SaveError
from app.models.session import (
    Effect,
    Hold,
    Session,
    SessionRecord,
    TokenCount,
    Turn,
    WriterQuestion,
)
from app.models.standalone_chat import (
    StandaloneChat,
    StandaloneChatRead,
    StandaloneChatRun,
)
from app.models.step import StepKind, StepTiming, StepTranscript
from app.models.store_update import StoreUpdate
from app.models.transcript import (
    Compaction,
    CompactionTrigger,
    Component,
    ComponentVersion,
    HookRun,
    Launch,
    LaunchComponent,
    Prompt,
    PromptSource,
    Repository,
    Transcript,
    Walk,
)
from app.models.usage import QuotaWeek, UsageReading, WindowShare
from app.models.user import User
from app.models.vocabulary import (
    AskCategory,
    AvoidableKind,
    BuildResult,
    CallClass,
    CommandClass,
    FileClass,
    ReworkKind,
    Rule,
    SegmentKind,
    ToolEffectKind,
    UnitMeasure,
    UnitOutcome,
    WaitCause,
    WorkUnitKind,
    WorkUnitKindNesting,
)
from app.models.wait import CardTransition, Wait, WaitFiring
from app.models.work import (
    ClaimAssignment,
    ClarificationRun,
    DebriefEntry,
    ProgressStep,
    ResearchAssignment,
    Work,
)
