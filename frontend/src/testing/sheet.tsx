/** What opens in its tab, or on a phone in its view, in the stage it fills under the project's head: `Opened` around whatever a test draws there, and an item's document, on a read the test builds. */

import type { ComponentProps, ReactNode } from 'react';
import { DocumentSheet } from '@/components/overlay/document-overlay';
import { DocTabContext } from '@/hooks/use-doc-tabs';
import type { ItemDocument } from '@/hooks/use-document';
import { PhoneViewContext } from '@/hooks/use-phone-tab';
import type { TimelineItem } from '@/hooks/use-timeline';
import { blockIn } from '@/testing/item-box';
import { mount } from '@/testing/mount';
import { InProject, PROJECT_ID } from '@/testing/on-timeline';
import { item } from '@/testing/timeline';
import { writes } from '@/testing/writes';

/** A document of the project's, by its item's fields, its text as written none unless given. */
export const documentOf = (over: Partial<TimelineItem>, text: string | null = null): ItemDocument => ({
  ...item({ kind: 'document', title: 'The camping trip', ...over }),
  project_id: PROJECT_ID,
  text,
});

interface OpenedProps {
  /** What the project's screens hand down around it. */
  project?: Omit<ComponentProps<typeof InProject>, 'children'>;
  /** It is a phone's view over the tabs, not a tab. */
  view?: boolean;
  /** Its tab's close, or its view's going off. */
  onClose?: () => void;
}

/** What opens, a document, an attachment or one of the project's own, in its tab or in a phone's view. */
export const Opened = ({ project, view = false, onClose = () => undefined, children }: OpenedProps & { children: ReactNode }) => (
  <InProject {...project}>
    <div className="flex h-window flex-col">
      <div className="stage">
        <PhoneViewContext value={view ? { back: onClose, under: null, scroll: 0, keep: () => undefined } : null}>
          <DocTabContext value={view ? null : { close: onClose, scroll: 0, keep: () => undefined }}>{children}</DocTabContext>
        </PhoneViewContext>
      </div>
    </div>
  </InProject>
);

interface Given extends Partial<ComponentProps<typeof DocumentSheet>>, OpenedProps {
  data: ItemDocument;
}

const sheet = ({ project, view, onClose, data, ...given }: Given) => (
  <Opened project={project} view={view} onClose={onClose}>
    <DocumentSheet
      projectId={PROJECT_ID}
      documentId={data.id}
      block={null}
      attachment={null}
      box={false}
      data={data}
      error={null}
      writes={writes()}
      {...given}
    />
  </Opened>
);

/** The document opened, by its parts. */
export async function sheetOf(given: Given, around?: Parameters<typeof mount>[1]) {
  const screen = await mount(sheet(given), around);
  return {
    screen,
    /** Draws it again, what changed over what it was given: the next read, an address. */
    redraw: (next: Partial<Given>) => screen.rerender(sheet({ ...given, ...next })),
    root: screen.getByTestId('overlay'),
    title: screen.getByTestId('overlay.title'),
    document: screen.getByTestId('overlay.document'),
    block: (id: string) => blockIn(screen.css(`[data-testid="timeline.block"][data-block-id="${id}"]`)),
    segment: (id: string) => screen.css(`[data-segment="${id}"]`),
  };
}
