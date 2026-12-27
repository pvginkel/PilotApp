"""`pilot-projects`' tools, any session's (F150), each one call to the
API's own routes for its caller, but `get_response`, which holds its call
while it asks where the conversation stands (`tools.py`)."""

from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult
from pydantic import Field

from pilot_mcp.api import WAIT_MS_DEFAULT, WAIT_MS_MAX, PilotProjectsApi
from pilot_mcp.api_data import (
    GAP_MIN_DEFAULT,
    ROWS_DEFAULT,
    DigestSection,
    FoundWork,
    MasterData,
    MasterDataPart,
    ViewInWords,
    WorkDigest,
)
from pilot_mcp.api_projects import (
    FIND_LIMIT_DEFAULT,
    FIND_LIMIT_MAX,
    LIST_LIMIT_DEFAULT,
    LIST_LIMIT_MAX,
    MAX_LOADED,
    Conversation,
    Conversations,
    FileListing,
    FileText,
    FoundFiles,
    ItemKind,
    Items,
    LoadedWorkflow,
    ProjectHead,
    Projects,
    RepositoryIndex,
    SentMessage,
    StartedProject,
    TurnResponse,
    WorkflowRatio,
    WorkflowView,
)
from pilot_mcp.tools import (
    _FOR,
    STILL_RUNNING,
    Call,
    ConversationRef,
    FilePath,
    MessageText,
    Offset,
    ProjectRef,
    WaitMs,
    _as_counted,
    _caller,
    _taking_for,
)


def register_projects_tools(mcp: FastMCP, api: PilotProjectsApi) -> None:
    @mcp.tool()
    async def list_projects(
        ctx: Call,
        archived: Annotated[
            bool,
            Field(
                description=(
                    "True for the archived projects; false, the default, for"
                    " every other"
                )
            ),
        ] = False,
    ) -> Projects:
        """List the projects Pilot manages, drafts included, in the order they
        were started: each one's id, folder, name, state and status. Without
        `archived` it lists every project that is not archived; with it, the
        archived ones alone. A project's `id` or `folder` is what every other
        tool takes as `project`."""
        return await api.list_projects(_caller(ctx), archived)

    @mcp.tool()
    async def get_project(ctx: Call, project: ProjectRef) -> ProjectHead:
        """Read the head of a project Pilot manages, by its id, its folder or
        a link: its state and status, whether auto pilot is on, whether it is
        unattended, Pilot creating, finishing and archiving it itself, both as
        they stood at its finish once it is finished, its members' handles,
        where its plan stands, its work items that run, each with its number,
        title and environment, its steps in progress and the time it still
        takes as Pilot's app shows it, the count of its open items and its page
        in Pilot's app. It answers no step or note of the plan and no file's
        content. A project no id, folder or link names is refused."""
        return await api.get_project(_caller(ctx), project)

    @mcp.tool()
    async def list_items(
        ctx: Call,
        project: ProjectRef,
        open: Annotated[
            bool,
            Field(
                description=(
                    "True, the default, for the open items alone; false for"
                    " every item, the done ones included"
                )
            ),
        ] = True,
        kind: Annotated[
            ItemKind | None,
            Field(description="The one kind of item to list. Omit for every kind."),
        ] = None,
        offset: Offset = 0,
        limit: Annotated[
            int,
            Field(
                ge=1,
                description=(
                    f"Maximum items to return. Default: {LIST_LIMIT_DEFAULT}, max:"
                    f" {LIST_LIMIT_MAX} — a larger ask is clamped to the max."
                ),
            ),
        ] = LIST_LIMIT_DEFAULT,
    ) -> Items:
        """List the items of a project Pilot manages, by its id, its folder or
        a link, in the order they were added: the index of its `timeline.json`.
        It lists the open items alone unless `open` is false. Returns `{items,
        totalCount, limitHit}`: an item has its `seq`, its number among the
        project's items, its `kind`, its `title`, its `path`, the file
        `read_file` takes, `created_at`, `done_cause`, `for` and `urgent`, and
        a field with nothing to say is left out: an open item has no `done_cause`, an item with no file no
        `path`. `totalCount` counts every item the call lists and `limitHit`
        says whether more remain past this page (page on with `offset`). A
        project no id, folder or link names is refused."""
        return await api.list_items(
            _caller(ctx),
            project,
            open_only=open,
            kind=kind,
            offset=offset,
            limit=min(limit, LIST_LIMIT_MAX),
        )

    @mcp.tool()
    async def list_files(
        ctx: Call,
        path: Annotated[
            str,
            Field(
                description=(
                    "The folder's path from the root of the projects' files (e.g."
                    " `draft-7/items`). Default: the root."
                )
            ),
        ] = "",
        offset: Offset = 0,
        limit: Annotated[
            int,
            Field(
                ge=1,
                description=(
                    f"Maximum entries to return. Default: {LIST_LIMIT_DEFAULT}, max:"
                    f" {LIST_LIMIT_MAX} — a larger ask is clamped to the max."
                ),
            ),
        ] = LIST_LIMIT_DEFAULT,
    ) -> FileListing:
        """List the files and folders in a folder of the projects Pilot
        manages, by its path from the root of their files: the root holds
        `reference.json` and the folder of every project, whatever its state,
        an archived one's included; a draft's and an adopted project's folder
        is `draft-<number>`. Folders come first, then files. Returns `{files: [{path,
        isDirectory}], totalCount, limitHit}`: every `path` runs from the
        root, so it passes straight to the other file tools, and a folder's
        ends with `/`; `totalCount` counts every entry and `limitHit` says
        whether more remain past this page (page on with `offset`). A path
        that is not a folder is a `not-a-directory` error, and one that starts
        with `/` or climbs above the root a `path-outside-projects` error."""
        return await api.list_files(
            _caller(ctx), path, offset, min(limit, LIST_LIMIT_MAX)
        )

    @mcp.tool()
    async def read_file(
        ctx: Call,
        path: FilePath,
        start_line: Annotated[
            int | None,
            Field(
                ge=1, description="1-based starting line. Omit to start from line 1."
            ),
        ] = None,
        end_line: Annotated[
            int | None,
            Field(
                ge=1,
                description=(
                    "1-based ending line (inclusive). Omit to read to end of file."
                ),
            ),
        ] = None,
        tail_lines: Annotated[
            int | None,
            Field(
                ge=1,
                description=(
                    "Read the last N lines of the file. Not with"
                    " `start_line`/`end_line`."
                ),
            ),
        ] = None,
    ) -> FileText:
        r"""Read a text file of the projects Pilot manages, by its path from
        the root of their files. Returns `{content, sha256, totalCount,
        limitHit, lineCut}`: `content` has the file's own line numbers
        prefixed (e.g. `"1: line\n2: line\n"`), 1-indexed; `sha256` is the
        hash of the whole file's bytes, whatever was read; `totalCount` counts
        the file's lines.

        A link of Pilot's, `https://<stage>/projects/<folder>/<path>`, given
        as `path` reads the file that holds what it names: the file
        `<folder>/<path>.md`; an item's file by the item's number, whichever
        folder it is in; a block's document; `<folder>/plan.json` for a plan
        task or a note; an attachment. A draft's folder in a link goes on
        naming its project after Create project. A link that names nothing is
        a `not-found` error, and one that names what no file holds, a project,
        an item with no file, a removed task, a struck note or an ask the
        draft dropped, a `not-a-file` error saying what it names.

        A read that names no range returns the whole file, however many lines,
        up to 128 KB; a larger file is a `file-too-large` error giving its
        line count.

        A line range (`start_line`..`end_line`) or a tail (`tail_lines`, the
        last N lines) reads a file of any size, and its answer holds at most
        2,000 lines and 128 KB of `content`. Past either limit it is cut there
        and `limitHit` is true: a range keeps its start, so page on from the
        line after the last one returned, and a tail keeps the file's end. A
        line over 128 KB on its own comes back cut, as the answer's only line,
        with `lineCut` true: its start for a range, its end for a tail.
        `tail_lines` together with a range is an error.

        A file that is not UTF-8 text, as an attachment may be, is a
        `not-text` error. A folder is a `not-a-file` error."""
        return await api.read_file(
            _caller(ctx),
            path,
            start_line=start_line,
            end_line=end_line,
            tail_lines=tail_lines,
        )

    @mcp.tool()
    async def find_files(
        ctx: Call,
        path_pattern: Annotated[
            str,
            Field(
                min_length=1,
                description=(
                    "Glob matched against the files' paths from the root of the"
                    " projects' files (e.g. `**/timeline.json`,"
                    " `draft-7/items/*.md`, `**/{project.md,plan.json}`). Supports"
                    " *, **, ?, {a,b}. A pattern that starts with `/`, where no"
                    " path does, is a `path-outside-projects` error."
                ),
            ),
        ],
        offset: Offset = 0,
        limit: Annotated[
            int,
            Field(
                ge=1,
                description=(
                    f"Maximum files to return. Default: {FIND_LIMIT_DEFAULT}, max:"
                    f" {FIND_LIMIT_MAX} — a larger ask is clamped to the max."
                ),
            ),
        ] = FIND_LIMIT_DEFAULT,
    ) -> FoundFiles:
        """Find the files of the projects Pilot manages whose path matches a
        glob, the path taken from the root of their files. Use it to discover
        files by path or name; it does not search file contents. `*` matches
        any characters except `/`, `**` any path segments, `?` a single
        character, `{a,b}` either alternative (`*`, `**`, `?` work inside; no
        nesting). Other glob syntax (`[...]` classes, `\\` escapes, nested or
        unbalanced braces) is a `validation-error` naming it, not zero
        results. Returns `{pattern, files, totalCount, limitHit}`: `files` are
        the matching paths in path order, `totalCount` counts every match and
        `limitHit` says whether more remain past this page (page on with
        `offset`)."""
        return await api.find_files(
            _caller(ctx), path_pattern, offset, min(limit, FIND_LIMIT_MAX)
        )

    @mcp.tool()
    async def find_repositories(
        ctx: Call,
        text: Annotated[
            str | None,
            Field(
                min_length=1,
                description=(
                    "A text the repository's `owner/Name` holds, case-blind, the"
                    " slash included (e.g. `recipe`, `example/recipebox`). Omit"
                    " for every repository."
                ),
            ),
        ] = None,
    ) -> RepositoryIndex:
        """Find where the fleet's repositories sit, in KubeCoder's
        environments: every repository an environment holds, its own or one
        its `.kubecoder/config.yaml` clones beside it, once by `owner/Name`,
        compared case-blind, in name order. Use it to learn which environments
        hold a repository and at which folder, rather than from memory: where
        to place work on it, or where to read it. Returns `{repositories,
        unprojectable}`: a repository's `holders` are the environments that
        hold it, grouped by their own repository, the group whose own it is
        first, its `own` true, then the others by name; each environment, in
        KubeCoder's order, has its `env_id`, its `name`, its `status` in
        KubeCoder's words, `managed_by`, the client that manages it, `dir`,
        the checkout's folder there, and `shared`, whether the clone is
        shared. With `text`, the repositories whose `owner/Name` holds it,
        case-blind, each with all its holders; a text that matches nothing
        answers none. `unprojectable` lists the ids of the environments
        KubeCoder could not read, in every answer: a repository not answered
        may sit in one of them. Each call reads KubeCoder's environments then
        and keeps nothing: a stopped environment is listed, a deleted one is
        gone. When KubeCoder does not answer, the call fails with the reason
        and nothing old is answered; a Pilot with no KubeCoder configured
        refuses the same way."""
        return await api.find_repositories(_caller(ctx), text)

    @mcp.tool()
    async def find_work(
        ctx: Call,
        words: Annotated[
            str,
            Field(
                min_length=1,
                description=(
                    "A name, a key, a card or a number: every word, the case"
                    " aside, held by a thing's name or key, or the words a card"
                    " or a number whole"
                ),
            ),
        ],
        kind: Annotated[
            str | None,
            Field(
                min_length=1,
                description=(
                    "The one kind of thing to find, a dimension a view opens on,"
                    ' as `describe_data("dimensions")` marks with `focus`.'
                    " Omit for every kind."
                ),
            ),
        ] = None,
        project: Annotated[
            str | None,
            Field(
                min_length=1,
                description=(
                    "The one project whose things to find: its id, its folder, a"
                    " link of Pilot's to it or to a thing of it, or its token,"
                    " `project:<id>`. Omit for every project's."
                ),
            ),
        ] = None,
    ) -> Annotated[CallToolResult, FoundWork]:
        """Find the things of the projects Pilot manages by their name, their
        card or their number: a project, a session of Pilot's, a work item's
        run by its title or its number among its project's items, and a part
        of the work of any kind a view opens on, of one `kind` or one
        `project` where asked. It reads every project's work, whichever
        project your session works on. Returns `{words, as_of, things, total,
        notes, cut}`: at most 10 things, those the words name whole first,
        each with its `token`, `<dimension>:<key>`, which the other data
        tools take, its `kind`, its name, its project, whether it runs or
        ended, its first and last call with their offset, their cost in US
        dollars, and `open`, its page in Pilot's app; `total` counts every
        thing the words found, and `as_of` is when Pilot last gathered the
        fleet's transcripts. Refused, with what is allowed: words with
        nothing in them, a `kind` no thing is of, with the nearest, and a
        `project` no id, folder or link names."""
        return _as_counted(await api.find_work(_caller(ctx), words, kind, project))

    @mcp.tool()
    async def read_work(
        ctx: Call,
        thing: Annotated[
            str,
            Field(
                min_length=1,
                description=(
                    "The thing as its token, `<dimension>:<key>`, as `find_work`"
                    " hands it back and a view's focus writes it (e.g."
                    " `psession:<id>`)"
                ),
            ),
        ],
        sections: Annotated[
            tuple[DigestSection, ...],
            Field(
                description=(
                    "The sections to answer, of `now`, `figures`, `timeline` and"
                    " `problems`. Omit for all four."
                )
            ),
        ] = (),
        gap_min: Annotated[
            int,
            Field(
                ge=1,
                description=(
                    "The shortest gap between two of its calls the timeline"
                    f" names, in minutes. Default: {GAP_MIN_DEFAULT}."
                ),
            ),
        ] = GAP_MIN_DEFAULT,
    ) -> Annotated[CallToolResult, WorkDigest]:
        """Read how a thing of the projects Pilot manages goes, by its token,
        as `find_work` hands it back: a project, a session of Pilot's, a work
        item's run or a part of its work, of any project. It answers how the
        work goes, why it is slow and whether there are problems, in four
        sections, all of them unless `sections` names some. `now`: where it
        stands, running, held by Pilot, waiting on a person's answer or
        ended, since when and on what, each run that still goes with its
        steps and the time it still takes as Pilot's app shows it, its last
        call, and when and how it ended. `figures`: its cost, its calls, the
        time from its first call to its last, held, waited on a person and
        active, its parts and their cost, each against the peers of its
        project and of every project, with their median, quartiles and count
        and what they are in words, a running thing's partial. `timeline`:
        its parts one level down in the order they began, and each gap
        between its calls of `gap_min` minutes or more with its cause.
        `problems`: each kind of trouble against its peers' median, and its
        parts far above their role's usual cost; `none` where nothing is out
        of the ordinary. Returns `{thing, kind, kind_name, name, project,
        as_of, now, figures, timeline, problems, cut}`, a section not asked
        for none, each section ending on its `address`, the view of it in
        the dashboard, the link to give a person. Times have their offset and
        a duration is seconds; the answer stays within 16 KB and `cut` says
        what it left out. No tool estimates: where the app shows no time
        left, neither does this. A thing of a kind no view opens on, or a key
        no thing of its kind has, is refused with the nearest names and an
        example of a thing."""
        return _as_counted(await api.read_work(_caller(ctx), thing, sections, gap_min))

    @mcp.tool()
    async def read_view(
        ctx: Call,
        state: Annotated[
            str,
            Field(
                min_length=1,
                description=(
                    "The view's state as the dashboard's address writes it after"
                    " `#dash/` (e.g. `t=qw&by=project&m=cost.sum`): one an"
                    " answer's `address` or a row's `drill` handed back, one of"
                    " those changed, or one written anew"
                ),
            ),
        ],
        things: Annotated[
            tuple[str, ...],
            Field(
                description=(
                    "Rows to tell whatever their rank, each a thing's token,"
                    " `<dimension>:<key>`. Omit for none."
                )
            ),
        ] = (),
        rows: Annotated[
            int,
            Field(
                ge=0,
                description=(
                    f"The leading rows to tell. Default: {ROWS_DEFAULT}; 0 for none."
                ),
            ),
        ] = ROWS_DEFAULT,
    ) -> Annotated[CallToolResult, ViewInWords]:
        """Read what a view of the dashboard of the projects Pilot manages
        shows, from its state, every project's work in it: rows or a table, a
        series in order or over time, or lanes. Check a state you wrote with
        it before you show it to a person, and give them the answer's
        `address`, the same view in its normal form, its time range fixed.
        Returns `{address, as_of, shown, presentation, scope, window, by,
        order, measures, rows, total_rows, color, markers, notes, cut}`: the
        view in one line of words, its scope, each measure with its
        definition, its total, the median the dashboard draws with what it is
        over and a series' band at its last point, the leading `rows` and the
        `things` asked for, each with its values, their multiple of the
        median, its rank, its `drill`, the view a click on it gives, and its
        page in Pilot's app, the color's five largest values, a series'
        markers in range, of the kinds the state's `mk` names where it has
        one, and `notes`, what is not wrong but probably not meant. A row of
        calls names its conversation, and its `drill` opens the dashboard's
        reader on it; no answer holds a transcript's text. Times have their
        offset; the answer stays within 16 KB and `cut` says what it left
        out. A state with faults is refused with every fault at once, each
        with its part as written, what is wrong, what is allowed there and
        what was probably meant, and an example of each kind of part
        refused."""
        return _as_counted(await api.read_view(_caller(ctx), state, things, rows))

    @mcp.tool()
    async def describe_data(
        ctx: Call,
        part: Annotated[
            MasterDataPart,
            Field(
                description=(
                    "`dimensions`, `measures`, `values`, `time` or `views`: the"
                    " one part to answer"
                )
            ),
        ],
        keys: Annotated[
            tuple[str, ...],
            Field(
                description=(
                    "The entries to answer, each by its key, a saved view by its"
                    " name too and a value as a view's state writes it. Omit for"
                    " every entry."
                )
            ),
        ] = (),
        dimension: Annotated[
            str | None,
            Field(
                min_length=1,
                description="`values` alone: the dimension whose values to list",
            ),
        ] = None,
        state: Annotated[
            str | None,
            Field(
                min_length=1,
                description=(
                    "`values` alone: the view's state whose scope the values are"
                    " in, as the dashboard's address writes it after `#dash/`."
                    " Omit for all time."
                ),
            ),
        ] = None,
        words: Annotated[
            str | None,
            Field(
                min_length=1,
                description=(
                    "`values` alone: words a value's label or key holds, the case aside"
                ),
            ),
        ] = None,
    ) -> Annotated[CallToolResult, MasterData]:
        """Describe the data of the projects Pilot manages that a view's state
        is written from, one part at a call, so that you write a state from
        what is there now. `dimensions`: what a view is By, filtered on and
        colored by, each defined, `focus` where its values are things
        `read_work` reads, and the kinds of marker a series draws. `measures`:
        the figures with the aggregates and grains each takes, the
        aggregates, the grains and the ratios, each defined. `values`: one
        `dimension`'s values in the scope of a view's `state`, all time where
        none is given, searched by `words`, each as a token with how many
        rows hold it and their cost. `time`: the ranges a state names and the
        quota weeks, each by its key. `views`: the saved views and the quick
        filters, each with its address. `keys` narrows a part to the entries
        named. Returns `{part, as_of, …, notes, cut}`, the fields of the part
        asked for set and every other part's none: `notes` names a key that
        names nothing, with the nearest that would, and `cut` what the answer
        left out to stay within 16 KB. Refused, with what is allowed: the
        values with no dimension or one there is not, a `dimension`, `state`
        or `words` on another part, and a `state` with faults, every fault
        named."""
        return _as_counted(
            await api.describe_data(_caller(ctx), part, keys, dimension, state, words)
        )

    @mcp.tool()
    @_taking_for
    async def start_project(
        ctx: Call,
        brief: Annotated[
            str,
            Field(
                pattern=r"\S",
                description=(
                    "The project's brief, in your own words: what it is for and"
                    " what it is to do. Pilot reads it verbatim, as the first"
                    " message of the draft's chat"
                ),
            ),
        ],
        title: Annotated[
            str | None,
            Field(
                pattern=r"^[^\r\n]*\S[^\r\n]*$",
                description=(
                    "A title for the draft, one line, which names the project"
                    " until Pilot writes its own. Omit to leave the draft"
                    " untitled"
                ),
            ),
        ] = None,
        for_: Annotated[
            str | None,
            Field(
                alias=_FOR,
                min_length=1,
                description=(
                    "The handle of the person the project is started for, a"
                    " member of it from its start. Omit when it is for no one"
                    " person"
                ),
            ),
        ] = None,
        autopilot: Annotated[
            bool,
            Field(
                description=(
                    "True to turn auto pilot on from the draft's start, so that"
                    " Pilot goes ahead where it would otherwise ask a member to"
                    " confirm; false, the default, leaves it off"
                )
            ),
        ] = False,
        unattended: Annotated[
            bool,
            Field(
                description=(
                    "True to start the project unattended: Pilot creates,"
                    " finishes and archives it itself, and reaches its members"
                    " only with what needs them; false, the default, leaves"
                    " all three to a person"
                )
            ),
        ] = False,
    ) -> StartedProject:
        """Start a project Pilot manages, as a draft: Pilot takes `brief` as
        the first message of the draft's chat and writes the draft from it.
        Attended, the default, Pilot asks in the draft what it still has to
        know, and a draft runs no work: a person reads it in Pilot's app,
        answers what it asks and presses Create project, and the project's
        Finish and Archive are theirs too. With `unattended`, Pilot carries
        the project through its lifecycle itself: it writes the draft from the
        brief alone and creates the project, finishes it once its plan is done
        and archives it with that Finish, its members reached only by the asks
        that need them. You fire and forget: no tool creates, finishes or
        archives a project. With `autopilot`, auto pilot is on from the
        draft's start. Its members are the person `for` names and
        every person who joins the projects started on their behalf; with
        neither, an attended draft has none and waits in Pilot's project
        list, and an unattended start is refused, nobody to reach: start it
        attended or name someone. Answers `{id, folder, url}`: hold the draft
        by its `id`, which `get_project` takes, and read what Pilot wrote of
        it with `read_file`, at `<folder>/project.md`. A `for` that names no
        person is refused, as is every call while Pilot is updating, and
        nothing is started."""
        return await api.start_project(
            _caller(ctx),
            brief,
            title,
            for_,
            autopilot=autopilot,
            unattended=unattended,
        )

    @mcp.tool()
    async def load_workflow_views(
        ctx: Call,
        views: Annotated[
            list[WorkflowView],
            Field(
                max_length=MAX_LOADED,
                description=(
                    "Every view of the workflow's file, each key once, at most"
                    " 200; an empty list removes every view of the workflow's"
                ),
            ),
        ],
        ratios: Annotated[
            list[WorkflowRatio],
            Field(
                max_length=MAX_LOADED,
                description=(
                    "Every ratio of the workflow's file, each key once, at most"
                    " 200; an empty list removes every ratio of the workflow's"
                ),
            ),
        ],
    ) -> LoadedWorkflow:
        """Load the workflow's views and ratios into the dashboard of what
        the projects Pilot manages cost, from the entries of the workflow's
        file, each under its key: after the call the workflow's views and
        ratios on the dashboard are those entries. A view or a ratio whose
        key the call holds is changed in place, a view keeping the stars
        people gave it; one whose key is new is added; one whose key the call
        no longer holds is removed, a view's stars with it. A view's `state`
        is the view as the dashboard's address writes it after `#dash/`, and
        may name a ratio of the same call by `r:<key>`; a ratio's `numerator`
        and `denominator` are measures as a view's state writes them after
        `m=`. Each is kept as the dashboard writes it. Every entry is checked
        before any is written, and a call with a fault anywhere is refused
        whole, every fault named with its entry, and changes nothing: a state
        or a measure the dashboard cannot read, a key or a name given twice,
        a view under the name of one of Pilot's own views, and a ratio under
        the key of one built into the dashboard or a key that begins
        `person_`, which a person's ratios take. Answers `{views, ratios,
        notes}`: how many views and how many ratios it added, changed and
        removed, and a note for each part of a view's state left out, a quick
        filter or a ratio it names that is gone."""
        return await api.load_workflow_views(_caller(ctx), views, ratios)

    @mcp.tool()
    async def start_conversation(
        ctx: Call, project: ProjectRef, text: MessageText
    ) -> Conversation:
        """Open a conversation with Pilot about a project Pilot manages, by
        its id, its folder or a link, with your first message: Pilot reads `text`
        verbatim and answers it in a turn of its own, which runs on after the
        call returns: read its reply with `get_response`. On a finished project Pilot answers from what it reads
        and changes nothing. Answers the conversation as `get_conversation`
        does, `{id, project, environment, session, opened_at, closed_at,
        close_cause, turns, running}`, its first turn running: hold it by its
        `id`, which the other conversation tools take as `conversation`. It
        is your environment's: a later session there finds it with
        `list_conversations`, and no other environment's session reaches it.
        Several may be open on one project at once. Refused, with nothing
        opened: a project no id, folder or link names, a draft, an archived
        project, a call whose entry for these tools sends no environment, and
        every call while Pilot is updating."""
        return await api.start_conversation(_caller(ctx), project, text)

    @mcp.tool()
    async def send(
        ctx: Call, conversation: ConversationRef, text: MessageText
    ) -> SentMessage:
        """Send your next message in a conversation with Pilot about a
        project Pilot manages, by the conversation's id: Pilot reads `text`
        verbatim, in a new turn. It answers at once with `{turn}`, the
        turn's number in the conversation, and the turn runs on: read its
        reply with `get_response`. One message
        is in flight at a time and nothing is queued: while a turn of the
        conversation is in flight, a stopped one that has not ended yet
        included, the call is refused and nothing is sent. Refused the same
        way: a closed conversation, an archived project's, and every call
        while Pilot is updating. A message that could not be delivered is an
        error saying why. A conversation no id names is refused, and one
        that another environment opened is refused in the same words."""
        return await api.send(_caller(ctx), conversation, text)

    @mcp.tool()
    async def get_response(
        ctx: Call, conversation: ConversationRef, wait_ms: WaitMs = WAIT_MS_DEFAULT
    ) -> TurnResponse:
        """Wait for Pilot's reply to your latest message in a conversation
        with Pilot about a project Pilot manages, by the conversation's id:
        the one way a reply comes back. It holds until the turn in flight
        ends or `wait_ms` runs out, whichever comes first, and answers at
        once when no turn is in flight. Returns `{turn, state, text}`:
        `state` is `done` when the turn ended, `error` when it failed,
        `interrupted` when it was stopped, and `running` when the wait ran
        out first: call again; `turn` is the number `send` answered for your
        message, 1 for the conversation's first, and none on `running`;
        `text` is every message Pilot wrote in the turn, in
        order, separated by `\\n\\n---\\n\\n`, and none when there is none.
        Several sections mean several messages; only `state` says the turn
        is over. On `running` it holds the messages so far, and a later call
        returns them all again. A turn that failed ends `text` with why, as
        a section of its own. Called again after the turn has ended, it
        answers the same reply, until your next `send`; a closed
        conversation answers its last. While it holds it reports progress
        twice a minute, which keeps a client that ends a silent call from
        ending it. A conversation no id names is refused, and one
        that another environment opened is refused in the same words."""

        async def still_running(waited: float, wait: float) -> None:
            await ctx.report_progress(waited, wait, STILL_RUNNING)

        return await api.get_response(
            _caller(ctx), conversation, min(wait_ms, WAIT_MS_MAX) / 1000, still_running
        )

    @mcp.tool()
    async def get_conversation(
        ctx: Call, conversation: ConversationRef
    ) -> Conversation:
        """Read where a conversation with Pilot about a project Pilot manages
        stands, by the conversation's id. Returns `{id, project, environment,
        session, opened_at, closed_at, close_cause, turns, running}`:
        `project` is the project's id, `environment` and `session` the
        environment's id and the session's name that opened it; `closed_at`
        and `close_cause` are none while it is open; `turns` counts its turns
        so far, and `running` says whether one is in flight, when `send` is
        refused. It answers no message of the conversation: `get_response`
        does. A conversation no id names is refused, and one
        that another environment opened is refused in the same words."""
        return await api.get_conversation(_caller(ctx), conversation)

    @mcp.tool()
    async def list_conversations(
        ctx: Call,
        project: Annotated[
            str | None,
            Field(
                min_length=1,
                description=(
                    "The one project whose conversations to list, by its id, its"
                    " folder or a link, as `start_conversation` takes it. Omit"
                    " for every project's."
                ),
            ),
        ] = None,
    ) -> Conversations:
        """List the conversations with Pilot about the projects Pilot manages
        that your environment opened, open and closed, in the order they were
        opened: this session's and every earlier session's there, so that a
        later session finds its predecessor's. With `project`, those about
        that project alone. Returns `{conversations}`, each as
        `get_conversation` answers it. No other environment's conversation is
        listed, and a call whose entry for these tools sends no environment
        lists none. A `project` no id, folder or link names is refused."""
        return await api.list_conversations(_caller(ctx), project)

    @mcp.tool()
    async def interrupt(ctx: Call, conversation: ConversationRef) -> Conversation:
        """Stop the turn in flight of a conversation with Pilot about a
        project Pilot manages, by the conversation's id: the turn ends where
        it is, and the conversation is kept for your next `send`. Answers
        the conversation as `get_conversation` does; its `running` stays true
        until the stopped turn has ended, and `send` is refused until then:
        `get_response` waits for that end, and answers the turn
        `interrupted`.
        With no turn in flight it changes nothing, on a closed conversation
        too. A conversation no id names is refused, and one
        that another environment opened is refused in the same words."""
        return await api.interrupt(_caller(ctx), conversation)

    @mcp.tool()
    async def end_conversation(
        ctx: Call, conversation: ConversationRef
    ) -> Conversation:
        """Close a conversation with Pilot about a project Pilot manages, by
        the conversation's id: a turn in flight is stopped first, and the
        conversation takes no further message. Answers the conversation as
        `get_conversation` does, its `close_cause` `ended`. Ending one that
        is closed already succeeds and changes nothing: it stays closed as it
        was. A conversation no id names is refused, and one
        that another environment opened is refused in the same words."""
        return await api.end_conversation(_caller(ctx), conversation)
