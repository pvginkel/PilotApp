"""The collector's walk (F152.2): the home compared with Pilot's inventory,
and each transcript the inventory lacks or holds differently published, one
call per transcript.

A walk takes Pilot's inventory, lists every transcript on the home with a
`stat`, and publishes in two turns:

- **New or changed**: a transcript the inventory lacks, or holds at another
  size or time than its file's. Every one is published, the most recently
  changed first.
- **Behind**: a transcript held at its file's size and time that differs
  otherwise: read under another version of the collector's, due its replay
  at rest (F152.16), which is one whose `replayed_size` is short of its
  `file_size`, appended publications having been taken since its last whole
  one, and whose file has not changed for the settling time, or, where a
  labeller answers, labelled under another major of the labeller's version
  than the one answering, or under another stamp than the one it would give
  now (F152.6, F152.7). The most recently changed first, until the walk's
  interval has passed since the walk began, the time the stamps and their
  declaration took not counted; the rest wait for the next walk.

A transcript Pilot holds and the home lacks is left alone, as is a symlink
(F119.2).

**Whole or appended** (F152.15). The walk keeps a carry of each transcript
it published (`carry.py`). A transcript whose file is new or changed, and
that the inventory holds at exactly what its carry was built on, the file's
size and time and the collector's version, is read from the carry's boundary
on and published appended. Where the labeller answers for it, the carry must
also hold the checkpoint the labeller handed back with its last labels,
built on the stamp and under the major of the labeller's version that Pilot
holds its labels under and that the labeller would give now: the labeller is
then handed the Calls from that boundary on with the checkpoint, and the
appended publication carries their labels. Every other is published whole,
and so is one, in the same walk and logged with the reason, whose carry the
file does not continue (F152.17), whose lines reach behind the boundary,
that the labeller answers `whole` for, or whose appended publication Pilot
refuses; those the labeller answers for are read and labelled whole once the
rest of their batch is published.

**The labeller** (F152.6, F152.7). After the listing a walk asks the
workflow's labeller, in one call, the stamp it would give now for every
transcript on the home (`labeller.py`). It declares the labeller's
vocabularies to Pilot once after the collector starts, and again whenever
the stamps come from another version of the labeller's, or name another
digest of its declarations, than those it last declared. A walk that no
labeller answers, or whose vocabularies Pilot refuses, publishes as it
would with none, and the reason is logged where it differs from the last
walk's. The walk's line says what the stamps took.

Where the labeller answers, each turn is published in batches, a batch
labelled in one call: each transcript it gives a stamp is read, whole or
appended, and handed with what the inventory gives for its conversation, and
published with the labels the labeller gives of it, under the version its
answer names, which is declared to Pilot first where it is another than the
last declared. One that only the labeller makes differ is read and labelled
whole and published as its labels alone, built on its file as the reading
read it (F152.3); one whose labels alone Pilot refuses as not building on
what it holds, or not fitting it, is published whole in the same walk, from
the reading and labels in hand, and logged with the reason. A transcript it
labels nothing of, an error in its answer or one its answer was cut short
of, is published as with no labeller where its file is new or changed or the
collector's version or the replay at rest makes it differ, and is left for
the next walk where only the labeller does. A call that gives no answer, or
is cut short, labels nothing further in the walk.

Pilot refusing a transcript's labels has the vocabularies declared again,
and the labels published again, once for a version of the labeller's and a
digest of its declarations, not once a walk. Refused once more, or refused
once that declaration was made, the transcript is published as with no
labeller, and, where Pilot took that declaration, its labels are not given
again until its file, the labeller's version or the stamp it would give now
changes. What is refused is in the collector's memory alone.

After its last publication the walk tells Pilot it ended, whether it
published or not. A walk Pilot does not admit, or cannot be reached by, ends
where it stands and tells no end; the next starts over from the inventory.

**The clones and the Files** (F152.11, F158.5). After it ended, the first
walk after the collector starts, and then the first once the settings'
`COLLECTOR_MIRROR_SECONDS` have passed since the last read began, reads the
clones of the mirror of every Repository Pilot holds (`mirror.py`) and gives
Pilot what each gave, a Repository's read in one call where it fits; a
walk that left transcripts of its behind turn for the next waits for one
that did not, so that a Repository is read after every transcript on the
home is published, since Pilot's tie settles a commit's hash before its
subject within one call alone. A Repository whose clone cannot be made, fetched or
read is logged where its reason is new, and read again at the next read.
Then, where the labeller answered the stamps, it has the labeller class the
Files Pilot holds with no class, or every File where the stamps' file rules
are other than those it last classed every File under, after a start among
them, and gives Pilot their classes (`labeller.md` § File classes): a walk
where nothing changed asks Pilot for no File beyond the knowledge that none
waits. A labeller that gives no classes is asked again at the next walk,
and logged where its reason is new. Classes Pilot refuses have the
vocabularies declared again and are given once more; refused again, no File
is classed until the labeller's version or its file rules change.

A transcript the collector cannot read, and one Pilot refuses for good, is
logged with its file and the reason and set aside: no walk takes it again
until its file's size or time changes. What is set aside is in the
collector's memory alone, so a restart logs each once more.

Walks run one after another, a walk's start the interval after the start of
the one before, or at once where that one took longer. A walk publishes one
transcript at a time, on the walker's thread, while the batch after the one
it publishes is read, and labelled where the labeller answers, on a thread
of its own: at most one batch is read ahead. A batch of the behind turn read
ahead publishes nothing where the interval has passed by its turn, and waits
for the next walk with its carries as they were. A stop is obeyed before
each reading and each publication, and waits for no batch being read ahead.
The labeller is called one call at a time, whichever thread calls it. The
interval and the settling time are Pilot's, which each inventory hands over.
"""

import threading
import time
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import Future
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from pilot_collection.inventory import HeldTranscriptSchema, InventorySchema

from pilot_collector import VERSION
from pilot_collector.carry import Carry
from pilot_collector.home import Listed, transcripts
from pilot_collector.labeller import Labels, Stamps, major
from pilot_collector.reader import Read, read
from pilot_collector.reader_thread import NotContinuedError
from pilot_collector.settings import Settings
from pilot_collector.walk_calls import (
    CallsLayer,
    Refusal,
    Walked,
    _Aside,
    _Labelling,
    _read_whole,
    _whole,
)

_BATCH = 64
"""The most transcripts a batch holds."""

_BATCH_BYTES = 32_000_000
"""The bytes of its files past which a batch takes no further transcript."""

type Turn = Literal["changed", "behind"]


@dataclass(frozen=True)
class Work:
    """What a walk publishes, each turn in the order it is taken."""

    changed: list[Listed]
    behind: list[Listed]
    labels_alone: frozenset[Path] = frozenset()
    """The files of those behind that the labeller alone makes differ."""


def _newest_first(found: list[Listed]) -> list[Listed]:
    return sorted(
        found,
        key=lambda each: (each.file_modified_at, each.transcript.name),
        reverse=True,
    )


def _held(
    inventory: InventorySchema,
) -> dict[tuple[str, str | None], HeldTranscriptSchema]:
    """What the inventory holds, by a transcript's two ids."""
    return {(each.session_id, each.agent_id): each for each in inventory.transcripts}


def labelled_under(
    listed: Listed, stamps: Stamps | None, refused: Mapping[Path, Refusal]
) -> str | None:
    """The stamp the labeller's labels of the transcript would be given
    under now; none where no labeller answers, it gives the transcript no
    stamp, or Pilot refused its labels under that stamp, the labeller's
    version and its file as it stands."""
    if stamps is None:
        return None
    stamp = stamps.stamps.get(
        (listed.transcript.session_id, listed.transcript.agent_id)
    )
    given = (listed.file_size, listed.file_modified_at, stamps.version, stamp)
    if stamp is None or refused.get(listed.transcript.path) == given:
        return None
    return stamp


def plan(
    listed: list[Listed],
    inventory: InventorySchema,
    now: datetime,
    stamps: Stamps | None = None,
    refused: Mapping[Path, Refusal] | None = None,
) -> Work:
    """The transcripts of `listed` that `inventory` lacks or holds
    differently at the moment `now`, in the walk's two turns, where the
    labeller answered `stamps` and Pilot refused the labels `refused`
    names."""
    held = _held(inventory)
    settling = timedelta(seconds=inventory.settling_seconds)
    changed: list[Listed] = []
    behind: list[Listed] = []
    alone: set[Path] = set()
    for each in listed:
        holds = held.get((each.transcript.session_id, each.transcript.agent_id))
        if (
            holds is None
            or holds.file_size != each.file_size
            or holds.file_modified_at != each.file_modified_at
        ):
            changed.append(each)
        elif holds.collector != VERSION or (
            holds.replayed_size < holds.file_size
            and now - each.file_modified_at >= settling
        ):
            behind.append(each)
        elif (
            stamps is not None
            and (stamp := labelled_under(each, stamps, refused or {})) is not None
            and (
                holds.labeller is None
                or major(holds.labeller) != major(stamps.version)
                or holds.stamp != stamp
            )
        ):
            behind.append(each)
            alone.add(each.transcript.path)
    return Work(_newest_first(changed), _newest_first(behind), frozenset(alone))


def _batches(listed: list[Listed]) -> Iterator[list[Listed]]:
    """`listed` in its order, in batches: each of at most `_BATCH`
    transcripts, and past `_BATCH_BYTES` of files only its first."""
    batch: list[Listed] = []
    size = 0
    for each in listed:
        if batch and (len(batch) == _BATCH or size + each.file_size > _BATCH_BYTES):
            yield batch
            batch, size = [], 0
        batch.append(each)
        size += each.file_size
    if batch:
        yield batch


@dataclass(frozen=True)
class _Taking:
    """A transcript of a batch as it is to be read: from the boundary of
    `carry` on where one is given, else whole, and for the labeller where
    `labelled`."""

    listed: Listed
    carry: Carry | None
    labelled: bool


def _reading(taking: _Taking, settings: Settings) -> Read | _Aside | None:
    """The transcript read as `taking` says, whole where its file does not
    continue the carry, with the reason logged; why it is set aside where it
    cannot be read, and none where its file is gone."""
    if taking.carry is not None:
        try:
            return read(taking.listed.transcript, settings, taking.carry)
        except NotContinuedError as error:
            why = str(error)
        except Exception as error:
            # A file's lines can make the reader raise anything, as in
            # `_read_whole`, where the whole reading meets the same lines.
            why = (
                f"reading it from its boundary on raised {type(error).__name__}:"
                f" {error}"
            )
        _whole(taking.listed, why)
    return _read_whole(taking.listed, settings)


@dataclass(frozen=True)
class _Taken:
    """A batch as it was read and labelled."""

    readings: dict[Path, Read | _Aside | None]
    """Each transcript read, by its file; one only the labeller makes
    differ is not read where the labeller does not answer for it."""
    labelled: frozenset[Path]
    """The files of those read for the labeller."""
    labels: Labels | None
    """The labeller's labels of those; none where it gave none."""


class _Ahead:
    """A batch read, and labelled where the labeller answers, on a thread of
    its own while the walk publishes the batch before it."""

    def __init__(
        self,
        reads: Callable[[Callable[[], bool]], _Taken | None],
        stop: threading.Event,
    ) -> None:
        self._dropped = threading.Event()
        self._taken: Future[_Taken | None] = Future()

        def run() -> None:
            try:
                self._taken.set_result(
                    reads(lambda: stop.is_set() or self._dropped.is_set())
                )
            except BaseException as error:
                self._taken.set_exception(error)

        # A daemon: the collector's exit on a stop waits for no batch being
        # read ahead.
        threading.Thread(target=run, name="read-ahead", daemon=True).start()

    def taken(self) -> _Taken | None:
        """The batch as it was read and labelled, once it is; none where
        the walk was told to stop before a reading or the labeller's call.
        Raises what reading it raised."""
        return self._taken.result()

    def drop(self) -> None:
        """Read and label nothing further of the batch."""
        self._dropped.set()

    def dropped(self) -> None:
        """Read and label nothing further of the batch, and wait until its
        thread has ended. Raises what reading it raised."""
        self.drop()
        self._taken.result()


class Walker(CallsLayer):
    """Walks one home for one Pilot, a walk at a time, until `stop` is
    set."""

    def _walk(self, walked: Walked, began: float) -> None:
        inventory = self._pilot.inventory()
        self.interval = inventory.walk_interval_seconds
        listed = transcripts(self._projects)
        walked.listed = len(listed)
        asked = time.perf_counter()
        walked.stamps = self._stamped(listed, inventory)
        began += time.perf_counter() - asked
        stands = {
            each.transcript.path: (each.file_size, each.file_modified_at)
            for each in listed
        }
        self._aside = {
            path: stood
            for path, stood in self._aside.items()
            if stands.get(path) == stood
        }
        self._refused = {
            path: given
            for path, given in self._refused.items()
            if stands.get(path) == given[:2]
        }
        work = plan(
            [each for each in listed if each.transcript.path not in self._aside],
            inventory,
            datetime.now(UTC),
            walked.stamps,
            self._refused,
        )
        labelling = (
            None if walked.stamps is None else _Labelling(walked.stamps, inventory)
        )
        batches: list[tuple[Turn, list[Listed]]] = [
            ("changed", batch) for batch in _batches(work.changed)
        ]
        batches += [("behind", batch) for batch in _batches(work.behind)]
        left = self._publish_batches(
            batches, _held(inventory), labelling, work, walked, began
        )
        if left is None:
            return
        self._pilot.end_walk()
        walked.ended = True
        if not left and not self._stop.is_set():
            self._read_clones(walked)
        if walked.stamps is not None and not self._stop.is_set():
            self._classify(walked.stamps, walked)

    def _publish_batches(
        self,
        batches: list[tuple[Turn, list[Listed]]],
        held: dict[tuple[str, str | None], HeldTranscriptSchema],
        labelling: _Labelling | None,
        work: Work,
        walked: Walked,
        began: float,
    ) -> bool | None:
        """Publish `batches` in their order, one publication at a time, each
        batch read and labelled on a thread of its own while the one before
        it publishes, and one of the behind turn only while the interval has
        not passed since `began`. Whether it left any for the next walk;
        none where the walk was told to stop."""
        ahead: _Ahead | None = None
        try:
            for at, (turn, batch) in enumerate(batches):
                if self._stop.is_set():
                    return None
                if turn == "behind" and self._passed(began):
                    walked.waiting += sum(len(rest) for _, rest in batches[at:])
                    if ahead is not None:
                        ahead.dropped()
                        ahead = None
                    return True
                if ahead is None:
                    ahead = self._ahead(turn, batch, held, labelling, work)
                taken = ahead.taken()
                ahead = None
                if taken is None:
                    return None
                labels = (
                    None
                    if taken.labels is None or labelling is None
                    else self._declared_for(taken.labels, labelling)
                )
                if at + 1 < len(batches) and not (
                    batches[at + 1][0] == "behind" and self._passed(began)
                ):
                    ahead = self._ahead(*batches[at + 1], held, labelling, work)
                if not self._published(batch, taken, labels, labelling, work, walked):
                    return None
            return False
        finally:
            if ahead is not None:
                ahead.drop()

    def _passed(self, began: float) -> bool:
        """Whether the walk's interval has passed since `began`."""
        return time.perf_counter() - began >= self.interval

    def _ahead(
        self,
        turn: Turn,
        batch: list[Listed],
        held: dict[tuple[str, str | None], HeldTranscriptSchema],
        labelling: _Labelling | None,
        work: Work,
    ) -> _Ahead:
        """A batch of one turn read, and labelled where the labeller answers
        for it, on a thread of its own."""
        takings = self._takings(turn, batch, held, labelling, work)
        return _Ahead(
            lambda halted: self._read_ahead(takings, labelling, halted), self._stop
        )

    def _takings(
        self,
        turn: Turn,
        batch: list[Listed],
        held: dict[tuple[str, str | None], HeldTranscriptSchema],
        labelling: _Labelling | None,
        work: Work,
    ) -> list[_Taking]:
        """How each transcript of a batch of one turn is read: for the
        labeller where it answers for it; from the boundary of its carry on
        where its file is new or changed and the carry allows, else whole,
        with the reason logged where it held a carry; and not at all where
        only the labeller makes it differ and it is not read for the
        labeller."""
        takings: list[_Taking] = []
        for each in batch:
            path = each.transcript.path
            labelled = (
                labelling is not None
                and labelling.answers
                and labelled_under(each, labelling.stamps, self._refused) is not None
            )
            if path in work.labels_alone and not labelled:
                continue
            carry = self._carries.get(path) if turn == "changed" else None
            if carry is not None:
                ids = (each.transcript.session_id, each.transcript.agent_id)
                why = self._unappendable(
                    each, held.get(ids), carry, labelling if labelled else None
                )
                if why is not None:
                    _whole(each, why)
                    carry = None
            takings.append(_Taking(each, carry, labelled))
        return takings

    def _read_ahead(
        self,
        takings: list[_Taking],
        labelling: _Labelling | None,
        halted: Callable[[], bool],
    ) -> _Taken | None:
        """The transcripts of `takings` read, and those for the labeller
        labelled in one call; none where `halted` answers true before a
        reading or the call. It runs on a thread of its own, so it reads
        nothing the walk keeps but what `_label` reads under `_calling`."""
        readings: dict[Path, Read | _Aside | None] = {}
        for taking in takings:
            if halted():
                return None
            readings[taking.listed.transcript.path] = _reading(taking, self._settings)
        labelled = [
            (taking.listed, reading)
            for taking in takings
            if taking.labelled
            and isinstance(reading := readings[taking.listed.transcript.path], Read)
        ]
        if labelled and halted():
            return None
        return _Taken(
            readings,
            frozenset(
                taking.listed.transcript.path for taking in takings if taking.labelled
            ),
            self._label(labelled, labelling)
            if labelled and labelling is not None
            else None,
        )

    def _published(
        self,
        batch: list[Listed],
        taken: _Taken,
        labels: Labels | None,
        labelling: _Labelling | None,
        work: Work,
        walked: Walked,
    ) -> bool:
        """Publish a batch as it was read, those read for the labeller with
        its `labels`, and then, read and labelled whole, those of them to be
        published whole instead. False where the walk was told to stop."""
        again: list[Listed] = []
        for each in batch:
            if self._stop.is_set():
                return False
            path = each.transcript.path
            if path not in taken.readings:
                walked.waiting += 1
                continue
            reading = self._unless_aside(each, taken.readings[path], walked)
            if reading is None:
                continue
            if path in taken.labelled:
                if not self._publish_labelled(
                    each,
                    reading,
                    labels,
                    labelling,
                    path in work.labels_alone,
                    walked,
                ):
                    again.append(each)
            elif reading.publication.appended is None:
                self._send(each, reading, walked)
            elif not self._sent_appended(each, reading, walked):
                self._publish(each, walked)
        return not again or self._whole_instead(again, labelling, walked)

    def _whole_instead(
        self, again: list[Listed], labelling: _Labelling | None, walked: Walked
    ) -> bool:
        """Read the transcripts of `again` whole, label them in one call and
        publish them, their labels with each where the labeller gives them.
        False where the walk was told to stop."""
        readings: list[tuple[Listed, Read]] = []
        for each in again:
            if self._stop.is_set():
                return False
            reading = self._read(each, walked)
            if reading is not None:
                readings.append((each, reading))
        labels = (
            self._labels(readings, labelling)
            if readings and labelling is not None
            else None
        )
        for each, reading in readings:
            if self._stop.is_set():
                return False
            self._publish_labelled(each, reading, labels, labelling, False, walked)
        return True

    def _unappendable(
        self,
        listed: Listed,
        holds: HeldTranscriptSchema | None,
        carry: Carry,
        labelling: _Labelling | None,
    ) -> str | None:
        """Why the transcript is not read from the boundary of `carry` on,
        and labelled from there on where `labelling` is given; none where it
        is."""
        if holds is None or (
            holds.file_size,
            holds.file_modified_at,
            holds.collector,
        ) != (carry.file_size, carry.file_modified_at, carry.collector):
            return "Pilot does not hold it as it was last read"
        if labelling is None:
            return None
        checkpoint = carry.checkpoint
        if checkpoint is None:
            return "the labeller handed back no checkpoint of its last reading"
        if (
            holds.labeller is None
            or major(holds.labeller) != major(checkpoint.version)
            or holds.stamp != checkpoint.stamp
        ):
            return "Pilot does not hold its labels as the labeller last gave them"
        if major(labelling.stamps.version) != major(checkpoint.version) or (
            labelled_under(listed, labelling.stamps, self._refused) != checkpoint.stamp
        ):
            return (
                "the labeller would label it under another stamp or major now,"
                " which relabels it whole"
            )
        return None
