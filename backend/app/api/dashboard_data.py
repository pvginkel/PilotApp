"""What a view shows, told in words for a data tool (F150.17, F150.20); the
master data a view's state is written from, a part at a call, for a data tool
(F150.21); things found by words, for a data tool (F150.18); and the digest of
a thing, for a data tool (F150.19), each a route of its own."""

from dataclasses import asdict
from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint
from pydantic import BaseModel
from spectree import Response as SpectreeResponse

from app.api.dashboard import _dimension
from app.dashboard.digest import Digest, DigestService
from app.dashboard.digest import capped as capped_digest
from app.dashboard.digest_figures import Against, FigureWords
from app.dashboard.digest_problems import Problems
from app.dashboard.digest_timeline import Timeline
from app.dashboard.master_data import MasterData, MasterDataService
from app.dashboard.master_data import capped as capped_data
from app.dashboard.search import Found, SearchService
from app.dashboard.search import capped as capped_found
from app.dashboard.words import WordsService, capped
from app.dashboard.words_view import ColorWords, MeasureWords, ViewInWords
from app.schemas.common import ApiErrorResponseSchema
from app.schemas.dashboard import SpanSchema
from app.schemas.dashboard_data import (
    DataDimensionSchema,
    DataFigureSchema,
    DataGrainSchema,
    DataQuickFilterSchema,
    DataQuotaWeekSchema,
    DataRatioSchema,
    DataSavedViewSchema,
    DataValueSchema,
    DefinedSchema,
    FindQuerySchema,
    FoundResponseSchema,
    FoundThingSchema,
    MasterDataQuerySchema,
    MasterDataResponseSchema,
    NamedSchema,
)
from app.schemas.dashboard_words import (
    AgainstSchema,
    AskedSchema,
    BandWordsSchema,
    BaselineSchema,
    ColorWordsSchema,
    ColorWordsValueSchema,
    DigestQuerySchema,
    DigestResponseSchema,
    FiguresSchema,
    FigureWordsSchema,
    GapSchema,
    MarkerWordsSchema,
    MeasureWordsSchema,
    NowSchema,
    OutlierSchema,
    PartSchema,
    ProblemsSchema,
    RowWordsSchema,
    RunNowSchema,
    SplitSchema,
    StepsSchema,
    TimelineSchema,
    TroubleSchema,
    ViewWordsResponseSchema,
    WordsQuerySchema,
)
from app.schemas.projects import EtaSchema
from app.services.container import ServiceContainer
from app.utils.spectree_config import api

dashboard_data_bp = Blueprint("dashboard_data", __name__, url_prefix="/dashboard")


@dashboard_data_bp.route("/master-data", methods=["GET"])
@api.validate(
    query=MasterDataQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=MasterDataResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def get_master_data(
    query: MasterDataQuerySchema,
    master_data_service: MasterDataService = Provide[
        ServiceContainer.master_data_service
    ],
) -> Any:
    """Read one part of the master data a view's state is written from, as
    a data tool reads it: the dimensions, each defined, with the kinds of
    marker; the measures, the figures with the aggregates and grains each
    takes, the aggregates, the grains and the ratios; one dimension's values
    in a view's scope, all time where no state is given, searched by words,
    each as a token; the time ranges and the quota weeks, each by the key a
    state names it by; or the saved views and the quick filters, each with
    its address. The keys narrow a part to the entries they name, and a key
    that names none is noted with the nearest; times are in the view's zone
    with their offset, as of the collector's last walk. Past its budget, 16
    KB at most, it cuts the part's lists in a fixed order and names each cut.

    Returns:
        200: The part asked for
        400: No part, or one there is not; the values with no dimension, or
            one there is not; another part narrowed as the values are; or the
            values' state has faults, every one named
        401: No one is signed in
        403: The caller lacks the editor role
        409: The values' read passed the engine's bounds (`QUERY_TIMEOUT`,
            `QUERY_TEMP_FILE_LIMIT` or `QUERY_BUSY`)
    """
    found = master_data_service.part(
        query.part,
        keys=query.keys,
        dimension=query.dimension,
        state=query.state,
        words=query.words,
    )
    return _master_data(
        capped_data(found, query.budget, lambda one: _size(_master_data(one)))
    )


@dashboard_data_bp.route("/things", methods=["GET"])
@api.validate(
    query=FindQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=FoundResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def find_things(
    query: FindQuerySchema,
    search_service: SearchService = Provide[ServiceContainer.search_service],
) -> Any:
    """Find things by words, as a data tool finds them: a project, a Session
    of Pilot's, a work item's run by its title or its number among its
    project's items, and a unit of each kind of work, by its name, its key,
    its card or its number, of one kind or one project where asked. At most
    10, those the words are whole first, each with its token, its kind, its
    name, its project, whether it runs or ended, its first and last call and
    their cost, and its page in the app; its times in the view's zone with
    their offset, as of the collector's last walk, and how many the words
    found. Past its budget, 16 KB at most, it cuts the things from the last
    and names the cut.

    Returns:
        200: The things found
        400: No words, or a kind no thing is of
        401: No one is signed in
        403: The caller lacks the editor role
        404: No project is at the project named
        409: A read passed the engine's bounds (`QUERY_TIMEOUT`,
            `QUERY_TEMP_FILE_LIMIT` or `QUERY_BUSY`)
    """
    found = search_service.find(query.words, kind=query.kind, project=query.project)
    return _found(capped_found(found, query.budget, lambda one: _size(_found(one))))


@dashboard_data_bp.route("/digest", methods=["GET"])
@api.validate(
    query=DigestQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=DigestResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def get_digest(
    query: DigestQuerySchema,
    digest_service: DigestService = Provide[ServiceContainer.digest_service],
) -> Any:
    """Read the digest of a thing of any kind, as a data tool reads it, a
    route no control of the screen calls: where it stands, running, held,
    waiting on a person or ended, since when and on what, each of its runs
    still going with its steps and the time it still takes as the app shows
    it, its last call, and when and how it ended; and its figures, cost,
    calls, its time from first call to last, held, waited on a person and
    active, its parts, cost per part, the rework share, the misses' cost and
    peak context, each against the peers of its project and of every
    project, a running thing's partial; its timeline, its parts one level
    down in the order they began with their active time, cost, round and
    outcome, and its gaps of `gap_min` minutes or more with their causes;
    and its problems, each kind of trouble against the peers' median and its
    parts far above their role's usual cost, `none` where nothing is out of
    the ordinary. Each section ends on its address, its time fixed; times in
    the view's zone with their offset, as of the collector's last walk. Past
    its budget, 16 KB at most, it cuts the timeline's parts and gaps, the
    parts far above, the asks, the runs and the figures, each from its last,
    and names each cut.

    Returns:
        200: The sections asked for, every one where none is named
        400: The thing is no thing: the error names its fault, its kind one
            no view opens on or a key no thing of it has, with the nearest
            names, and ends on a correct example
        401: No one is signed in
        403: The caller lacks the editor role
        409: A read passed the engine's bounds (`QUERY_TIMEOUT`,
            `QUERY_TEMP_FILE_LIMIT` or `QUERY_BUSY`)
    """
    found = digest_service.read(
        query.thing, sections=query.sections, gap_min=query.gap_min
    )
    return _digest(capped_digest(found, query.budget, lambda one: _size(_digest(one))))


@dashboard_data_bp.route("/words", methods=["GET"])
@api.validate(
    query=WordsQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=ViewWordsResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def get_view_in_words(
    query: WordsQuerySchema,
    words_service: WordsService = Provide[ServiceContainer.words_service],
) -> Any:
    """Tell what a view shows in words, as a data tool reads it, its rows as
    its presentation draws them, a series' points or its lanes: the view in
    one line, its scope, each measure with its definition, its total, the
    median the screen draws with what it is over and a series' band at its
    last point, the leading rows and the things asked for, each with its
    value, its multiple of the median, its rank, the view a click on it
    gives and its page in the app, the color's largest values, a series'
    markers in range, and notes on what is probably not meant; its times in
    the view's zone with their offset, as of the collector's last walk, and
    its address with its time range fixed. Past its budget, 16 KB at most,
    it cuts rows, the color's values and markers in a fixed order and names
    each cut.

    Returns:
        200: What the view shows, in words
        400: The state has faults: the error names every one, and ends on a
            correct example of each kind of part refused
        401: No one is signed in
        403: The caller lacks the editor role
        409: The view passed the engine's bounds: a statement past its
            timeout (`QUERY_TIMEOUT`), one past the database's limit on
            temporary files (`QUERY_TEMP_FILE_LIMIT`), or no slot among its
            statements at once freed in time (`QUERY_BUSY`)
    """
    found = words_service.view(query.state, things=query.things, rows=query.rows)
    return _view_in_words(
        capped(found, query.budget, lambda one: _size(_view_in_words(one)))
    )


def _size(answer: BaseModel) -> int:
    """An answer's bytes as JSON, as its cap counts them: its route returns
    it whole, which spectree sends as these bytes."""
    return len(answer.model_dump_json().encode())


def _view_in_words(found: ViewInWords) -> ViewWordsResponseSchema:
    return ViewWordsResponseSchema(
        address=found.address,
        as_of=found.as_of,
        shown=found.shown,
        presentation=found.presentation,
        scope=list(found.scope),
        window=None
        if found.window is None
        else [SpanSchema(start=start, end=end) for start, end in found.window],
        by=_dimension(found.by),
        order=found.order,
        measures=[_measure_words(measure) for measure in found.measures],
        rows=[
            RowWordsSchema(
                token=row.token,
                label=row.label,
                at=row.at,
                rank=row.rank,
                focus=row.focus,
                marked=row.marked,
                values=list(row.values),
                times=list(row.times),
                drill=row.drill,
                open=row.open,
                conversation=None
                if row.conversation is None
                else NamedSchema(
                    token=row.conversation.token, label=row.conversation.label
                ),
                starts_at=row.starts_at,
                ends_at=row.ends_at,
            )
            for row in found.rows
        ],
        total_rows=found.total_rows,
        color=_color_words(found.color),
        markers=None
        if found.markers is None
        else [
            MarkerWordsSchema(kind=marker.kind, at=marker.at, label=marker.label)
            for marker in found.markers
        ],
        notes=list(found.notes),
        cut=list(found.cut),
    )


def _measure_words(measure: MeasureWords) -> MeasureWordsSchema:
    baseline = measure.baseline
    return MeasureWordsSchema(
        key=measure.key,
        name=measure.name,
        unit=measure.unit,
        definition=measure.definition,
        total=measure.total,
        baseline=None
        if baseline is None
        else BaselineSchema(
            median=baseline.median,
            first=baseline.first,
            third=baseline.third,
            count=baseline.count,
            over=baseline.over,
        ),
        refused=measure.refused,
        stand_in=measure.stand_in,
        band=None
        if measure.band is None
        else BandWordsSchema(
            first=measure.band.first,
            median=measure.band.median,
            third=measure.band.third,
        ),
    )


def _color_words(color: ColorWords | None) -> ColorWordsSchema | None:
    return (
        None
        if color is None
        else ColorWordsSchema(
            key=color.key,
            label=color.label,
            measure=color.measure,
            values=[
                ColorWordsValueSchema(token=token, label=label, total=total)
                for token, label, total in color.values
            ],
            more=color.more,
        )
    )


def _master_data(found: MasterData) -> MasterDataResponseSchema:
    return MasterDataResponseSchema(
        part=found.part,
        as_of=found.as_of,
        dimensions=_entries(found.dimensions, DataDimensionSchema),
        markers=_entries(found.markers, DefinedSchema),
        figures=_entries(found.figures, DataFigureSchema),
        aggregates=_entries(found.aggregates, DefinedSchema),
        grains=_entries(found.grains, DataGrainSchema),
        ratios=_entries(found.ratios, DataRatioSchema),
        dimension=None if found.dimension is None else _dimension(found.dimension),
        address=found.address,
        values=_entries(found.values, DataValueSchema),
        total=found.total,
        ranges=_entries(found.ranges, DefinedSchema),
        quota_weeks=_entries(found.quota_weeks, DataQuotaWeekSchema),
        zone=found.zone,
        saved_views=_entries(found.saved_views, DataSavedViewSchema),
        quick_filters=_entries(found.quick_filters, DataQuickFilterSchema),
        notes=list(found.notes),
        cut=list(found.cut),
    )


def _found(found: Found) -> FoundResponseSchema:
    return FoundResponseSchema(
        words=found.words,
        as_of=found.as_of,
        things=[
            FoundThingSchema(
                token=one.token,
                kind=one.kind,
                kind_name=one.kind_name,
                name=one.name,
                project=None
                if one.project is None
                else NamedSchema(token=one.project.token, label=one.project.label),
                state=one.state,
                first_call=one.first_call,
                last_call=one.last_call,
                cost=one.cost,
                open=one.open,
            )
            for one in found.things
        ],
        total=found.total,
        notes=list(found.notes),
        cut=list(found.cut),
    )


def _digest(found: Digest) -> DigestResponseSchema:
    now = found.now
    figures = found.figures
    return DigestResponseSchema(
        thing=found.thing,
        kind=found.kind,
        kind_name=found.kind_name,
        name=found.name,
        project=None
        if found.project is None
        else NamedSchema(token=found.project.token, label=found.project.label),
        as_of=found.as_of,
        now=None
        if now is None
        else NowSchema(
            state=now.state,
            since=now.since,
            held=now.held,
            asks=[
                AskedSchema(document=one.document, asks=one.asks, since=one.since)
                for one in now.asks
            ],
            runs=[
                RunNowSchema(
                    token=run.token,
                    name=run.name,
                    steps=None
                    if run.steps is None
                    else StepsSchema(
                        done=run.steps.done,
                        of=run.steps.of,
                        in_progress=list(run.steps.in_progress),
                        since=run.steps.since,
                    ),
                    eta=None
                    if run.eta is None
                    else EtaSchema(line=run.eta.line, kind=run.eta.kind),
                    open=run.open,
                )
                for run in now.runs
            ],
            last_call=now.last_call,
            ended_at=now.ended_at,
            outcome=now.outcome,
            address=now.address,
        ),
        figures=None
        if figures is None
        else FiguresSchema(
            partial=figures.partial,
            figures=[_figure_words(one) for one in figures.figures],
            address=figures.address,
        ),
        timeline=None if found.timeline is None else _timeline(found.timeline),
        problems=None if found.problems is None else _problems(found.problems),
        cut=list(found.cut),
    )


def _timeline(found: Timeline) -> TimelineSchema:
    return TimelineSchema(
        parts=[
            PartSchema(
                token=one.token,
                name=one.name,
                start=one.start,
                end=one.end,
                active=one.active,
                cost=one.cost,
                round=one.round,
                outcome=one.outcome,
            )
            for one in found.parts
        ],
        gap_min=found.gap_min,
        gaps=[
            GapSchema(
                start=one.start,
                end=one.end,
                seconds=one.seconds,
                cause=one.cause,
                detail=one.detail,
                before=one.before,
            )
            for one in found.gaps
        ],
        address=found.address,
    )


def _problems(found: Problems) -> ProblemsSchema:
    return ProblemsSchema(
        none=found.none,
        over=found.over,
        troubles=[
            TroubleSchema(
                key=one.key,
                name=one.name,
                definition=one.definition,
                count=one.count,
                median=one.median,
                amount=one.amount,
                amount_median=one.amount_median,
                by=[
                    SplitSchema(
                        label=split.label, count=split.count, amount=split.amount
                    )
                    for split in one.by
                ],
            )
            for one in found.troubles
        ],
        outliers=[
            OutlierSchema(
                token=one.token,
                name=one.name,
                role=one.role,
                cost=one.cost,
                against=_against_schema(one.against),
            )
            for one in found.outliers
        ],
        more=found.more,
        address=found.address,
    )


def _figure_words(found: FigureWords) -> FigureWordsSchema:
    return FigureWordsSchema(
        key=found.key,
        name=found.name,
        unit=found.unit,
        definition=found.definition,
        value=found.value,
        project=_against(found.project),
        every=_against(found.every),
    )


def _against(found: Against | None) -> AgainstSchema | None:
    return None if found is None else _against_schema(found)


def _against_schema(found: Against) -> AgainstSchema:
    baseline = found.baseline
    return AgainstSchema(
        baseline=BaselineSchema(
            median=baseline.median,
            first=baseline.first,
            third=baseline.third,
            count=baseline.count,
            over=baseline.over,
        ),
        times=found.times,
        rank=found.rank,
        of=found.of,
    )


def _entries[Schema: BaseModel](
    entries: tuple[Any, ...] | None, schema: type[Schema]
) -> list[Schema] | None:
    """A list of the master data, each entry as its schema writes it."""
    return None if entries is None else [schema(**asdict(one)) for one in entries]
