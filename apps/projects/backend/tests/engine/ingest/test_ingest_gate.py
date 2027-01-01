"""The engine's side of the file put: the parse gate and the faults (design 1 §5.3, §6), driven as the sidecar drives it."""

from datetime import UTC, datetime

import pilot_dsl as dsl
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.ingest import Ingested, PathKind
from app.engine.paths import sha256_hex
from app.models import Block, Document, Environment, Project, SaveError, User
from app.models.reference import ErrorKind
from app.services.container import ServiceContainer
from tests.engine.ingest.support import (
    ANSWERED,
    BROKEN,
    DRAFT,
    RETITLED,
    TENT_FRONT_MATTER,
    UNANSWERED,
    _bear_draft,
    _errors,
    _ingest,
    _open,
    _task,
)
from tests.support.environments import add_environment


class TestIngestServiceGate:
    def test_a_clean_save_is_stored_and_published(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        draft = _bear_draft(container, project, DRAFT)

        answer = _ingest(
            container,
            f"draft-{project.number}/project.md",
            RETITLED,
            environment,
            base=sha256_hex(DRAFT),
        )

        assert answer == Ingested(
            kind=PathKind.DOCUMENT,
            content=None,
            hash=sha256_hex(RETITLED),
            stale=False,
            held=False,
            faults=(),
        )
        assert draft.ingested_text == RETITLED
        assert draft.ingested_hash == sha256_hex(RETITLED)
        assert draft.ingested_at is not None
        assert draft.published_text == RETITLED
        assert draft.published_hash == sha256_hex(RETITLED)
        assert project.name == "Badge palette"
        assert _errors(session) == []

    def test_a_save_with_a_fault_is_held(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        draft = _bear_draft(container, project, ANSWERED)
        published_at = draft.published_at
        path = f"draft-{project.number}/project.md"
        save = RETITLED + BROKEN

        answer = _ingest(container, path, save, environment, base=sha256_hex(ANSWERED))

        assert answer == Ingested(
            kind=PathKind.DOCUMENT,
            content=None,
            hash=sha256_hex(save),
            stale=False,
            held=True,
            faults=(dsl.Fault(6, "a fence opened with ``` is not closed"),),
        )
        assert draft.ingested_text == save
        assert draft.published_text == ANSWERED
        assert draft.published_hash == sha256_hex(ANSWERED)
        assert draft.published_at == published_at
        assert project.name == "Which tent?"
        assert [block.answer for block in session.scalars(select(Block))] == ["Dome"]
        assert _errors(session) == [
            (
                environment.id,
                path,
                ErrorKind.PARSE,
                6,
                "a fence opened with ``` is not closed",
            )
        ]

    def test_a_service_users_handle_names_no_one(
        self,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        service_user: User,
    ) -> None:
        """No item is for a service user, and it answers nothing (DB 338)."""
        _bear_draft(container, project, DRAFT)
        save = "---\nfor: fleet\n---\n\n```question id=Q1\nby: fleet\n```\n"

        answer = _ingest(
            container, f"draft-{project.number}/project.md", save, environment
        )

        assert answer.faults == (
            dsl.Fault(2, "front matter: `for: fleet` names no handle"),
            dsl.Fault(6, "block Q1: `by: fleet` names no handle"),
        )

    def test_every_fault_of_a_held_save_stands(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _bear_draft(container, project, DRAFT)
        save = (
            "---\nfor: nobody\n---\n\n"
            "```decision id=D1\noptions: 3\n```\n\n"
            "```question id=Q1\nby: nobody\n```\n"
        )

        answer = _ingest(
            container, f"draft-{project.number}/project.md", save, environment
        )

        assert answer.faults == (
            dsl.Fault(2, "front matter: `for: nobody` names no handle"),
            dsl.Fault(6, "block D1: `options` is not a list"),
            dsl.Fault(10, "block Q1: `by: nobody` names no handle"),
        )
        assert [(kind, line) for _, _, kind, line, _ in _errors(session)] == [
            (ErrorKind.PARSE, 2),
            (ErrorKind.PARSE, 6),
            (ErrorKind.PARSE, 10),
        ]

    def test_each_save_replaces_the_paths_parse_errors(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        draft = _bear_draft(container, project, DRAFT)
        path = f"draft-{project.number}/project.md"

        for lead in ("", "Intro.\n\n", "Intro.\n\nMore.\n\n"):
            _ingest(container, path, lead + BROKEN, environment)

        assert [line for _, _, _, line, _ in _errors(session)] == [5]
        _ingest(container, path, RETITLED, environment)
        assert _errors(session) == []
        assert draft.published_text == RETITLED

    def test_a_save_leaves_reverted_errors_and_other_paths_standing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _bear_draft(container, project, DRAFT)
        path = f"draft-{project.number}/project.md"
        handbook = f"draft-{project.number}/handbook.md"
        other = add_environment(session, "example-env-2", "Example-2")
        session.add(other)
        session.flush()
        _ingest(container, path, BROKEN, other)
        session.add_all(
            SaveError(
                environment_id=environment.id,
                path=error_path,
                kind_code=kind,
                line=1,
                message="a fault",
            )
            for error_path, kind in (
                (path, ErrorKind.REVERTED),
                (handbook, ErrorKind.PARSE),
            )
        )
        session.flush()

        _ingest(container, path, RETITLED, environment)

        assert [(env, p, kind) for env, p, kind, _, _ in _errors(session)] == [
            (environment.id, path, ErrorKind.REVERTED),
            (environment.id, handbook, ErrorKind.PARSE),
        ]

    @pytest.mark.parametrize(
        ("front_matter", "fault"),
        [
            (
                "step: nowhere",
                "front matter: `step: nowhere` names no task of the project",
            ),
            ("for: nobody", "front matter: `for: nobody` names no handle"),
            (
                "slug: Badge Colours",
                "front matter: `slug: Badge Colours` is not lower-case letters,"
                " digits and hyphens",
            ),
            ("slug: tents", "front matter: `slug: tents` is taken by another project"),
            (
                "slug: dashboard",
                "front matter: `slug: dashboard` is the address of one of Pilot's"
                " own screens",
            ),
        ],
    )
    def test_a_front_matter_reference_naming_nothing_holds_the_save(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        environment: Environment,
        front_matter: str,
        fault: str,
    ) -> None:
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        _open(session, other, "tents")
        draft = _bear_draft(container, project, DRAFT)
        save = f"---\ntitle: Badge palette\n{front_matter}\n---\n"

        answer = _ingest(
            container, f"draft-{project.number}/project.md", save, environment
        )

        assert answer.held
        assert answer.faults == (dsl.Fault(3, fault),)
        assert draft.published_text == DRAFT

    def test_references_the_record_holds_are_no_fault(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _task(session, project, "build", removed=True)
        draft = _bear_draft(container, project, DRAFT)
        save = "---\ntitle: Badges\nstep: build\nfor: ada\nslug: badges\n---\n"

        answer = _ingest(
            container, f"draft-{project.number}/project.md", save, environment
        )

        assert not answer.held
        assert draft.published_text == save

    def test_the_drafts_missing_slug_is_no_fault(
        self, container: ServiceContainer, project: Project, environment: Environment
    ) -> None:
        draft = _bear_draft(container, project, "")

        answer = _ingest(
            container, f"draft-{project.number}/project.md", DRAFT, environment
        )

        assert not answer.held
        assert draft.published_text == DRAFT

    def test_an_open_projects_own_slug_is_no_fault(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        draft = _bear_draft(container, project, DRAFT)
        _open(session, project, "badges")
        save = "---\ntitle: Badge palette\nslug: badges\n---\n"

        answer = _ingest(container, "badges/project.md", save, environment)

        assert not answer.held
        assert draft.published_text == save

    @pytest.mark.parametrize(
        "save",
        [
            pytest.param(UNANSWERED.replace(TENT_FRONT_MATTER, ""), id="one-block"),
            pytest.param("Rain is due.\n", id="prose"),
            pytest.param(
                UNANSWERED.replace(TENT_FRONT_MATTER, "") + "```question id=Q1\n```\n",
                id="two-blocks",
            ),
        ],
    )
    @pytest.mark.parametrize("registered", [False, True], ids=["own", "registered"])
    def test_a_save_pilot_makes_of_an_item_needs_a_title(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
        save: str,
        registered: bool,
    ) -> None:
        with scoped_session(container):
            item = container.document_service().bear_item(
                project, "decision", "Which tent?", project_session, ANSWERED
            )
        document = session.get_one(Document, item.id)
        if registered:
            document.source_environment_id = environment.id
            document.source_path = "/work/Example/tents.md"
            session.flush()

        answer = _ingest(
            container,
            f"draft-{project.number}/items/1-which-tent.md",
            save,
            environment,
        )

        assert answer.held
        assert answer.faults == (
            dsl.Fault(
                None,
                "the item has no title: give it `title` in the front matter"
                " or a first heading",
            ),
        )
        assert document.published_text == ANSWERED
        assert item.title == "Which tent?"

    @pytest.mark.parametrize(
        ("because", "faults"),
        [
            ("irreversible", ()),
            (
                "hurry",
                (
                    dsl.Fault(
                        5,
                        "block C1: `because: hurry` is not a confirmation reason"
                        " (auto-pilot-off, irreversible, product-hold, rider,"
                        " self-approval, standing-grant); the reasons are in"
                        " `reference.json`",
                    ),
                ),
            ),
        ],
    )
    def test_a_confirmations_reason_is_one_the_record_holds(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
        because: str,
        faults: tuple[dsl.Fault, ...],
    ) -> None:
        with scoped_session(container):
            item = container.document_service().bear_item(
                project, "decision", "Ship the badges?", project_session
            )
        save = (
            "# Ship the badges?\n\n```decision id=C1\ntype: confirmation\n"
            f"because: {because}\nproposal: Ship the badges on Friday\n```\n"
        )

        answer = _ingest(
            container,
            f"draft-{project.number}/items/1-ship-the-badges.md",
            save,
            environment,
        )

        assert answer.held is bool(faults)
        assert answer.faults == faults
        published = session.get_one(Document, item.id).published_text
        assert published == ("---\ntitle: Ship the badges?\n---\n" if faults else save)

    @pytest.mark.parametrize(
        "answer_lines",
        [
            "answer: deferred\nby: agent\nto: build\n",
            "answer: deferred\nby: ada\nat: 2026-10-12T09:40:00Z\nto: build\n",
        ],
    )
    def test_a_to_carried_unchanged_is_not_checked_again(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        answer_lines: str,
    ) -> None:
        published = (
            f"# Where?\n\n```question id=Q1\ndefault: The lake\n{answer_lines}```\n"
        )
        task = _task(session, project, "build")
        draft = _bear_draft(container, project, published)
        task.position = None
        task.removed_at = datetime.now(UTC)
        session.flush()
        save = published.replace("# Where?", "# Where do we camp?")

        answer = _ingest(
            container, f"draft-{project.number}/project.md", save, environment
        )

        assert not answer.held
        assert draft.published_text == save

    def test_a_to_the_save_changes_is_checked_against_the_plan(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        published = "```question id=Q1\nanswer: deferred\nby: agent\nto: build\n```\n"
        _task(session, project, "build")
        _task(session, project, "pack", removed=True)
        draft = _bear_draft(container, project, published)

        answer = _ingest(
            container,
            f"draft-{project.number}/project.md",
            published.replace("to: build", "to: pack"),
            environment,
        )

        assert answer.faults == (
            dsl.Fault(
                4, "block Q1: `to: pack` names neither `plan` nor a task in the plan"
            ),
        )
        assert draft.published_text == published

    @pytest.mark.parametrize(
        ("content", "fault"),
        [
            pytest.param(
                UNANSWERED.replace("  - Dome\n", '  - "Dome\\0"\n'),
                dsl.Fault(
                    7,
                    "block D1: the body is not text: a key or value holds NUL or"
                    " an unpaired surrogate",
                ),
                id="not-text",
            ),
            pytest.param(
                "```decision id=D1\noptions: " + "[" * 3000 + "]" * 3000 + "\n```\n",
                dsl.Fault(2, "block D1: the body is nested too deep to read"),
                id="nested-too-deep",
            ),
        ],
    )
    def test_a_save_the_reader_cannot_read_is_held(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        content: str,
        fault: dsl.Fault,
    ) -> None:
        draft = _bear_draft(container, project, DRAFT)
        path = f"draft-{project.number}/project.md"

        answer = _ingest(container, path, content, environment)

        assert (answer.held, answer.faults) == (True, (fault,))
        assert _errors(session) == [
            (environment.id, path, ErrorKind.PARSE, fault.line, fault.message)
        ]
        assert draft.ingested_text == content
        assert draft.published_text == DRAFT

    @pytest.mark.parametrize(
        ("content", "line", "text"),
        [
            (b"Caf\xe9 au lait.\n", 1, "Caf� au lait.\n"),
            (b"One.\nTw\x00o.\n", 2, "One.\nTw�o.\n"),
            # The fault stands at the first bad byte, a NUL before the
            # sequence that is not UTF-8.
            (b"A\x00\nB\n\xe9\n", 1, "A�\nB\n�\n"),
            # A truncated sequence is replaced whole.
            (b"One.\na\xe2\x82b\n", 2, "One.\na�b\n"),
        ],
    )
    def test_bytes_that_are_not_text_are_held_replaced(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        content: bytes,
        line: int,
        text: str,
    ) -> None:
        draft = _bear_draft(container, project, DRAFT)

        answer = _ingest(
            container, f"draft-{project.number}/project.md", content, environment
        )

        assert answer == Ingested(
            kind=PathKind.DOCUMENT,
            content=text.encode(),
            hash=sha256_hex(text),
            stale=True,
            held=True,
            faults=(
                dsl.Fault(
                    line,
                    "the file is not UTF-8 text: each sequence that is not, and"
                    " each NUL, is replaced by U+FFFD",
                ),
            ),
        )
        assert draft.ingested_text == text
        assert draft.published_text == DRAFT


class TestIngestServiceStale:
    def test_a_base_of_the_published_hash_is_not_stale(
        self, container: ServiceContainer, project: Project, environment: Environment
    ) -> None:
        _bear_draft(container, project, DRAFT)

        answer = _ingest(
            container,
            f"draft-{project.number}/project.md",
            RETITLED,
            environment,
            base=sha256_hex(DRAFT),
        )

        assert not answer.stale

    def test_no_base_is_stale(
        self, container: ServiceContainer, project: Project, environment: Environment
    ) -> None:
        _bear_draft(container, project, DRAFT)

        answer = _ingest(
            container, f"draft-{project.number}/project.md", DRAFT, environment
        )

        assert answer.stale
        assert answer.content is None

    def test_a_fix_up_of_a_held_save_is_not_stale(
        self, container: ServiceContainer, project: Project, environment: Environment
    ) -> None:
        _bear_draft(container, project, DRAFT)
        path = f"draft-{project.number}/project.md"
        held = _ingest(container, path, BROKEN, environment, base=sha256_hex(DRAFT))

        answer = _ingest(container, path, RETITLED, environment, base=held.hash)

        assert held.hash == sha256_hex(BROKEN)
        assert not answer.stale

    def test_the_published_hash_is_stale_while_the_path_is_held(
        self, container: ServiceContainer, project: Project, environment: Environment
    ) -> None:
        _bear_draft(container, project, DRAFT)
        path = f"draft-{project.number}/project.md"
        _ingest(container, path, BROKEN, environment, base=sha256_hex(DRAFT))

        answer = _ingest(container, path, RETITLED, environment, base=sha256_hex(DRAFT))

        assert answer.stale
