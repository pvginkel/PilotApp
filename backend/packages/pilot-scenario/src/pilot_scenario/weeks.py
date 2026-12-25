"""The weeks: a scenario of four quota weeks, one after the other and all
over, for what a view over time draws, in the dev seed's own world and all of
it Pilot's work, so that the projects a load puts it on hold it whole.

Its moments are times of the calendar (`script.Scenario.weeks`): moment 0 is
the midnight that opens the Thursday its first week begins on. Each week has
the same five days, Friday, Saturday, Monday, Tuesday and Wednesday, and
each day an errand in the recipe box, a cook's, at nine, and one in the bike
log, a mender's, at two in the afternoon, a Turn of six Calls each. On a
week's Wednesday a job tidies the larder at four. The bike log has one chat a
week, in which Ada and Ben write eight messages on each of its days from
eleven, each a Turn of one Call, so that its waits run over the nights and
the scenario has 204 Turns.

What a chart marks falls on days of its own. In the third week every day runs
a later version of Claude Code than the day before, and its Friday brings the
pantry's next version and both roles a new model, so that one week has eight
markers. Errors and other events fall on the days `_HAPPENED` gives, and
three Calls write a feast, far past what any other costs (`_FEASTS`).

The figures are drawn from each Call's place, never at random, so that two
builds have the same. The model names are the public ones. Everything else is
invented.
"""

from dataclasses import replace

from pilot_scenario.script import (
    Call,
    Carried,
    Compaction,
    HookRun,
    Launch,
    Occurrence,
    Prompt,
    Ran,
    Retry,
    Scenario,
    Session,
    Tokens,
    ToolUse,
    Turn,
    Unit,
)
from pilot_scenario.transcript import MANAGED

SPAN = 4
"""The quota weeks it spans."""

FRIDAY, SATURDAY, MONDAY, TUESDAY, WEDNESDAY = DAYS = (1, 2, 4, 5, 6)
"""The days of each week that hold work, in days from the Thursday it begins
on. That Thursday holds none: its morning is the week's before."""

COOK, MENDER = "cook", "mender"

STORE = "/work/Larder"
STORE_REPOSITORY = "Larder"
STORE_ENVIRONMENT = "pilot-larder-4b7d21"

_SKILL = "pantry:scaling"

_MODELS = {
    COOK: (("claude-opus-4-5", "high"), ("claude-opus-5-5", "medium")),
    MENDER: (("claude-sonnet-4-6", "medium"), ("claude-sonnet-5-5", "medium")),
}
"""The model and the effort each role runs with, in the first two weeks and
in the last two."""

_HAPPENED = {
    (0, TUESDAY, COOK): "api_error",
    (0, WEDNESDAY, MENDER): "denied",
    (1, FRIDAY, COOK): "burnt",
    (1, MONDAY, MENDER): "api_retry",
    (1, WEDNESDAY, COOK): "hook_error",
    (2, SATURDAY, COOK): "compaction",
    (2, MONDAY, COOK): "api_error",
    (2, MONDAY, MENDER): "max_tokens",
    (3, FRIDAY, MENDER): "burnt",
    (3, TUESDAY, COOK): "output_saved",
    (3, WEDNESDAY, COOK): "api_error",
}
"""What went wrong, or else occurred, in an errand, by its week, its day and
its role: an Event Kind, the stub labeller's `burnt` among them."""

_FEASTS = {(0, MONDAY, COOK), (2, TUESDAY, MENDER), (3, SATURDAY, COOK)}
"""The errands whose fourth Call writes a feast."""

_MINUTES = (0, 4, 8, 15, 19, 26, 30, 38)
"""The minutes past eleven the chat's messages come at: three waits of five
minutes or more a day."""

_ASKED = (
    "Which bike needs oil next?",
    "How far did we ride?",
    "Is the spare chain still in the shed?",
)
"""What the chat's messages ask, in turn."""


def moment(week: int, day: int, hour: int, minute: int = 0) -> int:
    """A time of day of the scenario, the weeks counted from 0."""
    return (((week * 7 + day) * 24 + hour) * 60 + minute) * 60


def _versions(week: int, day: int, skilled: bool) -> tuple[tuple[str, str], ...]:
    """What a process of that day runs: Claude Code, a later version on each
    day of the third week, and, where it is `skilled`, the pantry's plugin."""
    release = 318 if week < 2 else 321 + (DAYS.index(day) if week == 2 else 4)
    versions = (("claude-code", f"2.1.{release}"),)
    if not skilled:
        return versions
    return (*versions, ("plugin:pantry", "0.3.1" if week < 2 else "0.4.0"))


def _opening(directory: str) -> tuple[Carried, ...]:
    """What a process's first Call carries."""
    return (
        Carried("system_prompt", 9_100),
        Carried("tool_schemas", 45_200),
        Carried("instruction_file", 2_350, MANAGED),
        Carried("instruction_file", 3_750, f"{directory}/CLAUDE.md"),
    )


def _tokens(place: int, step: int) -> Tokens:
    """The tokens of the Call at `place` of the scenario, its thread's at
    `step`: a little more or less from one to the next."""
    return Tokens(
        input=8 + place % 5,
        cache_write_1h=900 + 130 * (place * 5 % 11),
        cache_read=14_000 + 1_500 * step,
        output=260 + 45 * (place * 7 % 13),
    )


def _call(at: int, place: int, step: int, tools: tuple[ToolUse, ...] = ()) -> Call:
    """A Call of an answer of Pilot's own, sent twelve seconds before."""
    return Call(
        at=at,
        sent=at - 12,
        model="claude-opus-5-5",
        tokens=_tokens(place, step),
        carried=_opening(STORE) if step == 0 else (),
        tools=tools,
    )


def _missed(call: Call, cause: str) -> Call:
    """The Call with its cache missed, for that `cause`: what it would have
    read of it written again."""
    spent = call.tokens
    return replace(
        call,
        miss=cause,
        tokens=replace(
            spent,
            cache_read=0,
            cache_write_1h=spent.cache_read + spent.cache_write_1h,
        ),
    )


def _errand_calls(
    start: int, place: int, role: str, model: str, effort: str, directory: str
) -> list[Call]:
    """An errand's six Calls: it looks, a cook loads the pantry's skill, it
    looks again, changes a file, runs a script and says what it did."""
    kept = "recipes" if role == COOK else "rides"
    tools: tuple[tuple[ToolUse, ...], ...] = (
        (ToolUse("Read", f"{kept}/list.md", took=1, characters=1_860),),
        (
            ToolUse("Skill", _SKILL, took=1, characters=31)
            if role == COOK
            else ToolUse("Grep", "gears", took=1, characters=940),
        ),
        (ToolUse("Read", f"{kept}/notes.md", took=1, characters=1_200),),
        (ToolUse("Edit", f"{kept}/notes.md", took=1, characters=96),),
        (ToolUse("Bash", "python tally.py", took=9, characters=388),),
        (),
    )
    calls = [
        Call(
            at=start + 20 + 35 * step,
            sent=start + 8 + 35 * step,
            model=model,
            effort=effort,
            tokens=_tokens(place + step, step),
            carried=_opening(directory) if step == 0 else (),
            tools=used,
        )
        for step, used in enumerate(tools)
    ]
    if role == COOK:
        calls[2] = replace(
            calls[2],
            skill=_SKILL,
            plugin="pantry",
            carried=(Carried("skill_body", 4_300, _SKILL),),
        )
    return calls


def _befell(
    happened: str | None, calls: list[Call]
) -> tuple[tuple[Call | Compaction, ...], tuple[HookRun, ...]]:
    """An errand's steps, and the hook that ran at its end, with what
    `happened` in it."""
    hook = HookRun("tidy_up.sh", took_ms=140, failed=happened == "hook_error")
    looked, fourth, ran, last = calls[2], calls[3], calls[4], calls[5]
    if happened == "api_error":
        calls[5] = replace(
            last, occurred=(Occurrence(last.at + 3, "api_error", "529"),)
        )
    elif happened == "api_retry":
        assert fourth.sent is not None
        failed = Retry(sent=fourth.sent - 6, failed=fourth.sent - 1, status=529)
        calls[3] = replace(fourth, retried=(failed,))
    elif happened == "max_tokens":
        calls[5] = replace(last, stop="max_tokens")
    elif happened == "burnt":
        script = ran.tools[0]
        calls[4] = replace(ran, tools=(replace(script, failed=True, exit_code=1),))
    elif happened == "denied":
        script = ran.tools[0]
        calls[4] = replace(ran, tools=(replace(script, failed=True, denied="rule"),))
    elif happened == "output_saved":
        read = looked.tools[0]
        calls[2] = replace(
            looked, tools=(replace(read, characters=2_164, saved=33_180),)
        )
    elif happened == "compaction":
        calls[4] = replace(
            _missed(ran, "compaction"), carried=(Carried("compact_summary", 8_100),)
        )
        assert ran.sent is not None
        compacted = Compaction(
            at=ran.sent - 2, trigger="auto", before=158_000, after=14_000, took_ms=9_000
        )
        return (*calls[:4], compacted, *calls[4:]), (hook,)
    return tuple(calls), (hook,)


def _errand(week: int, day: int, role: str, number: int) -> tuple[Session, Unit]:
    """A day's errand of `role`, the scenario's `number`th, from 0, and the
    unit it carries out."""
    cook = role == COOK
    start = moment(week, day, 9 if cook else 14)
    project = "recipe-box" if cook else "bike-log"
    repository = "RecipeBox" if cook else "BikeLog"
    directory = f"/work/{repository}"
    title = f"{'Cook supper' if cook else 'Tune the bike'} {number // 2 + 1}"
    model, effort = _MODELS[role][week // 2]
    calls = _errand_calls(start, number * 6, role, model, effort, directory)
    if (week, day, role) in _FEASTS:
        calls[3] = replace(calls[3], tokens=replace(calls[3].tokens, output=16_000))
    steps, hooks = _befell(_HAPPENED.get((week, day, role)), calls)
    session = Session(
        name=f"{project}-{number // 2 + 1}",
        directory=directory,
        environment=f"pilot-{repository.lower()}-7a2e90",
        repository=repository,
        ran=Ran(
            project=project,
            title=title,
            turns=(Turn(message=f"{title}.", at=start, ended=start + 240),),
        ),
        unit=title,
        launches=(
            Launch(
                versions=_versions(week, day, skilled=cook),
                prompts=(
                    Prompt(
                        at=start + 4,
                        source="sdk",
                        characters=380,
                        steps=steps,
                        hooks=hooks,
                    ),
                ),
            ),
        ),
    )
    return session, Unit("errand", title, project=project, role=role)


def _job(week: int) -> Session:
    """The week's job of Pilot's own, of no unit of work."""
    start = moment(week, WEDNESDAY, 16)
    title = f"Tidy the larder {week + 1}"
    return Session(
        name=f"larder-{week + 1}",
        directory=STORE,
        environment=STORE_ENVIRONMENT,
        repository=STORE_REPOSITORY,
        ran=Ran(
            project="recipe-box",
            kind="job",
            title=title,
            trigger="item_done",
            turns=(Turn(message=f"{title}.", at=start, ended=start + 90),),
        ),
        launches=(
            Launch(
                versions=_versions(week, WEDNESDAY, skilled=False),
                prompts=(
                    Prompt(
                        at=start + 3,
                        source="sdk",
                        characters=260,
                        steps=(
                            _call(
                                start + 20,
                                300 + 2 * week,
                                0,
                                (ToolUse("Read", "shelves.md", 1, 2_400),),
                            ),
                            _call(start + 60, 301 + 2 * week, 1),
                        ),
                    ),
                ),
            ),
        ),
    )


def _chat(week: int) -> Session:
    """The week's chat about the bikes: eight messages on each of its days,
    Ada's and Ben's in turn, each answered by a process of its own in one
    Call. A day's first Call, but the week's, comes after its cache's
    lifetime."""
    turns = []
    launches = []
    for number, (day, minute) in enumerate(
        (day, minute) for day in DAYS for minute in _MINUTES
    ):
        at = moment(week, day, 11, minute)
        place = 248 + week * len(DAYS) * len(_MINUTES) + number
        author = ("ada", "ben")[number % 2]
        words = f"Question {number + 1}: {_ASKED[number % len(_ASKED)]}"
        message = f"The message, from {author} (a member):\n{words}"
        call = _call(at + 20, place, 0)
        if number and minute == 0:
            call = _missed(call, "ttl")
        turns.append(Turn(message, at, at + 25, "person", author, words))
        prompt = Prompt(at + 3, "sdk", len(message), (call,), message=message)
        launches.append(Launch(_versions(week, day, skilled=False), (prompt,)))
    return Session(
        name=f"bikes-{week + 1}",
        directory=STORE,
        environment=STORE_ENVIRONMENT,
        repository=STORE_REPOSITORY,
        ran=Ran(project="bike-log", kind="chat", chat="project", turns=tuple(turns)),
        launches=tuple(launches),
    )


def _scenario() -> Scenario:
    errands = [
        _errand(week, day, role, number)
        for number, (week, day, role) in enumerate(
            (week, day, role)
            for week in range(SPAN)
            for day in DAYS
            for role in (COOK, MENDER)
        )
    ]
    return Scenario(
        name="weeks",
        people=("ada", "ben"),
        projects=("recipe-box", "bike-log"),
        kinds=("errand",),
        units=tuple(unit for _, unit in errands),
        sessions=(
            *(session for session, _ in errands),
            *(_job(week) for week in range(SPAN)),
            *(_chat(week) for week in range(SPAN)),
        ),
        weeks=SPAN,
    )


WEEKS = _scenario()
