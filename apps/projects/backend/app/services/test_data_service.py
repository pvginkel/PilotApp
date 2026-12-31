"""The invented record: the dev stack's seed, which `cli load-test-data`
loads into the dev database and into the seed every Playwright worker clones,
and the environments, projects, items, agent saves and Pilot's marks,
and the brain's waits, their runs and their close, a spec or the dev stage's
deployed check makes through `/api/projects/testing/` (TEST-6, D027).

Documents, attachments, the record's writes and the plan go through the
engine's own operations, so the seed is a record the engine could have
produced. The people are copies of those of Core's own seed, taken as Core's
are. The rows the engine does not write (projects with their members and
transitions, an environment, the session that added the items, and the sessions
and debriefs of two runs, the second with its debrief's notice, placed as the end
of its pass places it) are written through the models. Beside it the seed holds a
history of the fleet's work over the weeks before its load (`load_history`),
drawn from a fixed seed. Every name and text in it is invented: this repository
is public.
"""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from pilot_core_client.people import UserSchema
from sqlalchemy import func, select

from app.engine.attachments import Copy
from app.engine.views import utc_time
from app.exceptions import InvalidOperationException
from app.models import (
    Attachment,
    Block,
    DebriefEntry,
    Document,
    Environment,
    Item,
    PlanNote,
    PlanTask,
    Project,
    ProjectMember,
    Turn,
    User,
)
from app.models import Session as AgentSession
from app.models.reference import (
    AnswerChannel,
    ProjectState,
    SessionState,
    TransitionKind,
    TurnCause,
    UserKind,
)
from app.schemas.testing_record import OPENING_WORDS
from app.services.people_copy import PeopleCopy
from app.services.scenario_service import HISTORY
from app.services.start_gate import WORK_KIND
from app.services.test_data_pilot import PilotLayer
from app.services.test_data_record import _plan_json

SLUG = "recipe-box"
"""The open project's slug; the draft beside it has none."""

FINISHED_SLUG = "bike-log"
ARCHIVED_SLUG = "photo-album"

ENVIRONMENT_ID = "example-recipes-1"

PILOT = UserSchema(
    id=uuid.UUID("957ba600-3076-4a6a-8db9-cf551c6476c0"),
    kind="agent",
    subject=None,
    handle="agent",
    name="Pilot",
    email=None,
    avatar_slot=None,
    alarms=True,
    created_at=datetime(2026, 10, 2, 8, 0, tzinfo=UTC),
)
"""Pilot itself, under the id that it has in every new database of Core's
(apps/core/backend/alembic/versions/)."""

PEOPLE = [
    PILOT,
    UserSchema(
        id=uuid.UUID("6a1aae0b-8079-424a-80a2-147b8acc5f90"),
        kind="person",
        subject="example-ada",
        handle="ada",
        name="Ada Example",
        email="ada@example.com",
        avatar_slot=1,
        alarms=True,
        created_at=datetime(2026, 10, 2, 9, 0, tzinfo=UTC),
    ),
    UserSchema(
        id=uuid.UUID("19993c01-4c8b-491b-9234-e3e14523c698"),
        kind="person",
        subject="example-ben",
        handle="ben",
        name="Ben Example",
        email="ben@example.com",
        avatar_slot=2,
        alarms=True,
        created_at=datetime(2026, 10, 5, 9, 0, tzinfo=UTC),
    ),
]
"""The seed's people as the copy has them of the Core that has its own seed: the
same ids and the same values (apps/core/backend/app/services/test_data_service.py).
So the two databases fit, whichever of them was loaded first."""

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


class TestDataService(PilotLayer):
    def load_all(self) -> dict[str, int]:
        """Seed the record into an empty database, in the caller's
        transaction, which has read and written nothing yet, and return how
        many rows of each kind it holds. Agents has its environment first, in
        a transaction of its own."""
        environment = self._invented_environment(ENVIRONMENT_ID, "Recipes-1")
        # The transaction's time, the one the rows' server defaults take.
        now = self.db.scalar(select(func.now()))
        assert now is not None
        PeopleCopy(self.db).take_all(PEOPLE)
        ada, ben = (self._invented_member(handle) for handle in ("ada", "ben"))

        garden = self._project(ada, None, now)
        self.document_service.bear_draft(garden, GARDEN_DRAFT)

        recipes = self._project(ada, SLUG, now)
        self.db.add(ProjectMember(project_id=recipes.id, user_id=ben.id, joined_at=now))
        self._transitions(recipes, ada, now, TransitionKind.OPENED)
        self.document_service.bear_draft(recipes, RECIPE_DRAFT)
        self.document_service.bear_handbook(recipes, HANDBOOK)
        self.document_service.bear_journal(recipes)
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
