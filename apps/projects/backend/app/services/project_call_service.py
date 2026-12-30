"""The start of a project by a call (F150.9), whichever of the API's addresses
the call came to: a service user's draft, and its definition chat started with
the call's brief."""

from app.models import Project, User
from app.services.brief_service import Call
from app.services.caller_environment_service import CallerEnvironmentService
from app.services.chat_service import ChatService
from app.services.project_service import ProjectService


class ProjectCallService:
    def __init__(
        self,
        project_service: ProjectService,
        chat_service: ChatService,
        caller_environment_service: CallerEnvironmentService,
    ) -> None:
        self.project_service = project_service
        self.chat_service = chat_service
        self.caller_environment_service = caller_environment_service

    def start(
        self,
        service_user: User,
        words: str,
        *,
        environment_id: str | None,
        title: str | None,
        for_handle: str | None,
        autopilot: bool,
        unattended: bool,
    ) -> Project:
        """`service_user`'s draft (`ProjectService.create_by_call`), started
        with `words`, the call's brief, as their message. The brief that Pilot
        gets says that a call started it, from the environment
        `environment_id` where the call names one and for the person
        `for_handle` where it names one.

        Raises:
            RecordNotFoundException: no person has the handle `for_handle`.
            InvalidOperationException: `unattended` with nobody to be its
                member; Pilot is updating its store; or no controller or store
                environment is configured.
        """
        call = Call(
            environment=(
                self.caller_environment_service.name(environment_id)
                if environment_id
                else None
            ),
            for_handle=for_handle,
        )
        project = self.project_service.create_by_call(
            service_user,
            title,
            for_handle,
            autopilot=autopilot,
            unattended=unattended,
        )
        self.chat_service.send(project.id, service_user, words, call)
        return project
