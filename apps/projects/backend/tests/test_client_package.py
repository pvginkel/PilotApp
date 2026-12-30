"""The client package that Projects has for Pilot's other apps, on Projects' own routes,
over HTTP and with the tokens that the real Core gives."""

import time
from collections.abc import Generator
from dataclasses import replace
from hashlib import sha256
from threading import Event
from typing import Any
from uuid import UUID

import pytest
from dependency_injector import providers
from flask import Flask, request
from pilot_projects_client.calls import Call, Projects
from pilot_projects_client.conversations import ReplySchema, SentMessageSchema
from pilot_projects_client.errors import NotLetInError, RefusedError, UnavailableError
from pilot_projects_client.files import FileTextSchema
from pilot_projects_client.projects import ListedProjectSchema
from sqlalchemy.orm import Session

from app.engine.paths import folder
from app.exceptions import (
    InvalidOperationException,
    RecordNotFoundException,
    ValidationException,
)
from app.models import Environment, Project, Turn, User
from app.services.caller_environment_service import (
    CALLER_ENVIRONMENT_HEADER,
    CALLER_SESSION_HEADER,
)
from app.services.container import ServiceContainer
from tests.api.conversations.support import _controller, _on_starts
from tests.api.projects.support import BASE_URL, _make, _running
from tests.services.tree_read_service.support import _keep
from tests.support.core import RunningCore, a_port_where_nobody_answers
from tests.support.serving import Serving
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise


@pytest.fixture
def projects(oidc_app: Flask) -> Generator[Projects]:
    """The calls to an app that is served."""
    serving = Serving(oidc_app)
    yield Projects(serving.url)
    serving.close()


@pytest.fixture
def call(core: RunningCore) -> Call:
    """One of an app's, as itself."""
    return Call(core.service_token("the-ferry"))


@pytest.fixture
def asked(oidc_app: Flask) -> list[tuple[str, str | None, str | None]]:
    """What Projects is asked, each time: the path, and the environment and the session
    that the call says it comes from."""
    seen: list[tuple[str, str | None, str | None]] = []

    @oidc_app.before_request
    def note() -> None:
        headers = request.headers
        seen.append(
            (
                request.full_path,
                headers.get(CALLER_ENVIRONMENT_HEADER),
                headers.get(CALLER_SESSION_HEADER),
            )
        )

    return seen


class TestProjects:
    @pytest.fixture
    def made(self, container: ServiceContainer, session: Session, person: User) -> Any:
        """A project, and one that is archived."""
        made = [
            _make(container, name="Recipe box"),
            _make(container, name="Photo album", archived=True),
        ]
        session.commit()
        return made

    def test_the_list_of_them(self, projects: Projects, call: Call, made: Any) -> None:
        (listed,) = projects.projects(call).projects

        assert listed == ListedProjectSchema(
            id=made[0],
            link=f"{BASE_URL}/projects/{listed.folder}",
            folder=listed.folder,
            name="Recipe box",
            state="open",
            status="idle",
        )
        (archived,) = projects.projects(call, archived=True).projects
        assert (archived.id, archived.name) == (made[1], "Photo album")


class TestAProject:
    @pytest.fixture
    def made(
        self,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
        person: User,
    ) -> UUID:
        """One whose second item is work that runs."""
        made = _make(container, name="Recipe box")
        _running(container, session, made, environment, "Scale the recipes")
        session.commit()
        return made

    def test_by_itself_with_its_work(
        self, projects: Projects, call: Call, made: UUID
    ) -> None:
        found = projects.project(call, str(made))

        assert (found.id, found.name, found.members, found.open_items) == (
            made,
            "Recipe box",
            ["ada"],
            0,
        )
        assert [(work.number, work.state) for work in found.work] == [(2, "running")]
        assert projects.project(call, found.link) == found

    def test_its_items(self, projects: Projects, call: Call, made: UUID) -> None:
        opening, work = projects.items(call, str(made)).items

        assert (opening.kind, work.kind, work.title) == (
            "opening",
            "work",
            "Scale the recipes",
        )
        assert projects.items(call, str(made), kind="work").items == [work]
        assert projects.items(call, str(made), open_only=False).items == [opening, work]

    def test_what_is_refused_is_in_projects_own_words(
        self, projects: Projects, call: Call, made: UUID
    ) -> None:
        for ask, status, words in (
            (
                lambda: projects.project(call, ""),
                400,
                "project: String should have at least 1 character",
            ),
            (
                lambda: projects.project(call, "harbour"),
                404,
                "Project harbour was not found",
            ),
            (
                lambda: projects.items(call, str(made), kind="memo"),
                400,
                "kind: 'memo' is no kind of item. There are opening, decision,"
                " confirmation, question, action, notice, document, review,"
                " archive_question, work, card_wait, timed_wait, debrief_notice",
            ),
        ):
            with pytest.raises(RefusedError) as refused:
                ask()

            assert (refused.value.status, refused.value.words) == (status, words)


class TestStartProject:
    @pytest.fixture(autouse=True)
    def _its_start(
        self, oidc_app: Flask, supervise: Supervise, person: User, store: Environment
    ) -> None:
        """Its loops never run."""
        oidc_app.container.session_start_service.override(
            providers.Object(configured_starts(oidc_app.container, supervise))
        )

    def test_a_service_starts_one(
        self,
        projects: Projects,
        core: RunningCore,
        session: Session,
        service_user: User,
    ) -> None:
        call = Call(core.service_token("subject-fleet"), "example-harbour-1a2b3c")

        started = projects.start_project(
            call, "Sort the inbox.", title="The inbox", person="ada", autopilot=True
        )

        found = projects.project(call, started.link)
        assert (found.id, found.folder) == (started.id, started.folder)
        assert (found.name, found.state, found.members) == (
            "The inbox",
            "draft",
            ["ada"],
        )
        assert (found.autopilot, found.unattended) == (True, False)
        (draft,) = session.query(Project)
        assert draft.created_by_user_id == service_user.id
        assert "Started by a call from example-harbour-1a2b3c, for ada." in (
            session.query(Turn).one().message
        )

    def test_what_is_refused_is_in_projects_own_words(
        self, projects: Projects, call: Call, session: Session
    ) -> None:
        for brief, status, words in (
            (" ", 400, "brief: It has no words"),
            (
                "Sort the inbox.",
                409,
                "Cannot start a project because Pilot has no User for the service"
                " 'the-ferry', by which the record could name it",
            ),
        ):
            with pytest.raises(RefusedError) as refused:
                projects.start_project(call, brief)

            assert (refused.value.status, refused.value.words) == (status, words)
        assert session.query(Project).all() == []


class TestWorkItem:
    @pytest.fixture
    def link(
        self,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
        person: User,
    ) -> str:
        """Of one that runs, the second item of its project."""
        project = _make(container, name="Recipe box")
        _running(container, session, project, environment, "Scale the recipes")
        session.commit()
        link: str = container.work_item_service().numbered(str(project), 2).now.link
        return link

    def test_by_its_link_and_by_its_project_and_number(
        self, projects: Projects, call: Call, link: str
    ) -> None:
        found = projects.work_item(call, link=link)

        assert (found.link, found.number, found.title, found.state) == (
            link,
            2,
            "Scale the recipes",
            "running",
        )
        again = projects.work_item(call, project=str(found.project.id), number=2)
        assert again == found

    def test_what_is_refused_is_in_projects_own_words(
        self, projects: Projects, call: Call, link: str
    ) -> None:
        project = link.partition("/items/")[0]
        for asked, status, words in (
            ({}, 400, "Give a link alone, or a project and a number"),
            (
                {"project": project, "number": 0},
                400,
                "number: Input should be greater than or equal to 1",
            ),
            ({"project": "harbour", "number": 2}, 404, "Project harbour was not found"),
            (
                {"link": project},
                409,
                f"Cannot read {project!r} as a work item because it names the project"
                f" `{project.rpartition('/')[2]}`, 'Recipe box'",
            ),
        ):
            with pytest.raises(RefusedError) as refused:
                projects.work_item(call, **asked)  # type: ignore[arg-type]

            assert (refused.value.status, refused.value.words) == (status, words)


class TestFiles:
    LAKE = "The lake\n\n1: froze over"

    @pytest.fixture
    def lake(self, container: ServiceContainer, session: Session, person: User) -> str:
        """The path of a file of three lines, the one attachment of a project."""
        made = session.get_one(Project, _make(container, name="Winter camp"))
        _keep(container, made, 1, "lake.txt", self.LAKE.encode())
        session.commit()
        return f"{folder(made)}/attachments/1/lake.txt"

    def test_from_the_root_to_the_text(
        self, projects: Projects, call: Call, lake: str
    ) -> None:
        at = lake.partition("/")[0]

        root = projects.folder(call).entries
        assert [(entry.path, entry.is_folder) for entry in root] == [
            (f"{at}/", True),
            ("reference.json", False),
        ]
        (attachments, *_) = projects.folder(call, root[0].path).entries
        assert attachments.path == f"{at}/attachments/"
        assert projects.matching_files(call, "**/*.txt").paths == [lake]
        text = projects.file_text(call, lake)
        assert text == FileTextSchema(
            lines=self.LAKE.split("\n"),
            first_line=1,
            total_lines=3,
            sha256=sha256(self.LAKE.encode()).hexdigest(),
            cut=False,
            line_cut=False,
        )

    def test_the_lines_that_are_asked_for(
        self, projects: Projects, call: Call, lake: str
    ) -> None:
        for asked, first, lines in (
            ({"start_line": 2}, 2, ["", "1: froze over"]),
            ({"end_line": 1}, 1, ["The lake"]),
            ({"tail_lines": 1}, 3, ["1: froze over"]),
        ):
            text = projects.file_text(call, lake, **asked)  # type: ignore[arg-type]

            assert (text.first_line, text.lines) == (first, lines)

    def test_what_is_refused_is_in_projects_own_words(
        self, projects: Projects, call: Call, lake: str
    ) -> None:
        for ask, status, words in (
            (
                lambda: projects.folder(call, lake),
                409,
                f"Cannot list '{lake}' because it is a file, not a folder"
                " [not-a-directory]",
            ),
            (
                lambda: projects.matching_files(call, ""),
                400,
                "pattern: String should have at least 1 character",
            ),
            (
                lambda: projects.file_text(call, "harbour.md"),
                404,
                "File 'harbour.md' was not found [not-found]",
            ),
            (
                lambda: projects.file_text(call, lake, tail_lines=0),
                400,
                "tail_lines: Input should be greater than or equal to 1",
            ),
        ):
            with pytest.raises(RefusedError) as refused:
                ask()

            assert (refused.value.status, refused.value.words) == (status, words)


class TestConversations:
    CALLER = "example-harbour-1a2b3c"

    @pytest.fixture(autouse=True)
    def _its_start(
        self, oidc_app: Flask, supervise: Supervise, store: Environment
    ) -> Generator[None]:
        """Its loops never run."""
        with (
            _controller(oidc_app.container),
            _on_starts(oidc_app.container, supervise),
        ):
            yield

    @pytest.fixture
    def call(self, core: RunningCore, service_user: User) -> Call:
        """One of a service that a User stands for, from an environment."""
        return Call(core.service_token("subject-fleet"), self.CALLER, "tides")

    @pytest.fixture
    def soup(self, container: ServiceContainer, session: Session, person: User) -> UUID:
        made = _make(container, name="Soup club")
        session.commit()
        return made

    def test_one_from_its_start_to_its_end(
        self, projects: Projects, call: Call, soup: UUID
    ) -> None:
        started = projects.start_conversation(
            call, str(soup), "How is the stock going?"
        )

        assert (started.project_id, started.environment, started.session) == (
            soup,
            self.CALLER,
            "tides",
        )
        assert (started.turns, started.running, started.closed_at) == (1, True, None)
        assert projects.conversation(call, started.id) == started
        assert projects.conversations(call).conversations == [started]
        assert projects.conversations(call, project=started.link).conversations == [
            started
        ]
        assert projects.reply(call, started.id) == ReplySchema(
            turn=1, state="running", text=None
        )

        stopped = projects.interrupt(call, started.id)
        assert (stopped.running, stopped.closed_at) == (False, None)
        # Nothing of the first message went out, so this one starts it afresh.
        sent = projects.send(call, started.id, "And the bread?")
        assert sent == SentMessageSchema(conversation=started.id, turn=2, error=None)

        ended = projects.end_conversation(call, started.id)
        assert (ended.turns, ended.running, ended.close_cause) == (2, False, "ended")
        assert projects.reply(call, started.id) == ReplySchema(
            turn=2, state="interrupted", text=None
        )

    def test_what_is_refused_is_in_projects_own_words(
        self, projects: Projects, call: Call, soup: UUID, session: Session
    ) -> None:
        started = projects.start_conversation(call, str(soup), "How is it going?")
        elsewhere = replace(call, environment="example-lake-9f8e7d")

        for ask, status, words in (
            (
                lambda: projects.start_conversation(call, "harbour", "Hello?"),
                404,
                "Project harbour was not found",
            ),
            (
                lambda: projects.start_conversation(call, str(soup), " "),
                400,
                "message: It has no words",
            ),
            (
                lambda: projects.conversations(call, project=""),
                400,
                "project: String should have at least 1 character",
            ),
            (
                lambda: projects.conversation(elsewhere, started.id),
                404,
                f"Conversation {started.id} was not found",
            ),
            (
                lambda: projects.send(call, started.id, "And the bread?"),
                409,
                "Cannot send a message to Pilot in Soup club because a turn of its"
                " conversation is in flight",
            ),
        ):
            with pytest.raises(RefusedError) as refused:
                ask()

            assert (refused.value.status, refused.value.words) == (status, words)
        assert session.query(Turn).count() == 1


class TestACall:
    """Of all that there are, on the list of the projects."""

    def test_it_says_where_it_comes_from(
        self,
        projects: Projects,
        core: RunningCore,
        asked: list[tuple[str, str | None, str | None]],
    ) -> None:
        token = core.service_token("the-ferry")

        projects.projects(Call(token, "example-harbour-1a2b3c", "tides"))
        projects.projects(Call(token))

        assert asked == [
            (
                "/api/projects/list?archived=false",
                "example-harbour-1a2b3c",
                "tides",
            ),
            ("/api/projects/list?archived=false", None, None),
        ]

    def test_who_is_not_let_in_is_told_why(
        self, projects: Projects, core: RunningCore
    ) -> None:
        for token, status, words in (
            (None, 401, "No valid token provided"),
            (core.token(), 403, "Only another service may call this"),
            (
                core.service_token("the-reader", ["reader"]),
                403,
                "No recognized role -- access denied",
            ),
        ):
            with pytest.raises(NotLetInError) as refused:
                projects.projects(Call(token))

            assert (refused.value.status, str(refused.value)) == (status, words)

    @pytest.mark.parametrize(
        ("refusal", "status", "code"),
        [
            (ValidationException("[bad-path] no/../way"), 400, "VALIDATION_FAILED"),
            (RecordNotFoundException("Project", "none"), 404, "RECORD_NOT_FOUND"),
            (
                InvalidOperationException("open a conversation", "it is archived"),
                409,
                "INVALID_OPERATION",
            ),
        ],
        ids=["wrong in itself", "not there", "not as things stand"],
    )
    def test_a_refusal_has_its_status_and_its_words_whole(
        self,
        oidc_app: Flask,
        projects: Projects,
        call: Call,
        refusal: ValidationException | RecordNotFoundException,
        status: int,
        code: str,
    ) -> None:
        # The list refuses nothing that the package lets an app ask.
        @oidc_app.before_request
        def refuse() -> None:
            raise refusal

        with pytest.raises(RefusedError) as refused:
            projects.projects(call)

        assert (refused.value.status, refused.value.code) == (status, code)
        assert refused.value.words == str(refused.value) == refusal.message

    @pytest.mark.parametrize(
        ("answer", "said"),
        [
            (("<h1>Bad gateway</h1>", 502), "502"),
            (({"error": "Resource not found", "details": {}}, 404), "404: Resource"),
            (({"projects": [{"id": "none"}]}, 200), "can't be read"),
            (("Moved", 302, {"Location": "/"}), "302"),
        ],
        ids=["not in its words", "an older Projects", "another shape", "elsewhere"],
    )
    def test_an_answer_that_is_of_no_use_is_none(
        self, oidc_app: Flask, projects: Projects, call: Call, answer: Any, said: str
    ) -> None:
        oidc_app.before_request(lambda: answer)

        with pytest.raises(UnavailableError, match=said):
            projects.projects(call)

    def test_nor_is_an_error_of_its_own(
        self, oidc_app: Flask, projects: Projects, call: Call
    ) -> None:
        @oidc_app.before_request
        def fail() -> None:
            raise RuntimeError("the rope broke")

        with pytest.raises(UnavailableError, match="500: Internal server error"):
            projects.projects(call)

    def test_nor_is_there_one_while_no_token_can_be_checked(
        self, coreless_app: Flask, call: Call
    ) -> None:
        serving = Serving(coreless_app)
        try:
            with pytest.raises(UnavailableError, match="503: .* Core hasn't answered"):
                Projects(serving.url).projects(call)
        finally:
            serving.close()

    def test_nor_from_an_app_that_is_not_there(self, call: Call) -> None:
        with a_port_where_nobody_answers() as port:
            with pytest.raises(UnavailableError, match="ConnectError"):
                Projects(f"http://127.0.0.1:{port}").projects(call)

    def test_it_waits_as_long_as_its_caller_says_and_is_sent_once(
        self,
        oidc_app: Flask,
        projects: Projects,
        core: RunningCore,
        asked: list[tuple[str, str | None, str | None]],
    ) -> None:
        given_up, over = Event(), Event()

        @oidc_app.before_request
        def dawdle() -> str:
            given_up.wait(30)
            return "too late"

        @oidc_app.teardown_appcontext
        def end(_: BaseException | None) -> None:
            over.set()

        began = time.perf_counter()

        with pytest.raises(UnavailableError, match="ReadTimeout"):
            projects.projects(Call(core.service_token("the-ferry"), seconds=0.3))

        assert time.perf_counter() - began < 10
        given_up.set()
        # Until then it is on the test's session.
        assert over.wait(30)
        assert len(asked) == 1
