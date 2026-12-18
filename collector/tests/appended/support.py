"""The helpers the appended reading's tests share."""

from pathlib import Path

from pilot_collection.publication import PublicationSchema

from pilot_collector.carry import Checkpoint
from pilot_collector.home import Transcript
from pilot_collector.reader import Read, read
from tests import support
from tests.support import Line, chained, filed, linked

SETTINGS = support.settings()


def _added(named: Transcript, lines: list[Line]) -> None:
    """Append the lines to the file."""
    with named.path.open("ab") as file:
        file.write(support.content(lines))


def _grown(
    projects: Path, first: list[Line], then: list[Line], agent: str | None = None
) -> tuple[Read, Read]:
    """A thread's file holding `first`, read, then grown by `then` and read
    from where the first reading stood: both readings."""
    named = filed(projects, first, agent)
    before = read(named, SETTINGS)
    _added(named, then)
    return before, read(named, SETTINGS, before.carry)


def _continuing(last: str, lines: list[Line], name: str = "grown") -> list[Line]:
    """The lines as a chain that goes on from the line `last` names."""
    first, *rest = linked(lines, name)
    follows = "logicalParentUuid" if "logicalParentUuid" in first else "parentUuid"
    return [first | {follows: last}, *rest]


def _held(held: PublicationSchema, grown: PublicationSchema) -> PublicationSchema:
    """What Pilot holds once it took `grown`, an appended publication, of a
    transcript it held as `held`: what lies before the boundary's places as
    it was, and from them on what the call carries."""
    assert grown.appended is not None
    boundary = grown.appended.boundary
    before = held.launches[: boundary.launch - 1]
    kept = boundary.prompt - 1 - sum(len(launch.prompts) for launch in before)
    carried = list(grown.launches)
    if carried and boundary.launch <= len(held.launches):
        first = held.launches[boundary.launch - 1]
        carried[0] = carried[0].model_copy(
            update={"prompts": first.prompts[:kept] + carried[0].prompts}
        )
    return grown.model_copy(
        update={
            "appended": None,
            "launches": before + carried,
            "compactions": held.compactions[: boundary.compaction - 1]
            + grown.compactions,
            "calls": held.calls[: boundary.call - 1] + grown.calls,
        }
    )


def _ticks(count: int) -> list[Line]:
    """That many `system` lines, each a second after the one before."""
    return [
        chained("system", 5 + place / 10, subtype="turn_duration", durationMs=1_000)
        for place in range(count)
    ]


def _places(publication: PublicationSchema) -> tuple[int, int, int, int]:
    """The four places an appended publication's boundary names."""
    assert publication.appended is not None
    boundary = publication.appended.boundary
    return boundary.call, boundary.launch, boundary.prompt, boundary.compaction


def _at(call: str) -> Checkpoint:
    """A labeller's checkpoint whose boundary is the Call of that id."""
    return Checkpoint(
        version="1.0.0",
        stamp="1:stamp",
        call=call,
        byte=0,
        text="1:1.0.0:checkpoint",
        position=1,
        shift=0,
    )


def filed_again(projects: Path, agent: str | None = None) -> Transcript:
    """The main thread's file as it stands or, with `agent`, a sub-agent's."""
    path = projects / support.FOLDER / f"{support.SESSION}.jsonl"
    if agent is not None:
        path = (
            projects
            / support.FOLDER
            / support.SESSION
            / "subagents"
            / f"agent-{agent}.jsonl"
        )
    return Transcript(projects, path, support.SESSION, agent)
