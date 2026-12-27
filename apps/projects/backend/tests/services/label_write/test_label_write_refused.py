"""A labelled row the replay at rest changes is logged with its Transcript
(F152.16); a labelling that contradicts its call or the record's rules for
labels is a fault of the call, and nothing is written."""

import logging
from typing import Any

import pytest
from pilot_collection.publication import PublicationSchema
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.exceptions import PublicationInvalidException
from app.models import Document, Transcript
from app.services.container import ServiceContainer
from app.services.publication_service import PublicationService
from tests.services.label_write.support import (
    AGAIN,
    JOB,
    MENU,
    OPENING,
    SECTIONS,
    SOUP,
    STARTERS,
    SUITE,
    _appended_labelling,
    _appended_labels,
    _at,
    _changed,
    _grown,
    _labelling,
    _labels,
    _published,
    _regrown,
    _units,
)
from tests.support.database import writes
from tests.support.publications import call, labelling, sub_agent
from tests.support.transcripts import SUB_AGENT
from tests.support.vocabularies import lists, vocabularies

LOGGER = "app.services.publication_facts"


class TestReplayedAtRest:
    """A labelled row the replay at rest changes is logged with its
    Transcript, beside the facts' rows, where the labelling is under the
    labeller's version and stamp Pilot held (F152.16)."""

    LATER = call(4, prompt=2, predecessor="msg_0003")
    GROWN = {"file_size": 61_000, "file_modified_at": _at(30)}

    def _held_appended(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """The transcript labelled whole, then grown by a fourth Call taken
        appended and labelled from it on, under the stamp the rest was
        labelled under: the fourth Call in the second Segment, and the
        starters' run, which every answer for the transcript gives."""
        publications.publish(_published(labelling=_labelling()))
        publications.publish(
            _grown(
                labelling=_appended_labelling(
                    labels={
                        "launches": [{"n": 2, "work_unit": AGAIN}],
                        "calls": [{"id": "msg_0004", "segment": 2}],
                        "segments": [{"position": 2, "kind": "cook"}],
                        "test_runs": _labels()["test_runs"][1:],
                    },
                    ci_builds=[],
                )
            )
        )

    def _at_rest(self, **overrides: Any) -> PublicationSchema:
        calls = _published().model_dump(mode="json")["calls"]
        return _published(calls=[*calls, self.LATER], **self.GROWN | overrides)

    def _logged(self, caplog: pytest.LogCaptureFixture) -> list[str]:
        return [r.getMessage() for r in caplog.records if r.name == LOGGER]

    def test_a_label_it_changes_is_logged_beside_the_facts(
        self,
        session: DbSession,
        publications: PublicationService,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        self._held_appended(session, publications)
        labels = _labels()
        labels["calls"].append({"id": "msg_0004", "segment": 2, "call_class": "stir"})

        with caplog.at_level(logging.WARNING, LOGGER):
            publications.publish(self._at_rest(labelling=_labelling(labels=labels)))

        assert self._logged(caplog) == [
            "The replay at rest of transcript"
            f" {_published().session_id}, 12888 of its 61000 bytes taken in parts,"
            " wrote labels that differ from what Pilot held: calls 1"
        ]

    def test_the_labels_it_changes_are_logged_by_table(
        self,
        session: DbSession,
        publications: PublicationService,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A label row written, added or removed is counted once, a
        Test Failure that goes with its run's result among them."""
        self._held_appended(session, publications)
        labels = _changed()
        labels["launches"][0]["work_unit"] = MENU
        labels["calls"].append({"id": "msg_0004", "segment": 2, "call_class": "stir"})
        labels["tool_calls"][0]["rules"] = []
        labels["ci_waits"] = labels["ci_waits"][:1]

        with caplog.at_level(logging.WARNING, LOGGER):
            publications.publish(self._at_rest(labelling=_labelling(labels=labels)))

        assert self._logged(caplog) == [
            "The replay at rest of transcript"
            f" {_published().session_id}, 12888 of its 61000 bytes taken in parts,"
            " wrote labels that differ from what Pilot held: calls 1, ci_waits 1,"
            " events 1, launches 1, rule_breaches 1, segments 1, test_failures 2,"
            " test_runs 1"
        ]

    def test_a_new_labelled_call_is_logged_with_the_facts_and_the_labels(
        self,
        session: DbSession,
        publications: PublicationService,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A fifth Call the appended calls did not take."""
        self._held_appended(session, publications)
        labels = _labels()
        labels["calls"] += [
            {"id": "msg_0004", "segment": 2},
            {"id": "msg_0005", "segment": 2, "call_class": "stir"},
        ]
        calls = self._at_rest().model_dump(mode="json")["calls"]
        fifth = call(5, prompt=2, predecessor="msg_0004")

        with caplog.at_level(logging.WARNING, LOGGER):
            publications.publish(
                _published(
                    calls=[*calls, fifth],
                    labelling=_labelling(labels=labels),
                    **self.GROWN,
                )
            )

        assert self._logged(caplog) == [
            "The replay at rest of transcript"
            f" {_published().session_id}, 12888 of its 61000 bytes taken in parts,"
            " wrote rows that differ from what Pilot held: calls 1, and labels that"
            " differ: calls 1"
        ]

    def test_a_carve_that_moved_with_the_labels_is_no_fact_that_changed(
        self,
        session: DbSession,
        publications: PublicationService,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        self._held_appended(session, publications)
        labels = _labels(
            context_parts=[{"call": "msg_0001", "kind": "recipe_card", **SECTIONS[0]}]
        )
        labels["calls"].append({"id": "msg_0004", "segment": 2})

        with caplog.at_level(logging.WARNING, LOGGER):
            publications.publish(self._at_rest(labelling=_labelling(labels=labels)))

        assert self._logged(caplog) == [
            "The replay at rest of transcript"
            f" {_published().session_id}, 12888 of its 61000 bytes taken in parts,"
            " wrote labels that differ from what Pilot held: context_parts 1"
        ]

    @pytest.mark.parametrize(
        "held",
        [{"version": "1.4.3"}, {"version": "1.5.0"}, {"stamp": "1:7e3f00c1"}],
        ids=["a newer patch", "a newer minor", "another stamp"],
    )
    def test_one_under_another_version_or_stamp_logs_no_label(
        self,
        session: DbSession,
        publications: PublicationService,
        caplog: pytest.LogCaptureFixture,
        held: dict[str, str],
    ) -> None:
        """What a whole publication under a newer minor or patch improves is
        no replay difference."""
        self._held_appended(session, publications)
        labels = _labels()
        labels["calls"].append({"id": "msg_0004", "segment": 2, "call_class": "stir"})

        with caplog.at_level(logging.WARNING, LOGGER):
            publications.publish(
                self._at_rest(labelling=_labelling(labels=labels, **held))
            )

        assert self._logged(caplog) == []


class TestRefusedLabelling:
    """A labelling that contradicts its call or the record's rules for
    labels is a fault of the call, and nothing is written."""

    @staticmethod
    def _faults(
        session: DbSession,
        publications: PublicationService,
        publication: PublicationSchema,
    ) -> list[str]:
        with (
            writes(session) as wrote,
            pytest.raises(PublicationInvalidException) as raised,
        ):
            publications.publish(publication)
        assert wrote == {}
        return raised.value.faults

    @pytest.mark.parametrize(
        ("labelled", "fault"),
        [
            (
                {"labels": _labels(launches=[{"n": 3}])},
                "launch 3: the call has 2 launches",
            ),
            (
                {"labels": _labels(launches=[{"n": 1, "work_unit": "autumn"}])},
                "launch 1: the unit `autumn` is none of the call's `units`",
            ),
            (
                {
                    "labels": _labels(
                        calls=[*_labels()["calls"], {"id": "msg_0001", "segment": 1}]
                    )
                },
                "call `msg_0001` is labelled 2 times",
            ),
            (
                {"labels": _labels(calls=[*_labels()["calls"], {"id": "msg_0009"}])},
                "call `msg_0009`: no call of the call's",
            ),
            (
                {"labels": _labels(segments=[{"position": 2, "kind": "prep"}])},
                "the segments' positions are not 1 to their number, in order",
            ),
            (
                {
                    "labels": _labels(
                        calls=[
                            {"id": "msg_0001", "segment": 1},
                            {"id": "msg_0002", "segment": 2},
                            {"id": "msg_0003", "segment": 1},
                        ]
                    )
                },
                "call `msg_0003`: segment 1 follows segment 2",
            ),
            (
                {"labels": _labels(calls=[{"id": "msg_0001", "segment": 1}])},
                "call `msg_0002`: names no segment",
            ),
            (
                {
                    "labels": _labels(
                        segments=[
                            {"position": 1, "kind": "prep"},
                            {"position": 2, "kind": "cook"},
                            {"position": 3, "kind": "plate"},
                        ]
                    )
                },
                "segment 3 holds no call",
            ),
            (
                {"labels": _labels(tool_calls=[{"tool_use_id": "toolu_0099"}])},
                "tool call `toolu_0099`: no tool call of the call's",
            ),
            (
                {
                    "labels": _labels(
                        tool_calls=[
                            {"tool_use_id": "toolu_0003", "effect_subject": "ORDER-12"}
                        ]
                    )
                },
                "tool call `toolu_0003`: an `effect_subject` with no `effect_kind`",
            ),
            (
                {
                    "labels": _labels(
                        events=[{"call": "msg_0009", "kind": "burnt", "at": _at(1)}]
                    )
                },
                "call `msg_0009`: no call of the call's",
            ),
            (
                {
                    "labels": _labels(
                        context_parts=[
                            {
                                "call": "msg_0001",
                                "kind": "recipe_card",
                                "characters": len(OPENING) + 1,
                            }
                        ]
                    )
                },
                f"call `msg_0001`: its labelled context parts carry {len(OPENING) + 1}"
                f" characters, more than its opening `prompt`'s {len(OPENING)}",
            ),
            (
                {
                    "labels": _labels(
                        context_parts=[
                            {
                                "call": "msg_0002",
                                "kind": "recipe_card",
                                "characters": 10,
                            }
                        ]
                    )
                },
                "call `msg_0002`: its labelled context parts carry 10 characters, and"
                " it carries no `prompt` to carve them from",
            ),
            (
                {
                    "labels": _labels(
                        test_runs=[{"suite": SUITE, "passed": True, "tests": 1}]
                    )
                },
                "test run 1: run by exactly one of a tool call and a unit",
            ),
            (
                {
                    "labels": _labels(
                        test_runs=[
                            {
                                "work_unit": MENU,
                                "suite": "Pantry/test",
                                "passed": True,
                                "tests": 1,
                            }
                        ]
                    )
                },
                "test run 1: the suite `Pantry/test` is none of the call's `test_suites`",
            ),
            (
                {
                    "labels": _labels(
                        ci_waits=[
                            {"tool_use_id": "toolu_0005", "job": JOB, "number": 813}
                        ]
                    )
                },
                f"ci wait of `toolu_0005`: {JOB} #813 is none of the call's `ci_builds`",
            ),
            (
                {"units": [*_units(), _units()[0]]},
                f"unit `{MENU}` is labelled 2 times",
            ),
            (
                {"units": [_units()[1], _units()[0], *_units()[2:]]},
                f"unit `{STARTERS}`: its `part_of` `{MENU}` is no unit before it",
            ),
        ],
        ids=[
            "a launch past the call's",
            "a launch's unit not given",
            "a call twice",
            "a call not the call's",
            "segments not from 1",
            "a segment going back",
            "a call in no segment",
            "a segment of no call",
            "a tool call not the call's",
            "a subject of no effect",
            "an event of no call",
            "a carve past the prompt",
            "a carve of no prompt",
            "a run of no runner",
            "a suite not given",
            "a build not given",
            "a unit twice",
            "a unit before its own",
        ],
    )
    def test_a_labelling_that_contradicts_its_call_is_a_fault(
        self,
        session: DbSession,
        publications: PublicationService,
        labelled: dict[str, Any],
        fault: str,
    ) -> None:
        faults = self._faults(
            session, publications, _published(labelling=_labelling(**labelled))
        )

        assert fault in faults

    @pytest.mark.parametrize(
        ("labels", "fault"),
        [
            (
                _appended_labels(launches=[{"n": 1, "work_unit": SOUP}]),
                "launch 1: before the call's boundary, at launch 2",
            ),
            (
                _appended_labels(launches=[{"n": 3}]),
                "launch 3: the call has 2 launches",
            ),
            (
                _appended_labels(
                    segments=[
                        {"position": 2, "kind": "cook"},
                        {"position": 4, "kind": "plate"},
                    ]
                ),
                "the segments' positions do not follow one another, in order",
            ),
            (
                _appended_labels(
                    calls=[
                        {"id": "msg_0003", "segment": 1},
                        {"id": "msg_0004", "segment": 2},
                    ]
                ),
                "call `msg_0003`: names segment 1, of none",
            ),
            (
                _appended_labels(
                    calls=[
                        {"id": "msg_0003", "segment": 3},
                        {"id": "msg_0004", "segment": 3},
                    ]
                ),
                "call `msg_0003`: segment 3 follows segment 1",
            ),
            (
                _appended_labels(
                    calls=[
                        *_appended_labels()["calls"],
                        {"id": "msg_0001", "segment": 1},
                    ]
                ),
                "call `msg_0001`: no call of the call's",
            ),
            (
                _appended_labels(tool_calls=[{"tool_use_id": "toolu_0002"}]),
                "tool call `toolu_0002`: no tool call of the call's",
            ),
        ],
        ids=[
            "a launch before the boundary",
            "a launch past the call's",
            "segments with a gap",
            "the boundary's call in a segment before",
            "the boundary's call past the first segment",
            "a call before the boundary",
            "a tool call before the boundary",
        ],
    )
    def test_an_appended_labelling_labels_what_its_call_carries(
        self,
        session: DbSession,
        publications: PublicationService,
        labels: dict[str, Any],
        fault: str,
    ) -> None:
        publications.publish(_published(labelling=_labelling()))

        faults = self._faults(
            session,
            publications,
            _regrown(labelling=_appended_labelling(labels=labels)),
        )

        assert fault in faults

    @pytest.mark.parametrize("grown", [False, True], ids=["whole", "appended"])
    def test_a_group_with_no_labelling_is_a_fault(
        self, session: DbSession, publications: PublicationService, grown: bool
    ) -> None:
        group = {"key": "spring-menus", "name": "Spring menus", "summary": "Soups."}
        publications.publish(_published())

        publication = _grown(group=group) if grown else _published(group=group)
        assert self._faults(session, publications, publication) == [
            "a call with no labelling names no `group`"
        ]

    def test_a_value_no_list_declares_is_a_fault(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        labels = _labels()
        labels["calls"][0]["call_class"] = "simmer"
        labels["segments"][1]["kind"] = "garnish"

        assert self._faults(
            session, publications, _published(labelling=_labelling(labels=labels))
        ) == [
            "`segment_kind` `garnish`: no value the labeller declares",
            "`call_class` `simmer`: no value the labeller declares",
        ]

    def test_a_value_its_list_no_longer_declares_is_a_fault(
        self,
        session: DbSession,
        container: ServiceContainer,
        publications: PublicationService,
    ) -> None:
        """P1 keeps it, with no place, while a label names it."""
        publications.publish(_published(labelling=_labelling()))
        container.vocabulary_service().declare(
            vocabularies(lists=lists(call_class=lists()["call_class"][::2]))
        )

        assert self._faults(
            session, publications, _published(labelling=_labelling())
        ) == ["`call_class` `stir`: no value the labeller declares"]

    def test_a_unit_where_no_nesting_pairs_its_kind_is_a_fault(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        units = _units()
        units[2]["part_of"] = MENU

        assert self._faults(
            session, publications, _published(labelling=_labelling(units=units))
        ) == [f"unit `{SOUP}`: no nesting pairs a `dish` in a `menu`"]

    def test_a_document_pilot_does_not_hold_is_a_fault(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        named = "0b5e3c1a-0000-4f6e-9a18-2c4d6e8f0a1b"

        assert self._faults(
            session,
            publications,
            _published(labelling=_labelling(labels=_labels(documents=[{"id": named}]))),
        ) == [f"document `{named}`: no document Pilot holds"]

    def test_a_prompt_too_short_for_the_labels_pilot_holds_is_a_fault(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """Pilot keeps the labels of a call with no labelling, so the
        prompt they carve must hold them."""
        publications.publish(_published(labelling=_labelling()))
        first = _published().calls[0].model_dump(mode="json")
        first["context_parts"][1]["characters"] = 40
        rest = _published().model_dump(mode="json")["calls"][1:]
        carved = sum(section["characters"] for section in SECTIONS)

        assert self._faults(
            session, publications, _published(calls=[first, *rest])
        ) == [
            f"call `msg_0001`: the labelled context parts Pilot holds carry {carved}"
            " characters, more than its opening `prompt`'s 40"
        ]


def test_the_sub_agents_labels_name_no_document(
    session: DbSession, publications: PublicationService, draft_document: Document
) -> None:
    with pytest.raises(PublicationInvalidException) as raised:
        publications.publish(
            sub_agent(
                labelling=labelling(
                    labels={"documents": [{"id": str(draft_document.id)}]}
                )
            )
        )

    assert raised.value.faults == ["a sub-agent's thread labels no document"]
    assert (
        session.scalars(
            select(Transcript.id).where(Transcript.agent_id == SUB_AGENT)
        ).all()
        == []
    )
