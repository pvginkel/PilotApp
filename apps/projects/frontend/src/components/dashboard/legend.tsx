/**
 * A chart's legend (`lib/dashboard/legend.ts`): the color's values, each its hue, its label, its amount
 * and its share, and each a button that lights it (F164.4; `lib/dashboard/lit.ts`): the values lit while
 * others are muted keep the look of the hover, and none is faint. While the pointer is over a label the
 * legend and the chart show what lighting its value would do, until the pointer leaves the legend, so
 * that going from one label to the next, their targets meeting, shows nothing between; after a press they
 * show what was done until it leaves the label. The chart is shown so by its own `show`, by hand: the
 * pointer over the legend renders the legend alone.
 */

import { useEffect, useState } from 'react';
import type { LegendWords } from '@/lib/dashboard/legend';
import { litDoes, litOf, pressed, shownOver, type Lit, type LitValue } from '@/lib/dashboard/lit';
import type { ViewState } from '@/lib/dashboard/state';
import { cn } from '@/lib/utils';

interface LegendProps {
  legend: LegendWords;
  /** The values lit, as the view's state has them. */
  lit: ViewState['lit'];
  /** Takes the values a press lights; none while the chart drawn is not in the view's color. */
  onLit: ((lit: ViewState['lit']) => void) | undefined;
  /** Shows the chart with `lit` of the color's `values` lit. */
  show: (values: readonly LitValue[], lit: Lit) => void;
}

export function Legend({ legend: { lead, values }, lit: held, onLit, show }: LegendProps) {
  const all = values.map(({ value }) => value);
  const lit = litOf(held, all);
  // The label the pointer went over last, until it leaves the legend; `done` once it is pressed.
  const [over, setOver] = useState<{ value: LitValue; done: boolean } | null>(null);
  const shown = over === null || over.done || !all.includes(over.value) ? lit : shownOver(lit, over.value, all);
  useEffect(() => show(all, shown));
  // One value alone has none to mute.
  const still = onLit === undefined || values.length < 2;
  return (
    <div className="legend" onMouseLeave={() => setOver(null)} data-testid="dashboard.legend">
      <span className="lbl">{lead}</span>
      {values.map(({ value, fill, label, amount }) => (
        <button
          key={value ?? ''}
          type="button"
          className={cn('lg', shown?.has(value) && 'on')}
          disabled={still}
          aria-pressed={lit !== null && lit.has(value)}
          title={still ? undefined : litDoes(lit, value)}
          onMouseEnter={() => setOver({ value, done: false })}
          onMouseLeave={() => setOver((was) => (was?.done ? null : was))}
          onClick={() => {
            const next = pressed(lit, value, all);
            onLit!(next === null ? null : [...next]);
            setOver({ value, done: true });
          }}
          data-testid="dashboard.legend.value"
        >
          <span className="sw" style={{ background: fill }} />
          {label}
          <span className="amt">{amount}</span>
        </button>
      ))}
    </div>
  );
}
