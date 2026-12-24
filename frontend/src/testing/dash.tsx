/** The dashboard's screen around a part of its view: its main area, which scrolls, over the view's card and its chart (dashboard-screen.tsx), the markup its styles are keyed on. */

import type { ReactNode } from 'react';
import '@/components/dashboard/dashboard.css';

export function Dash({ children }: { children: ReactNode }) {
  return (
    <div className="h-window flex flex-col">
      <section className="dash">
        <div className="dash-main" data-testid="dashboard.main">
          <section className="dash-card">
            <div className="dash-chart">{children}</div>
          </section>
        </div>
      </section>
    </div>
  );
}
