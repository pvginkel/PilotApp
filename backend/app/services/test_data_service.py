"""The invented record: the dev stack's seed, which `cli load-test-data`
loads into the dev database and into the seed every Playwright worker clones,
and the people, environments, projects, items, agent saves and Pilot's marks,
and the brain's waits, their runs and their close, a spec or the dev stage's
deployed check makes through `/api/testing/` (TEST-6, D027).

Documents, attachments, the record's writes and the plan go through the
engine's own operations, so the seed is a record the engine could have
produced. The rows the engine does not write (people, projects with their
members and transitions, an environment, the session that added the items, and
the sessions and debriefs of two runs, the second with its debrief's notice,
placed as the end of its pass places it) are written through the models. Beside it the seed holds
a history of the fleet's work over the weeks before its load (`load_history`), drawn from a fixed
seed. Every name and text in it is invented: this repository is public.
"""

import hashlib
import json
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import exists, func, select, update
from sqlalchemy.orm import Session

from app.engine.attachments import AttachService, Copy
from app.engine.documents import DocumentService, Registration
from app.engine.ingest import Ingested, IngestService
from app.engine.paths import tree_path
from app.engine.plan import PlanService
from app.engine.record import RecordService
from app.engine.record_work_items import WORK
from app.engine.tree import TreeService
from app.engine.views import ViewService, utc_time
from app.exceptions import (
    InvalidOperationException,
    RecordNotFoundException,
    ResourceConflictException,
    ValidationException,
)
from app.models import (
    Attachment,
    Block,
    Chat,
    ClarificationRun,
    DebriefEntry,
    Document,
    Environment,
    Item,
    ItemSighting,
    PlanNote,
    PlanTask,
    ProgressStep,
    Project,
    ProjectMember,
    ProjectTransition,
    Turn,
    User,
    Wait,
    Work,
    WriterQuestion,
)
from app.models import Session as AgentSession
from app.models.reference import (
    AnswerChannel,
    DocumentRole,
    EnvironmentUse,
    ProjectState,
    SessionState,
    TransitionKind,
    TurnCause,
    UserKind,
    WorkTrigger,
)
from app.schemas.pilot_store import NotableOutcome, StandingOutcome
from app.schemas.pilot_work import (
    DebriefEntryRequestSchema,
    ProgressStepRequestSchema,
)
from app.schemas.testing_record import (
    OPENING_WORDS,
    InventedFileSchema,
    InventedNoteSchema,
    InventedPlanSaveSchema,
    InventedProjectCreateSchema,
    InventedTaskSchema,
    InventedWaitCreateSchema,
    InventedWriterQuestionSchema,
)
from app.services.auth_service import AuthContext
from app.services.clarification_service import asked, message, title
from app.services.effect_service import EffectLine
from app.services.environment_store import STORE_REPOSITORY, recorded_store
from app.services.job_service import JobService
from app.services.people_service import PeopleService
from app.services.pilot_server import turn_running
from app.services.pilot_store_brain import JOB, Brain
from app.services.pilot_store_service import PilotStoreService
from app.services.pilot_work_service import PilotWorkService, Worker
from app.services.project_uses import project_id_of
from app.services.scenario_service import HISTORY, ScenarioService
from app.services.session_scope import STORE_REPO
from app.services.session_start_service import SessionStartService
from app.services.session_use import SessionUses
from app.services.start_gate import WORK_KIND
from app.services.wait_service import CARD_WAIT, WAITS, WaitService

SLUG = "recipe-box"
"""The open project's slug; the draft beside it has none."""

FINISHED_SLUG = "bike-log"
ARCHIVED_SLUG = "photo-album"

ENVIRONMENT_ID = "example-recipes-1"

GARDEN_DRAFT = """# Garden planner

A planting calendar for the allotment: what to sow when, and where each bed
stands in its rotation.

What should the calendar remind you of?

```question id=Q1
default: Sowing and watering
```
"""

RECIPE_DRAFT = """---
slug: recipe-box
---

# Recipe box

One shared box for the family's recipes, typed up from the old cards and
searchable on a phone in the kitchen.

## What it must do

- Show a recipe as a card, readable at arm's length.
- Find a recipe by its name or by what is in the fridge.
- Let each of us add recipes and fix them.
"""

HANDBOOK = """# Handbook

How the recipe box is worked on.

- The code is in the `recipe-box` repository; `main` deploys.
- A recipe is a Markdown file, one per card.
- Ask before deleting a recipe someone typed up.
"""

OPENING = """# Recipe box

Grandma's recipe cards are fading, and only one of us can read her
handwriting. Let's type them up into something we can all search and add to.
"""

DECISION = """---
step: build
summary: How a recipe card is laid out on a phone.
---

# Which layout for a recipe card?

The sketches are attached. Two columns fit a tablet; one column reads better
on a phone.

```decision id=D1
options:
  - One column: ingredients above the method
  - Two columns: ingredients beside the method
recommend: One column
```
"""

CONFIRMATION = """---
step: import
urgent: true
for: ada
---

# Delete the scanned duplicates?

Eleven cards were scanned twice. The duplicates take up space and confuse
the search.

```decision id=C1
type: confirmation
because: irreversible
proposal: Delete the eleven duplicate scans
```
"""

# `{at}` is the seed's run: Pilot's answers carry the clock's time.
QUESTION = """# Which units do the recipes use?

Grandma wrote ounces and cups; the newer cards use grams.

```question id=Q1
default: Both, as written
answer: Both, as written
by: agent
at: {at}
```
"""

ACTION = """---
step: import
---

# Put the card scanner on the kitchen desk

The import needs the scanner beside the card box for an afternoon.

```action id=A1
```
"""

NOTICE = """---
summary: The first twenty cards are typed up.
---

# Twenty cards typed up

The breakfast section is in the box: twenty recipes, each checked against
its card.
"""

IMPORT_PLAN = """---
step: import
summary: How the remaining cards get into the box.
---

# How to import the remaining cards

About two hundred cards are left, in six sections.

## Who types

```decision id=D1
options:
  - Everyone takes a section
  - One of us types, the others check
recommend: Everyone takes a section
```

## Faded cards

What to do with a card nobody can read at a glance?

```question id=Q1
default: Photograph it and type it later
```

## Card photos

```decision id=D2
options:
  - Keep the photo beside each recipe
  - Drop the photos once typed
```

## Print view

Should the box print a recipe as a card?

```question id=Q2
answer: deferred
to: plan
by: agent
at: {at}
```

## Sorting

Sort the cards into their six sections before anyone starts.

```action id=A1
```
"""

PHOTO_STORAGE = """---
step: model
summary: Where recipe photos live, and how big one may be.
---

# Storing recipe photos

```decision id=D1
options:
  - In the repository
  - In object storage
recommend: In object storage
```

How large may one photo be?

```question id=Q1
default: 2 MB
```

Create the bucket for the photos.

```action id=A1
```
"""

REVIEW = """---
step: build
summary: The recipe card page, ready for a read-through.
---

# Review the recipe card page

The card page follows the one-column layout. Read a few recipes on your
phone, in the kitchen, and say what is hard to read.
"""

SKETCHES = b"""# Layout sketches

One column: the ingredients, then the method, in one scroll.

Two columns: the ingredients on the left, the method on the right.
"""

TASKS = [
    ("scope", "Agree what the box must do", "done"),
    ("model", "Model recipes and photos", "done"),
    ("build", "Build the recipe card page", "in_progress"),
    ("import", "Import the old cards", "pending"),
    ("launch", "Hand the box to the family", "pending"),
]

REMOVED_TASK = ("spike", "Try a static site generator", "pending")

DEBRIEF_SUBJECT = "Slice 3 · The recipe card page"
"""The subject the recipes' planning and run give their debriefs."""

NOTABLE = """The phone's layout cost a round again, as it did in slice 2: the plan left it \
to the build, and the review sent the card back from two columns to one.

- **Second slice in a row** where the phone's layout was settled in a review.
- The planning took two rounds for the same reason.
"""
"""Pilot's lines on the recipes' run, invented, as its pass's `write_notable`
gives them."""

DEBRIEFED_RUNS = [
    (
        "Planning the recipe card page",
        "The plan took two rounds: the reviewer asked for the phone's layout first.",
        ("Plan", "plan-writer", 600, "The phases follow the card's parts."),
        False,
        1380,
        None,
    ),
    (
        "Building the recipe card page",
        "It went well: the card reads in one column, and the review found one slip.",
        ("P1 · The card", "code-writer", 1260, "The card reads well on a phone."),
        True,
        6000,
        NOTABLE,
    ),
]
"""The recipes' planning and run, each its title, its debrief, its one entry's
section, role, seconds and words, whether it completes the subject, the
seconds its one turn took, and Pilot's lines on it, if any."""

BIKES_DRAFT = """---
slug: bike-log
---

# Bike repair log

What was fixed on which bike, and when each chain was last oiled.
"""

BIKES_HANDBOOK = """# Handbook

- The code is in the `bike-log` repository.
"""

BIKES_OPENING = """# Bike repair log

The notebook in the shed is full. Let's keep the repairs somewhere we can
search.
"""

BIKES_TASKS = [
    ("page", "Build the log's page", "done"),
    ("notebook", "Type up the shed notebook", "done"),
]

ALBUM_DRAFT = """---
slug: photo-album
---

# Photo album

The scanned family photos, sorted by year and captioned.
"""

ALBUM_HANDBOOK = """# Handbook

- The code is in the `photo-album` repository.
"""

ALBUM_OPENING = """# Photo album

The scans sit in one folder with camera names. Let's sort them by year.
"""

ALBUM_TASKS = [
    ("sort", "Sort the scans by year", "in_progress"),
    ("caption", "Caption the photos", "pending"),
]

NOTICE_TEXT = "# {title}\n"
"""An open item a spec asks for: a notice, open until read."""

PASS_BRIEF = "An invented pre-ruling pass, made for a test."
"""The one Turn of the job's Session a spec's pass asks the writer in."""

SAVING_BRIEF = "An invented turn that saves the project's documents, made for a test."
"""The Turn of the project's session a spec's saves land in, until its end."""

PASS_TITLE = "Pre-ruling, invented"
"""The line of a spec's pass once its writer has replied."""


class TestDataService:
    def __init__(
        self,
        db: Session,
        document_service: DocumentService,
        record_service: RecordService,
        plan_service: PlanService,
        people_service: PeopleService,
        ingest_service: IngestService,
        tree_service: TreeService,
        attach_service: AttachService,
        pilot_work_service: PilotWorkService,
        pilot_store_service: PilotStoreService,
        session_start_service: SessionStartService,
        view_service: ViewService,
        wait_service: WaitService,
        job_service: JobService,
        scenario_service: ScenarioService,
        session_uses: SessionUses,
    ) -> None:
        self.db = db
        self.document_service = document_service
        self.record_service = record_service
        self.plan_service = plan_service
        self.people_service = people_service
        self.ingest_service = ingest_service
        self.tree_service = tree_service
        self.attach_service = attach_service
        self.pilot_work_service = pilot_work_service
        self.pilot_store_service = pilot_store_service
        self.session_start_service = session_start_service
        self.view_service = view_service
        self.wait_service = wait_service
        self.job_service = job_service
        self.scenario_service = scenario_service
        self.session_uses = session_uses

    def load_all(self) -> dict[str, int]:
        """Seed the record into an empty database, in the caller's
        transaction, and return how many rows of each kind it holds."""
        # The transaction's time, the one the rows' server defaults take.
        now = self.db.scalar(select(func.now()))
        assert now is not None
        ada = self._person("ada", "Ada Example", 1)
        ben = self._person("ben", "Ben Example", 2)

        garden = self._project(ada, None, now)
        self.document_service.bear_draft(garden, GARDEN_DRAFT)

        recipes = self._project(ada, SLUG, now)
        self.db.add(ProjectMember(project_id=recipes.id, user_id=ben.id, joined_at=now))
        self._transitions(recipes, ada, now, TransitionKind.OPENED)
        self.document_service.bear_draft(recipes, RECIPE_DRAFT)
        self.document_service.bear_handbook(recipes, HANDBOOK)
        self.document_service.bear_journal(recipes)
        environment = Environment(
            id=ENVIRONMENT_ID, name="Recipes-1", exempt=False, last_seen_at=now
        )
        self.db.add(environment)
        self.db.flush()
        session = AgentSession(
            project_id=recipes.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/RecipeBox",
            token_hash=hashlib.sha256(b"example recipe box session").hexdigest(),
            state_code=SessionState.IDLE,
            started_at=now,
        )
        self.db.add(session)
        self.db.flush()

        self._save_plan(recipes, "RB-12", "recipe-box", [*TASKS, REMOVED_TASK], {})

        stamp = utc_time(now)
        self.document_service.bear_opening(recipes, "Recipe box", ada, OPENING)
        decision = self._item(recipes, session, "decision", DECISION)
        self._item(recipes, session, "confirmation", CONFIRMATION)
        self._item(recipes, session, "question", QUESTION.format(at=stamp))
        action = self._item(recipes, session, "action", ACTION)
        notice = self._item(recipes, session, "notice", NOTICE)
        import_plan = self._item(
            recipes, session, "document", IMPORT_PLAN.format(at=stamp)
        )
        photo_storage = self._item(recipes, session, "document", PHOTO_STORAGE)
        self._item(recipes, session, "review", REVIEW)

        self.record_service.answer(self._document(decision), "D1", ben, "One column")
        self.record_service.done_action(
            self._document(action), "A1", ada, note="It is on the desk, plugged in."
        )
        self.record_service.read(notice, ada)
        self.record_service.answer(
            self._document(import_plan),
            "Q1",
            ada,
            "Photograph it; Ben reads most of them",
            via=AnswerChannel.CHAT,
        )
        self.record_service.answer(
            self._document(import_plan), "D2", ben, "deferred", to="launch"
        )
        self.record_service.done_action(self._document(photo_storage), "A1", ada)
        self.record_service.done(photo_storage, ada)

        self.attach_service.attach(
            decision,
            session,
            [
                Copy(
                    "Layout sketches",
                    "layout-sketches.md",
                    "text/markdown",
                    SKETCHES,
                    "/work/RecipeBox/notes/layout-sketches.md",
                )
            ],
            environment_id=environment.id,
        )
        for run_title, debrief, entry, completes, took, notable in DEBRIEFED_RUNS:
            self._debriefed_run(
                recipes,
                environment,
                now,
                run_title,
                debrief,
                entry,
                completes,
                took,
                notable,
            )

        self._save_plan(
            recipes,
            "RB-12",
            "recipe-box",
            TASKS,
            {
                "build": [
                    _note(
                        "card-layout",
                        "Cards are one column",
                        "Ben chose one column, the ingredients above the method.",
                        decision,
                        "D1",
                    )
                ],
                "launch": [
                    _note(
                        "card-photos",
                        "Keep the card photos or drop them, at the launch",
                        "Ben deferred whether a card's photo stays beside its recipe.",
                        import_plan,
                        "D2",
                    )
                ],
                None: [
                    _note(
                        "print-view",
                        "A print view is the plan's question",
                        "No task covers printing a recipe yet.",
                        import_plan,
                        "Q2",
                    )
                ],
            },
        )

        bikes = self._project(ben, FINISHED_SLUG, now)
        self.db.add(ProjectMember(project_id=bikes.id, user_id=ada.id, joined_at=now))
        self.document_service.bear_draft(bikes, BIKES_DRAFT)
        self.document_service.bear_handbook(bikes, BIKES_HANDBOOK)
        self.document_service.bear_journal(bikes)
        self.document_service.bear_opening(bikes, "Bike repair log", ben, BIKES_OPENING)
        self._save_plan(bikes, "BL-3", "bike-log", BIKES_TASKS, {})
        # Finish turns auto pilot off at its instant, by its person (DB 171).
        self._transitions(
            bikes,
            ben,
            now,
            TransitionKind.OPENED,
            TransitionKind.AUTOPILOT_ON,
            TransitionKind.FINISHED,
            TransitionKind.AUTOPILOT_OFF,
        )
        bikes.state_code = ProjectState.FINISHED
        # A plain Finish puts its archive question (DB 263).
        self.document_service.bear_archive_question(bikes)

        album = self._project(ada, ARCHIVED_SLUG, now)
        self.document_service.bear_draft(album, ALBUM_DRAFT)
        self.document_service.bear_handbook(album, ALBUM_HANDBOOK)
        self.document_service.bear_journal(album)
        self.document_service.bear_opening(album, "Photo album", ada, ALBUM_OPENING)
        self._save_plan(album, "PA-1", "photo-album", ALBUM_TASKS, {})
        self._transitions(
            album, ada, now, TransitionKind.OPENED, TransitionKind.ARCHIVED
        )
        album.archived = True
        self.db.flush()

        return {
            "users": self._count(User, User.kind_code == UserKind.PERSON),
            "projects": self._count(Project),
            "items": self._count(Item),
            "documents": self._count(Document),
            "blocks": self._count(Block),
            "plan tasks": self._count(PlanTask),
            "plan notes": self._count(PlanNote),
            "attachments": self._count(Attachment),
        }

    def load_history(self) -> int:
        """The seed's history (`ScenarioService.history`), in the caller's
        transaction, after the seed (`load_all`): each of its places a
        project of its own under the place's slug, open, Ada's with Ben a
        member, born as a project made with no words of its own is
        (`project`); and the Calls it holds."""
        now = self.db.scalar(select(func.now()))
        assert now is not None
        ada, ben = (self._invented_member(handle) for handle in ("ada", "ben"))
        projects: dict[str, uuid.UUID] = {}
        for place in HISTORY.places:
            project = self._project(ada, place.slug, now)
            self.db.add(
                ProjectMember(project_id=project.id, user_id=ben.id, joined_at=now)
            )
            self._transitions(project, ada, now, TransitionKind.OPENED)
            self.document_service.bear_draft(project, f"# {place.name}\n")
            self.document_service.bear_handbook(project)
            self.document_service.bear_journal(project)
            self.document_service.bear_opening(project, place.name, ada, OPENING_WORDS)
            projects[place.slug] = project.id
        return self.scenario_service.history(projects)

    def person(self, handle: str, name: str | None) -> User:
        """A person on the record as the handle step puts one, under a
        subject no one signs in with; the handle is the name without one.

        Raises:
            ValidationException: the handle is not lower-case letters, digits
                and hyphens.
            InvalidOperationException: the handle is Pilot's or another
                person's.
        """
        return self.people_service.choose_handle(
            AuthContext(
                subject=f"invented-{uuid.uuid4()}", email=None, name=name, roles=set()
            ),
            handle,
        )

    def environment(
        self, environment_id: str, name: str, *, store: bool = False
    ) -> Environment:
        """An environment Pilot has touched, its row as a report of the
        controller's left it; with `store`, the store the record names, of
        Pilot's own created from the store's repository, as the store's
        update records the one it creates, exempt as the store is (F170.1).

        Raises:
            ResourceConflictException: an environment has the id.
            InvalidOperationException: `store`, and the record names a store
                already.
        """
        if self.db.get(Environment, environment_id) is not None:
            raise ResourceConflictException("Environment", environment_id)
        now = datetime.now(UTC)
        environment = Environment(
            id=environment_id, name=name, exempt=store, last_seen_at=now
        )
        if store:
            recorded = recorded_store(self.db)
            if recorded is not None:
                raise InvalidOperationException(
                    f"record {environment_id} as the store",
                    f"the record names the store {recorded} already",
                )
            environment.use_code = EnvironmentUse.STORE
            environment.server_created_at = now
            environment.repo = STORE_REPOSITORY
        self.db.add(environment)
        self.db.flush()
        return environment

    def project(self, spec: InventedProjectCreateSchema) -> Project:
        """A project in the standing `spec` gives, made now by its first
        member: the transitions to that standing, its members in order, its
        draft titled by its name and its plan; past the draft, its handbook,
        born empty as Create project bears it (F129.2), and its opening, the
        first member's words verbatim, titled by its name; with an
        environment, a session there that adds its open items, notices.

        Raises:
            ValidationException: a finished project with auto pilot on, a
                paused project that is not open, a member named twice, open
                items without an environment, or a plan with a fault.
            RecordNotFoundException: a member is no person, or no environment
                has the id.
        """
        operation = "make the project"
        if spec.state is ProjectState.FINISHED and spec.autopilot:
            raise ValidationException(
                f"Cannot {operation} because a finished project has auto pilot off"
            )
        if spec.paused and spec.state is not ProjectState.OPEN:
            raise ValidationException(
                f"Cannot {operation} because only an open project is paused"
            )
        if len(set(spec.members)) < len(spec.members):
            raise ValidationException(
                f"Cannot {operation} because a member is named twice"
            )
        if spec.open_items and spec.environment_id is None:
            raise ValidationException(
                f"Cannot {operation} because its open items need a session's "
                "environment, and no environment_id is given"
            )
        people = [self._invented_member(handle) for handle in spec.members]
        environment = None
        if spec.environment_id is not None:
            environment = self.db.get(Environment, spec.environment_id)
            if environment is None:
                raise RecordNotFoundException("Environment", spec.environment_id)

        now = self.db.scalar(select(func.now()))
        assert now is not None
        project_id = uuid.uuid4()
        draft = spec.state is ProjectState.DRAFT
        project = Project(
            id=project_id,
            slug=None if draft else f"project-{project_id.hex[:12]}",
            state_code=spec.state,
            archived=spec.archived,
            autopilot=spec.autopilot,
            paused=spec.paused,
            unattended=spec.unattended,
            created_by_user_id=people[0].id,
            created_at=now,
        )
        self.db.add(project)
        self.db.flush()
        for person in people:
            self.db.add(
                ProjectMember(project_id=project.id, user_id=person.id, joined_at=now)
            )
            # One flush each: at one instant, the ids keep the joining order.
            self.db.flush()
        kinds = [
            kind
            for kind, written in (
                (TransitionKind.UNATTENDED_ON, spec.unattended),
                (TransitionKind.OPENED, not draft),
                (TransitionKind.FINISHED, spec.state is ProjectState.FINISHED),
                (TransitionKind.AUTOPILOT_ON, spec.autopilot),
                (TransitionKind.PAUSED, spec.paused),
                (TransitionKind.ARCHIVED, spec.archived),
            )
            if written
        ]
        self._transitions(project, people[0], now, *kinds)
        self.document_service.bear_draft(
            project, "" if spec.name is None else f"# {spec.name}\n"
        )
        faults = self.plan_service.save(
            project,
            _invented_plan(spec.ticket, spec.repo, spec.tasks, spec.notes),
        )
        if faults:
            raise ValidationException(
                f"Cannot {operation} because its plan has a fault: "
                + "; ".join(fault.message for fault in faults)
            )
        if not draft:
            self.document_service.bear_handbook(project)
            self.document_service.bear_journal(project)
            self.document_service.bear_opening(
                project,
                "New project" if spec.name is None else spec.name,
                people[0],
                spec.opening,
            )
        if environment is not None:
            session = self._session(project, environment, now)
            for number in range(1, spec.open_items + 1):
                title = f"Notice {number}"
                self.document_service.bear_item(
                    project, "notice", title, session, NOTICE_TEXT.format(title=title)
                )
        return project

    def save_plan(self, project_id: uuid.UUID, spec: InventedPlanSaveSchema) -> None:
        """An agent's save of the project's `plan.json`, taken as the store's
        sync takes it: a step left out is removed and a note left out struck.

        Raises:
            RecordNotFoundException: no project has the id.
            ValidationException: the save has a fault, which changes nothing.
        """
        project = self.db.get(Project, project_id)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        faults = self.plan_service.save(
            project,
            _invented_plan(spec.ticket, spec.repo, spec.tasks, spec.notes),
        )
        if faults:
            raise ValidationException(
                f"Cannot save the plan of project {project_id} because it has a "
                "fault: " + "; ".join(fault.message for fault in faults)
            )

    def item(
        self,
        project_id: uuid.UUID,
        kind: str,
        title: str,
        text: str,
        *,
        by_pilot: bool = False,
    ) -> Item:
        """A prose item of `kind` the project's session adds with `title` and
        `text`, born through the engine's `bear_item`; `by_pilot`, a job of
        Pilot's own adds it instead, one whose turn has ended, as a person's
        close of an item of Pilot's own finds it.

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the project has no session and the item
                is not `by_pilot`, or the text holds a fault.
        """
        project = self.db.get(Project, project_id)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        session = (
            self._job(project)
            if by_pilot
            else self._session_of(project, f"add an item to project {project.id}")
        )
        return self.document_service.bear_item(project, kind, title, session, text)

    def archive_listed(self) -> list[uuid.UUID]:
        """Every project the list shows archived at once, its ids answered:
        the flag alone, no transition written and none of Archive's effects
        run (F128.1), so that `bring_back` of those ids leaves each project as
        it was."""
        return list(
            self.db.scalars(
                update(Project)
                .where(Project.archived.is_(False))
                .values(archived=True)
                .returning(Project.id)
            )
        )

    def bring_back(self, project_ids: Sequence[uuid.UUID]) -> None:
        """The projects listed again by their flag alone, as `archive_listed`
        archived them: no transition written and none of Bring back's
        effects run.

        Raises:
            RecordNotFoundException: an id names no project.
        """
        found = set(
            self.db.scalars(select(Project.id).where(Project.id.in_(project_ids)))
        )
        for project_id in project_ids:
            if project_id not in found:
                raise RecordNotFoundException("Project", str(project_id))
        self.db.execute(
            update(Project).where(Project.id.in_(project_ids)).values(archived=False)
        )

    def sightings(self, project_id: uuid.UUID, handle: str) -> list[uuid.UUID]:
        """The items the person's open membership of the project was alerted
        of, in the order of their ids.

        Raises:
            RecordNotFoundException: No person has the handle, or none of
                theirs is an open membership of the project.
        """
        person = self._invented_member(handle)
        member_id = self.db.scalar(
            select(ProjectMember.id).where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == person.id,
                ProjectMember.left_at.is_(None),
            )
        )
        if member_id is None:
            raise RecordNotFoundException(
                "Project membership", f"{handle} in {project_id}"
            )
        return list(
            self.db.scalars(
                select(ItemSighting.item_id)
                .where(ItemSighting.member_id == member_id)
                .order_by(ItemSighting.item_id)
            )
        )

    def save(self, item_id: uuid.UUID, text: str) -> Ingested:
        """An agent's save of the item's file by the project's session in its
        turn, on the tree's current hash, through the ingest the store's sync
        calls: held on a fault, else merged and published.

        Raises:
            RecordNotFoundException: no item has the id, or its project is
                archived, so the store does not sync its file.
            InvalidOperationException: the project has no session.
        """
        item = self.db.get(Item, item_id)
        if item is None:
            raise RecordNotFoundException("Item", str(item_id))
        project = self.db.get_one(Project, item.project_id)
        document = self.db.get_one(Document, item.id)
        session = self._session_of(project, f"save item {item.id}")
        return self._ingest(project, document, session, text)

    def save_project_document(
        self, project_id: uuid.UUID, role: DocumentRole, text: str
    ) -> Ingested:
        """An agent's save of the project's draft, handbook or journal by the
        project's session in its turn, on the tree's current hash, through the ingest
        the store's sync calls: held on a fault, else merged and published.

        Raises:
            RecordNotFoundException: no project has the id, it has no
                document of the role, as a draft has no handbook and no
                journal, or it is archived, so the store does not sync its file.
            InvalidOperationException: the project has no session.
        """
        project = self.db.get(Project, project_id)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        document = self.db.scalars(
            select(Document).where(
                Document.project_id == project.id, Document.role_code == role
            )
        ).one_or_none()
        if document is None:
            raise RecordNotFoundException(
                f"{role.value.capitalize()} of project", str(project.id)
            )
        session = self._session_of(
            project, f"save the {role.value} of project {project.id}"
        )
        return self._ingest(project, document, session, text)

    def mark_done(self, item_id: uuid.UUID) -> None:
        """Pilot's Done on a document it settled or deferred whole, by the
        project's session, as its `mark` takes it: a `done` Version cut and
        the item done by Pilot, its cause `settled` (F65.2, F86.3).

        Raises:
            RecordNotFoundException: no item has the id.
            InvalidOperationException: the project has no session, or the
                record refuses the Done: the item is no document, it is
                done, or a block of it is unanswered.
        """
        item = self.db.get(Item, item_id)
        if item is None:
            raise RecordNotFoundException("Item", str(item_id))
        project = self.db.get_one(Project, item.project_id)
        self._session_of(project, f"mark item {item.id} done")
        pilot = self.db.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()
        self.record_service.done(item, pilot)

    def end_turn(self, project_id: uuid.UUID) -> None:
        """The turn of the project's session ended, as the relay ends it for
        the documents: its Turns in flight ended, the writing columns of the
        documents it was saving cleared and told to the browsers, a `turn`
        Version cut of each whose published text moved since its last
        Version (design 1 §7).

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the project has no session.
        """
        project = self.db.get(Project, project_id)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        session = self._session_of(project, f"end a turn of project {project.id}")
        now = self.db.scalar(select(func.now()))
        for turn in self.db.scalars(
            select(Turn).where(Turn.session_id == session.id, Turn.ended_at.is_(None))
        ):
            turn.ended_at = now
            session.turn_ended_at = now
        self.document_service.turn_ended(session)

    def register_document(
        self, item_id: uuid.UUID, path: str, tool_use_id: str | None
    ) -> Registration:
        """The document the work item's session wrote at `path` in its
        environment, registered as its worker registers it (F85.1, ruling
        D1): the file read through the controller and parsed now, its text
        read at the end of its run; a minted one the call `tool_use_id`'s
        effect while the session's turn is in flight.

        Raises:
            RecordNotFoundException: no work item has the id.
            AuthorizationException: its session has no turn running, as
                `PilotWorkService.register_document` refuses it.
            InvalidOperationException: its start has given its session no
                environment yet, or the file cannot be registered, as
                `PilotWorkService.register_document` refuses it.
            ExternalServiceException: the controller did not answer, or
                refused for a reason of its own.
        """
        worker = self._worker(item_id, f"register document {path}")
        return self.pilot_work_service.register_document(worker, path, tool_use_id)

    def attach_as_worker(
        self,
        item_id: uuid.UUID,
        path: str,
        to: uuid.UUID | None,
        tool_use_id: str | None,
    ) -> list[Attachment]:
        """The file or the folder the work item's session wrote at `path` in
        its environment, attached as its worker attaches it (F85.2): copied
        through the controller now and hung on the item `to` names, else on
        the work item, the call `tool_use_id`'s effect while the session's
        turn is in flight.

        Raises:
            RecordNotFoundException: no work item has the id, or `to` names no
                item of its project.
            InvalidOperationException: its start has given its session no
                environment yet, or a file cannot be copied, as
                `PilotWorkService.attach_file` refuses it.
            ExternalServiceException: the controller did not answer, or
                refused for a reason of its own.
        """
        worker = self._worker(item_id, f"attach {path}")
        return self.pilot_work_service.attach_file(worker, path, to, tool_use_id)

    def set_progress(
        self, item_id: uuid.UUID, steps: Sequence[ProgressStepRequestSchema]
    ) -> list[ProgressStep]:
        """The work item's list of steps replaced by `steps`, in their order,
        as its worker's `set_progress` replaces it (F85.3, F145.1), its status
        moved on every browser once this commits, while the session's turn is
        in flight.

        Returns:
            The list as it stands, in order.

        Raises:
            RecordNotFoundException: no work item has the id.
            AuthorizationException: its session has no turn running, as
                `PilotWorkService.set_progress` refuses it.
            InvalidOperationException: its start has given its session no
                environment yet, or a code is repeated or a step the call
                leaves not done has a duration, as
                `PilotWorkService.set_progress` refuses it.
        """
        worker = self._worker(item_id, f"set the progress of work item {item_id}")
        return self.pilot_work_service.set_progress(worker, steps)

    def register_debrief(
        self,
        item_id: uuid.UUID,
        debrief: str,
        entries: Sequence[DebriefEntryRequestSchema],
        *,
        subject: str | None = None,
        completes: bool = True,
        figures: str | None = None,
    ) -> list[DebriefEntry]:
        """The work item's debrief, `debrief` and its `entries` in their
        order, with the `subject` it names, whether it `completes` it and
        the loop's `figures`, stored once as its worker's `register_debrief`
        stores it (F85.5; DB 323 to 325, 608, 635), while the session's turn
        is in flight; its line shows it once the turn ends (DB 329).

        Returns:
            The entries stored, in order.

        Raises:
            RecordNotFoundException: no work item has the id.
            AuthorizationException: its session has no turn running, as
                `PilotWorkService.register_debrief` refuses it.
            InvalidOperationException: its start has given its session no
                environment yet, or it has its debrief already, as
                `PilotWorkService.register_debrief` refuses it.
        """
        worker = self._worker(item_id, f"register the debrief of work item {item_id}")
        return self.pilot_work_service.register_debrief(
            worker,
            debrief,
            entries,
            subject=subject,
            completes=completes,
            figures=figures,
        )

    def write_notable(self, item_id: uuid.UUID, text: str) -> NotableOutcome:
        """Pilot's lines `text` on the work item's debrief, written as the
        pass's `write_notable` writes them (F52.4; DB 636), with no pass.

        Raises:
            RecordNotFoundException: no work item has the id.
            InvalidOperationException: the work item gave no debrief.
        """
        replaced = self.record_service.write_notable(item_id, text)
        return "replaced" if replaced else "written"

    def work(
        self,
        project_id: uuid.UUID,
        repo: str | None,
        *,
        environment: str | None,
        title: str,
        brief: str,
        cwd: str,
        step: str | None,
        claims: Sequence[str],
        researches: Sequence[str],
    ) -> Work:
        """A work item placed by the repository `repo`, or in the environment
        `environment` by name, exactly one of them given, and its session
        started, as every work item's start is (DB 344), named for the
        claimed actions `claims` and for the blocks `researches` whose facts
        it checks, by their blocks' ids, as a pass's `add_item` names them
        (F21.6, F52.3; DB 261, 293). The environment's row is made on Pilot's
        first touch of it, as `add_item` makes it.

        Raises:
            RecordNotFoundException: no project has the id, its plan has no
                task `step`, a claimed or researched block's item is not of
                the project, its document has no such block, or the
                controller has no environment `environment`.
            InvalidOperationException: the record refuses a claim or a
                research; no controller is configured, the environment is
                the store's, or the project is finished or archived.
            ExternalServiceException: the controller did not answer the read
                of the environment, or failed otherwise.
        """
        project = self.db.get(Project, project_id)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        if environment is not None:
            # Before any lock: it asks the controller.
            self.session_start_service.named_environment(self.db, environment)
        claimed = self.record_service.claimable(project, claims, "add a work item")
        researched = self.record_service.researchable(
            project, researches, "add a work item"
        )
        if environment is not None:
            work = self.session_start_service.start_work_in(
                self.db,
                project_id,
                environment,
                title=title,
                brief=brief,
                message=brief,
                cwd=cwd,
                plan_task_id=step,
            )
        else:
            # The route's schema let through a work item with one placement.
            assert repo is not None
            work = self.session_start_service.start_work(
                self.db,
                project_id,
                repo,
                title=title,
                brief=brief,
                message=brief,
                cwd=cwd,
                plan_task_id=step,
            )
        self.record_service.give(project, work, claimed)
        self.record_service.research(project, work, researched)
        return work

    def wait(self, project_id: uuid.UUID, spec: InventedWaitCreateSchema) -> Item:
        """A wait the project's session adds as `add_item` adds one (F86.1),
        through `WaitService`, with its refusals, placed at `spec.placed_at`:
        its times moved back to then, as a wait added then reads, so that a
        timed wait's due time is passed with no wait for it.

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the project has no session,
                `placed_at` is ahead or not before the due time, or the add
                refuses the wait.
        """
        project = self.db.get(Project, project_id)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        operation = f"add a {spec.kind} item to project {project.id}"
        session = self._session_of(project, operation)
        now = datetime.now(UTC)
        placed_at = spec.placed_at or now
        if placed_at > now:
            raise InvalidOperationException(operation, "its `placed_at` is ahead")
        if spec.due_at is not None and spec.due_at <= placed_at:
            raise InvalidOperationException(
                operation,
                f"its due time, {utc_time(spec.due_at)}, is not after its"
                f" `placed_at`, {utc_time(placed_at)}",
            )
        if spec.kind == CARD_WAIT:
            # The schema gives a card wait its two lists.
            assert spec.cards is not None and spec.states is not None
            item = self.wait_service.add_card_wait(
                project, session, spec.title, spec.cards, spec.states, None
            )
        else:
            assert spec.due_at is not None
            item = self.wait_service.add_timed_wait(
                project, session, spec.title, spec.due_at + (now - placed_at), None
            )
        if spec.placed_at is not None:
            item.created_at = placed_at
            wait = self.db.get_one(Wait, item.id)
            wait.due_at = spec.due_at
            self.db.flush()
            self.view_service.timeline_moved(project)
        return item

    def wait_run(self, item_id: uuid.UUID) -> Work:
        """The wait's run placed now, as the batcher places it once its oldest
        pending firing is a quiet window old (F136.4), the window passed:
        read under its Project's row and its Wait's (`WaitService.hold_batch`).

        Raises:
            RecordNotFoundException: no wait has the id.
            InvalidOperationException: no run of it is due, it being done, its
                project not open, no firing of it pending, or a run of it in
                flight; or no controller or no store environment is
                configured.
        """
        item = self._wait(item_id)
        held = self.wait_service.hold_batch(item.project_id, item.id, datetime.now(UTC))
        if held is None:
            raise InvalidOperationException(
                f"place the run of wait {item.id}",
                "no run of it is due: it is done, its project is not open, no"
                " firing of it is pending, or a run of it is in flight",
            )
        return self.job_service.wait_fired(*held)

    def close_wait(self, item_id: uuid.UUID, note: str) -> None:
        """Pilot's `done` on the open wait with `note`, as its `mark` closes
        one (F27.4), under its project's row, as `mark` holds it: by the
        wait's latest run briefed, else by the project's session started
        last.

        Raises:
            RecordNotFoundException: no wait has the id.
            InvalidOperationException: it has no run briefed and the project
                no session, or the close refuses it: the project is archived
                or the wait done.
        """
        item = self._wait(item_id)
        project = self.db.scalars(
            select(Project)
            .where(Project.id == item.project_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).one()
        run = self.db.scalar(
            select(Work.id)
            .join(Item, Item.id == Work.id)
            .join(AgentSession, AgentSession.id == Work.id)
            .where(
                Work.trigger_code == WorkTrigger.WAIT_FIRED,
                Work.trigger_item_id == item.id,
                AgentSession.turns > 0,
            )
            .order_by(Item.seq.desc())
            .limit(1)
        )
        by = (
            run
            if run is not None
            else self._session_of(project, f"mark item {item.id} done").id
        )
        pilot = self.db.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()
        self.wait_service.close(
            project, self.db.get_one(Wait, item.id), pilot, by, note
        )

    def ask_writer(
        self, item_id: uuid.UUID, questions: Sequence[InventedWriterQuestionSchema]
    ) -> list[str]:
        """The pre-ruling pass's `questions` to the writer of the registered
        document, each about a block of it by its local id, asked as its
        `ask_writer` asks them (F86.8): in the one Turn of a job's Session of
        the item's project placed for the pass, the server's, ended once they
        are asked, the Session idle with nothing started.

        Returns:
            The local ids of the document's blocks its writer is asked about

        Raises:
            RecordNotFoundException: no item has the id, or its document has no
                such block.
            InvalidOperationException: the item is no registered document or
                is done, or a block is answered or was asked about already.
        """
        item = self._existing(item_id)
        asked: list[str] = []
        with self._in_a_pass(item) as brain:
            for asking in questions:
                asked = self.pilot_store_service.ask_writer(
                    brain, f"{item.id}/{asking.block}", asking.question
                )
        return asked

    def note(
        self,
        item_id: uuid.UUID,
        block: str | None,
        *,
        text: str | None,
        suggested_answer: str | None,
        suggested_note: str | None,
        offer: str | None,
    ) -> StandingOutcome:
        """Pilot's note on the block `block`, by its local id, of the open
        prose item, or with none on the item as a whole, written as the
        pre-ruling pass's `note` writes it (F86.10), in the one Turn of a
        job's Session of the item's project placed for the pass, ended once
        it is written, the Session idle with nothing started. None of the
        four takes the standing note off.

        Raises:
            RecordNotFoundException: no item has the id, or its document has no
                such block.
            InvalidOperationException: as `note` refuses the call.
        """
        item = self._existing(item_id)
        with self._in_a_pass(item) as brain:
            return self.pilot_store_service.note(
                brain,
                item.id,
                None if block is None else f"{item.id}/{block}",
                text=text,
                suggested_answer=suggested_answer,
                suggested_note=suggested_note,
                offer=offer,
            )

    def alert(
        self, item_id: uuid.UUID, *, text: str | None, awaits: str | None
    ) -> StandingOutcome:
        """Pilot's alert on the open prose item that the block `awaits`,
        `<item id>/<local id>`, of another open item comes before its Send,
        written as the pre-ruling pass's `alert` writes it (F86.11), in a
        pass's Turn as `note` writes one. Neither takes the standing alert
        off.

        Raises:
            RecordNotFoundException: no item has the id, or the awaited block
                is not of the project.
            InvalidOperationException: as `alert` refuses the call.
        """
        item = self._existing(item_id)
        with self._in_a_pass(item) as brain:
            return self.pilot_store_service.alert(
                brain, item.id, text=text, awaits=awaits
            )

    def _existing(self, item_id: uuid.UUID) -> Item:
        item = self.db.get(Item, item_id)
        if item is None:
            raise RecordNotFoundException("Item", str(item_id))
        return item

    @contextmanager
    def _in_a_pass(self, item: Item) -> Iterator[Brain]:
        """The brain of a job's Session of `item`'s project placed for a
        pre-ruling pass, the server's, its one Turn running while the block
        runs and ended after it, the Session idle with nothing started."""
        now = self.db.scalar(select(func.now()))
        assert now is not None
        session = AgentSession(
            project_id=item.project_id,
            kind_code=JOB,
            cwd=STORE_REPO,
            token_hash=hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
            state_code=SessionState.RUNNING,
            turns=1,
            turn_started_at=now,
        )
        self.db.add(session)
        self.db.flush()
        turn = Turn(
            session_id=session.id,
            seq=1,
            message=PASS_BRIEF,
            started_at=now,
            cause_code=TurnCause.BRIEF,
        )
        self.db.add(turn)
        self.db.flush()
        yield Brain(session.id, project_id_of(session), JOB)
        turn.ended_at = now
        session.state_code = SessionState.IDLE
        session.turn_ended_at = now
        self.db.flush()

    def clarify(self, item_id: uuid.UUID, reply: str | None) -> AgentSession:
        """The clarification run of the pre-ruling pass that asked about the
        registered document's blocks (`ask_writer`), with the writer's
        `reply`, or placed to run with none (F52.2; DB 254, 255). A spec's
        pass, which has no work item, is given one: the job after the turn of
        the run that registered the document, done. The run is placed on that
        run's conversation and in its environment, titled and its first Turn
        written as the pass's end places it. With `reply`, its turn is ended
        with it and its work item done: no controller call is made, and no
        job follows. With none, it is placed as the pass's end places it
        (`SessionStartService.clarify`), through the gate, its start run once
        this commits, its turn's end recording the reply.

        Returns:
            The clarification run's Session

        Raises:
            RecordNotFoundException: no item has the id.
            InvalidOperationException: its writer was asked nothing, or the
                pass that asked has its clarification run already; with no
                `reply`, the project is finished or archived.
        """
        item = self.db.get(Item, item_id)
        if item is None:
            raise RecordNotFoundException("Item", str(item_id))
        operation = f"place the clarification run of item {item_id}"
        pass_id = self.db.scalars(
            select(Turn.session_id)
            .join(WriterQuestion, WriterQuestion.turn_id == Turn.id)
            .join(Block, Block.id == WriterQuestion.block_id)
            .where(Block.document_id == item.id)
            .order_by(WriterQuestion.id)
            .limit(1)
        ).first()
        if pass_id is None:
            raise InvalidOperationException(operation, "its writer was asked nothing")
        if self.db.scalar(select(exists().where(ClarificationRun.pass_id == pass_id))):
            raise InvalidOperationException(
                operation, "the pass that asked has its clarification run already"
            )
        project = self.db.get_one(Project, item.project_id)
        # A registered document is a worker's run's (F85.1).
        assert item.created_by_session_id is not None
        writer = self.db.get_one(AgentSession, item.created_by_session_id)
        now = self.db.scalar(select(func.now()))
        assert now is not None
        if self.db.get(Work, pass_id) is None:
            self.record_service.place_work(
                project,
                self.db.get_one(AgentSession, pass_id),
                PASS_TITLE,
                trigger=WorkTrigger.WORKER_TURN_ENDED,
                trigger_item_id=writer.id,
            )
            self.record_service.work_done(pass_id, now)
        questions = asked(self.db, pass_id)
        if reply is None:
            self.document_service.lock_project(project)
            return self.session_start_service.clarify(
                self.db,
                project,
                pass_id,
                writer.id,
                title(questions),
                message(questions),
            )
        run = AgentSession(
            project_id=project.id,
            environment_id=writer.environment_id,
            kind_code=WORK_KIND,
            conversation_id=writer.conversation_id,
            cwd=writer.cwd,
            agent=writer.agent,
            token_hash=hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
            state_code=SessionState.IDLE,
            turns=1,
            turn_started_at=now,
            turn_ended_at=now,
        )
        self.db.add(run)
        self.db.flush()
        turn = Turn(
            session_id=run.id,
            seq=1,
            message=message(questions),
            started_at=now,
            cause_code=TurnCause.CLARIFICATION,
        )
        turn.ended_at = now
        self.db.add(turn)
        self.record_service.place_work(
            project,
            run,
            title(questions),
            repo=self.db.get_one(Work, writer.id).repo,
        )
        self.db.add(
            ClarificationRun(id=run.id, pass_id=pass_id, reply=reply, replied_at=now)
        )
        self.record_service.work_done(run.id, now)
        self.db.flush()
        return run

    def answer_in_chat(
        self,
        project_id: uuid.UUID,
        block_id: str,
        value: str,
        person: str,
        *,
        note: str | None,
        to: str | None,
        tool_use_id: str | None,
    ) -> EffectLine:
        """The answer `value` of the person whose handle is `person` to the
        block `block_id`, `<item id>/<local id>`, or `project.md/<local id>` in
        a draft's definition chat, recorded through the project's open chat as
        its brain's `answer` records it (F42.1,
        F86.2), with `note` and, for `deferred`, `to`: the call
        `tool_use_id`'s effect in the chat's Turn in flight, the place *In the
        chat* goes to (F42.3).

        Raises:
            RecordNotFoundException: no project has the id, the block is not
                of it, or no person has the handle.
            InvalidOperationException: the project has no chat open, its chat
                has no turn in flight, or the record refuses the answer.
        """
        return self.pilot_store_service.answer(
            self._chats_brain(
                project_id,
                f"answer block {block_id} in the chat of project {project_id}",
            ),
            block_id,
            value,
            person,
            note=note,
            to=to,
            tool_use_id=tool_use_id,
        )

    def cancel_in_chat(
        self,
        project_id: uuid.UUID,
        item_id: uuid.UUID,
        person: str,
        *,
        tool_use_id: str | None,
    ) -> EffectLine:
        """The ask `item_id` called off on the word of the person whose handle
        is `person`, through the project's open chat as its brain's
        `cancel_ask` calls it off (DB 297): the call `tool_use_id`'s effect
        in the chat's Turn in flight.

        Raises:
            RecordNotFoundException: no project has the id, the item is not
                of it, or no person has the handle.
            InvalidOperationException: the project has no chat open, its chat
                has no turn in flight, or the record refuses the cancel.
        """
        return self.pilot_store_service.cancel_ask(
            self._chats_brain(
                project_id,
                f"cancel item {item_id} in the chat of project {project_id}",
            ),
            item_id,
            person,
            tool_use_id,
        )

    def stop_in_chat(
        self,
        project_id: uuid.UUID,
        item_id: uuid.UUID,
        *,
        reason: str | None,
        tool_use_id: str | None,
    ) -> EffectLine:
        """The work item `item_id` stopped by Pilot through the project's open
        chat as its brain's `stop_work` stops it (F86.4) and, with `reason`,
        closes it for good (DB 345): the call `tool_use_id`'s effect in the
        chat's Turn in flight.

        Raises:
            RecordNotFoundException: no project has the id, or the item is
                not of it.
            InvalidOperationException: the project has no chat open, its chat
                has no turn in flight, or the stop or the close is refused.
        """
        return self.pilot_store_service.stop_work(
            self._chats_brain(
                project_id,
                f"stop item {item_id} in the chat of project {project_id}",
            ),
            item_id,
            tool_use_id,
            reason=reason,
        )

    def finish_in_chat(
        self, project_id: uuid.UUID, *, archive: bool, tool_use_id: str | None
    ) -> EffectLine:
        """The project finished through its open chat as its brain's `finish`
        finishes it (F86.5), with `archive` Finish and archive: the call
        `tool_use_id`'s effect in the chat's Turn in flight, whose author the
        archive is recorded under.

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the project has no chat open, its chat
                has no turn in flight, or the project's standing does not
                allow Finish.
        """
        return self.pilot_store_service.finish(
            self._chats_brain(project_id, f"finish project {project_id} in its chat"),
            tool_use_id,
            archive=archive,
        )

    def _chats_brain(self, project_id: uuid.UUID, operation: str) -> Brain:
        """The brain of the project's open chat, its turn in flight, read as
        pilot-store's gate reads it (`turn_running`).

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the project has no chat open, or its
                chat has no turn in flight.
        """
        if self.db.get(Project, project_id) is None:
            raise RecordNotFoundException("Project", str(project_id))
        chat = self.db.scalars(
            select(AgentSession)
            .join(Chat, Chat.id == AgentSession.id)
            .where(Chat.project_id == project_id, Chat.closed_at.is_(None))
        ).one_or_none()
        if chat is None:
            raise InvalidOperationException(operation, "the project has no chat open")
        if not turn_running(self.db, chat, self.session_uses.of(chat)):
            raise InvalidOperationException(operation, "its chat has no turn in flight")
        return Brain(chat.id, project_id, chat.kind_code)

    def attach(
        self, item_id: uuid.UUID, files: Sequence[InventedFileSchema]
    ) -> list[Attachment]:
        """`files` hung on the item, copied from the session's working folder
        by the project's session in one call: one batch, the project's next,
        after the item's attachments.

        Raises:
            ValidationException: a file is over 16 MiB.
            RecordNotFoundException: no item has the id.
            InvalidOperationException: the project has no session.
        """
        item = self.db.get(Item, item_id)
        if item is None:
            raise RecordNotFoundException("Item", str(item_id))
        project = self.db.get_one(Project, item.project_id)
        return self._copied(project, item, files, f"attach files to item {item.id}")

    def attach_to_draft(
        self, project_id: uuid.UUID, files: Sequence[InventedFileSchema]
    ) -> list[Attachment]:
        """`files` copied into the draft from the session's working folder by
        the project's session in one call, as its definition chat's
        `attach_file` copies them with no `to` (F36.6): one batch, the
        project's next, hung on nothing.

        Raises:
            ValidationException: a file is over 16 MiB.
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the project is no draft, or has no
                session.
        """
        project = self.db.get(Project, project_id)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        operation = f"attach files to the draft of project {project.id}"
        if project.state_code is not ProjectState.DRAFT:
            raise InvalidOperationException(
                operation, "the project is no draft: a file hangs on nothing in one"
            )
        return self._copied(project, None, files, operation)

    def _copied(
        self,
        project: Project,
        item: Item | None,
        files: Sequence[InventedFileSchema],
        operation: str,
    ) -> list[Attachment]:
        """`files` copied by the project's session in one call, hung on `item`
        or on nothing."""
        session = self._session_of(project, operation)
        # A spec makes the project's sessions with an environment_id.
        assert session.environment_id is not None
        return self.attach_service.attach(
            item,
            session,
            [
                Copy(
                    file.title,
                    file.filename,
                    file.content_type,
                    file.content,
                    f"{session.cwd}/{file.filename}",
                )
                for file in files
            ],
            environment_id=session.environment_id,
        )

    def _ingest(
        self, project: Project, document: Document, session: AgentSession, text: str
    ) -> Ingested:
        self._saving_turn(session)
        return self.ingest_service.ingest(
            tree_path(project, document.path),
            text.encode(),
            self.tree_service.hash(project, document),
            self.db.get_one(Environment, session.environment_id),
            session,
        )

    def _saving_turn(self, session: AgentSession) -> None:
        """A Turn of `session` in flight, opened when it has none, sent as a
        brief: a save that lands after its session's turn ended writes no
        document (design 1 §7)."""
        in_flight = Turn.session_id == session.id, Turn.ended_at.is_(None)
        if self.db.scalar(select(exists().where(*in_flight))):
            return
        now = self.db.scalar(select(func.now()))
        assert now is not None
        seq = self.db.scalar(
            select(func.coalesce(func.max(Turn.seq), 0) + 1).where(
                Turn.session_id == session.id
            )
        )
        self.db.add(
            Turn(
                session_id=session.id,
                seq=seq,
                message=SAVING_BRIEF,
                started_at=now,
                cause_code=TurnCause.BRIEF,
            )
        )
        session.turns += 1
        session.turn_started_at, session.turn_ended_at = now, None
        self.db.flush()

    def _worker(self, item_id: uuid.UUID, operation: str) -> Worker:
        """The work item's Session, as its bearer names it to `pilot-work`."""
        item = self.db.get(Item, item_id)
        if item is None or item.kind_code != WORK:
            raise RecordNotFoundException("Work item", str(item_id))
        session = self.db.get_one(AgentSession, item.id)
        if session.environment_id is None:
            raise InvalidOperationException(
                operation, f"work item {item.id} has no environment yet"
            )
        return Worker(
            session.id, project_id_of(session), session.environment_id, item.id
        )

    def _wait(self, item_id: uuid.UUID) -> Item:
        item = self.db.get(Item, item_id)
        if item is None or item.kind_code not in WAITS:
            raise RecordNotFoundException("Wait", str(item_id))
        return item

    def _session_of(self, project: Project, operation: str) -> AgentSession:
        """The project's session started last."""
        session = self.db.scalars(
            select(AgentSession)
            .where(AgentSession.project_id == project.id)
            .order_by(AgentSession.started_at.desc().nulls_last(), AgentSession.id)
            .limit(1)
        ).first()
        if session is None:
            raise InvalidOperationException(
                operation,
                "the project has no session: make it with an environment_id",
            )
        return session

    def _job(self, project: Project) -> AgentSession:
        """A job of Pilot's own of `project`, in the store, idle, with no work
        item of its own."""
        session = AgentSession(
            project_id=project.id,
            kind_code=JOB,
            cwd=STORE_REPO,
            token_hash=hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
            state_code=SessionState.IDLE,
        )
        self.db.add(session)
        self.db.flush()
        return session

    def _invented_member(self, handle: str) -> User:
        person = self.db.scalars(
            select(User).where(User.handle == handle, User.kind_code == UserKind.PERSON)
        ).first()
        if person is None:
            raise RecordNotFoundException("Person", handle)
        return person

    def _session(
        self, project: Project, environment: Environment, now: datetime
    ) -> AgentSession:
        """An idle work session of `project` in `environment`."""
        session = AgentSession(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Invented",
            token_hash=hashlib.sha256(project.id.bytes).hexdigest(),
            state_code=SessionState.IDLE,
            started_at=now,
        )
        self.db.add(session)
        self.db.flush()
        return session

    def _debriefed_run(
        self,
        project: Project,
        environment: Environment,
        now: datetime,
        title: str,
        debrief: str,
        entry: tuple[str, str, int, str],
        completes: bool,
        took: int,
        notable: str | None,
    ) -> None:
        """A worker's run of `project` in `environment` on the task `build`,
        titled `title`, its debrief `debrief` with its one `entry`, naming
        `DEBRIEF_SUBJECT` and whether it `completes` it, as its
        `register_debrief` stores them, and done at `now`, at the end of its
        one turn, which `took` that many seconds, its stage's time (DB 637);
        with Pilot's lines `notable` on it, if any, and the debrief's notice
        where it completes, placed as the end of the job after its turn
        places it (DB 609), the seed holding no job. Its session has no
        start, so that the session started last, the one the testing routes
        act through (`_session_of`), stays the one that added the items."""
        session = AgentSession(
            project_id=project.id,
            environment_id=environment.id,
            kind_code=WORK_KIND,
            cwd="/work/RecipeBox",
            token_hash=hashlib.sha256(title.encode()).hexdigest(),
            state_code=SessionState.IDLE,
        )
        self.db.add(session)
        self.db.flush()
        work = self.record_service.place_work(project, session, title, "build")
        work.debrief = debrief
        work.debrief_subject = DEBRIEF_SUBJECT
        work.debrief_completes = completes
        section, role, duration, words = entry
        self.db.add(
            DebriefEntry(
                work_id=work.id,
                position=1,
                section=section,
                round=1,
                role=role,
                duration=duration,
                words=words,
            )
        )
        started = now - timedelta(seconds=took)
        session.turns, session.turn_started_at, session.turn_ended_at = 1, started, now
        self.db.add(
            Turn(
                session_id=session.id,
                seq=1,
                message=title,
                started_at=started,
                ended_at=now,
                cause_code=TurnCause.BRIEF,
            )
        )
        self.db.flush()
        self.record_service.work_done(work.id, now)
        if notable is not None:
            self.record_service.write_notable(work.id, notable)
        self.record_service.place_debrief_notice(
            project, self.db.get_one(Item, work.id)
        )

    def _transitions(
        self, project: Project, by: User, at: datetime, *kinds: TransitionKind
    ) -> None:
        """The transitions of `kinds`, in their order, at one instant."""
        for kind in kinds:
            self.db.add(
                ProjectTransition(
                    project_id=project.id, kind_code=kind, at=at, by_user_id=by.id
                )
            )
            # One flush each: at one instant, the ids keep `kinds`' order.
            self.db.flush()

    def _person(self, handle: str, name: str, avatar_slot: int) -> User:
        user = User(
            kind_code=UserKind.PERSON,
            subject=f"example-{handle}",
            handle=handle,
            name=name,
            email=f"{handle}@example.com",
            avatar_slot=avatar_slot,
        )
        self.db.add(user)
        self.db.flush()
        return user

    def _project(self, creator: User, slug: str | None, now: datetime) -> Project:
        """A project `creator` made at `now`, with the creator's membership
        (DB 156); open with `slug`, else a draft."""
        project = Project(
            slug=slug,
            state_code=ProjectState.DRAFT if slug is None else ProjectState.OPEN,
            created_by_user_id=creator.id,
            created_at=now,
        )
        self.db.add(project)
        self.db.flush()
        self.db.add(
            ProjectMember(project_id=project.id, user_id=creator.id, joined_at=now)
        )
        return project

    def _item(
        self, project: Project, session: AgentSession, kind: str, text: str
    ) -> Item:
        """A prose item `session` added, titled by its text's heading."""
        title = next(line[2:] for line in text.splitlines() if line.startswith("# "))
        return self.document_service.bear_item(project, kind, title, session, text)

    def _document(self, item: Item) -> Document:
        return self.db.get_one(Document, item.id)

    def _save_plan(
        self,
        project: Project,
        ticket: str,
        repo: str,
        tasks: list[tuple[str, str, str]],
        notes: dict[str | None, list[dict[str, Any]]],
    ) -> None:
        """Save `plan.json` as the agent would, `notes` by task id, the
        plan's own under none: a task left out is removed."""
        plan = _plan_json(
            ticket,
            repo,
            [
                {
                    "id": task_id,
                    "title": title,
                    "status": status,
                    "notes": notes.get(task_id, []),
                }
                for task_id, title, status in tasks
            ],
            notes.get(None, []),
        )
        faults = self.plan_service.save(project, plan)
        if faults:
            raise InvalidOperationException(
                f"seed the plan of project {project.slug}",
                "; ".join(fault.message for fault in faults),
            )

    def _count(self, model: Any, *where: Any) -> int:
        return (
            self.db.scalar(select(func.count()).select_from(model).where(*where)) or 0
        )


def _plan_json(
    ticket: str | None,
    repo: str | None,
    tasks: list[dict[str, Any]],
    notes: list[dict[str, Any]],
) -> bytes:
    """A save of `plan.json`: the ticket, the repo, the tasks with their
    notes, and the plan's own notes."""
    return json.dumps(
        {"ticket": ticket, "repo": repo, "tasks": tasks, "notes": notes}
    ).encode()


def _invented_plan(
    ticket: str | None,
    repo: str | None,
    tasks: list[InventedTaskSchema],
    notes: list[InventedNoteSchema],
) -> bytes:
    """A save of `plan.json` of an invented plan's steps, with their notes,
    and its own notes."""
    return _plan_json(
        ticket,
        repo,
        [
            {
                "id": task.id,
                "title": task.title,
                "status": task.status.value,
                "notes": [note.model_dump() for note in task.notes],
            }
            for task in tasks
        ],
        [note.model_dump() for note in notes],
    )


def _note(
    note_id: str, summary: str, content: str, item: Item, local_id: str
) -> dict[str, Any]:
    """An open note naming block `local_id` of `item` (TD §4.9)."""
    return {
        "id": note_id,
        "summary": summary,
        "content": content,
        "refs": [f"{item.id}/{local_id}"],
    }
