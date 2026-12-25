/** A chart's legend (`lib/dashboard/legend.ts`): the color's values, each its hue, its label, its amount and its share. */

import type { LegendWords } from '@/lib/dashboard/legend';

export function Legend({ legend }: { legend: LegendWords | null }) {
  if (legend === null) return null;
  return (
    <div className="legend" data-testid="dashboard.legend">
      <span className="lbl">{legend.lead}</span>
      {legend.values.map((value) => (
        <span key={value.key} className="lg" data-testid="dashboard.legend.value">
          <span className="sw" style={{ background: value.fill }} />
          {value.label}
          <span className="amt">{value.amount}</span>
        </span>
      ))}
    </div>
  );
}
