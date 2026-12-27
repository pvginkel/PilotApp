/**
 * The focus's ring (F164.7; `lib/dashboard/focus.ts`): at rest on what holds the focus, else there while
 * its row has the pointer or the keyboard's focus. In a chart it is a control of the row's
 * (`row-control.tsx`); in a table a button in a cell of its own (dashboard.css, `.focusbtn`).
 */

import type { MouseEvent } from 'react';
import { RING, type Ring } from '@/lib/dashboard/focus';
import { cn } from '@/lib/utils';
import { RowControl, type RowControlProps } from './row-control';

const TEST_ID = 'dashboard.focus-ring';

export function FocusRing({ ring, ...at }: { ring: Ring } & Omit<RowControlProps, 'sign' | 'on' | 'testId'>) {
  return <RowControl {...at} sign={RING} on={ring === 'rest'} testId={TEST_ID} />;
}

/** The ring in a table's row, which may take a press too. */
export function FocusButton({ ring, title, onPress }: { ring: Ring; title: string; onPress: () => void }) {
  const press = (event: MouseEvent) => {
    event.stopPropagation();
    onPress();
  };
  return (
    <button type="button" className={cn('focusbtn', ring === 'rest' && 'on')} title={title} aria-label={title} onClick={press} data-testid={TEST_ID}>
      {RING}
    </button>
  );
}
