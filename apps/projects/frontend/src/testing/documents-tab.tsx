/** The side panel's Documents tab, its lists as they come of the project's reads the test builds, in the panel's body; and a camping trip's timeline, with what is attached to its items. */

import type { Locator } from 'vitest/browser';
import { DocumentsList } from '@/components/panel/documents-list';
import { ScrollingBody } from '@/components/panel/panel';
import { documentsIn } from '@/hooks/use-panel';
import type { Attachment } from '@/hooks/use-timeline';
import { mount } from '@/testing/mount';
import { ADA, InProject } from '@/testing/on-timeline';
import { attachment, block, done, item, option, timeline } from '@/testing/timeline';

/** A time of 20 October 2026, given in Greenwich's: Amsterdam's clock is two hours on. */
const at = (time: string) => `2026-10-20T${time}:00Z`;

/** A file named `filename`, attached at `time` in the call `batch`, from a folder of its environment's. */
export const attached = (title: string, filename: string, batch: number, time = '09:00'): Attachment => ({
  ...attachment(title),
  filename,
  batch,
  copied_at: at(time),
  source: `example-1:/work/Invented/${filename}`,
});

const tent = block({ options: [option('Dome', { recommended: true }), option('Tunnel')] });

/**
 * The trip's items as they were placed: a notice, an open document, one answered in part and so
 * *Unsent*, a review and a document done; a file attached to the notice, two in one call to the
 * answered document, and one to the review.
 */
const ITEMS = [
  item({ id: 'friday', kind: 'notice', title: 'We leave on Friday', created_at: at('07:01'), attachments: [attached('The map', 'map.txt', 1, '08:11')] }),
  item({ id: 'packing', kind: 'document', title: 'Packing', created_at: at('07:02'), body: [{ type: 'block', block: tent }] }),
  item({
    id: 'tent',
    kind: 'document',
    title: 'The tent',
    created_at: at('07:03'),
    body: [{ type: 'block', block: { ...tent, answer: 'Tunnel', by: ADA, at: at('08:00') } }],
    attachments: [attached('Kit list', 'kit.md', 2, '08:12'), attached('Weights', 'weights.txt', 2, '08:12')],
  }),
  item({ id: 'campsites', kind: 'review', title: 'Campsites', created_at: at('07:04'), attachments: [attached('Site notes', 'sites.txt', 3, '08:13')] }),
  item({ id: 'route', kind: 'document', title: 'The route', created_at: at('07:05'), done: done() }),
];
export const CAMP = timeline(ITEMS);

type Read = Parameters<typeof documentsIn>;
interface Given {
  /** The two reads the tab waits on, the timeline's and the project document's: none before it landed, and its latest failure. */
  timeline?: Read[0]['data'];
  projectDocument?: Read[1]['data'];
  error?: Error;
  draft?: boolean;
}

/** The tab's body on what is read of the project. */
export function DocumentsOn({ timeline: data, projectDocument, error, draft = false }: Given) {
  const read = documentsIn({ data, error: error ?? null }, { data: projectDocument, error: null });
  return <DocumentsList draft={draft} titles={{ projectDocument: read.projectDocument, handbook: null, journal: null }} lists={read.lists} />;
}

const inPanel = (given: Given) => (
  <InProject>
    <div className="flex h-window flex-col">
      <aside className="panel" style={{ width: 420, flex: 1 }}>
        <ScrollingBody>
          <DocumentsOn {...given} />
        </ScrollingBody>
      </aside>
    </div>
  </InProject>
);

const rowIn = (root: Locator) => ({ root, title: root.getByTestId('panel.row.title'), sub: root.getByTestId('panel.row.sub') });

/** The tab by its parts, drawn again on the next read. */
export async function documentsTab(given: Given) {
  const screen = await mount(inPanel(given));
  const part = (name: string) => screen.getByTestId(`panel.${name}`);
  return {
    redraw: (next: Given) => screen.rerender(inPanel(next)),
    body: part('body'),
    find: part('documents.find'),
    /** The lists' headings. */
    headings: screen.css('h3'),
    /** The rows of either list and of the project's own documents. */
    rows: screen.css('.doc-row'),
    projectDocument: rowIn(part('project-document')),
    handbook: rowIn(part('handbook')),
    journal: rowIn(part('journal')),
    attachments: rowIn(part('attachment')),
    attachment: (id: string) => rowIn(screen.css(`[data-testid="panel.attachment"][data-attachment-id="${id}"]`)),
    batches: part('batch'),
    batch: rowIn(part('batch.head')),
    documents: rowIn(part('document')),
    document: (id: string) => rowIn(screen.css(`[data-testid="panel.document"][data-item-id="${id}"]`)),
    noAttachments: part('attachments.none'),
    noDocuments: part('timeline-documents.none'),
    none: part('documents.none'),
    failed: part('documents.failed'),
  };
}
