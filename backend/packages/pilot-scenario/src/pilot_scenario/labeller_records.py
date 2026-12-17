"""The stub labeller's run records and what it declares (F122.5): the
contract and version it answers under, its lists and its starting file
classes, the run records it reads and the index it hands back, a
transcript's stamp, the `vocabularies` answer and each file's class."""

import base64
import hashlib
import json
import re
import zlib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

CONTRACT = 1
"""The contract it speaks unless told another."""

VERSION = "1.0.0"
"""The labeller's own version it answers under unless told another."""

DATA = "scenario-labeller"
"""The folder under `<home.plugins>/data` that holds its run records."""

RECORDS = "records.json"
"""The run records' file in that folder."""

SERVED = "served"
"""The Unit Outcome of a unit done as it should be."""

RECOOKED = "recooked"
"""The Rework Kind of work cooked again."""

_FORMAT = "1"
"""The format of a stamp, a checkpoint and an index: their text's first field."""


def _value(code: str, name: str, description: str, **facts: Any) -> dict[str, Any]:
    return {"code": code, "name": name, "description": description, **facts}


_LISTS: dict[str, list[dict[str, Any]]] = {
    "unit_outcome": [
        _value(SERVED, "Served", "Done as it should be."),
        _value("sent_back", "Sent back", "Done, and sent back to be done again."),
    ],
    "rework_kind": [_value(RECOOKED, "Recooked", "Work cooked again.")],
    "unit_measure": [
        _value("parts", "Parts", "The units it was cut into.", unit="parts"),
    ],
    "segment_kind": [
        _value("prep", "Prep", "Looking things over."),
        _value("cook", "Cook", "The cooking itself."),
        _value("simmer", "Simmer", "Running a command."),
    ],
    "wait_cause": [
        _value("lighting", "Lighting", "Its process was starting."),
        _value("return", "Return", "A later process of it was started."),
        _value("guest", "Guest", "It waited for a person's message."),
        _value("timer", "Timer", "It waited for a background command to end."),
        _value("helper", "Helper", "A helper it sent off ran."),
        _value("stove", "Stove", "Its own command ran."),
    ],
    "call_class": [
        _value("look", "Look", "Read a recipe or a note."),
        _value("stir", "Stir", "Changed a recipe or a note."),
        _value("run", "Run", "Ran a command."),
        _value("send", "Send", "Sent a helper off."),
        _value("spill", "Spill", "A tool call that failed."),
        _value("muse", "Muse", "No tool."),
        _value("other", "Other", "Anything else."),
    ],
    "avoidable_kind": [_value("spilt", "Spilt", "A call that failed.")],
    "batchable_condition": [
        _value("lone", "Lone", "A look at one thing alone."),
        _value("several", "Several", "A look at several things at once."),
    ],
    "command_class": [
        _value("script", "Script", "Runs a script of the kitchen's."),
        _value("fetch", "Fetch", "Fetches from the network."),
        _value("search", "Search", "Searches the files."),
        _value("oven", "Oven", "Waits on the oven's bakes."),
    ],
    "build_result": [
        _value("RISEN", "RISEN", "The bake rose."),
        _value("FLAT", "FLAT", "The bake fell flat."),
    ],
    "file_class": [
        _value(
            "recipe", "Recipe", "What is cooked from, its settings too.", counted=True
        ),
        _value("tasting", "Tasting", "Tastings and what they need.", counted=True),
        _value("note", "Note", "Notes on the recipes.", counted=True),
        _value("menu", "Menu", "What the household means to cook.", counted=True),
        _value("printout", "Printout", "What a tool printed.", counted=False),
        _value("logbook", "Logbook", "What a session wrote of itself.", counted=False),
    ],
    "tool_effect_kind": [
        _value("order_placed", "Order placed", "Placed an order with the pantry."),
    ],
    "rule": [
        _value(
            "no_pantry_token",
            "No pantry token",
            "The pantry's token is never read.",
            home="/work/RecipeBox/CLAUDE.md",
        ),
    ],
    "ask_category": [
        _value("menu_question", "Menu question", "A question put on a page."),
        _value("house_note", "House note", "A note Pilot itself put."),
    ],
    "event_kind": [
        _value("burnt", "Burnt", "A script of the kitchen's failed.", is_error=False),
    ],
    "context_part_kind": [
        _value("recipe_card", "Recipe card", "One section of a prompt's recipe card."),
    ],
}
"""Every list but the Work Unit Kinds, which are the run records', each in its
order."""

_STARTING = (
    ("printout", ("*.lock", "**/printed/**")),
    ("tasting", ("**/tests/**", "test_*.py", "*_test.py")),
    ("note", ("*.md", "README*")),
    ("recipe", ("**",)),
)
"""The file-class rules after a repository's own, the first that names a file
having it."""

_CLASSES = frozenset(value["code"] for value in _LISTS["file_class"])


def major(version: str) -> str:
    """A version's major, its first field."""
    return version.split(".", 1)[0]


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _digest(value: Any) -> str:
    """22 characters of url-safe base64 of the sha256 over the value's
    canonical JSON."""
    digest = hashlib.sha256(_canonical(value).encode()).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii")[:22]


def _packed(version: str, body: Any) -> str:
    """`<format>:<version>:<base64 of zlib-compressed JSON>`."""
    raw = zlib.compress(_canonical(body).encode(), 6)
    return f"{_FORMAT}:{version}:{base64.b64encode(raw).decode('ascii')}"


def _unpacked(text: Any, version: str) -> Any:
    """What `_packed` packed under a version of `version`'s major, else none."""
    if not isinstance(text, str):
        return None
    parts = text.split(":", 2)
    if len(parts) != 3 or parts[0] != _FORMAT or major(parts[1]) != major(version):
        return None
    try:
        return json.loads(zlib.decompress(base64.b64decode(parts[2], validate=True)))
    except (ValueError, zlib.error):
        return None


# ---------------------------------------------------------------------------
# The run records


def _data(home: Mapping[str, Any]) -> Path:
    """The run records' folder: `home.data`, else the stub's own under the
    home's plugins."""
    if home.get("data"):
        return Path(home["data"])
    return Path(home["plugins"]) / "data" / DATA


def load(data: Path, index: Any, version: str) -> tuple[dict[str, Any], str]:
    """The run records in `data`, and the index to hand back: the parsed
    records keyed by their file's size, time and inode, taken from `index`
    where that still matches the file, else read again."""
    file = data / RECORDS
    try:
        stat = file.stat()
    except FileNotFoundError:
        key: list[int] | None = None
    else:
        key = [stat.st_size, stat.st_mtime_ns, stat.st_ino]
    held = _unpacked(index, version)
    if isinstance(held, dict) and held.get("file") == key and "records" in held:
        records: dict[str, Any] = held["records"]
    else:
        records = {} if key is None else json.loads(file.read_text())
    return records, _packed(version, {"file": key, "records": records})


def _units(records: Mapping[str, Any], session_id: str) -> list[dict[str, Any]]:
    """The unit the main thread of that session id carried out and every unit
    above it, each after the units it sits in and is occasioned by."""
    key = records.get("ran", {}).get(session_id)
    if key is None:
        return []
    rows = {unit["key"]: unit for unit in records.get("units", [])}
    ordered: list[dict[str, Any]] = []
    seen: set[str] = set()

    def visit(at: str) -> None:
        if at in seen:
            return
        seen.add(at)
        unit = rows[at]
        for above in (unit.get("part_of"), unit.get("occasioned_by")):
            if above is not None:
                visit(above)
        ordered.append(unit)

    visit(key)
    return ordered


def _runs(
    records: Mapping[str, Any], units: Sequence[Mapping[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The units' Test Runs, and the Test Suites they name."""
    keys = {unit["key"] for unit in units}
    runs = [run for run in records.get("unit_runs", []) if run["work_unit"] in keys]
    suites = {suite["code"]: suite for suite in records.get("suites", [])}
    named = dict.fromkeys(run["suite"] for run in runs)
    return runs, [suites[code] for code in named]


def _group(
    records: Mapping[str, Any], session_id: str, pilot: frozenset[str]
) -> dict[str, Any] | None:
    """The group that adopts the conversation of that session id, none where
    a session of Pilot's ran it."""
    if session_id in pilot:
        return None
    for group in records.get("groups", []):
        if session_id in group.get("conversations", []):
            return {key: group[key] for key in ("key", "name", "summary")}
    return None


def _stamp(
    records: Mapping[str, Any],
    conversation: Mapping[str, Any],
    transcript: Mapping[str, Any],
    pilot: frozenset[str],
) -> str:
    """The stamp of all it reads for a transcript besides its file: what
    Pilot handed with its conversation, its `agent_type`, whether a session
    of Pilot's ran it, and of a main thread the rows of its units, their Test
    Runs and Suites, and its group."""
    session_id = conversation["session_id"]
    inputs: dict[str, Any] = {
        "context": [
            conversation.get("sessions", []),
            conversation.get("documents", []),
        ],
        "agent_type": transcript.get("agent_type"),
        "pilot": session_id in pilot,
    }
    if transcript.get("agent_id") is None:
        units = _units(records, session_id)
        runs, suites = _runs(records, units)
        inputs |= {
            "units": units,
            "runs": runs,
            "suites": suites,
            "group": _group(records, session_id, pilot),
        }
    return f"{_FORMAT}:{_digest(inputs)}"


# ---------------------------------------------------------------------------
# The vocabularies and the file classes


def vocabularies(records: Mapping[str, Any], version: str = VERSION) -> dict[str, Any]:
    """The `vocabularies` answer: every list, the Work Unit Kinds the run
    records', their nestings, else each kind but the widest in the one before
    it, and the groups."""
    kinds: list[str] = records.get("kinds", [])
    nesting: list[dict[str, str]] = records.get(
        "nesting",
        [
            {"inner": inner, "outer": outer}
            for outer, inner in zip(kinds, kinds[1:], strict=False)
        ],
    )
    outers: dict[str, list[str]] = {}
    for pair in nesting:
        outers.setdefault(pair["inner"], []).append(pair["outer"].replace("_", " "))
    declared = {
        "work_unit_kind": [
            _value(
                kind,
                kind.replace("_", " ").capitalize(),
                f"A part of one {' or '.join(outers[kind])}."
                if kind in outers
                else "The widest kind of work.",
            )
            for kind in kinds
        ],
        **_LISTS,
    }
    ran = records.get("ran", {})
    return {
        "contract": CONTRACT,
        "version": version,
        "lists": {
            name: [
                value | {"position": place}
                for place, value in enumerate(values, start=1)
            ]
            for name, values in declared.items()
        },
        "nesting": nesting,
        "groups": [
            {
                "key": group["key"],
                "spec_repo": group.get("repository"),
                "name": group["name"],
                "summary": group["summary"],
                "slices": sorted(
                    {
                        ran[each]
                        for each in group.get("conversations", [])
                        if each in ran
                    }
                ),
            }
            for group in records.get("groups", [])
        ],
    }


def _declarations(records: Mapping[str, Any], version: str) -> str:
    """The digest of what `vocabularies` answers now."""
    return _digest(vocabularies(records, version))


def _rules_digest(records: Mapping[str, Any], version: str) -> str:
    """The digest of the file-class rules in effect."""
    return _digest({"major": major(version), "rules": records.get("file_rules", {})})


def _pattern(glob: str) -> re.Pattern[str]:
    """A path pattern as a regular expression over a path from the
    repository's root: `**/` any folders, none included, `**` anything, `*`
    and `?` within a name; one with no `/` matches a name in any folder."""
    glob = glob.lstrip("/")
    out = [] if "/" in glob else ["(?:.*/)?"]
    at = 0
    while at < len(glob):
        if glob.startswith("**/", at):
            out.append("(?:[^/]*/)*")
            at += 3
        elif glob.startswith("**", at):
            out.append(".*")
            at += 2
        elif glob[at] == "*":
            out.append("[^/]*")
            at += 1
        elif glob[at] == "?":
            out.append("[^/]")
            at += 1
        else:
            out.append(re.escape(glob[at]))
            at += 1
    return re.compile("".join(out))


def classes(records: Mapping[str, Any], files: Sequence[Sequence[str]]) -> list[str]:
    """The class of each file, by its repository and its path: the first rule
    that names it, the repository's own ahead of the starting list; a rule of
    a class not declared, or with no paths, skipped."""
    compiled: dict[str, list[tuple[str, list[re.Pattern[str]]]]] = {}
    own: Mapping[str, Any] = records.get("file_rules", {})
    found: list[str] = []
    for repository, path in files:
        rules = compiled.get(repository)
        if rules is None:
            given = [
                (rule["class"], rule["paths"])
                for rule in own.get(repository, [])
                if rule.get("class") in _CLASSES and rule.get("paths")
            ]
            rules = compiled[repository] = [
                (code, [_pattern(glob) for glob in globs])
                for code, globs in (*given, *_STARTING)
            ]
        found.append(
            next(
                code
                for code, patterns in rules
                if any(p.fullmatch(path) for p in patterns)
            )
        )
    return found
