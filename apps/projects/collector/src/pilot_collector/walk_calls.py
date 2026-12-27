"""The walker's first layer: its state, its runs and a walk's own line,
and the calls a walk makes: the labeller's stamps, vocabularies and labels
(F152.6, F152.7), each transcript's publication or setting aside (F152.2),
and the clones read and the Files classed (F152.11, F158.5) (`Walker`)."""

import logging
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from pilot_collection.inventory import InventorySchema
from pilot_collection.publication import (
    LabelsPublicationSchema,
    PublicationSchema,
    PublishedGroupSchema,
)

from pilot_collector.carry import Carries
from pilot_collector.home import PROJECTS, Listed
from pilot_collector.labeller import (
    Classed,
    Labelled,
    Labeller,
    Labels,
    Stamps,
    Unanswered,
    labelled,
)
from pilot_collector.mirror import Clones, Unread
from pilot_collector.pilot import (
    NotAdmitted,
    NotAdoptable,
    NotAlone,
    NotAppendable,
    Pilot,
    Refused,
    Unreachable,
)
from pilot_collector.reader import Read, UnreadableError, read
from pilot_collector.settings import Settings

logger = logging.getLogger(__name__)

_UNASKED = 30.0
"""Seconds from a walk's start to the next one's while no inventory has
given the interval: the server's default for it."""

type Refusal = tuple[int, datetime, str, str]
"""What labels Pilot refused were given under: the file's size and time,
the labeller's version and the stamp."""


@dataclass
class Walked:
    """How a walk went."""

    listed: int = 0
    published: int = 0
    appended: int = 0
    """Those of the published that were published appended."""
    labels_alone: int = 0
    """Those of the published that were published as their labels alone."""
    labelled: int = 0
    """Those of the published that carried the labeller's labels."""
    set_aside: int = 0
    waiting: int = 0
    """The transcripts left for the next walk: the interval had passed, or
    only the labeller made them differ and it gave them no labels."""
    ended: bool = False
    """Whether Pilot was told the walk ended."""
    stamps: Stamps | None = None
    """The labeller's stamps of the walk; none where no labeller answered,
    or Pilot refused its vocabularies."""
    commits: int = 0
    """The commits the clones gave Pilot."""
    classed: int = 0
    """The Files whose classes Pilot was given."""


def _labels_alone(publication: PublicationSchema) -> LabelsPublicationSchema:
    """The labels a labelled publication of a whole reading carries, alone,
    built on the file as the reading read it."""
    return LabelsPublicationSchema.model_validate(
        {
            "session_id": publication.session_id,
            "agent_id": publication.agent_id,
            "builds_on": {
                "file_size": publication.file_size,
                "file_modified_at": publication.file_modified_at,
                "collector": publication.collector.version,
            },
            "group": publication.group,
            "labelling": publication.labelling,
        }
    )


def _grew(line: Mapping[str, Any]) -> bool:
    """Whether a `label` answer's line is an error a file that changed since
    its reading gives: one whose Calls are not those handed, or one gone."""
    error = line.get("error")
    return (
        line.get("answer") == "error"
        and isinstance(error, dict)
        and error.get("code") in ("calls_mismatch", "unreadable")
    )


def _whole(listed: Listed, reason: str, instead: str = "from its boundary on") -> bool:
    logger.info(
        "The transcript %s, %s, is published whole, not %s: %s",
        listed.transcript.name,
        listed.transcript.path,
        instead,
        reason,
    )
    return False


@dataclass(frozen=True)
class _Aside:
    """Why a transcript is set aside: it cannot be read."""

    why: str


def _read_whole(listed: Listed, settings: Settings) -> Read | _Aside | None:
    """The transcript read whole; why it is set aside where it cannot be,
    and none where its file is gone."""
    try:
        return read(listed.transcript, settings)
    except FileNotFoundError as error:
        if error.filename == str(listed.transcript.path):
            return None
        return _Aside(f"it cannot be read: {error}")
    except (UnreadableError, OSError) as error:
        return _Aside(f"it cannot be read: {error}")
    except Exception as error:
        # A file's lines can make the reader raise what it does not turn
        # into an UnreadableError.
        return _Aside(f"reading it raised {type(error).__name__}: {error}")


@dataclass
class _Labelling:
    """The labeller in one walk that it answered the stamps of."""

    stamps: Stamps
    inventory: InventorySchema
    answers: bool = True
    """Whether it labels further in the walk; a `label` call checks it, and
    one that fails clears it, under the walker's `_calling`."""
    redeclared: bool | None = None
    """Whether the vocabularies a refusal of labels had declared again in
    the walk were taken by Pilot; none where no refusal of the walk's had
    them declared."""


class CallsLayer:
    """Holds the walker's state, runs its walks, and makes a walk's calls to
    the labeller and to Pilot."""

    _walk: Callable[[Walked, float], None]

    def __init__(self, pilot: Pilot, settings: Settings, stop: threading.Event) -> None:
        self.interval = _UNASKED
        self._pilot = pilot
        self._settings = settings
        self._stop = stop
        self._projects = settings.COLLECTOR_HOME / PROJECTS
        self._aside: dict[Path, tuple[int, datetime]] = {}
        """The transcripts set aside, by their file: its size and time as
        the walk that set it aside listed it."""
        self._carries = Carries(
            settings.COLLECTOR_CARRY_TRANSCRIPTS, settings.COLLECTOR_CARRY_BYTES
        )
        self._labeller = Labeller(settings)
        self._calling = threading.RLock()
        """Held over each call to the labeller, by whichever of the walk's
        threads makes it, and over what its answer settles: each call is
        handed the index the one before it handed back, so no two are made
        at once, and none is begun in a walk once one failed
        (`_Labelling.answers`)."""
        self._declared: tuple[str, str] | None = None
        """The labeller's version and the digest of its declarations that
        Pilot was last declared the vocabularies of."""
        self._groups: dict[str, PublishedGroupSchema] = {}
        """The groups the labeller declared then, by their key."""
        self._redeclared: tuple[str, str] | None = None
        """The labeller's version and the digest of its declarations whose
        vocabularies a refusal of labels had declared again and Pilot took;
        none before one did."""
        self._refused: dict[Path, Refusal] = {}
        """The transcripts Pilot refused the labels of, by their file: what
        the labels were given under, the file as the walk listed it."""
        self._unlabelled: str | None = None
        """Why the last walk had no labeller's stamps; none where it had."""
        self._clones = Clones(settings)
        self._mirror_seconds = settings.COLLECTOR_MIRROR_SECONDS
        self._mirrored: float | None = None
        """When the last read of the clones began; none before the first."""
        self._unread: dict[str, str] = {}
        """Each Repository whose clone was not read at the last read, by its
        name: why."""
        self._classed_under: str | None = None
        """The labeller's file rules the collector last classed every File
        Pilot holds under; none after a start."""
        self._unclassable: tuple[str, str] | None = None
        """The labeller's version and file rules whose classes Pilot refused
        twice; none where it took the last."""
        self._unclassed: str | None = None
        """Why the labeller gave no classes at the last walk that asked;
        none where it gave them."""

    def run(self) -> None:
        """Walk every interval until `stop` is set."""
        while not self._stop.is_set():
            began = time.perf_counter()
            self.walk()
            self._stop.wait(max(0.0, began + self.interval - time.perf_counter()))

    def walk(self) -> Walked:
        """One walk, to its end or to where Pilot stops answering."""
        began = time.perf_counter()
        walked = Walked()
        try:
            self._walk(walked, began)
        except NotAdmitted as error:
            logger.error("The walk ended early: %s", error)
        except Unreachable as error:
            logger.warning("The walk ended early: %s", error)
        logger.log(
            logging.INFO
            if walked.published or walked.set_aside or walked.waiting
            else logging.DEBUG,
            "A walk over %d transcripts: %d published, %d of them appended, %d"
            " labels alone and %d labelled, %d set aside, %d left for the next walk,"
            " in %.1f s; %s%s",
            walked.listed,
            walked.published,
            walked.appended,
            walked.labels_alone,
            walked.labelled,
            walked.set_aside,
            walked.waiting,
            time.perf_counter() - began,
            "no labeller's stamps"
            if walked.stamps is None
            else f"the labeller {walked.stamps.version}'s stamps took"
            f" {walked.stamps.seconds:.2f} s",
            "" if walked.ended else "; Pilot was not told it ended",
        )
        return walked

    def _stamped(
        self, listed: list[Listed], inventory: InventorySchema
    ) -> Stamps | None:
        """The labeller's stamps of every transcript of `listed`, its
        vocabularies declared to Pilot first where they are other than those
        last declared; none where no labeller answers, or Pilot refuses its
        vocabularies, which is logged where the reason is new."""
        try:
            with self._calling:
                stamps = self._labeller.stamps(listed, inventory)
                if (stamps.version, stamps.declarations) != self._declared:
                    self._declare(stamps.declarations)
        except Unanswered as error:
            why = f"the labeller did not answer: {error}"
        except Refused as error:
            why = f"Pilot refused the labeller's vocabularies with {error}"
        else:
            if self._unlabelled is not None:
                logger.info("The labeller %s answers again", stamps.version)
            self._unlabelled = None
            return stamps
        if why != self._unlabelled:
            logger.warning(
                "The walk has no labeller's stamps, and publishes no label: %s",
                why,
            )
        self._unlabelled = why
        return None

    def _read_clones(self, walked: Walked) -> None:
        """Read the clone of every Repository Pilot holds and give Pilot what
        each gave, where no read was made since the collector started or
        `_mirror_seconds` have passed since the last began."""
        now = time.monotonic()
        if self._mirrored is not None and now - self._mirrored < self._mirror_seconds:
            return
        self._mirrored = now
        began = time.perf_counter()
        given = 0
        for held in self._pilot.repositories().repositories:
            if self._stop.is_set():
                return
            try:
                reads = self._clones.read(held)
            except Unread as error:
                if self._unread.get(held.name) != str(error):
                    logger.warning(
                        "The clone of the Repository %s is not read: %s",
                        held.name,
                        error,
                    )
                self._unread[held.name] = str(error)
                continue
            if self._unread.pop(held.name, None) is not None:
                logger.info("The clone of the Repository %s is read again", held.name)
            for part in reads:
                try:
                    self._pilot.read(part)
                except Refused as error:
                    logger.warning(
                        "Pilot refused the read of the Repository %s with %s",
                        held.name,
                        error,
                    )
                    break
                walked.commits += len(part.commits)
                given += 1
        logger.log(
            logging.INFO if given else logging.DEBUG,
            "The clones gave Pilot %d commits in %d calls, in %.1f s",
            walked.commits,
            given,
            time.perf_counter() - began,
        )

    def _classify(self, stamps: Stamps, walked: Walked) -> None:
        """Have the labeller class the Files Pilot holds with no class, or
        every File where the file rules of `stamps` are other than those
        every File was last classed under, and give Pilot their classes;
        none while Pilot refuses those of the labeller's version and file
        rules as they stand. Where it gives none the reason is logged where
        it differs from the last, and where Pilot refuses them it is
        logged."""
        if (stamps.version, stamps.file_rules) == self._unclassable:
            return
        every = stamps.file_rules != self._classed_under
        files = self._pilot.files(unclassed=not every).files
        if not files:
            if every:
                self._classed_under = stamps.file_rules
            return
        try:
            with self._calling:
                classed = self._labeller.classes(files)
            self._classes_given(classed, stamps)
        except Unanswered as error:
            if str(error) != self._unclassed:
                logger.warning(
                    "No File is classed in this walk: the labeller did not answer: %s",
                    error,
                )
            self._unclassed = str(error)
            return
        except Refused as error:
            self._unclassed = None
            self._unclassable = (classed.version, classed.file_rules)
            logger.warning(
                "No File is classed until the labeller's version or its file rules"
                " change: %s",
                error,
            )
            return
        if every:
            self._classed_under = classed.file_rules
        self._unclassed = None
        self._unclassable = None
        walked.classed = len(files)
        logger.info(
            "%d Files are classed under the labeller %s's file rules",
            len(files),
            classed.version,
        )

    def _classes_given(self, classed: Classed, stamps: Stamps) -> None:
        """Give Pilot the classes `classed`, the vocabularies of its version
        declared first where Pilot was last declared another's, and declared
        again and given once more where Pilot refuses them.

        Raises:
            Unanswered: The labeller gave its vocabularies no answer.
            Refused: Pilot refused the vocabularies, or the classes twice.
        """
        if self._declared is None or classed.version != self._declared[0]:
            self._declare(stamps.declarations)
        try:
            self._pilot.classify(classed.classes)
        except Refused:
            self._declare(stamps.declarations)
            self._pilot.classify(classed.classes)

    def _declare(self, declarations: str) -> None:
        """Declare the labeller's vocabularies to Pilot, and keep its
        groups, as those of the digest `declarations`.

        Raises:
            Unanswered: The labeller gave its vocabularies no answer.
            Refused: Pilot refused them.
        """
        with self._calling:
            declared = self._labeller.vocabularies()
            self._pilot.declare(declared.vocabularies)
        self._declared = (declared.vocabularies.version, declarations)
        self._groups = declared.groups
        logger.info(
            "The vocabularies of the labeller %s are declared to Pilot",
            declared.vocabularies.version,
        )

    def _labels(
        self, taken: list[tuple[Listed, Read]], labelling: _Labelling
    ) -> Labels | None:
        """The labeller's labels of the transcripts `taken` read, in one
        call, under a version Pilot was declared the vocabularies of; none
        where it gives none."""
        labels = self._label(taken, labelling)
        return None if labels is None else self._declared_for(labels, labelling)

    def _label(
        self, taken: list[tuple[Listed, Read]], labelling: _Labelling
    ) -> Labels | None:
        """The labeller's labels of the transcripts `taken` read, in one
        call; none where it labels nothing further in the walk, or gives
        none, and it then labels nothing further."""
        with self._calling:
            if not labelling.answers:
                return None
            try:
                labels = self._labeller.label(taken, labelling.inventory)
            except Unanswered as error:
                self._labels_no_further(labelling, f"it did not answer: {error}")
                return None
            if labels.cut is not None:
                self._labels_no_further(
                    labelling, f"its answer was cut short: {labels.cut}"
                )
            return labels

    def _declared_for(self, labels: Labels, labelling: _Labelling) -> Labels | None:
        """`labels`, where Pilot was last declared the vocabularies of their
        version, declared again first where it was last declared another's;
        none where that fails or the labeller declares another, and it then
        labels nothing further in the walk."""
        with self._calling:
            if self._declared is None or labels.version != self._declared[0]:
                if not self._declared_again(labelling):
                    return None
                if self._declared is None or labels.version != self._declared[0]:
                    self._labels_no_further(
                        labelling,
                        f"it labelled under {labels.version} and declares the"
                        " vocabularies of another version",
                    )
                    return None
            return labels

    def _declared_again(self, labelling: _Labelling) -> bool:
        """Declare the labeller's vocabularies to Pilot once more; false
        where that fails, and it then labels nothing further in the walk."""
        with self._calling:
            try:
                self._declare(labelling.stamps.declarations)
            except Unanswered as error:
                self._labels_no_further(
                    labelling, f"its vocabularies gave no answer: {error}"
                )
                return False
            except Refused as error:
                self._labels_no_further(
                    labelling, f"Pilot refused its vocabularies with {error}"
                )
                return False
            return True

    def _labels_no_further(self, labelling: _Labelling, why: str) -> None:
        """Have the labeller label nothing further in the walk; made under
        `_calling`."""
        labelling.answers = False
        logger.warning("The labeller labels nothing further in this walk: %s", why)

    def _publish_labelled(
        self,
        listed: Listed,
        taken: Read,
        labels: Labels | None,
        labelling: _Labelling | None,
        alone: bool,
        walked: Walked,
    ) -> bool:
        """Publish a transcript read for the labeller, with the labels
        `labels` give of it: those labels alone where `alone`, only the
        labeller making it differ, and whole where Pilot does not take them
        alone. Where they give none, or Pilot refuses them, its facts alone,
        unless it was to be its labels alone. False, with the reason logged,
        where it was read appended and is to be read and labelled whole
        instead."""
        ids = (listed.transcript.session_id, listed.transcript.agent_id)
        line = None if labels is None else labels.lines.get(ids)
        appended = taken.publication.appended is not None
        given: Labelled | None = None
        if line is not None and labels is not None:
            if appended and line.get("answer") == "whole":
                return _whole(listed, f"the labeller answered whole: {line.get('why')}")
            try:
                given = self._labelled(taken, line, labels)
            except Unanswered as error:
                logger.log(
                    logging.INFO if _grew(line) else logging.WARNING,
                    "The labeller gave the transcript %s, %s, no labels: %s",
                    listed.transcript.name,
                    listed.transcript.path,
                    error,
                )
        if given is not None and labelling is not None:
            try:
                refused, alone = self._given(listed, given.publication, alone)
                if refused is not None and self._redeclaring(labelling):
                    refused, alone = self._given(listed, given.publication, alone)
            except NotAppendable as error:
                return _whole(listed, f"Pilot refused it appended: {error}")
            if refused is None:
                self._carries.keep(
                    listed.transcript.path, taken.carried(given.checkpoint)
                )
                walked.published += 1
                walked.appended += appended
                walked.labels_alone += alone
                walked.labelled += 1
                return True
            declared = bool(labelling.redeclared) or self._redeclared == self._declared
            stamp = labelling.stamps.stamps.get(ids)
            if declared and stamp is not None:
                self._refused[listed.transcript.path] = (
                    listed.file_size,
                    listed.file_modified_at,
                    labelling.stamps.version,
                    stamp,
                )
            logger.warning(
                "Pilot refused the labels of the transcript %s, %s%s: %s",
                listed.transcript.name,
                listed.transcript.path,
                ", which are not given again until its file, the labeller's version"
                " or its stamp changes"
                if declared
                else "",
                refused,
            )
        if alone:
            walked.waiting += 1
        elif appended:
            return self._sent_appended(listed, taken, walked)
        else:
            self._send(listed, taken, walked)
        return True

    def _redeclaring(self, labelling: _Labelling) -> bool:
        """Whether a refusal of labels had the vocabularies declared again,
        and Pilot took them: once for the labeller's version and digest of
        its declarations Pilot was last declared, and in a walk where that
        failed not again."""
        if labelling.redeclared is not None or self._redeclared == self._declared:
            return False
        labelling.redeclared = self._declared_again(labelling)
        if labelling.redeclared:
            self._redeclared = self._declared
        return labelling.redeclared

    def _labelled(self, taken: Read, line: dict[str, Any], labels: Labels) -> Labelled:
        """The transcript's publication with the labels its `line` gives,
        and the checkpoint it hands back.

        Raises:
            Unanswered: The line gives it no labels the collector takes.
        """
        if line.get("answer") == "error":
            error = line.get("error")
            said = (
                f"{error.get('code')}: {error.get('detail')}"
                if isinstance(error, dict)
                else repr(error)
            )
            raise Unanswered(f"it answered an error, {said}")
        return labelled(taken, line, labels.version, self._groups)

    def _given(
        self, listed: Listed, publication: PublicationSchema, alone: bool
    ) -> tuple[Refused | None, bool]:
        """Pilot's refusal of a labelled publication of the transcript, sent
        as its labels alone where `alone`, else whole, and whole too, with
        the reason logged, where Pilot does not take its labels alone; and
        whether it was sent as its labels alone."""
        if alone:
            try:
                return self._refusal(
                    self._pilot.publish_labels, _labels_alone(publication)
                ), True
            except NotAlone as error:
                _whole(
                    listed,
                    f"Pilot refused its labels alone: {error}",
                    "its labels alone",
                )
        return self._refusal(self._pilot.publish, publication), False

    def _refusal[P: (PublicationSchema, LabelsPublicationSchema)](
        self, send: Callable[[P], None], publication: P
    ) -> Refused | None:
        """Pilot's refusal of the publication `send` makes, made without its
        `group` where Pilot refuses that alone; none where it took it."""
        try:
            try:
                send(publication)
            except NotAdoptable as error:
                logger.warning(
                    "The main thread %s is published with no group: %s",
                    publication.session_id,
                    error,
                )
                send(publication.model_copy(update={"group": None}))
        except Refused as error:
            return error
        return None

    def _publish(self, listed: Listed, walked: Walked) -> None:
        """Publish one transcript whole."""
        taken = self._read(listed, walked)
        if taken is not None:
            self._send(listed, taken, walked)

    def _read(self, listed: Listed, walked: Walked) -> Read | None:
        """The transcript read whole; none where it cannot be, which sets it
        aside, or its file is gone."""
        return self._unless_aside(listed, _read_whole(listed, self._settings), walked)

    def _unless_aside(
        self, listed: Listed, reading: Read | _Aside | None, walked: Walked
    ) -> Read | None:
        """The transcript's `reading`; none where its file is gone, or where
        it is why the transcript cannot be read, which sets it aside."""
        if isinstance(reading, _Aside):
            self._set_aside(listed, walked, reading.why)
            return None
        return reading

    def _sent_appended(self, listed: Listed, taken: Read, walked: Walked) -> bool:
        """Publish what an appended reading took of the transcript, its facts
        alone. False, with the reason logged, where Pilot refuses it."""
        try:
            self._pilot.publish(taken.publication)
        except NotAppendable as error:
            return _whole(listed, f"Pilot refused it appended: {error}")
        except Refused as error:
            return _whole(listed, f"Pilot refused it appended with {error}")
        self._carries.keep(listed.transcript.path, taken.carry)
        walked.published += 1
        walked.appended += 1
        return True

    def _send(self, listed: Listed, taken: Read, walked: Walked) -> None:
        """Publish what a whole reading took of the transcript, its facts
        alone."""
        try:
            self._pilot.publish(taken.publication)
        except Refused as error:
            self._set_aside(listed, walked, f"Pilot refused it with {error}")
            return
        self._carries.keep(listed.transcript.path, taken.carry)
        walked.published += 1

    def _set_aside(self, listed: Listed, walked: Walked, reason: str) -> None:
        self._carries.forget(listed.transcript.path)
        self._aside[listed.transcript.path] = (
            listed.file_size,
            listed.file_modified_at,
        )
        walked.set_aside += 1
        logger.warning(
            "The transcript %s, %s, is set aside until its file changes: %s",
            listed.transcript.name,
            listed.transcript.path,
            reason,
        )
