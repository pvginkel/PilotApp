/**
 * Chat's divider, at its list's right edge off a phone (F175.7), a drag line (`useDragLine`):
 * dragged, or moved by the arrow keys while it has the focus, it sets the lists' one width, the
 * project list's with Chat's, which the browser keeps (`use-list-width.ts`). While dragged it sets
 * `--tabs` on the screen's columns, which the list's width reads (chats.css), the page taking the
 * width kept once the drag ends.
 */

import { useLayoutEffect } from 'react';
import { useDragLine } from '@/hooks/use-drag-line';
import { LIST_LEAST, useListMost } from '@/hooks/use-list-width';
import { rememberInBrowser, useBrowserState } from '@/lib/browser-state';

interface ListDividerProps {
  /** The screen's columns, the list's and the conversation's, once drawn. */
  columns: HTMLElement | null;
}

export function ListDivider({ columns }: ListDividerProps) {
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

  return <div className="drag-line" aria-label="The list’s width" data-testid="chats.list.divider" {...line} />;
}
