"""A transcript's file read from its boundary on (F152.15): a commit's hash a later Call shows or one held before the boundary, and where the file is read whole instead."""

import os
from pathlib import Path

import pytest
from pilot_collection.publication import PublicationSchema

from pilot_collector.carry import Carry, Unhashed
from pilot_collector.home import Transcript
from pilot_collector.reader import Read, read
from pilot_collector.reader_thread import NotContinuedError
from tests import support
from tests.appended.support import SETTINGS, _added, _at, _continuing, _held
from tests.reader.support import FORKED, _forked
from tests.reader.test_reader_commits import WEAVE, _committing, _made
from tests.support import (
    AGENT,
    Line,
    assistant,
    boundary,
    cost,
    expanded,
    fell_back,
    filed,
    hooked,
    linked,
    queue,
    recorded,
    request,
    requesting,
    result,
    sent,
    shaped,
    summary,
    typed,
    user,
)


def _logged(
    at: float, place: int, said: str, command: str = "git log --oneline -1"
) -> list[Line]:
    """A Call whose Bash call runs `command`, a `git log`, in the file's
    checkout, which says `said`."""
    return [
        requesting(
            at,
            f"toolu_0{place}",
            given={"command": command},
            message_id=f"msg_0{place}",
        ),
        result(at + 1, f"toolu_0{place}", said, error=False),
    ]


class TestACommitsHashALaterCallShows:
    """A commit whose hash only a later call shows (P-349): the carry holds
    the commits made before its boundary that showed none."""

    def test_the_carry_holds_each_one_made_before_the_boundary(
        self, tmp_path: Path
    ) -> None:
        taken = read(
            filed(tmp_path, _committing((WEAVE, ""), ("ls looms", "warp"))), SETTINGS
        )

        assert taken.carry.stands.unhashed == (
            Unhashed("toolu_01", "Loom", "Weave the warp"),
        )
        assert taken.stood["msg_01"].unhashed == ()

    def test_a_git_log_from_the_boundary_on_that_shows_one_reads_the_file_whole(
        self, tmp_path: Path
    ) -> None:
        """The appended publication holds no Call before the boundary to
        give the hash to."""
        named = filed(tmp_path, _committing((WEAVE, ""), ("ls looms", "warp")))
        before = read(named, SETTINGS)
        _added(named, _logged(8, 3, "1a2b3c4 Weave the warp"))

        with pytest.raises(
            NotContinuedError,
            match="a call shows the hash of a commit made before its boundary",
        ):
            read(named, SETTINGS, before.carry)
        assert _made(read(named, SETTINGS).publication)[0] == [
            ("Loom", "Weave the warp", "1a2b3c4")
        ]

    def test_one_made_from_the_boundary_on_takes_the_hash_a_later_call_shows(
        self, tmp_path: Path
    ) -> None:
        named = filed(tmp_path, _committing(("ls looms", "warp"), (WEAVE, "")))
        before = read(named, SETTINGS)
        _added(named, _logged(8, 3, "1a2b3c4 Weave the warp"))

        grown = read(named, SETTINGS, before.carry)

        assert _made(grown.publication) == [
            [("Loom", "Weave the warp", "1a2b3c4")],
            [],
        ]
        assert grown.carry.stands.unhashed == ()

    def test_one_a_later_call_the_reading_took_showed_is_held_nowhere_before_it(
        self, tmp_path: Path
    ) -> None:
        """Pilot holds the hash the reading gave it: one read on from a Call
        between the two, the labeller's boundary, goes on past the log."""
        named = filed(
            tmp_path,
            _committing(
                (WEAVE, ""),
                ("ls looms", "warp"),
                ("git log --oneline -1", "1a2b3c4 Weave the warp"),
            ),
        )
        taken = read(named, SETTINGS)
        _added(named, [assistant(10, "msg_04")])

        grown = read(named, SETTINGS, taken.carried(_at("msg_02")))

        assert taken.stood["msg_02"].unhashed == ()
        assert taken.stood["msg_02"].hashes == {("Loom", "1a2b3c4")}
        assert _made(grown.publication) == [[], []]


WOVEN = "[main 1a2b3c4] Weave the warp"


"""What a commit that is not quiet says: its subject and its hash."""


def _as_whole(named: Transcript, before: Read, carry: Carry) -> PublicationSchema:
    """The file read from the boundary of `carry` on, which a reading that
    took what `before` took left: what Pilot then holds, the carry, and
    where it stood at each Call it took are the whole reading's, which is
    given."""
    grown = read(named, SETTINGS, carry)
    whole = read(named, SETTINGS)
    assert _held(before.publication, grown.publication) == whole.publication
    assert grown.carry == whole.carry
    assert grown.stood == {each: whole.stood[each] for each in grown.stood}
    return whole.publication


class TestAHashHeldBeforeTheBoundary:
    """A hash a line from the boundary on shows that a commit made before it
    holds (P-498): the carry holds the hashes the whole reading checks
    against, so the appended reading gives the commits the whole one
    does."""

    def test_the_carry_holds_each_one_made_before_the_boundary(
        self, tmp_path: Path
    ) -> None:
        taken = read(
            filed(
                tmp_path,
                _committing(
                    ('git commit -m "Weave the warp"', WOVEN),
                    ("git -C /work/Shuttle commit -m Wind", "[main 9f8e7d6] Wind"),
                    ("ls looms", "warp"),
                ),
            ),
            SETTINGS,
        )

        assert taken.carry.stands.hashes == {
            ("Loom", "1a2b3c4"),
            ("Shuttle", "9f8e7d6"),
        }
        assert taken.stood["msg_02"].hashes == {("Loom", "1a2b3c4")}
        assert taken.stood["msg_01"].hashes == frozenset()

    def test_a_git_log_of_the_one_an_amend_showed_reads_on_from_the_boundary(
        self, tmp_path: Path
    ) -> None:
        """A quiet commit, an amend that prints the hash, then a `git log`
        appended that shows it: the hash is the amend's, and the quiet
        commit has none."""
        named = filed(
            tmp_path,
            _committing(
                (WEAVE, ""),
                ("git commit --amend --no-edit", WOVEN),
                ("ls looms", "warp"),
            ),
        )
        before = read(named, SETTINGS)
        _added(named, _logged(8, 4, "1a2b3c4 Weave the warp"))

        assert _made(_as_whole(named, before, before.carry)) == [
            [("Loom", "Weave the warp", None)],
            [("Loom", "Weave the warp", "1a2b3c4")],
            [],
            [],
        ]

    def test_a_commit_from_the_boundary_on_that_shows_it_is_not_held_again(
        self, tmp_path: Path
    ) -> None:
        named = filed(
            tmp_path,
            _committing(
                ('git commit -m "Weave the warp"', WOVEN), ("ls looms", "warp")
            ),
        )
        before = read(named, SETTINGS)
        _added(named, _logged(8, 3, WOVEN, 'git commit -m "Weave the warp"'))

        assert _made(_as_whole(named, before, before.carry)) == [
            [("Loom", "Weave the warp", "1a2b3c4")],
            [],
            [],
        ]

    def test_a_quiet_commits_git_log_that_shows_it_gives_that_commit_none(
        self, tmp_path: Path
    ) -> None:
        """The newest line of the commit's subject is the hash of an older
        commit's: the quiet one shows no hash of its own."""
        named = filed(
            tmp_path,
            _committing(
                ('git commit -m "Weave the warp"', WOVEN), ("ls looms", "warp")
            ),
        )
        before = read(named, SETTINGS)
        _added(
            named,
            _logged(8, 3, "1a2b3c4 Weave the warp", f"{WEAVE} && git log --oneline -1"),
        )

        assert _made(_as_whole(named, before, before.carry)) == [
            [("Loom", "Weave the warp", "1a2b3c4")],
            [],
            [("Loom", "Weave the warp", None)],
        ]

    def test_one_a_later_line_showed_of_a_commit_made_before_the_boundary_is_held(
        self, tmp_path: Path
    ) -> None:
        """Read on from a Call between the commit and the `git log` that
        showed its hash, the labeller's boundary: a commit from there on
        that shows the hash is not held again."""
        named = filed(
            tmp_path,
            _committing(
                (WEAVE, ""),
                ("ls looms", "warp"),
                ("git log --oneline -1", "1a2b3c4 Weave the warp"),
            ),
        )
        taken = read(named, SETTINGS)
        _added(named, _logged(8, 4, WOVEN, 'git commit -m "Weave the warp"'))

        assert _made(_as_whole(named, taken, taken.carried(_at("msg_02")))) == [
            [("Loom", "Weave the warp", "1a2b3c4")],
            [],
            [],
            [],
        ]


class TestAFileThatDoesNotContinueItsCarry:
    @pytest.fixture
    def named(self, tmp_path: Path) -> Transcript:
        return filed(
            tmp_path,
            linked(
                [
                    typed(0),
                    requesting(4, "toolu_01", message_id="msg_01"),
                    result(6, "toolu_01"),
                    assistant(9, "msg_02"),
                ]
            ),
        )

    @pytest.fixture
    def carry(self, named: Transcript) -> Carry:
        return read(named, SETTINGS).carry

    def test_a_file_at_the_same_size_is_not_read_from_the_boundary(
        self, named: Transcript, carry: Carry
    ) -> None:
        later = named.path.stat().st_mtime_ns + 5 * 10**9
        os.utime(named.path, ns=(later, later))

        with pytest.raises(NotContinuedError, match="no larger than the one last read"):
            read(named, SETTINGS, carry)

    def test_a_smaller_file_is_not(self, named: Transcript, carry: Carry) -> None:
        named.path.write_bytes(named.path.read_bytes()[: carry.stands.byte + 10])

        with pytest.raises(NotContinuedError, match="no larger than the one last read"):
            read(named, SETTINGS, carry)

    def test_a_file_with_other_bytes_before_its_old_end_is_not(
        self, named: Transcript, carry: Carry
    ) -> None:
        held = named.path.read_bytes()
        rewritten = held.replace(b"The warp is on.", b"The weft is in.")
        assert len(rewritten) == len(held)
        assert rewritten[: carry.stands.byte] == held[: carry.stands.byte]
        assert rewritten[carry.stands.byte :] != held[carry.stands.byte :]
        named.path.write_bytes(rewritten)
        _added(named, [assistant(14, "msg_03")])

        with pytest.raises(NotContinuedError, match="other bytes before its old end"):
            read(named, SETTINGS, carry)

    def test_a_line_that_follows_one_behind_the_boundary_is_not_read_on(
        self, named: Transcript, carry: Carry
    ) -> None:
        assert carry.stands.link == "line-3"
        _added(named, [typed(14) | {"uuid": "grown-1", "parentUuid": "line-2"}])

        with pytest.raises(NotContinuedError, match="follows one before its boundary"):
            read(named, SETTINGS, carry)

    def test_a_line_that_a_line_behind_the_boundary_follows_is_not_read_on(
        self, tmp_path: Path
    ) -> None:
        """A compaction's summary written before its boundary, with two
        Calls begun between them: the chain of the first, behind the
        carry's boundary, crosses the compaction once its line is there."""
        prompt, answer, made, left, *rest = linked(
            [
                typed(0),
                assistant(4, "msg_01"),
                boundary(30),
                summary(29.7),
                assistant(40, "msg_02"),
                typed(50),
                assistant(54, "msg_03"),
            ]
        )
        named = filed(tmp_path, [prompt, answer, left, *rest])
        before = read(named, SETTINGS)
        assert before.carry.stands.awaited == ("line-3",)
        assert before.publication.calls[1].compaction is None
        _added(named, [made | {"logicalParentUuid": None}])

        with pytest.raises(
            NotContinuedError,
            match="a line before its boundary follows one written from it on",
        ):
            read(named, SETTINGS, before.carry)

        assert read(named, SETTINGS).publication.calls[1].compaction == 1

    def test_a_result_for_a_request_behind_the_boundary_is_not_read_on(
        self, named: Transcript, carry: Carry
    ) -> None:
        _added(
            named,
            [result(14, "toolu_01") | {"uuid": "grown-1", "parentUuid": "line-4"}],
        )

        with pytest.raises(
            NotContinuedError, match="names a request no line from its boundary on"
        ):
            read(named, SETTINGS, carry)

    @pytest.mark.parametrize(
        "body",
        [
            expanded(10),
            user(10, [support.words("# Weave\n\nWeave tight.")])
            | {"isMeta": True, "sourceToolUseID": "toolu_01"},
        ],
        ids=["opening as a skill's", "opening otherwise"],
    )
    def test_a_skills_body_that_names_a_call_behind_the_boundary_is_not_read_on(
        self, body: Line, tmp_path: Path
    ) -> None:
        named = filed(
            tmp_path,
            linked(
                [
                    typed(0),
                    requesting(4, "toolu_01", "Skill", {"skill": "loom:weave"}),
                    result(5, "toolu_01", "Launching skill: loom:weave"),
                    assistant(9, "msg_02"),
                ]
            ),
        )
        carry = read(named, SETTINGS).carry
        _added(named, [body | {"uuid": "grown-1", "parentUuid": "line-4"}])

        with pytest.raises(
            NotContinuedError,
            match="a skill's body names a request no line from its boundary on",
        ):
            read(named, SETTINGS, carry)
        assert read(named, SETTINGS).publication.calls[-1].context_parts == []

    def test_a_launchs_first_request_naming_a_shape_behind_the_boundary_is_not_read_on(
        self, tmp_path: Path
    ) -> None:
        """A resumed process names the shapes an earlier one's lines
        record."""
        named = filed(
            tmp_path,
            linked(
                [
                    typed(0),
                    shaped(0.5),
                    request(1, shapeHash="shape-1"),
                    sent(assistant(4, "msg_01"), "request-1"),
                    typed(6),
                    assistant(9, "msg_02"),
                ]
            ),
        )
        carry = read(named, SETTINGS).carry
        _added(
            named,
            [cost(), request(61, "request-2", shapeHash="shape-1")],
        )

        with pytest.raises(
            NotContinuedError,
            match="a launch's first request names a shape no line from its boundary on",
        ):
            read(named, SETTINGS, carry)

    def test_a_fallbacks_line_that_names_a_call_behind_the_boundary_is_not_read_on(
        self, tmp_path: Path
    ) -> None:
        """One written once the next Call began names a Call the carry
        holds nothing of."""
        named = filed(
            tmp_path,
            linked(
                [
                    typed(0),
                    assistant(4, "msg_01") | {"requestId": "req_01"},
                    assistant(9, "msg_02") | {"requestId": "req_02"},
                ]
            ),
        )
        carry = read(named, SETTINGS).carry
        _added(
            named, _continuing("line-3", [fell_back(9.2, "req_01", "claude-opus-4-1")])
        )

        with pytest.raises(
            NotContinuedError,
            match="a fallback names a request no Call from its boundary on answered",
        ):
            read(named, SETTINGS, carry)

        assert [
            call.requested_model for call in read(named, SETTINGS).publication.calls
        ] == [
            "claude-opus-4-1",
            None,
        ]

    def test_a_summary_on_a_prompt_before_the_boundarys_launch_is_not_read_on(
        self, tmp_path: Path
    ) -> None:
        """Read whole, it lies on the Launch before's last Prompt."""
        named = filed(
            tmp_path,
            linked([typed(0), assistant(4, "msg_01"), cost(), assistant(30, "msg_02")]),
        )
        carry = read(named, SETTINGS).carry
        _added(named, _continuing("line-3", [hooked(31, "tidy.sh")]))

        with pytest.raises(
            NotContinuedError,
            match="a Stop hook's summary lies on a prompt received before its boundary's",
        ):
            read(named, SETTINGS, carry)
        whole = read(named, SETTINGS).publication
        assert [len(prompt.hook_runs) for prompt in whole.launches[0].prompts] == [1]

    def test_a_compaction_that_continues_a_line_behind_the_boundary_is_not_read_on(
        self, named: Transcript, carry: Carry
    ) -> None:
        """The carry holds where the chain leads from its own line alone."""
        (made,) = linked([boundary(14)], "grown")
        _added(named, [made | {"logicalParentUuid": "line-2"}])

        with pytest.raises(
            NotContinuedError, match="a compaction continues a line before its boundary"
        ):
            read(named, SETTINGS, carry)

        assert read(named, SETTINGS).publication.calls[-1].predecessor == "msg_01"

    def test_a_compaction_that_names_no_line_of_the_file_is_not_read_on(
        self, named: Transcript, carry: Carry
    ) -> None:
        """Read from its boundary on, a line the file does not hold is not
        told from one behind the boundary."""
        (made,) = linked([boundary(14)], "grown")
        _added(
            named,
            [made | {"logicalParentUuid": "a-line-of-another-file"}, summary(13.7)],
        )

        with pytest.raises(
            NotContinuedError, match="a compaction continues a line before its boundary"
        ):
            read(named, SETTINGS, carry)

    def test_a_compaction_that_continues_the_carrys_line_or_a_later_one_is_read_on(
        self, named: Transcript, carry: Carry
    ) -> None:
        assert carry.stands.link == "line-3"
        made, left, answer = linked(
            [boundary(14), summary(13.7), assistant(20, "msg_03")], "grown"
        )
        again, more = linked([boundary(30), assistant(34, "msg_04")], "more")
        _added(
            named,
            [
                made | {"logicalParentUuid": "line-3"},
                left,
                answer,
                again | {"logicalParentUuid": "grown-2"},
                more,
            ],
        )

        publication = read(named, SETTINGS, carry).publication

        assert len(publication.compactions) == 2
        assert [
            (call.message_id, call.predecessor, call.compaction)
            for call in publication.calls
        ] == [
            ("msg_02", "msg_01", None),
            ("msg_03", "msg_01", 1),
            ("msg_04", "msg_01", 2),
        ]

    def test_the_lines_of_a_file_that_grew_follow_the_carrys_line_and_each_other(
        self, named: Transcript, carry: Carry
    ) -> None:
        """The boundary's first line follows the last line before it, and a
        line beside the chain follows none."""
        _added(
            named,
            [
                queue("enqueue", 12, "Beat the weft."),
                typed(14) | {"uuid": "grown-1", "parentUuid": "line-4"},
                assistant(16, "msg_03") | {"uuid": "grown-2", "parentUuid": "line-3"},
                typed(18) | {"uuid": "grown-3", "parentUuid": None},
            ],
        )

        publication = read(named, SETTINGS, carry).publication

        assert [call.message_id for call in publication.calls] == ["msg_02", "msg_03"]

    @pytest.mark.parametrize(
        ("then", "reason"),
        [
            (
                FORKED | {"toolUseId": "toolu_77"},
                "its record names another fork's call than the one it was read with",
            ),
            (
                FORKED | {"agentType": "general-purpose"},
                "its record names another fork's call than the one it was read with",
            ),
        ],
        ids=["another fork's call", "no fork's"],
    )
    def test_a_record_that_names_another_fork_than_the_carrys_is_not_read_on(
        self, then: dict[str, str], reason: str, tmp_path: Path
    ) -> None:
        named = filed(tmp_path, _forked(), AGENT)
        recorded(tmp_path, **FORKED)
        carry = read(named, SETTINGS).carry
        recorded(tmp_path, **then)
        _added(named, [assistant(18, "msg_03", output=6)])

        with pytest.raises(NotContinuedError, match=reason):
            read(named, SETTINGS, carry)

    def test_a_forks_record_written_after_the_reading_it_continues_is_not_read_on(
        self, tmp_path: Path
    ) -> None:
        named = filed(tmp_path, _forked(), AGENT)
        carry = read(named, SETTINGS).carry
        recorded(tmp_path, **FORKED)
        _added(named, [assistant(18, "msg_03", output=6)])

        with pytest.raises(
            NotContinuedError, match="its record names another fork's call"
        ):
            read(named, SETTINGS, carry)

    def test_a_forks_line_from_the_boundary_on_holding_its_call_is_not_read_on(
        self, tmp_path: Path
    ) -> None:
        """Read before the file held the line, every line was the fork's."""
        lines = _forked()
        named = filed(tmp_path, lines[:5], AGENT)
        recorded(tmp_path, **FORKED)
        carry = read(named, SETTINGS).carry
        _added(named, lines[5:])

        with pytest.raises(
            NotContinuedError,
            match="a fork's line from its boundary on holds the call that started it",
        ):
            read(named, SETTINGS, carry)

    def test_a_whole_reading_drops_a_result_no_request_names(
        self, named: Transcript, carry: Carry
    ) -> None:
        _added(named, [result(14, "toolu_09")])

        publication = read(named, SETTINGS).publication

        assert [len(call.tool_calls) for call in publication.calls] == [1, 0]
