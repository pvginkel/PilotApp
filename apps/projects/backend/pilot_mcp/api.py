"""The MCP process's clients of the API, one call per tool.

- `pilot-work`'s (`app/api/pilot_work.py`) and `pilot-store`'s
  (`app/api/pilot_store.py`) call the tools' routes under the bearer the
  tool's caller presented, which the API resolves to its Session, with the
  call's tool-use id where it has one.
- `pilot-projects`' calls the API's external routes, under `/api/projects/`
  and never the screen's own under `/api/projects/ui/`, under the service
  user's token (`credential.py`) and never the caller's bearer, which
  its door has checked (F150.13), with the caller's environment and session
  as the call's two headers carried them. Its lists of items and files are
  paged here, as KubeCoder's fleet adapter pages its own: their routes answer
  a list whole. A conversation's tools call `/api/projects/conversations`
  (`app/api/conversations.py`), which reads whose a conversation is from
  those two headers; a message whose send failed is its tool's error. The
  load of the workflow's views and ratios calls `/api/projects/dashboard/workflow`
  (`app/api/dashboard_store.py`), which takes the service user alone. The
  four data tools each call a route of the dashboard's query engine,
  `/api/projects/dashboard/things`, `…/digest`, `…/words` and `…/master-data`
  (`app/api/dashboard_data.py`), and pass its answer on as it words it, its cap
  the route's own. `get_response` alone holds its call (F150.10): it asks
  the API where the conversation stands every `POLL_SECONDS`, each ask
  answered at once, until no turn is in flight or its wait is over, then
  reads the reply once, and reports progress to its caller every
  `PROGRESS_SECONDS` meanwhile. No request of it waits in the API.

An answer outside 2xx is a `ToolError` carrying the API's `error`, its reason
whole, or the answer's status where it is not the API's envelope; an API that
does not answer is one naming that.
"""

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from mcp.server.fastmcp.exceptions import ToolError

from pilot_mcp.api_data import (
    DigestSection,
    FoundWork,
    MasterData,
    MasterDataPart,
    ViewInWords,
    WorkDigest,
)
from pilot_mcp.api_projects import (
    Conversation,
    Conversations,
    Eta,
    FileEntry,
    FileListing,
    FileText,
    FoundFiles,
    ItemKind,
    Items,
    ListedItem,
    ListedProject,
    LoadedWorkflow,
    PlanProgress,
    ProjectHead,
    Projects,
    RepositoryIndex,
    RunningWork,
    SentMessage,
    StartedProject,
    TurnResponse,
    WorkflowRatio,
    WorkflowView,
)
from pilot_mcp.api_work_store import (
    Added,
    Asked,
    AttachedFiles,
    AttachedMaterial,
    DebriefEntry,
    Mark,
    NewItem,
    Progress,
    Recorded,
    RegisteredDebrief,
    RegisteredDocument,
    Researched,
    SeededStepTimings,
    Standing,
    Step,
    StepState,
    StepTiming,
    Written,
)
from pilot_mcp.credential import ServiceCredential

TOOL_USE_ID_HEADER = "Tool-Use-Id"
"""The header the routes read a call's tool-use id from
(`app/services/effect_service.py`)."""

_TIMEOUT = httpx.Timeout(300.0, connect=5.0)

WAIT_MS_DEFAULT = 900_000
WAIT_MS_MAX = 3_600_000
"""`get_response`'s wait, in ms, where its call gives none, and the most it
holds, KubeCoder's `get_session_response`'s own (F150.10)."""

POLL_SECONDS = 2.0
"""How long a held `get_response` leaves between two asks of where its
conversation stands."""

PROGRESS_SECONDS = 30.0
"""The seconds after which a held `get_response` tells its caller it still
waits, read after each ask: two progress notifications are this, one sleep
and one ask apart at most. Claude Code ends a tool call that sent no
response or progress for 300 s."""

_POLL_TIMEOUT = httpx.Timeout(20.0, connect=5.0)
"""The timeout of one ask of a held `get_response`: no progress is reported
while an ask is out."""


ENVIRONMENT_HEADER = "X-Pilot-Environment"
SESSION_HEADER = "X-Pilot-Session"
"""The two headers of a call to `pilot-projects` that name its caller: the
id of the environment it calls from, and its session's name there. The
operator's entry in `~/.claude.json` is written against them (F150.1)."""


@dataclass(frozen=True)
class Caller:
    """Who calls `pilot-projects`: the environment's id and the session's
    name, each none where its header is absent or empty (DB decision 77)."""

    environment: str | None
    session: str | None

    def headers(self) -> dict[str, str]:
        """The caller as the two headers, one that is none not sent."""
        return _given(
            **{ENVIRONMENT_HEADER: self.environment, SESSION_HEADER: self.session}
        )


class Clock(Protocol):
    """The time a held call waits by."""

    def now(self) -> float:
        """Seconds on a clock that never runs back."""
        ...

    async def sleep(self, seconds: float) -> None: ...


class _SystemClock:
    def now(self) -> float:
        return time.perf_counter()

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


Query = Mapping[str, str | list[str]]
"""A route's query: a value, or a list of them sent once each."""

StillRunning = Callable[[float, float], Awaitable[None]]
"""Tells a held call's caller it still waits: the seconds waited so far, and
the seconds of the whole wait."""


class _Routes:
    """One surface's routes, under `/tools/<surface>/`."""

    def __init__(
        self,
        surface: str,
        base_url: str,
        transport: httpx.AsyncBaseTransport | None,
    ) -> None:
        self._surface = surface
        self._base_url = base_url
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=_TIMEOUT, transport=transport
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _post(
        self,
        route: str,
        authorization: str,
        tool_use_id: str | None,
        body: dict[str, Any],
    ) -> Any:
        return await self._send("POST", route, authorization, tool_use_id, body)

    async def _send(
        self,
        method: str,
        route: str,
        authorization: str,
        tool_use_id: str | None,
        body: dict[str, Any],
    ) -> Any:
        headers = {"Authorization": authorization}
        if tool_use_id is not None:
            headers[TOOL_USE_ID_HEADER] = tool_use_id
        try:
            response = await self._http.request(
                method, f"/tools/{self._surface}/{route}", json=body, headers=headers
            )
        except httpx.RequestError as exc:
            raise ToolError(
                f"Cannot call {self._surface} because Pilot's API at"
                f" {self._base_url} did not answer ({type(exc).__name__})"
            ) from exc
        if response.is_error:
            raise ToolError(_refusal(response))
        return response.json()


class PilotWorkApi(_Routes):
    def __init__(
        self, base_url: str, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        """`transport` answers in place of the network, in the suite."""
        super().__init__("pilot-work", base_url, transport)

    async def register_document(
        self, authorization: str, tool_use_id: str | None, path: str
    ) -> RegisteredDocument:
        answer = await self._post(
            "documents", authorization, tool_use_id, {"path": path}
        )
        return RegisteredDocument.model_validate(answer)

    async def attach_file(
        self,
        authorization: str,
        tool_use_id: str | None,
        path: str,
        to: uuid.UUID | None,
    ) -> AttachedFiles:
        body = {"path": path} if to is None else {"path": path, "to": str(to)}
        answer = await self._post("attachments", authorization, tool_use_id, body)
        return AttachedFiles.model_validate(answer)

    async def set_progress(self, authorization: str, steps: list[Step]) -> Progress:
        """No tool-use id is sent: the call records no effect to name it."""
        body = {"steps": [step.model_dump(exclude_none=True) for step in steps]}
        answer = await self._send("PUT", "progress", authorization, None, body)
        return Progress.model_validate(answer)

    async def set_progress_step(
        self, authorization: str, code: str, state: StepState
    ) -> Progress:
        """No tool-use id is sent: the call records no effect to name it."""
        body = {"code": code, "state": state}
        answer = await self._send("PATCH", "progress", authorization, None, body)
        return Progress.model_validate(answer)

    async def seed_step_timings(
        self, authorization: str, timings: list[StepTiming]
    ) -> SeededStepTimings:
        """No tool-use id is sent: the call records no effect to name it."""
        body = {
            "timings": [
                timing.model_dump(mode="json", exclude_none=True) for timing in timings
            ]
        }
        answer = await self._post("step-timings", authorization, None, body)
        return SeededStepTimings.model_validate(answer)

    async def register_debrief(
        self,
        authorization: str,
        debrief: str,
        entries: list[DebriefEntry],
        subject: str | None,
        completes: bool,
        figures: str | None,
    ) -> RegisteredDebrief:
        """No tool-use id is sent: the call records no effect to name it."""
        body = {
            "debrief": debrief,
            "entries": [entry.model_dump(exclude_none=True) for entry in entries],
            "subject": subject,
            "completes": completes,
            "figures": figures,
        }
        answer = await self._post("debrief", authorization, None, body)
        return RegisteredDebrief.model_validate(answer)


class PilotStoreApi(_Routes):
    def __init__(
        self, base_url: str, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        """`transport` answers in place of the network, in the suite."""
        super().__init__("pilot-store", base_url, transport)

    async def add_item(
        self, authorization: str, tool_use_id: str | None, item: NewItem
    ) -> Added:
        body = item.model_dump(by_alias=True, exclude_defaults=True, mode="json")
        answer = await self._post("items", authorization, tool_use_id, body)
        return Added.model_validate(answer)

    async def attach_file(
        self,
        authorization: str,
        tool_use_id: str | None,
        *,
        source: str,
        to: uuid.UUID | None,
    ) -> AttachedMaterial:
        body = {"source": source} | _given(to=None if to is None else str(to))
        answer = await self._post("attachments", authorization, tool_use_id, body)
        return AttachedMaterial.model_validate(answer)

    async def answer(
        self,
        authorization: str,
        tool_use_id: str | None,
        *,
        block: str,
        value: str,
        person: str,
        note: str | None,
        to: str | None,
    ) -> Recorded:
        body = {"block": block, "value": value, "for": person}
        body |= _given(note=note, to=to)
        answer = await self._post("answers", authorization, tool_use_id, body)
        return Recorded.model_validate(answer)

    async def mark(
        self,
        authorization: str,
        tool_use_id: str | None,
        *,
        item: uuid.UUID | None,
        block: str | None,
        mark: Mark,
        person: str | None,
        note: str | None,
    ) -> Recorded:
        body = _given(item=None if item is None else str(item), block=block)
        body |= {"mark": mark} | _given(**{"for": person}, note=note)
        answer = await self._post("marks", authorization, tool_use_id, body)
        return Recorded.model_validate(answer)

    async def cancel_ask(
        self,
        authorization: str,
        tool_use_id: str | None,
        *,
        item: uuid.UUID,
        person: str,
    ) -> Recorded:
        answer = await self._post(
            "cancellations",
            authorization,
            tool_use_id,
            {"item": str(item), "for": person},
        )
        return Recorded.model_validate(answer)

    async def stop_work(
        self,
        authorization: str,
        tool_use_id: str | None,
        *,
        item: uuid.UUID,
        reason: str | None,
    ) -> Recorded:
        body = {"item": str(item)} | _given(reason=reason)
        answer = await self._post("stops", authorization, tool_use_id, body)
        return Recorded.model_validate(answer)

    async def add_researches(
        self,
        authorization: str,
        tool_use_id: str | None,
        *,
        item: uuid.UUID,
        blocks: list[str],
    ) -> Researched:
        body = {"item": str(item), "blocks": blocks}
        answer = await self._post("researches", authorization, tool_use_id, body)
        return Researched.model_validate(answer)

    async def finish(
        self, authorization: str, tool_use_id: str | None, *, archive: bool
    ) -> Recorded:
        answer = await self._post(
            "finish", authorization, tool_use_id, {"archive": archive}
        )
        return Recorded.model_validate(answer)

    async def ask_writer(
        self,
        authorization: str,
        tool_use_id: str | None,
        *,
        block: str,
        question: str,
    ) -> Asked:
        body = {"block": block, "question": question}
        answer = await self._post("writer-questions", authorization, tool_use_id, body)
        return Asked.model_validate(answer)

    async def write_notable(
        self, authorization: str, tool_use_id: str | None, *, text: str
    ) -> Written:
        answer = await self._post("notable", authorization, tool_use_id, {"text": text})
        return Written.model_validate(answer)

    async def note(
        self,
        authorization: str,
        tool_use_id: str | None,
        *,
        item: uuid.UUID,
        block: str | None,
        text: str | None,
        suggested_answer: str | None,
        suggested_note: str | None,
        offer: str | None,
    ) -> Standing:
        body = {"item": str(item)} | _given(
            block=block,
            text=text,
            suggested_answer=suggested_answer,
            suggested_note=suggested_note,
            offer=offer,
        )
        answer = await self._post("notes", authorization, tool_use_id, body)
        return Standing.model_validate(answer)

    async def alert(
        self,
        authorization: str,
        tool_use_id: str | None,
        *,
        item: uuid.UUID,
        text: str | None,
        awaits: str | None,
    ) -> Standing:
        body = {"item": str(item)} | _given(text=text, awaits=awaits)
        answer = await self._post("alerts", authorization, tool_use_id, body)
        return Standing.model_validate(answer)


class PilotProjectsApi:
    def __init__(
        self,
        base_url: str,
        credential: ServiceCredential,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Clock | None = None,
    ) -> None:
        """`transport` answers in place of the network and `clock` tells the
        time in place of the system's, in the suite."""
        self._base_url = base_url
        self._credential = credential
        self._clock = _SystemClock() if clock is None else clock
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=_TIMEOUT, transport=transport
        )

    async def aclose(self) -> None:
        await self._http.aclose()
        await self._credential.aclose()

    async def list_projects(self, caller: Caller, archived: bool) -> Projects:
        answer = await self._get(
            "/api/projects/projects",
            caller,
            {"archived": "true" if archived else "false"},
        )
        return Projects(
            projects=[
                ListedProject(
                    id=row["id"],
                    folder=row["address"],
                    name=row["name"],
                    state=row["state"],
                    status=row["status"],
                )
                for row in answer["projects"]
            ]
        )

    async def get_project(self, caller: Caller, project: str) -> ProjectHead:
        head = await self._get(
            "/api/projects/projects/head", caller, {"address": project}
        )
        # A finished project's settings as at its finish, not its switches,
        # which its Finish turned off (F150.7).
        finished_with = head["finished_with"]
        settings = head if finished_with is None else finished_with
        return ProjectHead(
            id=head["id"],
            folder=head["address"],
            name=head["name"],
            state=head["state"],
            archived=head["archived"],
            status=head["status"],
            autopilot=settings["autopilot"],
            unattended=settings["unattended"],
            members=[member["handle"] for member in head["members"]],
            progress=PlanProgress.model_validate(head["progress"]),
            running_work=[
                RunningWork(
                    seq=work["seq"],
                    title=work["title"],
                    environment=work["environment"],
                    in_progress=work["in_progress"],
                    eta=(
                        None if work["eta"] is None else Eta.model_validate(work["eta"])
                    ),
                )
                for work in head["running_work"]
            ],
            open_items=head["open_items"],
            url=head["url"],
        )

    async def start_project(
        self,
        caller: Caller,
        brief: str,
        title: str | None,
        person: str | None,
        *,
        autopilot: bool,
        unattended: bool,
    ) -> StartedProject:
        body: dict[str, str | bool] = {"words": brief}
        body |= _given(title=title, **{"for": person})
        body |= {
            name: True
            for name, on in (("autopilot", autopilot), ("unattended", unattended))
            if on
        }
        draft = await self._send("POST", "/api/projects/projects", caller, body=body)
        return StartedProject(id=draft["id"], folder=draft["address"], url=draft["url"])

    async def list_items(
        self,
        caller: Caller,
        project: str,
        *,
        open_only: bool,
        kind: ItemKind | None,
        offset: int,
        limit: int,
    ) -> Items:
        query = {"address": project, "open": "true" if open_only else "false"}
        answer = await self._get(
            "/api/projects/projects/items", caller, query | _given(kind=kind)
        )
        page, total, more = _page(answer["items"], offset, limit)
        return Items(
            items=[
                ListedItem.model_validate({**row, "for": row["for_handle"]})
                for row in page
            ],
            total_count=total,
            limit_hit=more,
        )

    async def list_files(
        self, caller: Caller, path: str, offset: int, limit: int
    ) -> FileListing:
        answer = await self._get("/api/projects/tree/entries", caller, {"path": path})
        page, total, more = _page(answer["entries"], offset, limit)
        return FileListing(
            files=[
                FileEntry(path=entry["path"], is_directory=entry["is_directory"])
                for entry in page
            ],
            total_count=total,
            limit_hit=more,
        )

    async def find_files(
        self, caller: Caller, pattern: str, offset: int, limit: int
    ) -> FoundFiles:
        answer = await self._get(
            "/api/projects/tree/matches", caller, {"pattern": pattern}
        )
        page, total, more = _page(answer["paths"], offset, limit)
        return FoundFiles(
            pattern=pattern, files=page, total_count=total, limit_hit=more
        )

    async def read_file(
        self,
        caller: Caller,
        path: str,
        *,
        start_line: int | None,
        end_line: int | None,
        tail_lines: int | None,
    ) -> FileText:
        lines = {
            "start_line": start_line,
            "end_line": end_line,
            "tail_lines": tail_lines,
        }
        query = {"path": path} | {
            name: str(number) for name, number in lines.items() if number is not None
        }
        return FileText.model_validate(
            await self._get("/api/projects/tree/text", caller, query)
        )

    async def find_repositories(
        self, caller: Caller, text: str | None
    ) -> RepositoryIndex:
        return RepositoryIndex.model_validate(
            await self._get("/api/projects/repositories", caller, _given(q=text))
        )

    async def start_conversation(
        self, caller: Caller, project: str, text: str
    ) -> Conversation:
        body = {"address": project, "words": text}
        opened = await self._send(
            "POST", "/api/projects/conversations", caller, body=body
        )
        return _conversation(opened)

    async def send(
        self, caller: Caller, conversation: uuid.UUID, text: str
    ) -> SentMessage:
        """A message whose send failed is the tool's error, the Turn's own."""
        turn = await self._send(
            "POST",
            f"/api/projects/conversations/{conversation}/messages",
            caller,
            body={"words": text},
        )
        if turn["error"] is not None:
            raise ToolError(turn["error"])
        return SentMessage(turn=turn["seq"])

    async def get_conversation(
        self, caller: Caller, conversation: uuid.UUID
    ) -> Conversation:
        return _conversation(
            await self._get(f"/api/projects/conversations/{conversation}", caller, {})
        )

    async def list_conversations(
        self, caller: Caller, project: str | None
    ) -> Conversations:
        answer = await self._get(
            "/api/projects/conversations", caller, _given(address=project)
        )
        return Conversations(
            conversations=[_conversation(row) for row in answer["conversations"]]
        )

    async def interrupt(self, caller: Caller, conversation: uuid.UUID) -> Conversation:
        return _conversation(
            await self._send(
                "POST", f"/api/projects/conversations/{conversation}/interrupt", caller
            )
        )

    async def end_conversation(
        self, caller: Caller, conversation: uuid.UUID
    ) -> Conversation:
        return _conversation(
            await self._send(
                "POST", f"/api/projects/conversations/{conversation}/end", caller
            )
        )

    async def get_response(
        self,
        caller: Caller,
        conversation: uuid.UUID,
        wait_seconds: float,
        still_running: StillRunning,
    ) -> TurnResponse:
        """Pilot's reply as it stands once no turn of the conversation is in
        flight, or once `wait_seconds` have passed, whichever comes first:
        the conversation asked every `POLL_SECONDS` where it stands, each ask
        answered at once, and `still_running` told every `PROGRESS_SECONDS`
        meanwhile. A reply read `running` before the wait is over, a turn
        started since the ask, is waited on."""
        path = f"/api/projects/conversations/{conversation}"
        started = self._clock.now()
        reported = started
        while True:
            over = self._clock.now() - started >= wait_seconds
            if over or not await self._in_flight(caller, path):
                reply = TurnResponse.model_validate(
                    await self._get(f"{path}/response", caller, {})
                )
                if over or reply.state != "running":
                    return reply
            now = self._clock.now()
            if now - reported >= PROGRESS_SECONDS:
                await still_running(now - started, wait_seconds)
                reported = now
            left = started + wait_seconds - self._clock.now()
            await self._clock.sleep(max(0.0, min(POLL_SECONDS, left)))

    async def _in_flight(self, caller: Caller, path: str) -> bool:
        """Whether a turn of the conversation at `path` is in flight, asked
        under `_POLL_TIMEOUT`."""
        standing = await self._send("GET", path, caller, timeout=_POLL_TIMEOUT)
        in_flight: bool = standing["in_flight"]
        return in_flight

    async def load_workflow_views(
        self,
        caller: Caller,
        views: list[WorkflowView],
        ratios: list[WorkflowRatio],
    ) -> LoadedWorkflow:
        body = {
            "views": [view.model_dump(exclude_none=True) for view in views],
            "ratios": [ratio.model_dump(exclude_none=True) for ratio in ratios],
        }
        return LoadedWorkflow.model_validate(
            await self._send(
                "PUT", "/api/projects/dashboard/workflow", caller, body=body
            )
        )

    async def find_work(
        self, caller: Caller, words: str, kind: str | None, project: str | None
    ) -> FoundWork:
        query = {"words": words} | _given(kind=kind, project=project)
        return FoundWork.model_validate(
            await self._get("/api/projects/dashboard/things", caller, query)
        )

    async def read_work(
        self,
        caller: Caller,
        thing: str,
        sections: Sequence[DigestSection],
        gap_min: int,
    ) -> WorkDigest:
        query = {"thing": thing, "gap_min": str(gap_min)} | _listed(sections=sections)
        return WorkDigest.model_validate(
            await self._get("/api/projects/dashboard/digest", caller, query)
        )

    async def read_view(
        self, caller: Caller, state: str, things: Sequence[str], rows: int
    ) -> ViewInWords:
        query = {"state": state, "rows": str(rows)} | _listed(things=things)
        return ViewInWords.model_validate(
            await self._get("/api/projects/dashboard/words", caller, query)
        )

    async def describe_data(
        self,
        caller: Caller,
        part: MasterDataPart,
        keys: Sequence[str],
        dimension: str | None,
        state: str | None,
        words: str | None,
    ) -> MasterData:
        query = (
            {"part": part}
            | _listed(keys=keys)
            | _given(dimension=dimension, state=state, words=words)
        )
        return MasterData.model_validate(
            await self._get("/api/projects/dashboard/master-data", caller, query)
        )

    async def _get(self, path: str, caller: Caller, query: Query) -> Any:
        return await self._send("GET", path, caller, query=query)

    async def _send(
        self,
        method: str,
        path: str,
        caller: Caller,
        *,
        query: Query | None = None,
        body: dict[str, Any] | None = None,
        timeout: httpx.Timeout = _TIMEOUT,
    ) -> Any:
        headers = {"Authorization": await self._credential.authorization()}
        headers |= caller.headers()
        try:
            response = await self._http.request(
                method,
                path,
                params=query,
                json=body,
                headers=headers,
                timeout=timeout,
            )
        except httpx.RequestError as exc:
            raise ToolError(
                "Cannot call pilot-projects because Pilot's API at"
                f" {self._base_url} did not answer ({type(exc).__name__})"
            ) from exc
        if response.is_error:
            raise ToolError(_refusal(response))
        return response.json()


def _conversation(row: dict[str, Any]) -> Conversation:
    """A conversation as the API answers it, in the surface's words."""
    return Conversation(
        id=row["id"],
        project=row["project_id"],
        environment=row["environment"],
        session=row["session"],
        opened_at=row["opened_at"],
        closed_at=row["closed_at"],
        close_cause=row["close_cause"],
        turns=row["turns"],
        running=row["in_flight"],
    )


def _page[T](rows: list[T], offset: int, limit: int) -> tuple[list[T], int, bool]:
    """The `limit` rows from `offset`, the count of them all, and whether
    more remain past the page."""
    return rows[offset : offset + limit], len(rows), offset + limit < len(rows)


def _given(**values: str | None) -> dict[str, str]:
    """The optional values a call was given; one it was not given is not sent."""
    return {name: value for name, value in values.items() if value is not None}


def _listed(**values: Sequence[str]) -> dict[str, list[str]]:
    """The repeated values a call was given, each sent once per value; one
    given none is not sent."""
    return {name: list(value) for name, value in values.items() if value}


def _refusal(response: httpx.Response) -> str:
    """The reason of an answer outside 2xx: the `error` of the API's envelope
    (`ApiErrorResponseSchema`), which every error its handlers build carries;
    else its status, for an answer that is not that envelope — spectree's own
    validation answer, or something other than the API at the URL."""
    try:
        error = response.json().get("error")
    except (ValueError, AttributeError):
        error = None
    if isinstance(error, str):
        return error
    return (
        f"Pilot's API answered {response.status_code} {response.reason_phrase},"
        " not its error envelope"
    )
