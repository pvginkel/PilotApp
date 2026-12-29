"""The command `create-service-user`."""

import pytest
from click.testing import CliRunner
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.app import App
from app.cli import cli
from app.models import User, UserKind
from app.service_user_cli import create_service_user, handle_create_service_user
from app.services.container import ServiceContainer
from app.startup import register_cli_commands
from tests.support.people import a_person, told


@pytest.fixture
def cli_app(app: Flask, container: ServiceContainer) -> App:
    """The session's app, whose commands are in the test's transaction."""
    assert isinstance(app, App)
    return app


def _service_users(session: Session) -> list[tuple[str, str, str | None]]:
    asked = select(User).where(User.kind_code == UserKind.SERVICE)
    return [(user.handle, user.name, user.subject) for user in session.scalars(asked)]


class TestCreateServiceUser:
    def test_it_is_a_command_of_the_apps(self) -> None:
        register_cli_commands(cli)

        assert cli.commands["create-service-user"] is create_service_user

    def test_it_takes_a_handle_a_name_and_a_subject(self, cli_app: App) -> None:
        result = CliRunner().invoke(create_service_user, [], obj={"app": cli_app})

        assert result.exit_code == 2
        assert "Missing option '--handle'" in result.output
        assert {option.name for option in create_service_user.params} == {
            "handle",
            "name",
            "subject",
        }

    def test_it_makes_the_row_and_says_so(self, cli_app: App, session: Session) -> None:
        asked = ["--handle", "ferry", "--name", "The ferry"]
        asked += ["--subject", "subject-ferry"]

        result = CliRunner().invoke(create_service_user, asked, obj={"app": cli_app})

        assert result.exit_code == 0
        assert result.output == (
            "Made the service user 'ferry', named 'The ferry', of subject "
            "'subject-ferry'.\n"
        )
        assert _service_users(session) == [("ferry", "The ferry", "subject-ferry")]
        [(kind, data)] = told(session)
        assert (kind, data["handle"]) == ("person_changed", "ferry")

    @pytest.mark.parametrize(
        ("handle", "subject", "refusal"),
        [
            pytest.param(
                "agent",
                "subject-ferry",
                "Cannot make the service user 'agent' because the handle is Pilot's",
                id="Pilot's handle",
            ),
            pytest.param(
                "ada",
                "subject-ferry",
                "Cannot make the service user 'ada' because the handle is taken",
                id="a handle taken",
            ),
            pytest.param(
                "ferry",
                "subject-ada",
                "Cannot make the service user 'ferry' because 'ada' holds the "
                "subject 'subject-ada' already",
                id="a subject that is a User's",
            ),
            pytest.param(
                "Ferry",
                "subject-ferry",
                "Cannot make the service user 'Ferry' because a handle holds only "
                "lower-case letters, digits and hyphens",
                id="a handle out of the pattern",
            ),
        ],
    )
    def test_a_refusal_exits_1_and_writes_nothing(
        self,
        cli_app: App,
        session: Session,
        capsys: pytest.CaptureFixture[str],
        handle: str,
        subject: str,
        refusal: str,
    ) -> None:
        session.add(a_person("ada", 1))
        session.commit()

        with pytest.raises(SystemExit) as exited:
            handle_create_service_user(
                cli_app, handle=handle, name="The ferry", subject=subject
            )

        assert exited.value.code == 1
        captured = capsys.readouterr()
        assert (captured.out, captured.err) == ("", f"{refusal}\n")
        assert _service_users(session) == []
        assert told(session) == []
