"""The stub labeller (F122.5): the command a collector's configuration names in
a suite, in place of the workflow's labeller, which no suite reaches.

It speaks the labeller's contract 1, as the installed `dev` plugin's
`docs/labeller.md` has it: one JSON request on stdin, one answer on stdout
(JSON Lines for `label`); the verbs `info`, `vocabularies`, `stamps`, `label`
and `classes`; the refusals, exit 2 with `{"error": {"code", "detail"}}`, of a
request that is no JSON (`json`), of the wrong shape (`request`), of an unknown
verb (`verb`), with no home (`home`) or of another contract (`contract`); and in
a `label` answer an error line for a transcript it cannot label, `unreadable`,
`calls_mismatch` or `internal`, the batch going on. A crash is exit 1. Its
stamp is of all it read for a transcript besides the file, `stamps` answers it
without reading one, and both hand back an index of the run records they
parsed. A transcript that grew is labelled from the boundary and checkpoint its
last answer handed back, or answered `whole` with the contract's `why`.

Its lists, its units and its file classes are the invented scenario's (F122.2,
F122.4), with no word of the workflow, and so are its rules: each a few lines
over what a transcript's file, the run records and what Pilot handed say.

    python3 -B labeller.py [--version V] [--speaks N] [--pause S] [--unpaused N] [--held F] [--calls F] <verb>

`--version` is the labeller's own version it answers under, `--speaks` the
contract it speaks, `--pause` the seconds it takes before each transcript's
line of a `label` answer, `--unpaused` the lines it gives first without that
pause, `--held` a file a `label` call waits for before its lines, for at most
30 seconds, so that a suite holds the call running until it writes the file,
`--calls` a file it appends a line to as a call
begins, its process's id, the verb and the time, and another as it ends, its
id and the time, so that a suite sees when its calls ran.

It imports the standard library alone besides its own two modules,
`labeller_records` and `labeller_labels`, so that a copy of this file runs
wherever the package is installed, and writes nothing anywhere but the file
`--calls` names.

Its run records are one file, `records.json`, in the folder the request's
`home.data` names, else `<home.plugins>/data/scenario-labeller`; a home with
none holds no records. Every key is optional:

- `kinds`: the kinds of work, the widest first, each but the first a part of
  the one before where there is no `nesting`;
- `nesting`: each pairing of kinds as the answer gives it, its `inner` a part
  of its `outer`;
- `units`: each Work Unit's row as a label answer gives it, its `key`, `kind`,
  `title` and `part_of` among them;
- `ran`: the key of the unit each conversation's main thread carried out, by
  its session id;
- `unit_runs` and `suites`: the units' Test Runs, as a label answer gives
  them, and the Test Suites they name;
- `groups`: each group's `key`, `name`, `summary` and `repository`, and the
  session ids of the `conversations` it adopts;
- `file_rules`: by a repository's name, its own file-class rules, each a
  `class` and its `paths`.
"""

import json
import os
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import IO, Any

from pilot_scenario.labeller_labels import _label_one
from pilot_scenario.labeller_records import (
    CONTRACT,
    VERSION,
    _data,
    _declarations,
    _rules_digest,
    _stamp,
    classes,
    load,
    vocabularies,
)

VERBS = ("info", "vocabularies", "stamps", "label", "classes")

HELD_SECONDS = 30
"""How long a `label` call waits for the file `--held` names."""


class Refusal(Exception):
    """A request refused: exit 2 with `{"error": {"code", "detail", ...}}`."""

    def __init__(self, code: str, detail: str, **extra: Any) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.extra = extra

    def answer(self) -> dict[str, Any]:
        return {"error": {"code": self.code, "detail": self.detail, **self.extra}}


# ---------------------------------------------------------------------------
# The command


def _conversations(request: Mapping[str, Any], verb: str) -> list[dict[str, Any]]:
    conversations = request.get("conversations")
    if not isinstance(conversations, list):
        raise Refusal("request", f"`{verb}` needs `conversations`, a list")
    for n, conversation in enumerate(conversations, start=1):
        where = f"conversation {n}"
        if not isinstance(conversation, dict) or not isinstance(
            conversation.get("session_id"), str
        ):
            raise Refusal("request", f"{where} has no `session_id`")
        for key in ("sessions", "documents"):
            if not isinstance(conversation.get(key, []), list):
                raise Refusal("request", f"{where}'s `{key}` is not a list")
        transcripts = conversation.get("transcripts")
        if not isinstance(transcripts, list) or not all(
            isinstance(transcript, dict) for transcript in transcripts
        ):
            raise Refusal(
                "request", f"{where}'s `transcripts` is not a list of objects"
            )
        if verb == "label":
            for m, transcript in enumerate(transcripts, start=1):
                _check_item(transcript, f"{where}, transcript {m}")
    return conversations


def _check_item(transcript: Mapping[str, Any], where: str) -> None:
    if not isinstance(transcript.get("path"), str) or not transcript["path"]:
        raise Refusal("request", f"{where} has no `path`")
    if transcript.get("mode") not in ("whole", "appended"):
        raise Refusal("request", f"{where}'s `mode` is neither whole nor appended")
    calls = transcript.get("calls")
    if not isinstance(calls, list) or not all(
        isinstance(call, dict) and isinstance(call.get("id"), str) for call in calls
    ):
        raise Refusal("request", f"{where} has no `calls` list of Calls with an `id`")
    if not isinstance(transcript.get("launches", []), list):
        raise Refusal("request", f"{where}'s `launches` is not a list")
    if transcript["mode"] == "appended" and not isinstance(
        transcript.get("from"), dict
    ):
        raise Refusal("request", f"{where} is appended and has no `from`")


def _home(request: Mapping[str, Any]) -> dict[str, Any]:
    home = request.get("home")
    if not isinstance(home, dict):
        raise Refusal("home", "the request names no `home`")
    for key in ("projects", "plugins"):
        if not isinstance(home.get(key), str) or not home[key]:
            raise Refusal("home", f"`home.{key}` is missing")
    if "data" in home and (not isinstance(home["data"], str) or not home["data"]):
        raise Refusal("home", "`home.data` is not a path")
    return home


def _pilot(request: Mapping[str, Any]) -> frozenset[str]:
    """The conversations any session of Pilot's ran, from the `pilot` header."""
    pilot = request.get("pilot")
    conversations = pilot.get("conversations") if isinstance(pilot, dict) else None
    return frozenset(each for each in conversations or [] if isinstance(each, str))


def _answered(
    verb: str,
    request: Mapping[str, Any],
    version: str,
    pause: float,
    unpaused: int,
    answer: Callable[[Any], None],
) -> None:
    home = _home(request)
    if verb == "classes":
        files = request.get("files")
        if not isinstance(files, list) or not all(
            isinstance(file, list)
            and len(file) == 2
            and all(isinstance(part, str) for part in file)
            for file in files
        ):
            raise Refusal(
                "request", "`classes` needs `files`, a list of [repo, path] pairs"
            )
        records, _ = load(_data(home), None, version)
        answer(
            {
                "contract": CONTRACT,
                "version": version,
                "file_rules": _rules_digest(records, version),
                "classes": classes(records, files),
            }
        )
        return
    if verb == "vocabularies":
        answer(
            vocabularies(load(_data(home), request.get("index"), version)[0], version)
        )
        return
    conversations = _conversations(request, verb)
    records, index = load(_data(home), request.get("index"), version)
    pilot = _pilot(request)
    if verb == "stamps":
        stamps = []
        for conversation in conversations:
            for transcript in conversation["transcripts"]:
                try:
                    stamp: str | None = _stamp(records, conversation, transcript, pilot)
                except Exception:  # one transcript it cannot stamp fails only itself
                    stamp = None
                stamps.append(
                    {
                        "session_id": conversation["session_id"],
                        "agent_id": transcript.get("agent_id"),
                        "stamp": stamp,
                    }
                )
        answer(
            {
                "contract": CONTRACT,
                "version": version,
                "declarations": _declarations(records, version),
                "file_rules": _rules_digest(records, version),
                "index": index,
                "stamps": stamps,
            }
        )
        return
    answer({"contract": CONTRACT, "version": version})
    projects = Path(home["projects"])
    count = 0
    for conversation in conversations:
        for transcript in _main_first(conversation["transcripts"]):
            time.sleep(pause if count >= unpaused else 0)
            answer(
                _label_one(projects, transcript, conversation, pilot, records, version)
            )
            count += 1
    answer({"done": True, "count": count, "index": index})


def _main_first(transcripts: Sequence[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    yield from (t for t in transcripts if t.get("agent_id") is None)
    yield from (t for t in transcripts if t.get("agent_id") is not None)


def main(
    argv: Sequence[str] | None = None,
    stdin: IO[str] | None = None,
    stdout: IO[str] | None = None,
) -> int:
    """Answer one request: exit 0 when answered, 2 when it was refused."""
    given = list(sys.argv[1:] if argv is None else argv)
    options = {
        "--version": VERSION,
        "--speaks": str(CONTRACT),
        "--pause": "0",
        "--unpaused": "0",
        "--held": "",
        "--calls": "",
    }
    while len(given) > 1 and given[0] in options:
        options[given[0]] = given[1]
        given = given[2:]
    verb = given[0] if given else None
    calls = Path(options["--calls"]) if options["--calls"] else None
    if calls is not None:
        _called(calls, verb=verb, began=time.time())
    try:
        return _answer(
            verb,
            options,
            sys.stdin if stdin is None else stdin,
            sys.stdout if stdout is None else stdout,
        )
    finally:
        if calls is not None:
            _called(calls, ended=time.time())


def _called(calls: Path, **noted: Any) -> None:
    """Append a line of `noted` to the file `--calls` names, with the
    process's id."""
    with calls.open("a", encoding="utf-8") as file:
        file.write(json.dumps({"pid": os.getpid()} | noted) + "\n")


def _held(until: Path) -> None:
    """Wait for the file `--held` names, for at most `HELD_SECONDS`, so that a
    call nobody releases still ends."""
    given_up = time.monotonic() + HELD_SECONDS
    while not until.exists() and time.monotonic() < given_up:
        time.sleep(0.05)


def _answer(
    verb: str | None, options: Mapping[str, str], read: IO[str], write: IO[str]
) -> int:
    """Answer the `verb` request `read` holds on `write`, as `options` say:
    0 when answered, 2 when it was refused."""
    version, speaks = options["--version"], int(options["--speaks"])

    def answer(value: Any) -> None:
        write.write(json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n")
        write.flush()

    try:
        if verb not in VERBS:
            raise Refusal(
                "verb", f"unknown verb {verb!r}; the verbs are {', '.join(VERBS)}"
            )
        text = read.read()
        if verb == "info":
            answer({"contract": speaks, "version": version, "verbs": list(VERBS)})
            return 0
        try:
            request = json.loads(text)
        except ValueError as error:
            raise Refusal("json", f"the request is not JSON: {error}") from None
        if not isinstance(request, dict):
            raise Refusal("request", "the request is not a JSON object")
        contract = request.get("contract")
        if type(contract) is not int or contract != speaks:
            raise Refusal(
                "contract", f"contract {contract!r} is not spoken here", speaks=[speaks]
            )
        pause, unpaused = float(options["--pause"]), int(options["--unpaused"])
        if verb == "label" and options["--held"]:
            _held(Path(options["--held"]))
        _answered(verb, request, version, pause, unpaused, answer)
    except Refusal as refusal:
        answer(refusal.answer())
        return 2
    return 0


def command(*options: str) -> list[str]:
    """The command that runs this stub, its `options` before the verb a
    caller appends."""
    return [sys.executable, "-B", str(Path(__file__).resolve()), *options]


if __name__ == "__main__":
    sys.exit(main())
