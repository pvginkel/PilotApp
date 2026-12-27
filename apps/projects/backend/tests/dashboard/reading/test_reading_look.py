"""The reader of a view's state (F154.1, F154.2): its quick filters, color,
sort, drawer, focus and look, every part read and checked against the
catalogue."""

import uuid
from dataclasses import replace
from datetime import date

import pytest

from app.dashboard.catalogue import Catalogue, Marker, QuickFilter
from app.dashboard.reading import read, read_chip, read_simple
from app.dashboard.state import (
    OTHERS,
    Draw,
    Filter,
    Focus,
    Item,
    OnItems,
    Roll,
    Selected,
    Simple,
    Sort,
    write,
)
from app.exceptions import StateRefusedException
from app.services.quota_week_service import Period
from tests.dashboard.reading.support import PROJECT, Reads, Refuses, _state

MARKERS = tuple(
    Marker(key, key, f"Where a version of {key} was first seen", key)
    for key in ("claude_code_version", "plugin_pantry_version")
)


class TestQuickFilters:
    def test_those_the_catalogue_holds_once_each_in_order(
        self, reads: Reads, held: Catalogue
    ) -> None:
        with_filters = replace(
            held,
            quick_filters=(
                QuickFilter("misses", "Cache misses", "miss:1"),
                QuickFilter("expensive", "Expensive calls", "@items,gt,1,cost.sum"),
            ),
        )

        checked = reads("b=misses,expensive,misses", with_filters)

        assert checked.state.quick_filters == ("expensive", "misses")
        assert checked.notes == ()

    def test_one_that_is_gone_is_dropped_with_a_note(
        self, reads: Reads, held: Catalogue
    ) -> None:
        with_filters = replace(
            held, quick_filters=(QuickFilter("misses", "Cache misses", "miss:1"),)
        )

        checked = reads("b=misses,missed", with_filters)

        assert checked.state.quick_filters == ("misses",)
        assert checked.notes == (
            'b=misses,missed: no quick filter has the key "missed", so it is '
            'dropped. Did you mean "misses"?',
        )

    def test_one_written_wrong_ends_on_an_example(self, refuses: Refuses) -> None:
        assert refuses("b=%zz")[1:] == [
            '- b=%zz: "%zz" holds a "%" that encodes no character. A value\'s '
            "reserved characters are percent-encoded, as in %2C for a comma.",
            "A list of quick filters reads b=<quick filter>,…, as in "
            "b=misses,outliers.",
        ]


class TestColor:
    def test_none_the_token_kinds_and_a_part_or_an_attribute(
        self, reads: Reads
    ) -> None:
        assert _state(reads, "col=none").color is None
        assert _state(reads, "col=token_kind").color == "token_kind"
        assert _state(reads, "col=event_kind").color == "event_kind"
        assert _state(reads, "col=conversation").color == "conversation"

    @pytest.mark.parametrize(
        ("written", "fault"),
        [
            (
                "col=day",
                '- col=day: "day" is no color, being a time dimension. A color is a '
                "part, an attribute, token_kind or none.",
            ),
            (
                "col=modle",
                '- col=modle: "modle" is no color. Did you mean "model"? A color is a '
                "part, an attribute, token_kind or none.",
            ),
        ],
    )
    def test_one_that_does_not_read(
        self, refuses: Refuses, written: str, fault: str
    ) -> None:
        assert refuses(written)[1] == fault


class TestSort:
    def test_the_bys_own_columns_and_a_measures(self, reads: Reads) -> None:
        assert _state(reads, "o=asc,label").sort == Sort("asc", "label")
        assert _state(
            reads, "m=cost.median.psession&o=desc,cost.median.psession"
        ).sort == (Sort("desc", "cost.median.psession"))

    def test_a_measure_spelled_otherwise_is_its_normal_form(self, reads: Reads) -> None:
        assert _state(reads, "m=cost&o=desc,cost.sum.call").sort == Sort(
            "desc", "cost.sum"
        )

    @pytest.mark.parametrize(
        ("written", "fault"),
        [
            (
                "o=desc,cost.max",
                '- o=desc,cost.max: "cost.max" is no column of the view. Its columns '
                "are label, axis, n and cost.sum.",
            ),
            (
                "o=down,label",
                '- o=down,label: "down" is no direction. A sort is asc or desc.',
            ),
            ("o=desc", "- o=desc: a sort reads <asc|desc>,<column>."),
        ],
    )
    def test_one_that_does_not_read(
        self, refuses: Refuses, written: str, fault: str
    ) -> None:
        assert refuses(written)[1] == fault


class TestDrawer:
    def test_a_call_beside_an_item_that_faulted_adds_no_fault(
        self, refuses: Refuses
    ) -> None:
        refusal = refuses("it=conversation,xyz&call=7")

        assert refusal[0] == "Cannot read the view because its state has 1 fault."
        assert refusal[1].startswith("- it=conversation,xyz: ")

    def test_its_parts(self, reads: Reads) -> None:
        state = _state(
            reads, f"d=items&sel={PROJECT}&ig=call&it=conversation,{PROJECT}&call=7"
        )

        assert (
            state.drawer,
            state.selected,
            state.item_grain,
            state.item,
            state.call,
        ) == (
            True,
            Selected(uuid.UUID(PROJECT)),
            "call",
            Item("conversation", uuid.UUID(PROJECT)),
            7,
        )

    def test_the_row_selected_is_a_value_of_what_the_view_asks_by(
        self, reads: Reads
    ) -> None:
        assert _state(reads, "sel=~").selected == Selected(None)
        assert _state(reads, "p=time,day&sel=2026-11-03").selected == Selected(
            date(2026, 11, 3)
        )
        assert _state(reads, f"by=psession&p=order&sel={PROJECT}").selected == (
            Selected(uuid.UUID(PROJECT))
        )

    def test_an_event_is_an_item_by_its_kind_and_the_id_of_its_row(
        self, reads: Reads
    ) -> None:
        state = _state(reads, "it=event,cache_miss%3A42")

        assert state.item == Item("event", "cache_miss:42")
        assert write(state).endswith("&it=event,cache_miss%3A42")

    @pytest.mark.parametrize(
        ("written", "fault"),
        [
            ("d=rows", '- d=rows: "rows" is no drawer. d takes items.'),
            ("sel=x", '- sel=x: project takes an id, a UUID, not "x".'),
            (
                "ig=calls",
                '- ig=calls: "calls" is no grain. Did you mean "call"? A grain is '
                "project, psession, pturn, sitting, conversation, call, work_unit "
                "or event.",
            ),
            ("it=conversation", "- it=conversation: an item reads <grain>,<its key>."),
            (
                "it=event,a%2Cb",
                "- it=event,a%2Cb: \"a,b\" is no event's key. An event's key reads "
                "<kind>:<id>, its kind and the event's id.",
            ),
            (
                "it=event,cache_miss%3A0",
                '- it=event,cache_miss%3A0: "cache_miss:0" is no event\'s key. An '
                "event's key reads <kind>:<id>, its kind and the event's id.",
            ),
            (
                "it=event,cache_mis%3A42",
                '- it=event,cache_mis%3A42: "cache_mis" is no kind of event. Did you '
                'mean "cache_miss"? describe_data("values", dimension="event_kind") '
                "lists the kinds.",
            ),
            (
                "it=pturn,3&call=7",
                "- call=7: a call is selected in the reader, which a conversation's "
                "item opens. call takes it=conversation,<id> beside it.",
            ),
            (
                f"it=conversation,{PROJECT}&call=x",
                '- call=x: call takes a whole number, not "x".',
            ),
        ],
    )
    def test_one_that_does_not_read(
        self, refuses: Refuses, written: str, fault: str
    ) -> None:
        assert refuses(written)[1] == fault


class TestFocus:
    @pytest.mark.parametrize("key", ["project", "psession"])
    def test_pilots_own(self, reads: Reads, key: str) -> None:
        assert _state(reads, f"f={key}:{PROJECT}").focus == Focus(
            key, uuid.UUID(PROJECT)
        )

    @pytest.mark.parametrize(
        ("written", "fault"),
        [
            (
                "f=slice:x",
                '- f=slice:x: "slice" is no focus. A focus is project or psession.',
            ),
            (
                "f=conversation:x",
                '- f=conversation:x: "conversation" is no focus. A focus is project or '
                "psession.",
            ),
            ("f=project:~", "- f=project:~: a focus names one project, never none."),
            ("f=project", "- f=project: a focus reads <dimension>:<key>."),
            ("f=project:1", '- f=project:1: project takes an id, a UUID, not "1".'),
        ],
    )
    def test_one_that_does_not_read(
        self, refuses: Refuses, written: str, fault: str
    ) -> None:
        assert refuses(written)[1] == fault


class TestLook:
    def test_relative_and_the_markers(self, reads: Reads, held: Catalogue) -> None:
        marked = replace(held, markers=MARKERS)

        assert _state(reads, "rel=1").relative
        assert not _state(reads, "rel=0").relative
        assert _state(reads, "mk=none").markers == ()
        # The mockup's key of the marker of a role's configuration.
        assert _state(reads, "mk=model").markers == ("model",)
        assert reads(
            "mk=plugin_pantry_version,claude_code_version,plugin_pantry_version",
            marked,
        ).state.markers == ("claude_code_version", "plugin_pantry_version")

    def test_a_marker_is_the_catalogues_kind_alone(
        self, held: Catalogue, weeks: list[Period]
    ) -> None:
        with pytest.raises(StateRefusedException) as refused:
            read("mk=claude_code_versoin,model", replace(held, markers=MARKERS), weeks)

        assert refused.value.message.splitlines()[1:3] == [
            '- mk=claude_code_versoin,model: "claude_code_versoin" is no kind of '
            'marker. Did you mean "claude_code_version"? A kind of marker is '
            "claude_code_version or plugin_pantry_version.",
            '- mk=claude_code_versoin,model: "model" is no kind of marker. A kind of '
            "marker is claude_code_version or plugin_pantry_version.",
        ]

    def test_what_a_series_draws(self, reads: Reads) -> None:
        assert _state(reads, "dw=band:off,dots:all,cols:on").draw == Draw(
            dots="all", band=False
        )
        assert write(_state(reads, "dw=cols:on")).endswith("col=none")

    def test_the_bands_length(self, reads: Reads) -> None:
        assert _state(reads, "roll=5,5").roll == Roll(5, 5)
        assert (
            write(_state(reads, "roll=10,15")) == "t=qw&by=project&m=cost.sum&col=none"
        )

    def test_the_values_lit_once_each_in_order(self, reads: Reads) -> None:
        assert _state(reads, "col=source&lit=work,~,%E2%80%A6,chat,work").lit == (
            OTHERS,
            "chat",
            "work",
            None,
        )
        assert _state(reads, "col=token_kind&lit=output,input").lit == (
            "input",
            "output",
        )

    def test_values_lit_beside_a_color_that_faulted_add_no_fault(
        self, refuses: Refuses
    ) -> None:
        refusal = refuses("col=dya&lit=work")

        assert refusal[0] == "Cannot read the view because its state has 1 fault."
        assert refusal[1].startswith("- col=dya: ")

    @pytest.mark.parametrize(
        ("written", "normal"),
        [
            ("col=source&lit=work,\u2026", "lit=%E2%80%A6,work"),
            ("col=token_kind&lit=input,inpu%74", "lit=input"),
        ],
    )
    def test_the_values_lit_read_back_as_written(
        self, reads: Reads, written: str, normal: str
    ) -> None:
        once = write(_state(reads, written))
        assert once.endswith(normal)
        assert write(_state(reads, once)) == once

    def test_the_events_drawn_by_their_kinds(self, reads: Reads) -> None:
        assert _state(reads, "ev=hook_error,-cache_miss").events == (
            ("cache_miss", False),
            ("hook_error", True),
        )

    def test_a_window(self, reads: Reads) -> None:
        assert _state(reads, "z=1763600000,1763686400.5").zoom == (
            1763600000.0,
            1763686400.5,
        )

    @pytest.mark.parametrize(
        ("written", "fault"),
        [
            ("rel=yes", '- rel=yes: "yes" is no switch. rel takes 1.'),
            (
                "mk=ccv",
                '- mk=ccv: "ccv" is no kind of marker. A kind of marker is model.',
            ),
            (
                "dw=dots:some",
                '- dw=dots:some: "some" is no setting of dots. dots takes all, out or none.',
            ),
            (
                "dw=med:no",
                '- dw=med:no: "no" is no setting of med. med takes on or off.',
            ),
            ("dw=line:off", '- dw=line:off: "line" is no part of what a series draws.'),
            (
                "roll=0,5",
                '- roll=0,5: "0,5" is no length of the band. It takes two whole numbers '
                "above 0, the items it reads and the items before it draws.",
            ),
            (
                "lit=work",
                "- lit=work: lit lights the color's values, and the view has no color. "
                "It takes col=<dimension> or col=token_kind beside it.",
            ),
            (
                "col=token_kind&lit=outputs",
                '- lit=outputs: "outputs" is no token kind. Did you mean "output"? A '
                "token kind is input, cache_write, cache_read or output.",
            ),
            (
                "ev=hook_errors",
                '- ev=hook_errors: "hook_errors" is no kind of event. Did you mean '
                '"hook_error"? describe_data("values", dimension="event_kind") lists '
                "the kinds.",
            ),
            (
                "z=2,1",
                '- z=2,1: "2,1" is no window. A window is two epoch seconds, the first '
                "the earlier.",
            ),
            (
                "z=nan,1",
                '- z=nan,1: "nan,1" is no window. A window is two epoch seconds, the '
                "first the earlier.",
            ),
            (
                "z=1,inf",
                '- z=1,inf: "1,inf" is no window. A window is two epoch seconds, the '
                "first the earlier.",
            ),
        ],
    )
    def test_one_that_does_not_read(
        self, refuses: Refuses, written: str, fault: str
    ) -> None:
        assert refuses(written)[1] == fault


class TestReadOne:
    def test_a_measure_of_a_figure(self, held: Catalogue, weeks: list[Period]) -> None:
        assert read_simple("cost.sum(source=chat|pilot)", held, weeks) == Simple(
            "cost", "sum", None, (Filter("source", ("chat", "pilot")),)
        )

    def test_the_built_in_ratios_sides_read(
        self, held: Catalogue, weeks: list[Period]
    ) -> None:
        for ratio in held.ratios:
            read_simple(ratio.numerator, held, weeks)
            read_simple(ratio.denominator, held, weeks)

    def test_a_chip(self, held: Catalogue, weeks: list[Period]) -> None:
        assert read_chip("@items,gt,1,cost.sum", held, weeks) == OnItems(
            "gt", 1.0, Simple("cost", "sum")
        )

    def test_one_with_a_fault_is_refused(
        self, held: Catalogue, weeks: list[Period]
    ) -> None:
        with pytest.raises(StateRefusedException) as refused:
            read_chip("miss:2", held, weeks)

        assert refused.value.message.splitlines()[1] == (
            '- c=miss:2: "2" is no value of miss. The values of miss are 1 and 0.'
        )

    def test_one_by_a_ratio_whose_key_is_gone_is_refused(
        self, held: Catalogue, weeks: list[Period]
    ) -> None:
        with pytest.raises(StateRefusedException) as refused:
            read_chip("@rows,gt,1,r:per_cal", held, weeks)

        assert refused.value.message.splitlines()[1] == (
            '- c=@rows,gt,1,r:per_cal: no ratio has the key "per_cal". Did you mean '
            '"per_call"? describe_data("measures") lists the ratios.'
        )

    def test_one_whose_threshold_is_no_finite_number_is_refused(
        self, held: Catalogue, weeks: list[Period]
    ) -> None:
        with pytest.raises(StateRefusedException) as refused:
            read_chip("@rows,gt,-inf,cost.sum", held, weeks)

        assert refused.value.message.splitlines()[1] == (
            '- c=@rows,gt,-inf,cost.sum: "-inf" is no number.'
        )
