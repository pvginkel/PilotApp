"""A view's series and its events strip (F163.3, F164.6), and its lanes
(F164.6), each a route of its own."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint
from spectree import Response as SpectreeResponse

from app.api.dashboard import (
    _by_row,
    _color,
    _detail,
    _dimension,
    _line,
    _measure,
    _window,
)
from app.dashboard.lanes import Lanes, LanesService
from app.dashboard.series import Series, SeriesService, Shift, Sighting
from app.dashboard.strip import Strip, StripService
from app.schemas.common import ApiErrorResponseSchema
from app.schemas.dashboard import (
    ByRowSchema,
    LineSchema,
    RowsDimensionSchema,
    RowsMeasureSchema,
    StateQuerySchema,
)
from app.schemas.dashboard_charts import (
    BandSchema,
    BucketSchema,
    ColoredBySchema,
    ConfigurationSchema,
    DotSchema,
    LaneEventSchema,
    LaneSchema,
    LanesResponseSchema,
    PanelSchema,
    PointSchema,
    RollSchema,
    RunColorSchema,
    RunColorValueSchema,
    RunSchema,
    SeenKindSchema,
    SeriesResponseSchema,
    ShiftSchema,
    SightingSchema,
    StripResponseSchema,
    WaitSchema,
)
from app.services.container import ServiceContainer
from app.utils.spectree_config import api

dashboard_charts_bp = Blueprint("dashboard_charts", __name__, url_prefix="/dashboard")


@dashboard_charts_bp.route("/series", methods=["GET"])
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
    query: its points along the axis, the latest of them past the answer's
    limit, each measure's value on each, with the split by the color, as a
    panel draws it — its dots, its outliers and its rolling band, the outliers
    judged among the items of one role — each point's largest value of the
    color, and the markers where a value of a marker's dimension was first
    seen or a role's configuration changed; its time as instants, with the
    zone its days are in.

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


@dashboard_charts_bp.route("/series/events", methods=["GET"])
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


@dashboard_charts_bp.route("/lanes", methods=["GET"])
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
                        next=dot.next,
                    )
                    for dot in panel.dots
                ],
                total_dots=panel.total_dots,
            )
            for panel in found.panels
        ],
        color=_color(found.color),
        colored_by=None
        if found.colored_by is None
        else ColoredBySchema(
            key=found.colored_by.key,
            label=found.colored_by.label,
            format=found.colored_by.format,
        ),
        all=LineSchema(**_line(found.all)),
        points=[
            PointSchema(
                **_by_row(point),
                color=point.color,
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
