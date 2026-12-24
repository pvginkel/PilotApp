/**
 * A block's panel in its open item on the timeline, around the controls a test draws in it: the
 * markup block.tsx, which reads and writes for itself, draws around them, and their styles are
 * keyed on (timeline.css). The timeline stands as high as the window and scrolls in it.
 */

import type { ReactNode } from 'react';
import { OnTimeline } from '@/testing/on-timeline';
import { cn } from '@/lib/utils';

interface PanelProps {
  /** A one-ask item's one block. */
  solo?: boolean;
  children: ReactNode;
}

export function Panel({ solo = false, children }: PanelProps) {
  return (
    <div className="flex h-window flex-col">
      <OnTimeline>
        <article className="item open">
          <div className="item-body">
            <section className={cn('block', solo && 'solo', 'open')}>
              <div className="block-controls">{children}</div>
            </section>
          </div>
        </article>
      </OnTimeline>
    </div>
  );
}
