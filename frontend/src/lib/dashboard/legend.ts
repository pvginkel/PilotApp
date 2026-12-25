/**
 * What a chart's legend says of its color (F164.4; the mockup's `rows.js` and `series.js`,
 * `legend`): the color's values, each with its amount of the first measure that stacks and its share
 * of All; in a series where none stacks and the points' dots take the color, each with its amount
 * of the measure they take it by. One for the rows and a series, whose answers name their color
 * alike. Pure, with no DOM.
 */

import { figure, percent, type Format } from './figures';
import { FOLDED, type LitValue } from './lit';
import { valueFill } from './palette';
import type { Rows } from './rows-layout';
import type { Series } from './series-layout';

type Color = NonNullable<Rows['color']>;

interface LegendValue {
  /** The value as a state's `lit=` names it. */
  value: LitValue;
  fill: string;
  label: string;
  /** Its amount and its share of the whole. */
  amount: string;
}

export interface LegendWords {
  /** What the values are of, and what their amounts are. */
  lead: string;
  /** In the color's order: a value's place here is its place among the answer's. */
  values: LegendValue[];
}

function valuesOf(color: Color, format: Format, total: number | null): LegendValue[] {
  return color.values.map((value, index) => ({
    value: value.others > 0 ? FOLDED : value.key === null ? null : String(value.key),
    fill: valueFill(value.others, index),
    label: value.label ?? String(value.key),
    amount: `${figure(format, value.total)}${total && value.total !== null ? ` · ${percent(value.total / total)}` : ''}`,
  }));
}

/** The legend of `answer`, its measures named by `names`; none where the view has no color. */
export function legendOf(answer: Rows | Series, names: readonly string[]): LegendWords | null {
  const { color } = answer;
  if (color === null) return null;
  const stacked = answer.measures.findIndex((measure) => measure.stacks);
  if (stacked >= 0) return { lead: `${color.label}, by ${names[stacked]}`, values: valuesOf(color, answer.measures[stacked].format, answer.all.values[stacked]) };
  const by = 'colored_by' in answer ? answer.colored_by : null;
  if (by === null) return { lead: `Color ${color.label}: no measure shown stacks.`, values: [] };
  const total = color.values.reduce((sum, value) => sum + (value.total ?? 0), 0);
  return { lead: `${color.label}: the dots by each point’s largest, by ${by.label}`, values: valuesOf(color, by.format, total) };
}
