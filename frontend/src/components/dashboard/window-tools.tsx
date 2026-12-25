/**
 * The tools of a chart's window in the card's bar, after By and the presentation (F164.5; the
 * mockup's `zoom.js`, `zoomTools`): pan left and right by half of it, zoom in and out by two about
 * its middle, Fit, the whole axis; Undo while there is a zoom to go back over, to the exact window
 * before it, a pan being none; and what is in view, cut short before the bar wraps and whole in its
 * tooltip. Those words are drawn by hand into a node rendered empty, since a gesture moves the window
 * outside React (`use-chart-window.ts`).
 */

import { ChevronLeft, ChevronRight, Expand, Minus, Plus, Undo2, type LucideIcon } from 'lucide-react';
import type { ChartWindow } from '@/hooks/use-chart-window';

interface WindowToolsProps {
  window: ChartWindow;
  /** What the whole of the axis is, for Fit. */
  whole: string;
  /** How many zooms Undo goes back over. */
  steps: number;
  onUndo: () => void;
}

export function WindowTools({ window: { panBy, scaleBy, fit, wordsIn }, whole, steps, onUndo }: WindowToolsProps) {
  return (
    <div className="dash-cardbar-part window" role="group" aria-label="Window" data-testid="dashboard.window">
      <Tool icon={ChevronLeft} title="Pan left" onClick={() => panBy(-0.5)} testId="left" />
      <Tool icon={ChevronRight} title="Pan right" onClick={() => panBy(0.5)} testId="right" />
      <Tool icon={Plus} title="Zoom in" onClick={() => scaleBy(0.5)} testId="in" />
      <Tool icon={Minus} title="Zoom out" onClick={() => scaleBy(2)} testId="out" />
      <Tool icon={Expand} title={`Fit: ${whole}`} onClick={fit} testId="fit" />
      {steps > 0 && (
        <button
          type="button"
          className="btn btn-sm"
          title={`Back to the exact window before the last zoom (${steps} ${steps === 1 ? 'step' : 'steps'}); a pan is no step`}
          onClick={onUndo}
          data-testid="dashboard.window.undo"
        >
          <Undo2 className="icon" aria-hidden="true" />
          Undo
        </button>
      )}
      <span ref={wordsIn} className="sub" data-testid="dashboard.window.words" />
    </div>
  );
}

interface ToolProps {
  icon: LucideIcon;
  title: string;
  onClick: () => void;
  testId: string;
}

/** A tool that is an icon alone, named by its tooltip. */
function Tool({ icon: Icon, title, onClick, testId }: ToolProps) {
  return (
    <button type="button" className="btn btn-sm btn-icon" title={title} aria-label={title} onClick={onClick} data-testid={`dashboard.window.${testId}`}>
      <Icon className="icon" aria-hidden="true" />
    </button>
  );
}
