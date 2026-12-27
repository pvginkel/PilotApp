"""An appended call's labelling replaces the labels from its boundary on
alone, and is taken only where it continues those Pilot holds
(`TestAppended`, F152.15)."""

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.exceptions import PublicationNotAppendableException
from app.models import (
    Call,
    CIBuild,
    CIWait,
    ComponentVersion,
    ContextPart,
    Document,
    Event,
    Launch,
    RuleBreach,
    Segment,
    TestFailure,
    TestRun,
    ToolCall,
    Transcript,
    WorkUnit,
)
from app.services.publication_service import PublicationService
from tests.services.label_write.support import (
    JOB,
    OPENING,
    SECTIONS,
    SOUP,
    STARTERS,
    _appended_labelling,
    _appended_labels,
    _calls,
    _count,
    _labelled,
    _labelling,
    _labels,
    _parts,
    _published,
    _regrown,
)
from tests.support.database import Written, writes
from tests.support.publications import STAMP, builds_on, call, labelling, sub_agent
from tests.support.transcripts import STARTED
from tests.support.vocabularies import VERSION


class TestAppended:
    """An appended call's labelling is the labeller's answer from the call's
    boundary on: Pilot replaces exactly the labels from there on, and keeps
    those before it as they were (F152.15; DB decision 81). It is no
    relabel: it is taken only where it continues the labels Pilot holds,
    under their stamp and their version's major, and the Transcript is then
    labelled under its version."""

    @staticmethod
    def _held_then_grown(
        publications: PublicationService, **labelled: Any
    ) -> Transcript:
        publications.publish(_published(labelling=_labelling()))
        return publications.publish(_regrown(labelling=_appended_labelling(**labelled)))

    def test_the_calls_and_launches_before_its_boundary_keep_their_labels(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = self._held_then_grown(publications)

        assert _calls(session) == [
            ("msg_0001", 1, "chop", None, "delivery"),
            ("msg_0002", 2, "stir", None, None),
            ("msg_0003", 2, "stir", None, "oven"),
            ("msg_0004", 3, "other", None, None),
        ]
        assert session.execute(
            select(Segment.position, Segment.kind_code).order_by(Segment.position)
        ).all() == [(1, "prep"), (2, "cook"), (3, "plate")]
        assert [
            key
            for (key,) in session.execute(
                select(WorkUnit.key)
                .select_from(Launch)
                .outerjoin(WorkUnit, WorkUnit.id == Launch.work_unit_id)
                .where(Launch.transcript_id == thread.id)
                .order_by(Launch.id)
            )
        ] == [SOUP, None]

    def test_the_segments_from_the_one_its_boundarys_call_falls_in_are_replaced(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """The Segment the Call before the boundary falls in takes the kind
        the labelling gives it, and one past the labelling's last goes."""
        publications.publish(
            _published(
                labelling=_labelling(
                    labels=_labels(
                        calls=[
                            {"id": "msg_0001", "segment": 1},
                            {"id": "msg_0002", "segment": 2},
                            {"id": "msg_0003", "segment": 3},
                        ],
                        segments=[
                            {"position": 1, "kind": "prep"},
                            {"position": 2, "kind": "cook"},
                            {"position": 3, "kind": "plate"},
                        ],
                    )
                )
            )
        )

        publications.publish(
            _regrown(
                labelling=_appended_labelling(
                    labels=_appended_labels(
                        calls=[
                            {"id": "msg_0003", "segment": 2},
                            {"id": "msg_0004", "segment": 2},
                        ],
                        segments=[{"position": 2, "kind": "plate"}],
                    )
                )
            )
        )

        assert session.execute(
            select(Segment.position, Segment.kind_code).order_by(Segment.position)
        ).all() == [(1, "prep"), (2, "plate")]
        assert [row[:2] for row in _calls(session)] == [
            ("msg_0001", 1),
            ("msg_0002", 2),
            ("msg_0003", 2),
            ("msg_0004", 2),
        ]

    def test_a_new_call_it_labels_is_written_once(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """The fourth Call is written with its labels and the third Segment
        before it; the third, which Pilot holds, takes its new labels."""
        publications.publish(_published(labelling=_labelling()))

        with writes(session) as wrote:
            publications.publish(_regrown(labelling=_appended_labelling()))

        assert (wrote["calls"], wrote["segments"]) == (
            Written(inserted=1, updated=1),
            Written(inserted=1),
        )
        assert _calls(session)[2:] == [
            ("msg_0003", 2, "stir", None, "oven"),
            ("msg_0004", 3, "other", None, None),
        ]

    def test_its_boundarys_call_may_open_the_segment_after_the_one_before(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """As a Call of another kind than the one before it does; the
        Segments before stand."""
        publications.publish(_published(labelling=_labelling()))

        publications.publish(
            _regrown(
                labelling=_appended_labelling(
                    labels=_appended_labels(
                        calls=[
                            {"id": "msg_0003", "segment": 3},
                            {"id": "msg_0004", "segment": 3},
                        ],
                        segments=[{"position": 3, "kind": "plate"}],
                    )
                )
            )
        )

        assert session.execute(
            select(Segment.position, Segment.kind_code).order_by(Segment.position)
        ).all() == [(1, "prep"), (2, "cook"), (3, "plate")]
        assert [row[:2] for row in _calls(session)] == [
            ("msg_0001", 1),
            ("msg_0002", 2),
            ("msg_0003", 3),
            ("msg_0004", 3),
        ]

    def test_one_from_the_first_call_starts_at_the_first_segment(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """No Call stands before its boundary, so it replaces every Segment."""
        publications.publish(
            sub_agent(
                calls=[call(1)],
                labelling=labelling(
                    labels={
                        "calls": [{"id": "msg_0001", "segment": 1}],
                        "segments": [{"position": 1, "kind": "prep"}],
                    }
                ),
            )
        )

        thread = publications.publish(
            sub_agent(
                file_size=61_000,
                appended={
                    "builds_on": builds_on(),
                    "boundary": {"call": 1, "launch": 1, "prompt": 1, "compaction": 1},
                },
                calls=[call(1), call(2, predecessor="msg_0001")],
                labelling=labelling(
                    labels={
                        "calls": [
                            {"id": "msg_0001", "segment": 1},
                            {"id": "msg_0002", "segment": 1},
                        ],
                        "segments": [{"position": 1, "kind": "cook"}],
                    }
                ),
            )
        )

        assert session.execute(
            select(Call.message_id, Call.segment_position)
            .where(Call.transcript_id == thread.id)
            .order_by(Call.position)
        ).all() == [("msg_0001", 1), ("msg_0002", 1)]
        assert session.execute(
            select(Segment.position, Segment.kind_code).where(
                Segment.transcript_id == thread.id
            )
        ).all() == [(1, "cook")]

    @staticmethod
    def _after_no_segment(
        publications: PublicationService, segments: list[dict[str, Any]]
    ) -> Transcript:
        """`_regrown` labelled with `segments`, after a labelling that put
        no Call in a Segment."""
        publications.publish(
            _published(
                labelling=_labelling(
                    labels=_labels(
                        calls=[{"id": f"msg_000{place}"} for place in (1, 2, 3)],
                        segments=[],
                    )
                )
            )
        )
        falls = {"segment": segments[0]["position"]} if segments else {}
        return publications.publish(
            _regrown(
                labelling=_appended_labelling(
                    labels=_appended_labels(
                        calls=[
                            {"id": "msg_0003", "call_class": "stir", **falls},
                            {"id": "msg_0004", "call_class": "other", **falls},
                        ],
                        segments=segments,
                    )
                )
            )
        )

    def test_one_after_a_call_held_in_no_segment_may_name_none(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        self._after_no_segment(publications, [])

        assert [row[:3] for row in _calls(session)] == [
            ("msg_0001", None, None),
            ("msg_0002", None, None),
            ("msg_0003", None, "stir"),
            ("msg_0004", None, "other"),
        ]
        assert _count(session, Segment) == 0

    def test_one_after_a_call_held_in_no_segment_naming_one_is_not_appended(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        with pytest.raises(PublicationNotAppendableException) as refused:
            self._after_no_segment(publications, [{"position": 1, "kind": "cook"}])

        assert refused.value.causes == [
            "the labelling's segments start at 1, and Pilot holds the call before"
            " its boundary in none"
        ]

    def test_the_rows_under_its_calls_take_its_labels_and_those_before_stand(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        self._held_then_grown(publications)

        assert session.execute(
            select(
                ToolCall.tool_use_id,
                ToolCall.command_class_code,
                ToolCall.effect_kind_code,
                ToolCall.effect_subject,
            ).order_by(ToolCall.tool_use_id)
        ).all() == [
            ("toolu_0001", None, None, None),
            ("toolu_0002", "timer", None, None),
            ("toolu_0003", None, "order_placed", "ORDER-12"),
            ("toolu_0004", None, None, None),
            ("toolu_0005", None, None, None),
            ("toolu_0006", "timer", None, None),
        ]
        assert sorted(
            session.execute(
                select(ToolCall.tool_use_id, RuleBreach.rule_code).join(
                    ToolCall, ToolCall.id == RuleBreach.tool_call_id
                )
            ).all()
        ) == [
            ("toolu_0002", "no_tasting_from_the_pot"),
            ("toolu_0006", "no_tasting_from_the_pot"),
        ]
        assert _labelled(session, Event) == [
            ("msg_0004", "burnt", STARTED + timedelta(minutes=4.5), None)
        ]
        assert _labelled(session, ContextPart) == [
            ("msg_0001", "recipe_card", "The menu", SECTIONS[0]["characters"]),
            ("msg_0001", "recipe_card", "The pantry", SECTIONS[1]["characters"]),
        ]
        assert session.execute(
            select(ToolCall.tool_use_id, CIBuild.job)
            .select_from(CIWait)
            .join(ToolCall, ToolCall.id == CIWait.tool_call_id)
            .join(CIBuild, CIBuild.id == CIWait.ci_build_id)
        ).all() == [("toolu_0005", JOB)]
        assert _count(session, CIBuild) == 2

    def test_its_test_runs_are_its_calls_and_the_units(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """A unit's run is given on every answer for the Transcript that
        carries it; a Tool Call's before the boundary stands."""
        runs = _labels()["test_runs"]
        ran_before = {**runs[0], "tool_use_id": "toolu_0002", "failures": []}
        publications.publish(
            _published(
                labelling=_labelling(labels=_labels(test_runs=[ran_before, *runs]))
            )
        )

        publications.publish(_regrown(labelling=_appended_labelling()))

        assert session.execute(
            select(ToolCall.tool_use_id, WorkUnit.key, TestRun.passed)
            .select_from(TestRun)
            .outerjoin(ToolCall, ToolCall.id == TestRun.tool_call_id)
            .outerjoin(WorkUnit, WorkUnit.id == TestRun.work_unit_id)
            .order_by(ToolCall.tool_use_id, WorkUnit.key)
        ).all() == [("toolu_0002", None, False), (None, STARTERS, True)]
        assert _count(session, TestFailure) == 0

    def test_its_documents_take_its_categories(
        self,
        session: DbSession,
        publications: PublicationService,
        draft_document: Document,
    ) -> None:
        publications.publish(_published(labelling=_labelling()))

        publications.publish(
            _regrown(
                labelling=_appended_labelling(
                    labels=_appended_labels(
                        documents=[
                            {
                                "id": str(draft_document.id),
                                "ask_category": "menu_question",
                            }
                        ]
                    )
                )
            )
        )

        session.refresh(draft_document)
        assert draft_document.ask_category_code == "menu_question"

    def test_the_prompt_of_a_call_it_labels_is_carved_and_those_before_stand(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        self._held_then_grown(
            publications,
            labels=_appended_labels(
                context_parts=[
                    {"call": "msg_0003", "kind": "recipe_card", "characters": 40}
                ]
            ),
        )

        assert _parts(session, "msg_0001")[1] == (
            "prompt",
            len(OPENING) - sum(section["characters"] for section in SECTIONS),
            False,
        )
        assert _parts(session, "msg_0003") == [
            ("prompt", 212 - 40, False),
            ("recipe_card", 40, True),
        ]

    @pytest.mark.parametrize(
        "version",
        [VERSION, "1.4.3", "1.5.0"],
        ids=["its own", "a newer patch", "a newer minor"],
    )
    def test_the_transcript_is_labelled_under_its_version_of_the_same_major(
        self, session: DbSession, publications: PublicationService, version: str
    ) -> None:
        thread = self._held_then_grown(publications, version=version)

        labelled_under = session.get_one(ComponentVersion, thread.labelled_under_id)
        assert (labelled_under.component_code, labelled_under.version) == (
            "labeller",
            version,
        )
        assert thread.records_stamp == STAMP

    @pytest.mark.parametrize(
        ("labelled", "cause"),
        [
            (
                {"stamp": "1:7e3f00c1"},
                "Pilot holds its labels under another stamp than the labelling's",
            ),
            (
                {"version": "2.0.0"},
                f"Pilot holds its labels under the labeller's {VERSION}, of another"
                " major than the labelling's 2.0.0",
            ),
            (
                {"version": "0.10.100"},
                f"Pilot holds its labels under the labeller's {VERSION}, of another"
                " major than the labelling's 0.10.100",
            ),
            (
                {
                    "labels": _appended_labels(
                        calls=[
                            {"id": "msg_0003", "segment": 1},
                            {"id": "msg_0004", "segment": 2},
                        ],
                        segments=[
                            {"position": 1, "kind": "prep"},
                            {"position": 2, "kind": "cook"},
                        ],
                    )
                },
                "the labelling's segments start at 1, and Pilot holds the call"
                " before its boundary in segment 2",
            ),
            (
                {
                    "labels": _appended_labels(
                        calls=[
                            {"id": "msg_0003", "segment": 4},
                            {"id": "msg_0004", "segment": 4},
                        ],
                        segments=[{"position": 4, "kind": "plate"}],
                    )
                },
                "the labelling's segments start at 4, and Pilot holds the call"
                " before its boundary in segment 2",
            ),
            (
                {
                    "labels": _appended_labels(
                        calls=[{"id": "msg_0003"}, {"id": "msg_0004"}], segments=[]
                    )
                },
                "the labelling names no segment, and Pilot holds the call before"
                " its boundary in segment 2",
            ),
        ],
        ids=[
            "another stamp",
            "a newer major",
            "an older major",
            "a segment before",
            "a segment past",
            "no segment",
        ],
    )
    def test_one_that_does_not_continue_the_labels_pilot_holds_is_not_appended(
        self,
        session: DbSession,
        publications: PublicationService,
        labelled: dict[str, Any],
        cause: str,
    ) -> None:
        """The collector then publishes it whole, and labelled whole."""
        publications.publish(_published(labelling=_labelling()))

        with (
            writes(session) as wrote,
            pytest.raises(PublicationNotAppendableException) as refused,
        ):
            publications.publish(_regrown(labelling=_appended_labelling(**labelled)))

        assert refused.value.causes == [cause]
        assert wrote == {}

    def test_one_after_a_call_with_no_labelling_is_not_appended(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """Pilot then holds no stamp, which no labelling continues."""
        publications.publish(_published(labelling=_labelling()))
        publications.publish(_published())

        with pytest.raises(PublicationNotAppendableException) as refused:
            publications.publish(_regrown(labelling=_appended_labelling()))

        assert refused.value.causes == ["Pilot holds its labels under no stamp"]

    def test_a_sub_agents_thread_is_labelled_from_its_boundary_on(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        def labelled(*calls: tuple[int, str]) -> dict[str, Any]:
            return labelling(
                labels={
                    "calls": [
                        {"id": f"msg_{place:04}", "segment": 1, "call_class": kind}
                        for place, kind in calls
                    ],
                    "segments": [{"position": 1, "kind": "prep"}],
                }
            )

        publications.publish(
            sub_agent(
                calls=[call(1), call(2)], labelling=labelled((1, "chop"), (2, "chop"))
            )
        )
        thread = publications.publish(
            sub_agent(
                file_size=61_000,
                appended={
                    "builds_on": builds_on(),
                    "boundary": {"call": 2, "launch": 1, "prompt": 1, "compaction": 1},
                },
                calls=[call(2), call(3, predecessor="msg_0002")],
                labelling=labelled((2, "stir"), (3, "other")),
            )
        )

        assert session.execute(
            select(Call.message_id, Call.segment_position, Call.call_class_code)
            .where(Call.transcript_id == thread.id)
            .order_by(Call.position)
        ).all() == [
            ("msg_0001", 1, "chop"),
            ("msg_0002", 1, "stir"),
            ("msg_0003", 1, "other"),
        ]
