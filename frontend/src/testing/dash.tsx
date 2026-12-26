/** The dashboard's screen around a part of its view: the view's own boxes (view-card.tsx), its main area over its card and its chart, which the styles are keyed on. */

import type { ComponentProps } from 'react';
import { ViewFrame } from '@/components/dashboard/view-card';
import '@/components/dashboard/dashboard.css';

type Frame = ComponentProps<typeof ViewFrame>;

/** `children` in the chart's box; what else the frame takes, a table's look, the card's head or the drawer, where the test gives it. */
export function Dash({ children, ...frame }: Pick<Frame, 'children'> & Partial<Frame>) {
  return (
    <div className="h-window flex flex-col">
      <section className="dash">
        <ViewFrame table={false} changing={false} filling={false} bodyRef={null} mainRef={null} scope={null} head={null} drawer={null} {...frame}>
          {children}
        </ViewFrame>
      </section>
    </div>
  );
}
