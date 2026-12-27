"""A publication's labelling, written with its facts in one transaction:
every label of the Transcript replaced together, the Work Units, Test Suites
and CI Builds written by their keys and kept (F152.3, F152.6, F152.7; DB
decision 81, assertion 561).

The rules that protect the most: a publication's facts never remove or
overwrite a label, nor its labels a fact (`TestFactsAndLabels`, slice 047's
I2), and a call with no labelling keeps every label Pilot holds, holding no
stamp (`TestNoLabelling`). A Call's labelled Context Parts are carved out of
its opening prompt's (`TestCarved`, D266). An appended call's labelling
replaces the labels from its boundary on alone, and is taken only where it
continues those Pilot holds (`TestAppended`, F152.15). A Transcript's labels
alone leave Pilot holding what the whole call of its file with that labelling
would, and write no fact (`TestLabelsAlone`, F152.3)."""

from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.event import listen, remove
from sqlalchemy.orm import Session as DbSession

from app.exceptions import LabelsNotAloneException, PublicationInvalidException
from app.models import (
    Call,
    CIWait,
    ComponentVersion,
    ContextPart,
    Document,
    Event,
    Launch,
    Project,
    RuleBreach,
    Segment,
    TestRun,
    ToolCall,
    User,
)
from app.services.publication_service import PublicationService
from tests.services.label_write.support import (
    _HELD,
    JOB,
    MENU,
    OPENING,
    SECTIONS,
    SUITE,
    _appended_labelling,
    _appended_labels,
    _at,
    _calls,
    _changed,
    _count,
    _grown,
    _ids,
    _labelled,
    _labelling,
    _labels,
    _parts,
    _published,
    _regrown,
    _units,
)
from tests.support.database import Written, writes
from tests.support.publications import (
    STAMP,
    builds_on,
    call,
    context_part,
    event,
    group,
    labelling,
    labels_alone,
    sub_agent,
)
from tests.support.transcripts import SUB_AGENT

RESTAMP = "1:7e3b10c4"


"""Another stamp of the invented labeller's, as a newer read gives it."""


def _relabelling(**overrides: Any) -> dict[str, Any]:
    """`_labelling` given again under `RESTAMP`: `_changed`'s labels, and
    the digest's first section alone carved out of the opening prompt."""
    labels = _changed()
    labels["context_parts"] = labels["context_parts"][:1]
    values: dict[str, Any] = {"labels": labels, "stamp": RESTAMP}
    return _labelling(**values | overrides)


class TestLabelsAlone:
    """A Transcript's labels alone (F152.3): its labelling written as a
    whole call's is, against the rows Pilot holds, its carve applied to the
    opening prompts Pilot holds, and no fact."""

    def test_it_leaves_pilot_holding_what_the_whole_call_would(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """The whole call of the same file with the same labelling then
        writes the Transcript's row alone."""
        publications.publish(_published(labelling=_labelling()))

        publications.publish_labels(labels_alone(labelling=_relabelling()))

        with writes(session) as wrote:
            publications.publish(_published(labelling=_relabelling()))
        assert wrote == {"transcripts": Written(updated=1)}

    def test_it_writes_its_labels_and_no_fact(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """Of the collector's rows, only the opening prompt the labels carve
        is written."""
        publications.publish(_published(labelling=_labelling()))
        held = {entity: _ids(session, entity) for entity in (Launch, Call, ToolCall)}

        with writes(session) as wrote:
            publications.publish_labels(labels_alone(labelling=_relabelling()))

        assert wrote == {
            "transcripts": Written(updated=1),
            "segments": Written(updated=1),
            "events": Written(updated=1),
            "context_parts": Written(updated=1, deleted=1),
            "test_runs": Written(updated=1),
            "test_failures": Written(deleted=2),
        }
        assert {entity: _ids(session, entity) for entity in held} == held
        assert _parts(session, "msg_0001") == [
            ("system_prompt", 9_100, False),
            ("prompt", len(OPENING) - SECTIONS[0]["characters"], False),
            ("recipe_card", SECTIONS[0]["characters"], True),
        ]

    def test_the_transcript_takes_the_labellers_version_and_stamp(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_published(labelling=_labelling()))

        thread = publications.publish_labels(
            labels_alone(labelling=_relabelling(version="1.5.0"))
        )

        version = session.get_one(ComponentVersion, thread.labelled_under_id)
        assert (version.component_code, version.version) == ("labeller", "1.5.0")
        assert thread.records_stamp == RESTAMP
        assert (thread.file_size, thread.replayed_size) == (48_112, 48_112)

    def test_a_transcript_held_with_no_labelling_takes_them(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_published())

        thread = publications.publish_labels(labels_alone(labelling=_labelling()))

        assert thread.records_stamp == STAMP
        with writes(session) as wrote:
            publications.publish(_published(labelling=_labelling()))
        assert wrote == {"transcripts": Written(updated=1)}

    def test_the_same_labels_again_write_the_transcripts_row_alone(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_published(labelling=_labelling()))

        with writes(session) as wrote:
            publications.publish_labels(labels_alone(labelling=_labelling()))

        assert wrote == {"transcripts": Written(updated=1)}

    def test_a_main_thread_is_adopted_by_its_group_and_by_none_without(
        self,
        session: DbSession,
        publications: PublicationService,
        service_user: User,
    ) -> None:
        """F152.8, as a whole call's labelling adopts it."""
        publications.publish(_published(labelling=_labelling()))

        thread = publications.publish_labels(
            labels_alone(labelling=_relabelling(), group=group())
        )

        project = session.scalars(select(Project)).one()
        assert thread.adopted_project_id == project.id

        thread = publications.publish_labels(labels_alone(labelling=_labelling()))

        assert thread.adopted_project_id is None

    def test_a_sub_agents_thread_takes_its_labels_alone(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(sub_agent(calls=[call(1)], labelling=labelling()))
        labelled = {"calls": [{"id": "msg_0001", "call_class": "chop"}]}

        thread = publications.publish_labels(
            labels_alone(
                agent_id=SUB_AGENT,
                labelling=labelling(labels=labelled, stamp=RESTAMP),
            )
        )

        assert thread.agent_id == SUB_AGENT
        assert thread.records_stamp == RESTAMP
        assert session.scalars(
            select(Call.call_class_code).where(Call.transcript_id == thread.id)
        ).all() == ["chop"]

    def test_no_row_it_holds_is_loaded_to_be_compared(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_published(labelling=_labelling()))
        loaded: list[str] = []

        def load(_session: DbSession, row: Any) -> None:
            if isinstance(row, _HELD):
                loaded.append(type(row).__tablename__)

        listen(session, "loaded_as_persistent", load)
        try:
            publications.publish_labels(labels_alone(labelling=_relabelling()))
        finally:
            remove(session, "loaded_as_persistent", load)

        assert loaded == []

    @staticmethod
    def _not_alone(
        session: DbSession,
        publications: PublicationService,
        publication: Any,
    ) -> list[str]:
        with (
            writes(session) as wrote,
            pytest.raises(LabelsNotAloneException) as raised,
        ):
            publications.publish_labels(publication)
        assert wrote == {}
        return raised.value.causes

    def test_one_for_a_transcript_pilot_does_not_hold_is_refused(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        assert self._not_alone(
            session, publications, labels_alone(labelling=_labelling())
        ) == ["Pilot does not hold it"]

    @pytest.mark.parametrize(
        "based",
        [
            {"file_size": 48_113},
            {"file_modified_at": _at(13)},
            {"collector": "1.0.1"},
        ],
        ids=["another size", "another time", "another collector's version"],
    )
    def test_one_built_on_another_file_is_refused(
        self,
        session: DbSession,
        publications: PublicationService,
        based: dict[str, Any],
    ) -> None:
        publications.publish(_published(labelling=_labelling()))

        assert self._not_alone(
            session,
            publications,
            labels_alone(labelling=_relabelling(), builds_on=builds_on(**based)),
        ) == [
            "Pilot holds it at another size, time or collector's version than"
            " the call builds on"
        ]

    @pytest.mark.parametrize(
        ("labels", "cause"),
        [
            (_labels(launches=[{"n": 3}]), "launch 3: Pilot holds 2 launches"),
            (
                _labels(calls=[*_labels()["calls"], {"id": "msg_0009"}]),
                "call `msg_0009`: no call Pilot holds",
            ),
            (
                _labels(events=[{"call": "msg_0009", "kind": "burnt", "at": _at(1)}]),
                "call `msg_0009`: no call Pilot holds",
            ),
            (
                _labels(calls=[{"id": "msg_0001", "segment": 1}]),
                "call `msg_0002`: names no segment",
            ),
            (
                _labels(
                    segments=[
                        {"position": 1, "kind": "prep"},
                        {"position": 2, "kind": "cook"},
                        {"position": 3, "kind": "plate"},
                    ]
                ),
                "segment 3 holds no call",
            ),
            (
                _labels(tool_calls=[{"tool_use_id": "toolu_0099"}]),
                "tool call `toolu_0099`: no tool call Pilot holds",
            ),
            (
                _labels(
                    test_runs=[
                        {
                            "tool_use_id": "toolu_0099",
                            "suite": SUITE,
                            "passed": True,
                            "tests": 1,
                        }
                    ]
                ),
                "test run 1: `toolu_0099` is no tool call Pilot holds",
            ),
            (
                _labels(
                    ci_waits=[{"tool_use_id": "toolu_0099", "job": JOB, "number": 812}]
                ),
                "ci wait of `toolu_0099`: no tool call Pilot holds",
            ),
            (
                _labels(
                    context_parts=[
                        {
                            "call": "msg_0001",
                            "kind": "recipe_card",
                            "characters": len(OPENING) + 1,
                        }
                    ]
                ),
                f"call `msg_0001`: its labelled context parts carry {len(OPENING) + 1}"
                f" characters, more than its opening `prompt`'s {len(OPENING)}",
            ),
            (
                _labels(
                    context_parts=[
                        {"call": "msg_0002", "kind": "recipe_card", "characters": 10}
                    ]
                ),
                "call `msg_0002`: its labelled context parts carry 10 characters, and"
                " it carries no `prompt` to carve them from",
            ),
        ],
        ids=[
            "a launch past pilot's",
            "a call pilot does not hold",
            "an event of no call",
            "a call in no segment",
            "a segment of no call",
            "a tool call pilot does not hold",
            "a run of no tool call",
            "a wait of no tool call",
            "a carve past the prompt pilot holds",
            "a carve of no prompt",
        ],
    )
    def test_labels_that_do_not_fit_what_pilot_holds_are_refused(
        self,
        session: DbSession,
        publications: PublicationService,
        labels: dict[str, Any],
        cause: str,
    ) -> None:
        """The carve is told against the prompt as the collector counted it,
        whatever the labelled parts Pilot holds carve out of it."""
        publications.publish(_published(labelling=_labelling()))

        causes = self._not_alone(
            session,
            publications,
            labels_alone(labelling=_labelling(labels=labels, stamp=RESTAMP)),
        )

        assert cause in causes

    @pytest.mark.parametrize(
        ("alone", "fault"),
        [
            (
                {
                    "labelling": _labelling(
                        labels=_labels(
                            calls=[
                                *_labels()["calls"],
                                {"id": "msg_0001", "segment": 1},
                            ]
                        )
                    )
                },
                "call `msg_0001` is labelled 2 times",
            ),
            (
                {
                    "labelling": _labelling(
                        labels=_labels(segments=[{"position": 2, "kind": "prep"}])
                    )
                },
                "the segments' positions are not 1 to their number, in order",
            ),
            (
                {"labelling": _labelling(units=[*_units(), _units()[0]])},
                f"unit `{MENU}` is labelled 2 times",
            ),
            (
                {"labelling": _labelling(), "group": group(name="The first menus ")},
                "the group's `name` is not one line of words with no space around them",
            ),
        ],
        ids=["a call twice", "segments not from 1", "a unit twice", "a group's name"],
    )
    def test_labels_that_contradict_themselves_are_a_fault(
        self,
        session: DbSession,
        publications: PublicationService,
        alone: dict[str, Any],
        fault: str,
    ) -> None:
        """A fault of the labelling's own, which the whole call has too."""
        publications.publish(_published(labelling=_labelling()))

        with (
            writes(session) as wrote,
            pytest.raises(PublicationInvalidException) as raised,
        ):
            publications.publish_labels(labels_alone(**alone))

        assert fault in raised.value.faults
        assert wrote == {}

    def test_a_value_no_list_declares_is_a_fault(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_published(labelling=_labelling()))
        labels = _labels()
        labels["calls"][0]["call_class"] = "simmer"

        with (
            writes(session) as wrote,
            pytest.raises(PublicationInvalidException) as raised,
        ):
            publications.publish_labels(
                labels_alone(labelling=_labelling(labels=labels))
            )

        assert raised.value.faults == [
            "`call_class` `simmer`: no value the labeller declares"
        ]
        assert wrote == {}

    def test_a_sub_agents_thread_names_no_group_and_labels_no_document(
        self,
        session: DbSession,
        publications: PublicationService,
        draft_document: Document,
    ) -> None:
        publications.publish(sub_agent(calls=[call(1)], labelling=labelling()))
        labelled = labelling(labels={"documents": [{"id": str(draft_document.id)}]})

        with pytest.raises(PublicationInvalidException) as raised:
            publications.publish_labels(
                labels_alone(agent_id=SUB_AGENT, labelling=labelled, group=group())
            )

        assert raised.value.faults == [
            "a sub-agent's thread names no `group`",
            "a sub-agent's thread labels no document",
        ]


class TestNoLabelling:
    """A call no labeller answered for writes its facts and leaves every
    label Pilot holds of the Transcript as it stands, with no stamp, so that
    the labeller's next answer differs from it (F152.2, F152.6)."""

    @pytest.mark.parametrize("grown", [False, True], ids=["whole", "appended"])
    def test_it_keeps_every_label_and_holds_no_stamp(
        self, session: DbSession, publications: PublicationService, grown: bool
    ) -> None:
        thread = publications.publish(_published(labelling=_labelling()))
        held = (
            _calls(session),
            _labelled(session, Event),
            _labelled(session, ContextPart),
            _ids(session, Segment),
            _ids(session, TestRun),
            _count(session, RuleBreach),
            _count(session, CIWait),
        )
        labelled_under = thread.labelled_under_id

        if grown:
            publications.publish(_grown())
        else:
            publications.publish(_published())

        assert (
            _calls(session)[:3],
            _labelled(session, Event),
            _labelled(session, ContextPart),
            _ids(session, Segment),
            _ids(session, TestRun),
            _count(session, RuleBreach),
            _count(session, CIWait),
        ) == held
        session.refresh(thread)
        assert (thread.labelled_under_id, thread.records_stamp) == (
            labelled_under,
            None,
        )

    def test_a_transcript_no_labelling_covered_holds_its_facts_and_no_label(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(_published())

        assert (thread.labelled_under_id, thread.records_stamp) == (None, None)
        assert {row[1:] for row in _calls(session)} == {(None, None, None, None)}
        assert _count(session, Segment) == 0
        assert _labelled(session, ContextPart) == []


class TestFactsAndLabels:
    """The facts are the Events and Context Parts the collector read, the
    labels those the labeller gave: neither writes the other's (slice 047's
    I2)."""

    @pytest.mark.parametrize("collected", [0, 1, 2], ids=["fewer", "the same", "more"])
    def test_the_collectors_events_under_a_call_leave_its_labelled_ones(
        self, session: DbSession, publications: PublicationService, collected: int
    ) -> None:
        publications.publish(_published(labelling=_labelling()))
        held = _ids(session, Event, Event.labelled.is_(True))
        labelled = _labelled(session, Event)
        published = _published()
        third = published.calls[2].model_dump(mode="json")
        third["events"] = [
            event(at=_at(3.5 + place / 10)) for place in range(collected)
        ]

        for labels in (None, _labelling()):
            publications.publish(
                _published(
                    calls=[*published.model_dump(mode="json")["calls"][:2], third],
                    labelling=labels,
                )
            )

            assert _ids(session, Event, Event.labelled.is_(True)) == held
            assert _labelled(session, Event) == labelled
            assert _count(session, Event) == 1 + collected + len(held)

    @pytest.mark.parametrize("collected", [1, 2, 3], ids=["fewer", "the same", "more"])
    def test_the_collectors_context_parts_under_a_call_leave_its_labelled_ones(
        self, session: DbSession, publications: PublicationService, collected: int
    ) -> None:
        publications.publish(_published(labelling=_labelling()))
        held = _ids(session, ContextPart, ContextPart.labelled.is_(True))
        labelled = _labelled(session, ContextPart)
        first = _published().calls[0].model_dump(mode="json")
        others = [
            context_part(),
            context_part(kind="tool_schemas", characters=45_300),
        ][: collected - 1]
        first["context_parts"] = [
            *others,
            context_part(kind="prompt", characters=len(OPENING)),
        ]
        rest = _published().model_dump(mode="json")["calls"][1:]

        publications.publish(_published(calls=[first, *rest]))

        assert _ids(session, ContextPart, ContextPart.labelled.is_(True)) == held
        assert _labelled(session, ContextPart) == labelled

    @pytest.mark.parametrize("labelled", [False, True], ids=["unlabelled", "labelled"])
    @pytest.mark.parametrize("collected", [0, 1, 2], ids=["fewer", "the same", "more"])
    def test_an_appended_calls_events_leave_the_labelled_ones_under_its_calls(
        self,
        session: DbSession,
        publications: PublicationService,
        collected: int,
        labelled: bool,
    ) -> None:
        publications.publish(_published(labelling=_labelling()))
        held = _ids(session, Event, Event.labelled.is_(True))
        labels = _labelled(session, Event)
        calls = _regrown().model_dump(mode="json")["calls"]
        calls[0]["events"] = [
            event(at=_at(3.5 + place / 10)) for place in range(collected)
        ]
        burnt = {"call": "msg_0003", "kind": "burnt", "at": _at(3.6)}

        publications.publish(
            _regrown(
                calls=calls,
                labelling=_appended_labelling(
                    labels=_appended_labels(events=[burnt | {"detail": "the sauce"}])
                )
                if labelled
                else None,
            )
        )

        assert _ids(session, Event, Event.labelled.is_(True)) == held
        assert _labelled(session, Event) == labels
        assert _count(session, Event) == 1 + collected + len(held)

    def test_a_relabel_leaves_the_collectors_rows(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_published(labelling=_labelling()))
        events = _ids(session, Event, Event.labelled.is_(False))
        parts = _ids(session, ContextPart, ContextPart.labelled.is_(False))

        with writes(session) as wrote:
            publications.publish(
                _published(
                    labelling=_labelling(
                        labels=_labels(
                            events=[
                                {"call": "msg_0001", "kind": "burnt", "at": _at(0.6)},
                                {"call": "msg_0003", "kind": "burnt", "at": _at(3.6)},
                            ]
                        )
                    )
                )
            )

        assert _ids(session, Event, Event.labelled.is_(False)) == events
        assert _ids(session, ContextPart, ContextPart.labelled.is_(False)) == parts
        assert wrote["events"] == Written(inserted=1, updated=1)


class TestCarved:
    """A dispatch's digest sections are carved out of its opening prompt's
    Context Part, not beside it: a first Call's parts add up to what it
    carried once (D266). The carve moves with the labels, and is made again
    from what the collector counted."""

    def test_the_digests_sections_are_carved_out_of_the_prompt_that_holds_them(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_published(labelling=_labelling()))

        carved = len(OPENING) - sum(section["characters"] for section in SECTIONS)
        assert _parts(session, "msg_0001") == [
            ("system_prompt", 9_100, False),
            ("prompt", carved, False),
            ("recipe_card", SECTIONS[0]["characters"], True),
            ("recipe_card", SECTIONS[1]["characters"], True),
        ]
        assert sum(characters for _, characters, _ in _parts(session, "msg_0001")) == (
            9_100 + len(OPENING)
        )

    def test_a_relabel_carves_again_from_what_the_collector_counted(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_published(labelling=_labelling()))
        menu = SECTIONS[0]

        publications.publish(
            _published(
                labelling=_labelling(
                    labels=_labels(
                        context_parts=[
                            {"call": "msg_0001", "kind": "recipe_card", **menu}
                        ]
                    )
                )
            )
        )
        assert _parts(session, "msg_0001")[1] == (
            "prompt",
            len(OPENING) - menu["characters"],
            False,
        )

        publications.publish(
            _published(labelling=_labelling(labels=_labels(context_parts=[])))
        )
        assert _parts(session, "msg_0001")[1] == ("prompt", len(OPENING), False)

    def test_a_publication_with_no_labelling_carves_with_the_parts_pilot_holds(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_published(labelling=_labelling()))
        held = _parts(session, "msg_0001")

        with writes(session) as wrote:
            publications.publish(_published())

        assert _parts(session, "msg_0001") == held
        assert wrote == {"transcripts": Written(updated=1)}

    def test_a_prompt_the_collector_counts_otherwise_is_carved_from_its_new_count(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_published(labelling=_labelling()))
        first = _published().calls[0].model_dump(mode="json")
        first["context_parts"][1]["characters"] = len(OPENING) + 40
        rest = _published().model_dump(mode="json")["calls"][1:]

        publications.publish(_published(calls=[first, *rest]))

        carved = sum(section["characters"] for section in SECTIONS)
        assert _parts(session, "msg_0001")[1] == (
            "prompt",
            len(OPENING) + 40 - carved,
            False,
        )
