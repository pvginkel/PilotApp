/**
 * The lists' divider, at the right edge of the project list's side column and of Chat's list off a
 * phone, never in the narrow width's drawer (F175.7), a drag line (`useDragLine`): dragged, or
 * moved by the arrow keys while it has the focus, it sets the lists' one width, which the browser
 * keeps (`use-list-width.ts`). While dragged it sets `--tabs` on the columns it stands between,
 * which the list's width reads (shell.css, chats.css), the page taking the width kept once the
 * drag ends.
 */

import { useLayoutEffect } from 'react';
import { useDragLine } from '@/hooks/use-drag-line';
import { LIST_LEAST, useListMost } from '@/hooks/use-list-width';
import { rememberInBrowser, useBrowserState } from '@/lib/browser-state';

interface ListDividerProps {
  /** The columns, the list's and what stands beside it, once drawn. */
  columns: HTMLElement | null;
  testId: string;
}

export function ListDivider({ columns, testId }: ListDividerProps) {
  const kept = useBrowserState().listWidth;
  const { width, dragging, line } = useDragLine({
    kept,
    least: LIST_LEAST,
    most: useListMost(),
    sizes: 'left',
    keep: (to) => rememberInBrowser({ listWidth: to }),
  });

  useLayoutEffect(() => {
    if (columns === null || !dragging) return undefined;
    columns.style.setProperty('--tabs', `${width}px`);
    return () => {
      columns.style.removeProperty('--tabs');
    };
  }, [columns, dragging, width]);

  return <div className="drag-line" aria-label="The list’s width" data-testid={testId} {...line} />;
}
