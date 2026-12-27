"""The helpers the label write's tests share."""

from datetime import timedelta
from typing import Any

from pilot_collection.publication import PublicationSchema
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.models import (
    Call,
    CIBuild,
    CIWait,
    ContextPart,
    Event,
    Launch,
    RuleBreach,
    Segment,
    Test,
    TestFailure,
    TestRun,
    TestSuite,
    ToolCall,
    Transcript,
    WorkUnit,
    WorkUnitMeasure,
)
from tests.support.publications import (
    appended,
    call,
    context_part,
    event,
    labelling,
    launch,
    prompt,
    tool_call,
    whole,
)
from tests.support.transcripts import STARTED

OPENING = (
    "Cook the spring menu's soup, and taste it before it goes out.\n\n"
    "# Orientation digest — the soup\n\n"
    "## The menu\n\nFour dishes, the soup first; the guests come at eight.\n\n"
    "## The pantry (as stocked this morning)\n\nLeeks, stock and cream.\n"
)


"""An invented opening prompt that holds a digest, as a dispatch's does."""


SUITE = "RecipeBox/backend/test"


JOB = "RecipeBox/Build-Main"


DEPLOY = "RecipeBox/Deploy"


MENU, STARTERS, SOUP, AGAIN, BREAD = (
    "spring",
    "spring|starters",
    "spring|starters|soup",
    "spring|starters|soup.2",
    "spring|starters|bread",
)


def _at(minutes: float) -> str:
    return (STARTED + timedelta(minutes=minutes)).isoformat()


def _digest(text: str) -> list[dict[str, Any]]:
    """The digest's sections as the labeller's page reads them: one per
    `## ` heading of the block that opens `# Orientation digest —`, named by
    its heading up to its first ` (`, its characters the section's length
    with its heading."""
    block = text[text.index("# Orientation digest —") :]
    sections = block.split("\n## ")[1:]
    return [
        {
            "name": section.split("\n", 1)[0].split(" (", 1)[0],
            "characters": len(("## " + section).rstrip("\n")),
        }
        for section in sections
    ]


SECTIONS = _digest(OPENING)


def _published(**overrides: Any) -> PublicationSchema:
    """The main thread: two Launches, three Calls. The first Call carries
    the opening prompt, the second places an order and runs a timer, the
    third runs the tests and waits on a build, each Call an Event of the
    collector's but the second."""
    values: dict[str, Any] = {
        "launches": [
            launch(ended_at=_at(2.5), prompts=[prompt(characters=len(OPENING))]),
            launch(started_at=_at(2.6), prompts=[prompt(received_at=_at(2.6))]),
        ],
        "calls": [
            call(
                1,
                prompt=1,
                tool_calls=[tool_call(1)],
                events=[event(at=_at(0.5))],
                context_parts=[
                    context_part(),
                    context_part(kind="prompt", characters=len(OPENING)),
                ],
            ),
            call(
                2,
                prompt=1,
                predecessor="msg_0001",
                tool_calls=[tool_call(2), tool_call(3)],
            ),
            call(
                3,
                prompt=2,
                predecessor="msg_0002",
                tool_calls=[tool_call(4), tool_call(5)],
                events=[event(at=_at(3.5))],
                context_parts=[context_part(kind="prompt", characters=212)],
            ),
        ],
    }
    return whole(**values | overrides)


def _grown(**overrides: Any) -> PublicationSchema:
    """`_published`'s file grown by a fourth Call under its second Launch,
    taken appended from that Call on."""
    values: dict[str, Any] = {
        "call": 4,
        "launch": 2,
        "prompt": 2,
        "launches": [
            launch(started_at=_at(2.6), prompts=[prompt(received_at=_at(2.6))])
        ],
        "calls": [call(4, prompt=2, predecessor="msg_0003")],
    }
    return appended(**values | overrides)


def _regrown(**overrides: Any) -> PublicationSchema:
    """`_published`'s file grown by a fourth Call under its second Launch,
    which runs a timer, taken appended from the third Call on: the one the
    labeller had not settled."""
    third = _published().model_dump(mode="json")["calls"][2]
    values: dict[str, Any] = {
        "call": 3,
        "launch": 2,
        "prompt": 2,
        "launches": [
            launch(started_at=_at(2.6), prompts=[prompt(received_at=_at(2.6))])
        ],
        "calls": [
            third,
            call(4, prompt=2, predecessor="msg_0003", tool_calls=[tool_call(6)]),
        ],
    }
    return appended(**values | overrides)


def _units() -> list[dict[str, Any]]:
    """The spring menu, its starters, and the soup sent back and cooked
    again."""
    return [
        {
            "key": MENU,
            "kind": "menu",
            "title": "The spring menu",
            "started_at": _at(0),
            "measures": [{"measure": "planned_dishes", "amount": 4}],
        },
        {"key": STARTERS, "kind": "course", "part_of": MENU, "title": "Starters"},
        {
            "key": SOUP,
            "kind": "dish",
            "part_of": STARTERS,
            "title": "Soup",
            "role": "cook",
            "round": 1,
            "outcome": "sent_back",
        },
        {
            "key": AGAIN,
            "kind": "dish",
            "part_of": STARTERS,
            "occasioned_by": SOUP,
            "rework_kind": "recooked",
            "title": "Soup again",
            "variant": "thicker",
            "role": "cook",
            "round": 2,
            "outcome": "served",
            "started_at": _at(2.6),
            "ended_at": _at(4),
            "card": "KITCHEN-12",
            "measures": [{"measure": "tastings", "amount": 3}],
        },
    ]


def _labels(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "launches": [{"n": 1, "work_unit": SOUP}, {"n": 2, "work_unit": AGAIN}],
        "calls": [
            {
                "id": "msg_0001",
                "segment": 1,
                "call_class": "chop",
                "wait_cause": "delivery",
            },
            {"id": "msg_0002", "segment": 2, "call_class": "stir"},
            {
                "id": "msg_0003",
                "segment": 2,
                "call_class": "other",
                "avoidable_kind": "spilt",
                "wait_cause": "oven",
            },
        ],
        "segments": [{"position": 1, "kind": "prep"}, {"position": 2, "kind": "cook"}],
        "tool_calls": [
            {
                "tool_use_id": "toolu_0002",
                "command_class": "timer",
                "rules": ["no_tasting_from_the_pot"],
            },
            {
                "tool_use_id": "toolu_0003",
                "effect_kind": "order_placed",
                "effect_subject": "ORDER-12",
            },
            {"tool_use_id": "toolu_0004", "command_class": "timer"},
        ],
        "events": [
            {"call": "msg_0003", "kind": "burnt", "at": _at(3.6), "detail": "the sauce"}
        ],
        "context_parts": [
            {"call": "msg_0001", "kind": "recipe_card", **section}
            for section in SECTIONS
        ],
        "test_runs": [
            {
                "tool_use_id": "toolu_0004",
                "suite": SUITE,
                "passed": False,
                "tests": 12,
                "retries_allowed": 1,
                "started_at": _at(3),
                "ended_at": _at(3.2),
                "failures": [
                    {
                        "test": "tests/test_scale.py::test_halves",
                        "attempts": 2,
                        "flaky": True,
                    },
                    {
                        "test": "tests/test_scale.py::test_doubles",
                        "attempts": 2,
                        "flaky": False,
                    },
                ],
            },
            {"work_unit": STARTERS, "suite": SUITE, "passed": True, "tests": 12},
        ],
        "ci_waits": [
            {"tool_use_id": "toolu_0005", "job": JOB, "number": 812},
            {"tool_use_id": "toolu_0005", "job": DEPLOY, "number": 40},
        ],
    }
    return values | overrides


def _labelling(**overrides: Any) -> dict[str, Any]:
    """The invented labeller's labels of `_published`'s transcript, every
    kind of label given."""
    values: dict[str, Any] = {
        "labels": _labels(),
        "units": _units(),
        "test_suites": [{"code": SUITE, "name": "RecipeBox backend test"}],
        "ci_builds": [
            {
                "job": JOB,
                "number": 812,
                "result": "DONE",
                "queued_at": _at(3.4),
                "started_at": _at(3.5),
                "ended_at": _at(9),
                "commit": "4f1c2a9",
                "deployed_at": _at(11),
            },
            {"job": DEPLOY, "number": 40, "result": "DONE"},
        ],
    }
    return labelling(**values | overrides)


def _appended_labels(**overrides: Any) -> dict[str, Any]:
    """The labeller's labels of `_regrown`'s calls, from the third on: the
    second Launch carries out no unit now, the third Call stirs in the
    second Segment and the fourth plates in a third, its timer breaks a
    rule and the sauce burns under it; the build's wait no longer names the
    deploy, and the starters' run stands."""
    values: dict[str, Any] = {
        "launches": [{"n": 2}],
        "calls": [
            {
                "id": "msg_0003",
                "segment": 2,
                "call_class": "stir",
                "wait_cause": "oven",
            },
            {"id": "msg_0004", "segment": 3, "call_class": "other"},
        ],
        "segments": [
            {"position": 2, "kind": "cook"},
            {"position": 3, "kind": "plate"},
        ],
        "tool_calls": [
            {
                "tool_use_id": "toolu_0006",
                "command_class": "timer",
                "rules": ["no_tasting_from_the_pot"],
            }
        ],
        "events": [{"call": "msg_0004", "kind": "burnt", "at": _at(4.5)}],
        "test_runs": [
            {"work_unit": STARTERS, "suite": SUITE, "passed": True, "tests": 12}
        ],
        "ci_waits": [{"tool_use_id": "toolu_0005", "job": JOB, "number": 812}],
    }
    return values | overrides


def _appended_labelling(**overrides: Any) -> dict[str, Any]:
    """The invented labeller's labels of `_regrown`, from its boundary on,
    under the stamp `_labelling` gives."""
    whole_labelling = _labelling()
    values: dict[str, Any] = {
        "labels": _appended_labels(),
        "units": _units(),
        "test_suites": whole_labelling["test_suites"],
        "ci_builds": whole_labelling["ci_builds"][:1],
    }
    return labelling(**values | overrides)


def _count(db: DbSession, entity: type) -> int:
    return db.scalar(select(func.count()).select_from(entity)) or 0


def _calls(db: DbSession) -> list[tuple[Any, ...]]:
    return [
        tuple(row)
        for row in db.execute(
            select(
                Call.message_id,
                Call.segment_position,
                Call.call_class_code,
                Call.avoidable_kind_code,
                Call.wait_cause_code,
            )
            .where(Call.transcript_id == Transcript.id, Transcript.agent_id.is_(None))
            .order_by(Call.position)
        )
    ]


def _labelled(db: DbSession, entity: type) -> list[tuple[Any, ...]]:
    """The labelled rows of an Event's or a Context Part's, by their Call."""
    columns = (
        (Event.kind_code, Event.at, Event.detail)
        if entity is Event
        else (ContextPart.kind_code, ContextPart.name, ContextPart.characters)
    )
    return [
        tuple(row)
        for row in db.execute(
            select(Call.message_id, *columns)
            .join(Call, Call.id == entity.call_id)
            .where(entity.labelled.is_(True))
            .order_by(entity.id)
        )
    ]


def _parts(db: DbSession, message_id: str) -> list[tuple[Any, ...]]:
    """The Context Parts of the Call, the collector's and the labeller's."""
    return [
        tuple(row)
        for row in db.execute(
            select(ContextPart.kind_code, ContextPart.characters, ContextPart.labelled)
            .join(Call, Call.id == ContextPart.call_id)
            .where(Call.message_id == message_id, Transcript.agent_id.is_(None))
            .join(Transcript, Transcript.id == Call.transcript_id)
            .order_by(ContextPart.id)
        )
    ]


def _ids(db: DbSession, entity: type, *where: Any) -> list[int]:
    return list(db.scalars(select(entity.id).where(*where).order_by(entity.id)))


_HELD = (
    Launch,
    Call,
    ToolCall,
    Segment,
    RuleBreach,
    Event,
    ContextPart,
    TestRun,
    TestFailure,
    CIWait,
    WorkUnit,
    WorkUnitMeasure,
    TestSuite,
    Test,
    CIBuild,
)


"""The entities whose rows a labelling writes."""


def _changed() -> dict[str, Any]:
    """`_labels` with the first Segment's kind, the burnt sauce's time and
    the first test run's result changed."""
    changed = _labels(
        segments=[
            {"position": 1, "kind": "plate"},
            {"position": 2, "kind": "cook"},
        ],
        events=[{"call": "msg_0003", "kind": "burnt", "at": _at(3.7)}],
    )
    changed["test_runs"][0] |= {"passed": True, "failures": []}
    return changed
