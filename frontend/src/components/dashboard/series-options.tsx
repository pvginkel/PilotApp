/**
 * What a series draws, its parts of Options (F164.2; the mockup's `options.js`, `seriesPanel`): its
 * columns, its dots, the choice in effect pressed and, while it is automatic, what it chose behind a
 * circled i, its medians, its band with the band's length under it, a switch per kind of marker it has,
 * with its count, and on a line one per kind of event (`event-options.tsx`), once the events have come
 * and else what stands in their way. All but the length is of the points in view (`series-options.ts`),
 * a part none of them can draw greyed with its setting kept. Each change takes the view's entry in
 * place, and asks nothing but the length, whose band the server draws.
 */

import { useLayoutEffect, useMemo, useRef } from 'react';
import { useViewWords } from '@/hooks/use-view-words';
import { eventTurned } from '@/lib/dashboard/events';
import { drawsOf } from '@/lib/dashboard/series-draws';
import { EVENTS_FAILED, eventsOf, type SeriesEvents } from '@/lib/dashboard/series-events';
import type { Series } from '@/lib/dashboard/series-layout';
import { dotsChosen, markersOf, turnedOver, undrawable } from '@/lib/dashboard/series-options';
import { inWindow } from '@/lib/dashboard/series-window';
import type { ViewState } from '@/lib/dashboard/state';
import type { Zoom } from '@/lib/dashboard/window';
import { cn } from '@/lib/utils';
import { EventOptions } from './event-options';
import { OptionGroup, OptionInfo, OptionNote, OptionSwitch } from './options';
import { Segmented } from './segmented';

type Draw = ViewState['draw'];
type Dots = NonNullable<Draw['dots']>;

const DOTS: readonly { value: Dots; label: string; testId: string }[] = [
  { value: 'all', label: 'All', testId: 'dashboard.options.dots.all' },
  { value: 'out', label: 'The outliers', testId: 'dashboard.options.dots.out' },
  { value: 'none', label: 'None', testId: 'dashboard.options.dots.none' },
];

/** The most the fields of the band's length take: what they have room for. */
const LONGEST = 9999;

interface SeriesOptionsProps {
  state: ViewState;
  /** The series drawn, and the window it is drawn in. */
  series: Series;
  zoom: Zoom;
  /** Its events; none where its axis is no line, which has no switch for them. */
  events: SeriesEvents | null;
  /** The view moved to `state` in place of its entry. */
  onState: (state: ViewState) => void;
}

export function SeriesOptions({ state, series, zoom, events, onState }: SeriesOptionsProps) {
  const words = useViewWords();
  const view = useMemo(() => inWindow(series, zoom), [series, zoom]);
  const { draw, markers } = state;
  const why = undrawable(view, draw);
  const chosen = why.dots === null ? dotsChosen(view, draw) : null;
  const kinds = markersOf(series, view, words);
  const drawn = (change: Partial<Draw>) => onState({ ...state, draw: { ...draw, ...change } });
  return (
    <>
      <OptionSwitch label="Columns" on={draw.cols} why={why.cols} onToggle={() => drawn({ cols: !draw.cols })} testId="dashboard.options.cols" />
      <div className={cn('dash-option', why.dots !== null && 'off')} title={why.dots ?? undefined} data-testid="dashboard.options.dots">
        <span className="l">Dots</span>
        <span className="ctl">
          <Segmented<Dots>
            label="Dots"
            small
            options={DOTS}
            value={drawsOf(view, draw).dots}
            onChange={(dots) => {
              if (dots !== draw.dots) drawn({ dots });
            }}
            disabled={why.dots !== null}
          />
          {chosen !== null && (
            <OptionInfo label="What the automatic choice chose" testId="dashboard.options.dots.info">
              {chosen}
            </OptionInfo>
          )}
        </span>
      </div>
      <OptionSwitch label="Median" title="The rolling median and the peers’, dashed" on={draw.med} why={why.med} onToggle={() => drawn({ med: !draw.med })} testId="dashboard.options.med" />
      <OptionSwitch label="Band" title="The quartiles about the rolling median" on={draw.band} why={why.band} onToggle={() => drawn({ band: !draw.band })} testId="dashboard.options.band" />
      <BandLength roll={state.roll} disabled={!draw.band} onRoll={(roll) => onState({ ...state, roll })} />
      {kinds.length > 0 && (
        <OptionGroup heading="Markers">
          {kinds.map(({ key, label, line, count }) => (
            <OptionSwitch
              key={key}
              label={label}
              title={line}
              on={markers === null || markers.includes(key)}
              count={count}
              onToggle={() => onState({ ...state, markers: turnedOver(markers, key, words) })}
              testId={`dashboard.options.marker.${key}`}
            />
          ))}
        </OptionGroup>
      )}
      {events !== null && <SeriesEventOptions events={events} view={view} chosen={state.events} onChosen={(chosen) => onState({ ...state, events: chosen })} />}
    </>
  );
}

interface SeriesEventOptionsProps {
  events: SeriesEvents;
  /** The points in view. */
  view: Series;
  chosen: ViewState['events'];
  onChosen: (chosen: ViewState['events']) => void;
}

/** The events under a series, a switch per kind; or that they are on their way, failed, or are none its points can hold. */
function SeriesEventOptions({ events, view, chosen, onChosen }: SeriesEventOptionsProps) {
  const without = events === 'waiting' ? 'The events are on their way…' : events === 'failed' ? EVENTS_FAILED : events.refused;
  if (typeof events === 'string' || without !== null) {
    return (
      <OptionGroup heading="Events">
        <OptionNote>{without}</OptionNote>
      </OptionGroup>
    );
  }
  return <EventOptions kinds={eventsOf(events, view, chosen)} where="this scope" onToggle={({ key, isError }) => onChosen(eventTurned(chosen, key, isError))} />;
}

type Roll = ViewState['roll'];

/** The band's length, its two fields in a row: a number is taken as its field ends on it, by Enter, a step or by leaving it, and one that is none gives way to the view's. */
function BandLength({ roll, disabled, onRoll }: { roll: Roll; disabled: boolean; onRoll: (roll: Roll) => void }) {
  const row = useRef<HTMLDivElement>(null);
  const read = useRef<HTMLInputElement>(null);
  const before = useRef<HTMLInputElement>(null);
  const { read: reads, before: draws } = roll;
  useLayoutEffect(() => {
    read.current!.value = String(reads);
    before.current!.value = String(draws);
  }, [reads, draws]);
  // The browser's own `change`, which React's `onChange` is not: that one comes at each letter typed.
  useLayoutEffect(() => {
    const element = row.current!;
    const taken = (field: HTMLInputElement, was: number) => {
      if (field.value === '' || !field.validity.valid) field.value = String(was);
      return field.valueAsNumber;
    };
    const change = () => {
      const next = { read: taken(read.current!, reads), before: taken(before.current!, draws) };
      if (next.read !== reads || next.before !== draws) onRoll(next);
    };
    element.addEventListener('change', change);
    return () => element.removeEventListener('change', change);
  });
  const field = { type: 'number', className: 'field', min: 1, max: LONGEST, step: 1, disabled } as const;
  return (
    <div ref={row} className={cn('dash-option length', disabled && 'off')} role="group" aria-label="The band’s length" data-testid="dashboard.options.length">
      <label title="How many items the band and the rolling median read">
        Reads
        <input ref={read} {...field} data-testid="dashboard.options.length.read" />
      </label>
      <label title="How many items come before the first it draws at">
        Draws after
        <input ref={before} {...field} data-testid="dashboard.options.length.before" />
      </label>
    </div>
  );
}
