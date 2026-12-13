"""The dashboard's catalogue (F154.4), what a view may name, read through
one route, a part at a call, with what the dashboard stores (F155); a view's
address (F159), its state checked and written back in its normal form; a
view's rows (F154.1), answered from the record at the query; what a view
shows, told in words for a data tool (F150.17, F150.20); the master data
a view's state is written from, a part at a call, for a data tool
(F150.21); things found by words, for a data tool (F150.18); the digest of a
thing, for a data tool (F150.19); a view's series
and its events strip (F163.3, F164.6), its lanes (F164.6), its items and a
conversation's calls (F165), and a conversation's reading in the reader
under the size rule (F154.7), each a route of its own."""

import uuid
from dataclasses import asdict
from datetime import UTC, date, datetime
from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint
from pydantic import BaseModel
from spectree import Response as SpectreeResponse
from sqlalchemy.orm import Session

from app.api.dashboard_store import (
    custom_ratio_response,
    quick_filter_response,
    saved_view_response,
)
from app.dashboard.address import AddressService, View
from app.dashboard.assembly import CatalogueService
from app.dashboard.catalogue import Catalogue, Dimension, Grain
from app.dashboard.counts import CountsService
from app.dashboard.digest import (
    Against,
    Digest,
    DigestService,
    FigureWords,
    Problems,
    Timeline,
)
from app.dashboard.digest import capped as capped_digest
from app.dashboard.items import Calls, Column, Detail, Items, ItemsService, Listed
from app.dashboard.lanes import Lanes, LanesService
from app.dashboard.master_data import MasterData, MasterDataService
from app.dashboard.master_data import capped as capped_data
from app.dashboard.planner import Window
from app.dashboard.reader import (
    Batch,
    BlockShown,
    CallBlocks,
    Head,
    Opened,
    Placed,
    ReaderService,
    Texts,
)
from app.dashboard.rows import (
    ByRow,
    Color,
    ColorValue,
    Line,
    Measure,
    Rows,
    RowsService,
)
from app.dashboard.search import Found, SearchService
from app.dashboard.search import capped as capped_found
from app.dashboard.series import Series, SeriesService, Shift, Sighting
from app.dashboard.strip import Strip, StripService
from app.dashboard.tasks import (
    AttributeCountsTask,
    CountsStarter,
    QuickFilterCountsTask,
)
from app.dashboard.words import (
    ColorWords,
    MeasureWords,
    ViewInWords,
    WordsService,
    capped,
)
from app.schemas.common import ApiErrorResponseSchema
from app.schemas.dashboard import (
    AddressQuerySchema,
    AddressResponseSchema,
    AgainstSchema,
    AggregateSchema,
    AskedSchema,
    AttributeValueSchema,
    BandSchema,
    BandWordsSchema,
    BaselineSchema,
    BucketSchema,
    ByRowSchema,
    CallEventSchema,
    CallSchema,
    CallsResponseSchema,
    CatalogueQuerySchema,
    CatalogueResponseSchema,
    ColorSchema,
    ColorValueSchema,
    ColorWordsSchema,
    ColorWordsValueSchema,
    ConfigurationSchema,
    CountsQuerySchema,
    CountsStartedSchema,
    DataDimensionSchema,
    DataFigureSchema,
    DataGrainSchema,
    DataQuickFilterSchema,
    DataQuotaWeekSchema,
    DataRatioSchema,
    DataSavedViewSchema,
    DataValueSchema,
    DefinedSchema,
    DigestQuerySchema,
    DigestResponseSchema,
    DimensionSchema,
    DotSchema,
    EventDetailSchema,
    FactSchema,
    FigureSchema,
    FiguresSchema,
    FigureWordsSchema,
    FindQuerySchema,
    FoundResponseSchema,
    FoundThingSchema,
    GapSchema,
    GrainSchema,
    ItemColumnSchema,
    ItemSchema,
    ItemsResponseSchema,
    LaneEventSchema,
    LaneSchema,
    LanesResponseSchema,
    LineSchema,
    MarkerSchema,
    MarkerWordsSchema,
    MasterDataQuerySchema,
    MasterDataResponseSchema,
    MeasureWordsSchema,
    NamedSchema,
    NowSchema,
    OpenedSchema,
    OutlierSchema,
    PanelSchema,
    PartSchema,
    PlacedBlockSchema,
    PointSchema,
    ProblemsSchema,
    QuotaWeekSchema,
    RatioSchema,
    ReaderBlockSchema,
    ReaderCallSchema,
    ReadingBlockQuerySchema,
    ReadingBlockResponseSchema,
    ReadingQuerySchema,
    ReadingResponseSchema,
    ReadingTextsResponseSchema,
    RollSchema,
    RowsDimensionSchema,
    RowsMeasureSchema,
    RowsResponseSchema,
    RowWordsSchema,
    RunColorSchema,
    RunColorValueSchema,
    RunNowSchema,
    RunSchema,
    SeenKindSchema,
    SelectedSchema,
    SeriesResponseSchema,
    ShiftSchema,
    ShownSchema,
    SightingSchema,
    SortSchema,
    SpanSchema,
    SplitSchema,
    StandInSchema,
    StateQuerySchema,
    StepsSchema,
    StripResponseSchema,
    TimelineSchema,
    TimeRangeSchema,
    TroubleSchema,
    ValueSchema,
    ValuesQuerySchema,
    ValuesResponseSchema,
    ViewWordsResponseSchema,
    WaitSchema,
    WordsQuerySchema,
)
from app.schemas.projects import EtaSchema
from app.services.base_task import BaseTask
from app.services.container import ServiceContainer
from app.services.dashboard_store_service import DashboardStoreService
from app.services.quota_week_service import Period, label, quota_weeks
from app.utils.auth import get_auth_context
from app.utils.spectree_config import api

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/dashboard")


@dashboard_bp.route("/catalogue", methods=["GET"])
@api.validate(
    query=CatalogueQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=CatalogueResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    ),
)
@inject
def get_catalogue(
    query: CatalogueQuerySchema,
    db: Session = Provide[ServiceContainer.db_session],
    catalogue_service: CatalogueService = Provide[ServiceContainer.catalogue_service],
    dashboard_store_service: DashboardStoreService = Provide[
        ServiceContainer.dashboard_store_service
    ],
) -> Any:
    """Read one part of what a view of the dashboard may name: its
    dimensions, each with its closed list of values where it has one; its
    measures, the facts, figures, aggregates, grains and ratios, built in
    and stored; its time, the ranges, the quota weeks as the record holds
    them at the call, the zone and the sitting's gap; or what it stores, the
    saved views, each with its address, the quick filters and the stored
    ratios, each with whether the catalogue offers it.

    Returns:
        200: The part asked for
        400: No part, or one the catalogue has not
        401: No one is signed in
        403: The caller lacks the editor role
    """
    catalogue = catalogue_service.catalogue(db)
    if query.part == "stored":
        return _stored(catalogue, dashboard_store_service).model_dump(mode="json")
    if query.part == "time":
        return _time(catalogue, quota_weeks(db)).model_dump(mode="json")
    part = {"dimensions": _dimensions, "measures": _measures}[query.part]
    return part(catalogue).model_dump()


@dashboard_bp.route("/master-data", methods=["GET"])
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
    ).model_dump(mode="json")


@dashboard_bp.route("/things", methods=["GET"])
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
    return _found(
        capped_found(found, query.budget, lambda one: _size(_found(one)))
    ).model_dump(mode="json")


@dashboard_bp.route("/digest", methods=["GET"])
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
    return _digest(
        capped_digest(found, query.budget, lambda one: _size(_digest(one)))
    ).model_dump(mode="json")


@dashboard_bp.route("/address", methods=["GET"])
@api.validate(
    query=AddressQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=AddressResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    ),
)
@inject
def get_address(
    query: AddressQuerySchema,
    address_service: AddressService = Provide[ServiceContainer.address_service],
) -> Any:
    """Check a view's state against the catalogue in every part and write it
    back in its normal form, the address a link carries; fill in an entry,
    its focus alone, from the record; and on request write its time range as
    it stands now.

    Returns:
        200: The view's address, its look-only parts and a note for each part
            dropped
        400: The state has faults: the error names every one, and ends on a
            correct example of each kind of part refused
        401: No one is signed in
        403: The caller lacks the editor role
    """
    found = address_service.address(query.state, fix_time=query.fix_time)
    return AddressResponseSchema(
        address=found.address, look=list(found.look), notes=list(found.notes)
    ).model_dump()


@dashboard_bp.route("/rows", methods=["GET"])
@api.validate(
    query=StateQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=RowsResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def get_rows(
    query: StateQuerySchema,
    rows_service: RowsService = Provide[ServiceContainer.rows_service],
) -> Any:
    """Answer a view's rows from the record at the query: each measure on
    every row of the By and on the All row, with the split by the color, in
    the view's sort; its time as instants, with the zone its days are in.

    Returns:
        200: The view's rows, with its address, its look-only parts and a
            note for each part dropped
        400: The state has faults: the error names every one, and ends on a
            correct example of each kind of part refused
        401: No one is signed in
        403: The caller lacks the editor role
        409: The view passed the engine's bounds: a statement past its
            timeout (`QUERY_TIMEOUT`), one past the database's limit on
            temporary files (`QUERY_TEMP_FILE_LIMIT`), or no slot among its
            statements at once freed in time (`QUERY_BUSY`)
    """
    return _rows(rows_service.rows(query.state)).model_dump(mode="json")


@dashboard_bp.route("/words", methods=["GET"])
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
    ).model_dump(mode="json")


@dashboard_bp.route("/series", methods=["GET"])
@api.validate(
    query=StateQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=SeriesResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def get_series(
    query: StateQuerySchema,
    series_service: SeriesService = Provide[ServiceContainer.series_service],
) -> Any:
    """Answer a view's series, in order or over time, from the record at the
    query: its points along the axis, each measure's value on each, with the
    split by the color, as a panel draws it — its dots, its outliers and its
    rolling band, the outliers judged among the items of one role — and the
    markers where a value of a marker's dimension was first seen or a role's
    configuration changed; its time as instants, with the zone its days are
    in.

    Returns:
        200: The view's series, with its address, its look-only parts and a
            note for each part dropped
        400: The state has faults, or is not in order or over time: the error
            names every one, and ends on a correct example of each kind of
            part refused
        401: No one is signed in
        403: The caller lacks the editor role
        409: The view passed the engine's bounds: a statement past its
            timeout (`QUERY_TIMEOUT`), one past the database's limit on
            temporary files (`QUERY_TEMP_FILE_LIMIT`), or no slot among its
            statements at once freed in time (`QUERY_BUSY`)
    """
    return _series(series_service.series(query.state)).model_dump(mode="json")


@dashboard_bp.route("/series/events", methods=["GET"])
@api.validate(
    query=StateQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=StripResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def get_series_events(
    query: StateQuerySchema,
    strip_service: StripService = Provide[ServiceContainer.strip_service],
) -> Any:
    """Answer a series' events strip from the record at the query: the
    events in each of its points, by their kind, and those that count as
    errors; asked apart from the series, so that it never holds the chart up.

    Returns:
        200: The strip, with the view's address, its look-only parts and a
            note for each part dropped
        400: The state has faults, or is not in order or over time: the error
            names every one, and ends on a correct example of each kind of
            part refused
        401: No one is signed in
        403: The caller lacks the editor role
        409: The view passed the engine's bounds: a statement past its
            timeout (`QUERY_TIMEOUT`), one past the database's limit on
            temporary files (`QUERY_TEMP_FILE_LIMIT`), or no slot among its
            statements at once freed in time (`QUERY_BUSY`)
    """
    return _strip(strip_service.strip(query.state)).model_dump(mode="json")


@dashboard_bp.route("/lanes", methods=["GET"])
@api.validate(
    query=StateQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=LanesResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def get_lanes(
    query: StateQuerySchema,
    lanes_service: LanesService = Provide[ServiceContainer.lanes_service],
) -> Any:
    """Answer a view's lanes from the record at the query: a lane per row of
    the By that holds Calls, the earliest first, with each measure on it,
    its runs of calls by the view's color or their Segment's kind, its waits
    and its events, each event with its detail, merged past a bound on how
    many the lanes carry; its time as instants, with the zone its days are
    in.

    Returns:
        200: The view's lanes, with its address, its look-only parts and a
            note for each part dropped
        400: The state has faults, or is not in lanes: the error names every
            one, and ends on a correct example of each kind of part refused
        401: No one is signed in
        403: The caller lacks the editor role
        409: The view passed the engine's bounds: a statement past its
            timeout (`QUERY_TIMEOUT`), one past the database's limit on
            temporary files (`QUERY_TEMP_FILE_LIMIT`), or no slot among its
            statements at once freed in time (`QUERY_BUSY`)
    """
    return _lanes(lanes_service.lanes(query.state)).model_dump(mode="json")


@dashboard_bp.route("/items", methods=["GET"])
@api.validate(
    query=StateQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=ItemsResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def get_items(
    query: StateQuerySchema,
    items_service: ItemsService = Provide[ServiceContainer.items_service],
) -> Any:
    """Answer a view's items from the record at the query: those of the row
    selected, else of every row, at the view's grain of items, or an opened
    item's calls, each with the columns the catalogue gives its grain, the
    earliest first; under a threshold on the By's rows those of the rows it
    keeps; its time as instants, with the zone its days are in.

    Returns:
        200: The view's items, with its address, its look-only parts and a
            note for each part dropped
        400: The state has faults: the error names every one, and ends on a
            correct example of each kind of part refused
        401: No one is signed in
        403: The caller lacks the editor role
        409: The view passed the engine's bounds: a statement past its
            timeout (`QUERY_TIMEOUT`), one past the database's limit on
            temporary files (`QUERY_TEMP_FILE_LIMIT`), or no slot among its
            statements at once freed in time (`QUERY_BUSY`)
    """
    return _items(items_service.items(query.state)).model_dump(mode="json")


@dashboard_bp.route("/conversations/<uuid:transcript_id>/calls", methods=["GET"])
@api.validate(
    query=StateQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=CallsResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def get_conversation_calls(
    transcript_id: uuid.UUID,
    query: StateQuerySchema,
    items_service: ItemsService = Provide[ServiceContainer.items_service],
) -> Any:
    """Answer a conversation's calls from the record at the query: every
    Call of the thread over all time with no chips, in its file's order,
    each with the call's columns, its events with their details and whether
    the view's window and scope hold it.

    Returns:
        200: The calls, with the view's address, its look-only parts and a
            note for each part dropped
        400: The state has faults: the error names every one, and ends on a
            correct example of each kind of part refused
        401: No one is signed in
        403: The caller lacks the editor role
        404: The record holds no such thread
        409: The read passed the engine's bounds: a statement past its
            timeout (`QUERY_TIMEOUT`), one past the database's limit on
            temporary files (`QUERY_TEMP_FILE_LIMIT`), or no slot among its
            statements at once freed in time (`QUERY_BUSY`)
    """
    return _calls(items_service.calls(query.state, transcript_id)).model_dump(
        mode="json"
    )


@dashboard_bp.route("/conversations/<uuid:transcript_id>/reading", methods=["GET"])
@api.validate(
    query=ReadingQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=ReadingResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def get_conversation_reading(
    transcript_id: uuid.UUID,
    query: ReadingQuerySchema,
    reader_service: ReaderService = Provide[ServiceContainer.reader_service],
) -> Any:
    """Answer a batch of a conversation's calls with their blocks, from its
    reading as the collector serves it now: 200 calls of those a
    conversation's calls answer, in their order, the batch holding the call
    the state selects where none is asked; each of a block's texts cut to its
    first 1,500 characters, a cut block with its full length. The head says
    whether the reading was served, the transcript is gone or the read was
    refused, with why; the batches in the order to take them; whether the
    reader stopped at 2,000 calls; and whether the full texts come in one
    answer.

    Returns:
        200: The batch, with the view's address, its look-only parts and a
            note for each part dropped
        400: The state has faults: the error names every one, and ends on a
            correct example of each kind of part refused
        401: No one is signed in
        403: The caller lacks the editor role
        404: The record holds no such thread
        409: The read passed the engine's bounds: a statement past its
            timeout (`QUERY_TIMEOUT`), one past the database's limit on
            temporary files (`QUERY_TEMP_FILE_LIMIT`), or no slot among its
            statements at once freed in time (`QUERY_BUSY`)
    """
    found = reader_service.batch(query.state, transcript_id, query.batch)
    return _reading(found).model_dump(mode="json")


@dashboard_bp.route(
    "/conversations/<uuid:transcript_id>/reading/texts", methods=["GET"]
)
@api.validate(
    query=StateQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=ReadingTextsResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def get_conversation_texts(
    transcript_id: uuid.UUID,
    query: StateQuerySchema,
    reader_service: ReaderService = Provide[ServiceContainer.reader_service],
) -> Any:
    """Answer every block of a conversation that a batch cuts, whole, in one
    answer, where its full texts add up to 2,000,000 characters or less;
    none where they add up to more, a block's whole coming as it opens.

    Returns:
        200: The blocks whole, with the view's address, its look-only parts
            and a note for each part dropped
        400: The state has faults: the error names every one, and ends on a
            correct example of each kind of part refused
        401: No one is signed in
        403: The caller lacks the editor role
        404: The record holds no such thread
        409: The read passed the engine's bounds: a statement past its
            timeout (`QUERY_TIMEOUT`), one past the database's limit on
            temporary files (`QUERY_TEMP_FILE_LIMIT`), or no slot among its
            statements at once freed in time (`QUERY_BUSY`)
    """
    found = reader_service.texts(query.state, transcript_id)
    return _texts(found).model_dump(mode="json")


@dashboard_bp.route(
    "/conversations/<uuid:transcript_id>/reading/block", methods=["GET"]
)
@api.validate(
    query=ReadingBlockQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=ReadingBlockResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def get_conversation_block(
    transcript_id: uuid.UUID,
    query: ReadingBlockQuerySchema,
    reader_service: ReaderService = Provide[ServiceContainer.reader_service],
) -> Any:
    """Answer one block of a conversation whole, as it opens, by its call,
    its part and its place in it.

    Returns:
        200: The block whole, with the view's address, its look-only parts
            and a note for each part dropped
        400: The state has faults: the error names every one, and ends on a
            correct example of each kind of part refused
        401: No one is signed in
        403: The caller lacks the editor role
        404: The record holds no such thread, or its reading no such block
            on a call the reader holds
        409: The read passed the engine's bounds: a statement past its
            timeout (`QUERY_TIMEOUT`), one past the database's limit on
            temporary files (`QUERY_TEMP_FILE_LIMIT`), or no slot among its
            statements at once freed in time (`QUERY_BUSY`)
    """
    found = reader_service.block(
        query.state, transcript_id, query.call, query.part, query.index
    )
    return _opened(found).model_dump(mode="json")


@dashboard_bp.route("/counts/attributes", methods=["POST"])
@api.validate(
    query=CountsQuerySchema,
    resp=SpectreeResponse(
        HTTP_202=CountsStartedSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def start_attribute_counts(
    query: CountsQuerySchema,
    address_service: AddressService = Provide[ServiceContainer.address_service],
    task: AttributeCountsTask = Provide[ServiceContainer.attribute_counts_task],
    counts_starter: CountsStarter = Provide[ServiceContainer.counts_starter],
) -> Any:
    """Start By's counts of a view, asked when By's panel opens: each
    dimension's count of values in the view's scope, under every chip, its
    own included, and before a threshold on the By's rows or the outlier
    rows' chip. The task's events go over the stream to the caller alone:
    each statement's counts as a progress update as they are counted, its
    `data` an `AttributeCountsSchema`, then every dimension's as its result.
    The task stops once cancelled, or once the stream it was asked on ends.

    Returns:
        202: The task started, with the view's address, its look-only parts
            and a note for each part dropped
        400: The state has faults: the error names every one, and ends on a
            correct example of each kind of part refused
        401: No one is signed in
        403: The caller lacks the editor role
        409: An entry's read passed the engine's bounds (`QUERY_TIMEOUT`,
            `QUERY_TEMP_FILE_LIMIT` or `QUERY_BUSY`), or this process holds
            no stream under `request_id` (`NOT_CONNECTED`)
    """
    return _started(counts_starter, task, query, address_service.view(query.state))


@dashboard_bp.route("/counts/quick-filters", methods=["POST"])
@api.validate(
    query=CountsQuerySchema,
    resp=SpectreeResponse(
        HTTP_202=CountsStartedSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def start_quick_filter_counts(
    query: CountsQuerySchema,
    address_service: AddressService = Provide[ServiceContainer.address_service],
    task: QuickFilterCountsTask = Provide[ServiceContainer.quick_filter_counts_task],
    counts_starter: CountsStarter = Provide[ServiceContainer.counts_starter],
) -> Any:
    """Start the quick filters' counts and amounts of a view, asked with the
    view: each quick filter's count and its figure's sum over what it keeps,
    in the view's scope and under the quick filters that are on. The task's
    result, a `QuickFilterCountsSchema`, goes over the stream to the caller
    alone. The task stops once cancelled, or once the stream it was asked on
    ends.

    Returns:
        202: The task started, with the view's address, its look-only parts
            and a note for each part dropped
        400: The state has faults: the error names every one, and ends on a
            correct example of each kind of part refused
        401: No one is signed in
        403: The caller lacks the editor role
        409: An entry's read passed the engine's bounds (`QUERY_TIMEOUT`,
            `QUERY_TEMP_FILE_LIMIT` or `QUERY_BUSY`), or this process holds
            no stream under `request_id` (`NOT_CONNECTED`)
    """
    return _started(counts_starter, task, query, address_service.view(query.state))


@dashboard_bp.route("/values", methods=["GET"])
@api.validate(
    query=ValuesQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=ValuesResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def get_values(
    query: ValuesQuerySchema,
    counts_service: CountsService = Provide[ServiceContainer.counts_service],
) -> Any:
    """Answer one attribute's values for a filter's pane, at once: in the
    view's scope without the attribute's own chips, so that its other
    values show, each with its rows and their cost, those whose label or
    key holds the words searched.

    Returns:
        200: The values, with the view's address, its look-only parts and a
            note for each part dropped
        400: The state has faults, every one named, or the catalogue has no
            such dimension
        401: No one is signed in
        403: The caller lacks the editor role
        409: The read passed the engine's bounds (`QUERY_TIMEOUT`,
            `QUERY_TEMP_FILE_LIMIT` or `QUERY_BUSY`)
    """
    found = counts_service.values(query.state, query.dimension, query.search)
    return ValuesResponseSchema(
        address=found.address.address,
        look=list(found.address.look),
        notes=list(found.address.notes),
        zone=found.zone,
        dimension=RowsDimensionSchema(
            key=found.dimension.key,
            label=found.dimension.label,
            group=found.dimension.group,
        ),
        values=[
            AttributeValueSchema(
                key=value.key, label=value.label, count=value.count, cost=value.cost
            )
            for value in found.values
        ],
        total=found.total,
    ).model_dump(mode="json")


def _started(
    counts_starter: CountsStarter,
    task: BaseTask,
    query: CountsQuerySchema,
    view: View,
) -> Any:
    """The task started on the view as it stands now, for the caller, on
    the stream the query names."""
    auth_context = get_auth_context()
    started = counts_starter.start(
        task,
        None if auth_context is None else auth_context.subject,
        query.request_id,
        view=view,
        now=datetime.now(UTC),
    )
    return (
        CountsStartedSchema(
            task_id=started.task_id,
            status=started.status,
            address=view.address.address,
            look=list(view.address.look),
            notes=list(view.address.notes),
        ).model_dump(mode="json"),
        202,
    )


def _rows(found: Rows) -> RowsResponseSchema:
    return RowsResponseSchema(
        address=found.address.address,
        look=list(found.address.look),
        notes=list(found.address.notes),
        zone=found.zone,
        window=_window(found.window),
        by=RowsDimensionSchema(
            key=found.by.key, label=found.by.label, group=found.by.group
        ),
        measures=[RowsMeasureSchema(**_measure(measure)) for measure in found.measures],
        color=_color(found.color),
        all=LineSchema(**_line(found.all)),
        rows=[ByRowSchema(**_by_row(row)) for row in found.rows],
        total_rows=found.total_rows,
        sort=SortSchema(direction=found.sort.direction, column=found.sort.column),
    )


def _size(answer: BaseModel) -> int:
    """An answer's bytes as JSON, as its cap counts them."""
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


def _series(found: Series) -> SeriesResponseSchema:
    return SeriesResponseSchema(
        address=found.address.address,
        look=list(found.address.look),
        notes=list(found.address.notes),
        zone=found.zone,
        window=_window(found.window),
        presentation=found.presentation,
        by=RowsDimensionSchema(
            key=found.by.key, label=found.by.label, group=found.by.group
        ),
        roll=RollSchema(read=found.roll.read, before=found.roll.before),
        measures=[
            PanelSchema(
                **_measure(panel.measure),
                kind=panel.kind,
                outliers=list(panel.outliers),
                band=None
                if panel.band is None
                else [
                    None
                    if band is None
                    else BandSchema(
                        first=band.first, median=band.median, third=band.third
                    )
                    for band in panel.band
                ],
                before=panel.before,
                dots=None
                if panel.dots is None
                else [
                    DotSchema(
                        point=dot.point,
                        key=dot.key,
                        label=dot.label,
                        value=dot.value,
                        at=dot.at,
                        focus=dot.focus,
                    )
                    for dot in panel.dots
                ],
                cut=panel.cut,
            )
            for panel in found.panels
        ],
        color=_color(found.color),
        all=LineSchema(**_line(found.all)),
        points=[
            PointSchema(
                **_by_row(point),
                axis=point.axis,
                starts_at=point.starts_at,
                ends_at=point.ends_at,
            )
            for point in found.points
        ],
        total_points=found.total_points,
        off_axis=None
        if found.off_axis is None
        else ByRowSchema(**_by_row(found.off_axis)),
        markers=[_marker(marker) for marker in found.markers],
    )


def _marker(marker: Sighting | Shift) -> SightingSchema | ShiftSchema:
    if isinstance(marker, Shift):
        return ShiftSchema(
            kind=marker.kind,
            role=marker.role,
            value=ConfigurationSchema(
                model=marker.value.model, effort=marker.value.effort
            ),
            before=ConfigurationSchema(
                model=marker.before.model, effort=marker.before.effort
            ),
            at=marker.at,
        )
    return SightingSchema(
        kind=marker.kind, value=marker.value, before=marker.before, at=marker.at
    )


def _strip(found: Strip) -> StripResponseSchema:
    return StripResponseSchema(
        address=found.address.address,
        look=list(found.address.look),
        notes=list(found.address.notes),
        zone=found.zone,
        window=_window(found.window),
        by=RowsDimensionSchema(
            key=found.by.key, label=found.by.label, group=found.by.group
        ),
        kinds=[
            SeenKindSchema(
                key=kind.key, label=kind.label, is_error=kind.is_error, total=kind.total
            )
            for kind in found.kinds
        ],
        buckets=[
            BucketSchema(
                key=bucket.key, counts=list(bucket.counts), errors=bucket.errors
            )
            for bucket in found.buckets
        ],
        refused=found.refused,
    )


def _lanes(found: Lanes) -> LanesResponseSchema:
    return LanesResponseSchema(
        address=found.address.address,
        look=list(found.address.look),
        notes=list(found.address.notes),
        zone=found.zone,
        window=_window(found.window),
        by=_dimension(found.by),
        measures=[RowsMeasureSchema(**_measure(measure)) for measure in found.measures],
        color=_color(found.color),
        all=LineSchema(**_line(found.all)),
        lanes=[
            LaneSchema(
                **_by_row(lane),
                starts_at=lane.starts_at,
                ends_at=lane.ends_at,
                runs=[
                    RunSchema(
                        starts_at=run.starts_at,
                        ends_at=run.ends_at,
                        color=run.color,
                        conversation=run.conversation,
                        n=run.n,
                        cost=run.cost,
                    )
                    for run in lane.runs
                ],
                waits=[
                    WaitSchema(
                        starts_at=wait.starts_at,
                        ends_at=wait.ends_at,
                        conversation=wait.conversation,
                        call=wait.call,
                        past_ttl=wait.past_ttl,
                        n=wait.n,
                    )
                    for wait in lane.waits
                ],
                events=[
                    LaneEventSchema(
                        at=event.at,
                        kind=event.kind,
                        is_error=event.is_error,
                        key=event.key,
                        conversation=event.conversation,
                        call=event.call,
                        cost=event.cost,
                        detail=_detail(event.detail),
                        n=event.n,
                    )
                    for event in lane.events
                ],
            )
            for lane in found.lanes
        ],
        run_color=RunColorSchema(
            key=found.run_color.key,
            label=found.run_color.label,
            values=[
                RunColorValueSchema(
                    key=value.key,
                    label=value.label,
                    total=value.total,
                    others=value.others,
                )
                for value in found.run_color.values
            ],
        ),
        total_lanes=found.total_lanes,
        starts_at=found.starts_at,
        ends_at=found.ends_at,
        weeks=list(found.weeks),
        kinds=[
            SeenKindSchema(
                key=kind.key, label=kind.label, is_error=kind.is_error, total=kind.total
            )
            for kind in found.kinds
        ],
        wait_seconds=found.wait_seconds,
        resolution=found.resolution,
    )


def _items(found: Items) -> ItemsResponseSchema:
    return ItemsResponseSchema(
        address=found.address.address,
        look=list(found.address.look),
        notes=list(found.address.notes),
        zone=found.zone,
        window=_window(found.window),
        grain=_grain(found.grain),
        by=_dimension(found.by),
        selected=None
        if found.selected is None
        else SelectedSchema(key=found.selected.value),
        opened=None
        if found.opened is None
        else OpenedSchema(grain=found.opened.grain, key=found.opened.key),
        figures=_columns(found.figures),
        shows=[_dimension(dimension) for dimension in found.shows],
        items=[ItemSchema(**_item(item)) for item in found.items],
        total=found.total,
    )


def _calls(found: Calls) -> CallsResponseSchema:
    return CallsResponseSchema(
        address=found.address.address,
        look=list(found.address.look),
        notes=list(found.address.notes),
        zone=found.zone,
        window=_window(found.window),
        conversation=found.conversation,
        figures=_columns(found.figures),
        shows=[_dimension(dimension) for dimension in found.shows],
        calls=[
            CallSchema(
                **_item(call),
                position=call.position,
                in_scope=call.in_scope,
                events=[
                    CallEventSchema(
                        key=event.key,
                        kind=event.kind,
                        label=event.label,
                        is_error=event.is_error,
                        at=event.at,
                        detail=EventDetailSchema(**_detail_fields(event.detail)),
                    )
                    for event in call.events
                ],
            )
            for call in found.calls
        ],
        total=found.total,
    )


def _head(head: Head) -> dict[str, Any]:
    return {
        "address": head.address.address,
        "look": list(head.address.look),
        "notes": list(head.address.notes),
        "conversation": head.conversation,
        "status": head.status,
        "why": head.why,
        "total": head.total,
        "held": head.held,
        "stopped": head.stopped,
        "batches": list(head.batches),
        "characters": head.characters,
        "whole": head.whole,
    }


def _reading(found: Batch) -> ReadingResponseSchema:
    return ReadingResponseSchema(
        **_head(found.head),
        batch=found.batch,
        calls=[_reader_call(call) for call in found.calls],
    )


def _reader_call(call: CallBlocks) -> ReaderCallSchema:
    return ReaderCallSchema(
        call=call.call,
        held=call.held,
        received=[_shown(block) for block in call.received],
        sent=[_shown(block) for block in call.sent],
        after=[_shown(block) for block in call.after],
    )


def _shown(shown: BlockShown) -> ReaderBlockSchema:
    return ReaderBlockSchema(block=shown.block, length=shown.length)


def _placed(placed: Placed) -> PlacedBlockSchema:
    return PlacedBlockSchema(
        call=placed.call, part=placed.part, index=placed.index, block=placed.block
    )


def _texts(found: Texts) -> ReadingTextsResponseSchema:
    return ReadingTextsResponseSchema(
        **_head(found.head), texts=[_placed(placed) for placed in found.texts]
    )


def _opened(found: Opened) -> ReadingBlockResponseSchema:
    return ReadingBlockResponseSchema(
        **_head(found.head),
        block=None if found.block is None else _placed(found.block),
    )


def _item(item: Listed) -> dict[str, Any]:
    return {
        "key": item.key,
        "label": item.label,
        "first": item.first,
        "last": item.last,
        "values": list(item.values),
        "kinds": [None if one is None else list(one) for one in item.kinds],
        "shown": [ShownSchema(key=one.key, label=one.label) for one in item.shown],
        "focus": item.focus,
        "conversation": item.conversation,
        "session": item.session,
        "turn_seq": item.turn_seq,
        "call": item.call,
        "detail": _detail(item.detail),
    }


def _columns(columns: tuple[Column, ...]) -> list[ItemColumnSchema]:
    return [
        ItemColumnSchema(
            key=column.key,
            label=column.label,
            format=column.format,
            kinds=None if column.kinds is None else list(column.kinds),
        )
        for column in columns
    ]


def _detail(detail: Detail | None) -> EventDetailSchema | None:
    return None if detail is None else EventDetailSchema(**_detail_fields(detail))


def _detail_fields(detail: Detail) -> dict[str, Any]:
    return {
        "qualifier": detail.qualifier,
        "tool": detail.tool,
        "characters": detail.characters,
        "denial": detail.denial,
        "command": detail.command,
        "trigger": detail.trigger,
        "model": detail.model,
    }


def _dimension(dimension: Dimension) -> RowsDimensionSchema:
    return RowsDimensionSchema(
        key=dimension.key, label=dimension.label, group=dimension.group
    )


def _grain(grain: Grain) -> GrainSchema:
    return GrainSchema(
        key=grain.key,
        one=grain.one,
        many=grain.many,
        figures=list(grain.figures),
        shows=list(grain.shows),
    )


def _window(window: Window) -> list[SpanSchema] | None:
    return (
        None
        if window is None
        else [SpanSchema(start=start, end=end) for start, end in window]
    )


def _measure(measure: Measure) -> dict[str, Any]:
    return {
        "key": measure.key,
        "label": measure.label,
        "format": measure.format,
        "aggregate": measure.aggregate,
        "grain": measure.grain,
        "stacks": measure.stacks,
        "refused": measure.refused,
        "stand_in": None
        if measure.stand_in is None
        else StandInSchema(key=measure.stand_in.key, label=measure.stand_in.label),
        "median": None if measure.baseline is None else measure.baseline.median,
        "over": None if measure.baseline is None else measure.baseline.over,
    }


def _color(color: Color | None) -> ColorSchema | None:
    return (
        None
        if color is None
        else ColorSchema(
            key=color.key,
            label=color.label,
            values=[_color_value(value) for value in color.values],
        )
    )


def _by_row(row: ByRow) -> dict[str, Any]:
    return {
        **_line(row),
        "key": row.key,
        "label": row.label,
        "at": row.at,
        "focus": row.focus,
        "marked": row.marked,
    }


def _color_value(value: ColorValue) -> ColorValueSchema:
    return ColorValueSchema(
        key=value.key, label=value.label, total=value.total, others=value.others
    )


def _line(line: Line) -> dict[str, Any]:
    return {
        "values": list(line.values),
        "n": list(line.n),
        "split": None
        if line.split is None
        else [None if one is None else list(one) for one in line.split],
        "marks": None if line.marks is None else list(line.marks),
    }


def _dimensions(catalogue: Catalogue) -> CatalogueResponseSchema:
    return CatalogueResponseSchema(
        part="dimensions",
        dimensions=[
            DimensionSchema(
                key=dimension.key,
                label=dimension.label,
                group=dimension.group,
                line=dimension.line,
                null=dimension.null,
                facts=list(catalogue.offered(dimension.key)),
                values=(
                    None
                    if dimension.values is None
                    else [
                        ValueSchema(
                            code=value.code,
                            name=value.name,
                            line=value.line,
                            position=value.position,
                            is_error=value.is_error,
                        )
                        for value in dimension.values
                    ]
                ),
                one=dimension.one,
                many=dimension.many,
                next=dimension.next,
                next_null=dimension.next_null,
                base=dimension.base,
                focus=dimension.focus,
                unit=dimension.unit,
            )
            for dimension in catalogue.dimensions
        ],
        markers=[
            MarkerSchema(
                key=marker.key,
                label=marker.label,
                line=marker.line,
                dimension=marker.dimension,
            )
            for marker in catalogue.markers
        ],
    )


def _measures(catalogue: Catalogue) -> CatalogueResponseSchema:
    return CatalogueResponseSchema(
        part="measures",
        facts=[
            FactSchema(
                key=fact.key,
                label=fact.label,
                counts=fact.counts,
                grain=fact.part or fact.key,
            )
            for fact in catalogue.facts
        ],
        figures=[
            FigureSchema(
                key=figure.key,
                label=figure.label,
                fact=figure.fact,
                line=figure.line,
                format=figure.format,
                aggregate=figure.aggregate,
                aggregates=list(catalogue.aggregates_of(figure)),
                token_kinds=None if figure.kinds is None else list(figure.kinds),
                stacks=figure.stacks,
            )
            for figure in catalogue.figures
        ],
        aggregates=[
            AggregateSchema(
                key=aggregate.key, label=aggregate.label, line=aggregate.line
            )
            for aggregate in catalogue.aggregates
        ],
        grains=[
            GrainSchema(
                key=grain.key,
                one=grain.one,
                many=grain.many,
                figures=list(grain.figures),
                shows=list(grain.shows),
            )
            for grain in catalogue.grains
        ],
        ratios=[
            RatioSchema(
                key=ratio.key,
                label=ratio.label,
                line=ratio.line,
                format=ratio.format,
                numerator=ratio.numerator,
                denominator=ratio.denominator,
                origin=ratio.origin,
            )
            for ratio in catalogue.ratios
        ],
    )


def _time(catalogue: Catalogue, weeks: tuple[Period, ...]) -> CatalogueResponseSchema:
    return CatalogueResponseSchema(
        part="time",
        ranges=[
            TimeRangeSchema(key=range_.key, label=range_.label, line=range_.line)
            for range_ in catalogue.ranges
        ],
        quota_weeks=[
            _quota_week(week, running=index == 0)
            for index, week in enumerate(reversed(weeks))
        ],
        zone=catalogue.zone,
        sitting_gap_seconds=catalogue.sitting_gap.total_seconds(),
    )


def _quota_week(week: Period, *, running: bool) -> QuotaWeekSchema:
    labelled = label(week.starts_at, week.ends_at)
    if isinstance(labelled, date):
        year, number, starts_on = None, None, labelled
    else:
        (year, number), starts_on = labelled, None
    return QuotaWeekSchema(
        starts_at=week.starts_at,
        ends_at=week.ends_at,
        year=year,
        week=number,
        starts_on=starts_on,
        running=running,
    )


def _stored(
    catalogue: Catalogue, dashboard_store_service: DashboardStoreService
) -> CatalogueResponseSchema:
    quick_filters = {quick_filter.key for quick_filter in catalogue.quick_filters}
    ratios = {ratio.key for ratio in catalogue.ratios if ratio.origin is not None}
    return CatalogueResponseSchema(
        part="stored",
        saved_views=[
            saved_view_response(view) for view in dashboard_store_service.saved_views()
        ],
        quick_filters=[
            quick_filter_response(row, offered=row.code in quick_filters)
            for row in dashboard_store_service.quick_filters()
        ],
        custom_ratios=[
            custom_ratio_response(row, offered=row.key in ratios)
            for row in dashboard_store_service.custom_ratios()
        ],
    )
