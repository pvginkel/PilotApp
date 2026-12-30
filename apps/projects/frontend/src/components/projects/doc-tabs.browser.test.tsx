/**
 * The desktop's tab line (F28.8, F97) on a project's page as the project's route has it: the
 * documents open in their order, the timeline before them, one already open its one tab; what
 * closing a tab shows, by its cross, the middle button and *Close all*; the line under the head on
 * its tint, what the tab showing shows in the timeline's place, and the line scrolling where its tabs
 * do not fit, in a page that is hidden as that is shown; a draft's first tab its Chat; a line the browser kept by its tabs' addresses (P-261);
 * and where the focus goes as a tab opens, shows and closes. That each kind of tab has its title as
 * the app reads it, that the bar holds an item's link while its document's tab shows, and what a
 * reload and a project's row bring back are tests/projects/doc-tabs.spec.ts's.
 */

import { useState } from 'react';
import { useLocation } from '@tanstack/react-router';
import { FileText } from 'lucide-react';
import { describe, expect, test } from 'vitest';
import { userEvent, type Locator } from 'vitest/browser';
import { DocumentSheet } from '@/components/overlay/document-overlay';
import { DocumentsList } from '@/components/panel/documents-list';
import { PanelDivider } from '@/components/panel/panel-divider';
import { PanelFrame, ScrollingBody } from '@/components/panel/panel';
import { DocTabLine, TabFace } from '@/components/projects/doc-tabs';
import { ProjectFrame } from '@/components/projects/project-frame';
import { ProjectHeadFrame } from '@/components/projects/project-head';
import { Feed } from '@/components/timeline/timeline';
import { DocTabContext, TabMovesContext, TIMELINE, useDocTabs, type TabLine } from '@/hooks/use-doc-tabs';
import type { ItemDocument } from '@/hooks/use-document';
import { ShownProjectContext } from '@/hooks/use-project-address';
import { titleOf } from '@/hooks/use-timeline';
import { loadLines, rememberInBrowser, type DocTab } from '@/lib/browser-state';
import { boxOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { PITCH, TENT, trip, VAN } from '@/testing/document';
import { held } from 'pilot-ui/testing/held';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { mount } from '@/testing/mount';
import { ADA, AT_PROJECT, InProject, PROJECT_ID } from '@/testing/on-timeline';
import { own } from '@/testing/own';
import { projectHead } from '@/testing/project';
import { documentOf } from '@/testing/sheet';
import { done, prose, timeline } from '@/testing/timeline';
import { writes } from '@/testing/writes';

/** A document done on the timeline, whose line has its Open. */
const document = (id: string, title: string): ItemDocument =>
  documentOf({ id, title, body: [prose('We leave on Friday.')], done: done({ cause: 'marked' }) });
const TRIP = document('trip', 'The trip');
const ROUTE = document('route', 'The route');

const addressOf = (id: string) => `${AT_PROJECT}/documents/${id}`;
const read = () => Promise.resolve();
const tabOf = (id: string): DocTab => ({ key: `document ${id}`, kind: 'document', id, path: `documents/${id}` });

interface PageProps {
  /** The project's id, which its line is kept by. */
  id: string;
  documents: ItemDocument[];
  draft?: boolean;
  onSend?: () => Promise<void>;
}

/** The project's page off a phone: its head over its line and the timeline, or the tab the address shows in its place, the side panel's Documents beside them. */
function ProjectPage({ id, documents, draft = false, onSend }: PageProps) {
  const { pathname } = useLocation();
  const shown = documents.find((each) => pathname === addressOf(each.id));
  const line = useDocTabs(shown === undefined ? null : tabOf(shown.id));
  const [frame, setFrame] = useState<HTMLElement | null>(null);
  const [head, setHead] = useState<HTMLElement | null>(null);
  const [data] = useState(() => timeline(documents));
  const titled = (tab: DocTab) => titleOf(documents.find((each) => each.id === tab.id)!);
  return (
    <ProjectFrame
      ref={setFrame}
      head={
        <ProjectHeadFrame
          ref={setHead}
          project={projectHead({ id, state: draft ? 'draft' : 'open' })}
          autopilot={null}
          menu={
            <button type="button" className="btn btn-ghost btn-icon head-icon">
              Menu
            </button>
          }
        />
      }
      tabs={<DocTabLine draft={draft} line={line} tab={(each) => <TabFace {...each} title={titled(each.tab)} icon={FileText} />} />}
      side={
        <>
          <PanelDivider project={frame} draft={draft} />
          <PanelFrame draft={draft} tab="documents" count={documents.length} dot={null} head={head} onTab={() => undefined}>
            <ScrollingBody>
              <DocumentsList draft={draft} titles={{ projectDocument: 'Camping', handbook: null, journal: null }} lists={{ batches: [], documents }} />
            </ScrollingBody>
          </PanelFrame>
        </>
      }
    >
      <Feed data={data} reading={false} readAgain={read} muted={false} writes={writes()} address={null} inert={shown !== undefined} />
      {shown !== undefined && (
        <DocTabContext key={shown.id} value={line.shown(`document ${shown.id}`)}>
          <DocumentSheet
            projectId={PROJECT_ID}
            documentId={shown.id}
            block={null}
            attachment={null}
            box={false}
            data={shown}
            error={null}
            writes={writes(onSend && { send: onSend })}
          />
        </DocTabContext>
      )}
    </ProjectFrame>
  );
}

/** The page drawn at the project's own address, by its parts. */
async function drawn(given: PageProps) {
  const screen = await mount(
    <InProject>
      <ShownProjectContext value={{ id: given.id, address: 'camping', archived: false, autopilotOff: false }}>
        <TabMovesContext value>
          <div className="flex h-window flex-col">
            <ProjectPage {...given} />
          </div>
        </TabMovesContext>
      </ShownProjectContext>
    </InProject>,
    { at: AT_PROJECT },
  );
  const root = screen.getByTestId('doc-tabs');
  const lineItem = (id: string) => screen.css(`.feed-inner > [data-item-id="${id}"]`);
  return {
    screen,
    at: (address: string) => expect.element(screen.getByTestId('address')).toHaveTextContent(address),
    head: screen.getByTestId('project.head'),
    line: root,
    row: root.css('.doc-tabs-row'),
    first: root.getByTestId('doc-tabs.first'),
    closeAll: root.getByTestId('doc-tabs.close-all'),
    keys: () => root.getByTestId('doc-tabs.tab').elements().map((tab) => tab.getAttribute('data-tab')),
    tab: (id: string) => {
      const tab = root.css(`[data-tab="document ${id}"]`);
      return { root: tab, show: tab.getByTestId('doc-tabs.tab.show'), title: tab.getByTestId('doc-tabs.tab.title'), close: tab.getByTestId('doc-tabs.tab.close') };
    },
    feed: screen.getByTestId('timeline'),
    lineTitle: (id: string) => lineItem(id).getByTestId('timeline.line.title'),
    open: async (id: string) => {
      await lineItem(id).getByTestId('timeline.line').hover();
      await lineItem(id).getByTestId('timeline.line.open').click();
    },
    opener: (id: string) => lineItem(id).getByTestId('timeline.line.open'),
    side: screen.getByTestId('panel'),
    listed: (id: string) => screen.css(`[data-testid="panel.document"][data-item-id="${id}"]`),
    tabbed: screen.getByTestId('overlay'),
    title: screen.getByTestId('overlay.title'),
    cross: screen.getByTestId('overlay.close'),
    send: screen.getByTestId('overlay').getByTestId('timeline.item.send'),
  };
}

const focus = (part: Locator) => (part.element() as HTMLElement).focus();
const showing = (tab: Locator) => expect.element(tab).toHaveAttribute('aria-selected', 'true');
const keysOf = (...ids: string[]) => ids.map((id) => `document ${id}`);

describe('The line', () => {
  test('has the timeline first, a tab per document in the order opened, one already open showing its tab', async () => {
    const { at, line, first, keys, tab, open, tabbed, title } = await drawn({ id: own('order'), documents: [TRIP, ROUTE] });
    expect(line.query()).toBeNull();

    await open('trip');
    await at(addressOf('trip'));
    await expect.element(first).toHaveTextContent('Timeline');
    await expect.element(first).toHaveAttribute('aria-selected', 'false');
    expect(keys()).toEqual(keysOf('trip'));
    await expect.element(tab('trip').title).toHaveTextContent('The trip');
    await expect.element(tab('trip').root).toHaveAttribute('title', 'The trip');
    await showing(tab('trip').show);
    await expect.element(title).toHaveTextContent('The trip');
    await expect.element(tabbed).toHaveRole('tabpanel');

    await first.click();
    await at(AT_PROJECT);
    await expect.element(tabbed).not.toBeInTheDocument();
    await showing(first);
    await open('route');
    await expect.element(title).toHaveTextContent('The route');
    expect(keys()).toEqual(keysOf('trip', 'route'));

    // Opened again, a document already open shows its tab, at the line's end no second one.
    await first.click();
    await open('trip');
    await showing(tab('trip').show);
    expect(keys()).toEqual(keysOf('trip', 'route'));
    await expect.element(title).toHaveTextContent('The trip');

    await tab('route').show.click();
    await at(addressOf('route'));
    await expect.element(title).toHaveTextContent('The route');
  });

  test('stands under the head on its tint, the tab showing on the page’s colour, and what it shows takes the timeline’s place, left of the side panel', async () => {
    const { head, line, tab, feed, side, open, tabbed, cross } = await drawn({ id: own('place'), documents: [TRIP] });
    const under = boxOf(feed);
    expect(under.top).toBeCloseTo(boxOf(head).bottom, 0);
    await open('trip');
    await showing(tab('trip').show);

    const at = boxOf(line);
    expect(at.top).toBeCloseTo(boxOf(head).bottom, 0);
    const tint = cssColour('hsl(var(--side))');
    expect(getComputedStyle(head.element()).backgroundColor).toBe(tint);
    expect(getComputedStyle(line.element()).backgroundColor).toBe(tint);
    const background = cssColour('hsl(var(--background))');
    expect(background).not.toBe(tint);
    expect(getComputedStyle(tab('trip').root.element()).backgroundColor).toBe(background);

    const box = boxOf(tabbed);
    expect(box.left).toBe(under.left);
    expect(box.top).toBeCloseTo(at.bottom, 0);
    expect(box.right).toBe(boxOf(side).left);
    expect(box.bottom).toBe(under.bottom);
    // Its cross is its tab's, with none of its own.
    expect(cross.query()).toBeNull();
  });

  test('has a draft’s Chat first', async () => {
    const { first, open, tab } = await drawn({ id: own('draft'), documents: [TRIP], draft: true });
    await open('trip');
    await showing(tab('trip').show);
    await expect.element(first).toHaveTextContent('Chat');
    await expect.element(first).toHaveAttribute('aria-selected', 'false');
    await first.click();
    await showing(first);
  });

  test('scrolls where its tabs do not fit, the tab showing scrolled into it, each tab from 200 to 300 px wide, Close all outside what scrolls', async () => {
    const ids = [1, 2, 3, 4, 5, 6].map(String);
    const many = ids.map((id) => document(id, `A document whose title is longer than the widest tab has room for, number ${id}`));
    const { line, row, tab, closeAll, listed } = await drawn({ id: own('many'), documents: many });
    const wide = (id: string) => {
      const { width } = boxOf(tab(id).root);
      expect(width).toBeGreaterThanOrEqual(200);
      expect(width).toBeLessThanOrEqual(300);
    };
    for (const id of ids) {
      await listed(id).click();
      await showing(tab(id).show);
      wide(id);
    }
    expect(row.element().scrollWidth).toBeGreaterThan(row.element().clientWidth);
    const inRow = (id: string) => {
      const [box, across] = [boxOf(tab(id).root), boxOf(row)];
      return box.left >= across.left - 0.5 && box.right <= across.right + 0.5;
    };
    expect(inRow('6')).toBe(true);
    ids.forEach(wide);
    expect(inRow('1')).toBe(false);
    await listed('1').click();
    await expect.poll(() => inRow('1')).toBe(true);

    expect(boxOf(closeAll).right).toBeLessThanOrEqual(boxOf(line).right);
    expect(boxOf(closeAll).left).toBeGreaterThanOrEqual(boxOf(row).right);
  });

  test('in a page that is hidden it has the tab showing in its middle as the page is shown, the last of two alone, and once', async () => {
    const tabs = Array.from({ length: 30 }, (_, index) => tabOf(`d${index}`));
    const moves: Omit<TabLine, 'tabs' | 'on'> = { show: () => undefined, close: () => undefined, closeAll: () => undefined, shown: () => ({ close: () => undefined, scroll: 0, keep: () => undefined }) };
    const line = (on: string) => <DocTabLine draft={false} line={{ ...moves, tabs, on }} tab={(each) => <TabFace {...each} title={each.tab.id!} icon={FileText} />} />;
    const screen = await mount(line(TIMELINE));
    const row = screen.css('.doc-tabs-row');
    /** How far the middle of the tab showing stands from the line's. */
    const offMiddle = () => {
      const [on, box] = [boxOf(screen.css('.dtab.on')), boxOf(row)];
      return on.left + on.width / 2 - (box.left + box.width / 2);
    };
    expect(row.element().scrollLeft).toBe(0);
    // In sight, in the draw that shows it.
    await screen.rerender(line(tabs[12].key));
    expect(offMiddle()).toBeCloseTo(0, 0);

    await hidePage();
    await screen.rerender(line(tabs[2].key));
    await screen.rerender(line(tabs[20].key));
    await showPage();
    expect(offMiddle()).toBeCloseTo(0, 0);

    // One out of sight showed, and one in sight does again: the line stands as it was.
    const stood = row.element().scrollLeft;
    await hidePage();
    await screen.rerender(line(tabs[2].key));
    await screen.rerender(line(tabs[21].key));
    await showPage();
    expect(row.element().scrollLeft).toBe(stood);

    await screen.rerender(line(tabs[20].key));
    row.element().scrollLeft = 0;
    await hidePage();
    await screen.rerender(line(tabs[20].key));
    await showPage();
    expect(row.element().scrollLeft).toBe(0);
  });

  test('kept by its tabs’ addresses still opens: each tab shows at the project’s own address, and the line is kept by its tabs’ paths from then', async () => {
    const id = own('kept before');
    // The line as a page before this one wrote it, each tab at the address it was opened at.
    const tabs = ['trip', 'route'].map((each) => ({ key: `document ${each}`, kind: 'document', id: each, href: `/projects/${PROJECT_ID}/documents/${each}` }));
    rememberInBrowser({ lines: loadLines({ [id]: { tabs, seen: ['timeline', 'document trip', 'document route'] } }) });
    const { at, first, keys, tab, title } = await drawn({ id, documents: [TRIP, ROUTE] });
    await showing(first);
    expect(keys()).toEqual(keysOf('trip', 'route'));

    await tab('route').show.click();
    await at(addressOf('route'));
    await expect.element(title).toHaveTextContent('The route');
    await tab('trip').show.click();
    await at(addressOf('trip'));
    await expect.element(title).toHaveTextContent('The trip');
    const kept = (JSON.parse(localStorage.getItem('pilot')!) as { lines: Record<string, { tabs: Record<string, unknown>[] }> }).lines[id].tabs;
    expect(kept.map((each) => [each.path, each.href])).toEqual([
      ['documents/trip', undefined],
      ['documents/route', undefined],
    ]);
  });
});

// Some thirty presses and looks in turn, under two seconds on a quiet host, have outlasted Vitest's own 15 s on a busy one.
test('closing the tab showing shows the one that showed before it, the middle button closes a tab, Close all every one, and the line hides once the last closes', { timeout: 60_000 }, async () => {
  const five = Object.entries({ a: 'Alpha', b: 'Bravo', c: 'Charlie', d: 'Delta', e: 'Echo' }).map(([id, title]) => document(id, title));
  const { at, line, first, closeAll, keys, tab, listed, open, tabbed, title } = await drawn({ id: own('close'), documents: five });
  for (const { id } of five) {
    await listed(id).click();
    await showing(tab(id).show);
  }
  expect(keys()).toEqual(keysOf('a', 'b', 'c', 'd', 'e'));
  // Shown in the order d, b: closing b goes back to d, neither of its neighbours nor the line's last tab.
  await tab('d').show.click();
  await tab('b').show.click();
  await tab('b').close.click();
  await at(addressOf('d'));
  await expect.element(title).toHaveTextContent('Delta');
  expect(keys()).toEqual(keysOf('a', 'c', 'd', 'e'));
  // The cross took its tab away under the focus: the tab showing has it.
  await expect.element(tab('d').show).toHaveFocus();
  // Shown in the order the timeline, c: closing c goes back to the timeline.
  await first.click();
  await tab('c').show.click();
  await tab('c').close.click();
  await at(AT_PROJECT);
  await expect.element(tabbed).not.toBeInTheDocument();
  expect(keys()).toEqual(keysOf('a', 'd', 'e'));

  // Closing a tab that is not showing leaves the tab showing as it is.
  await tab('d').show.click();
  for (const id of ['a', 'e']) await tab(id).root.click({ button: 'middle' });
  expect(keys()).toEqual(keysOf('d'));
  await at(addressOf('d'));
  await expect.element(title).toHaveTextContent('Delta');

  await tab('d').close.click();
  await at(AT_PROJECT);
  await expect.element(tabbed).not.toBeInTheDocument();
  await expect.element(line).not.toBeInTheDocument();

  await open('a');
  await showing(tab('a').show);
  await first.click();
  await open('b');
  await showing(tab('b').show);
  await expect.element(closeAll).toHaveAttribute('aria-label', 'Close all documents');
  await closeAll.click();
  await expect.element(line).not.toBeInTheDocument();
  await expect.element(tabbed).not.toBeInTheDocument();
  await at(AT_PROJECT);
});

describe('The focus', () => {
  test('goes to a tab opened from the timeline, Tab never reaching the timeline under it, and from its cross to the tab showing then, or back to what opened it', async () => {
    const { feed, line, tab, lineTitle, opener, tabbed } = await drawn({ id: own('focus'), documents: [TRIP] });
    focus(lineTitle('trip'));
    await userEvent.tab();
    await expect.element(opener('trip')).toHaveFocus();
    await userEvent.keyboard('{Enter}');
    await expect.element(tabbed).toHaveFocus();
    await expect.element(tabbed).toHaveAccessibleName(/The trip/);
    const within = (part: Locator) => part.element().contains(window.document.activeElement);
    let inTab = 0;
    for (let step = 0; step < 16; step++) {
      await userEvent.tab();
      expect(within(feed)).toBe(false);
      if (within(tabbed)) inTab++;
    }
    expect(inTab).toBeGreaterThan(0);

    focus(tab('trip').close);
    await userEvent.keyboard('{Enter}');
    await expect.element(tabbed).not.toBeInTheDocument();
    await expect.element(line).not.toBeInTheDocument();
    await expect.element(opener('trip')).toHaveFocus();
  });

  test('stays where it was as a tab shows from the line or opens from the side panel; one closed by Send answers gives it back to what opened it', async () => {
    const at = '2026-10-20T09:20:00Z';
    const answered = trip({
      tent: { ...TENT, answer: 'Dome', by: ADA, at },
      pitch: { ...PITCH, answer: 'By the lake', by: ADA, at },
      van: { ...VAN, done: at, by: ADA, at },
    });
    const sent = held();
    const { line, first, tab, listed, tabbed, title, send } = await drawn({
      id: own('line focus'),
      documents: [documentOf({ id: 'trip', title: 'The trip', body: answered })],
      onSend: () => sent.promise,
    });
    await listed('trip').click();
    await showing(tab('trip').show);
    focus(first);
    await userEvent.keyboard('{Enter}');
    await expect.element(tabbed).not.toBeInTheDocument();
    await expect.element(first).toHaveFocus();
    focus(tab('trip').show);
    await userEvent.keyboard('{Enter}');
    await expect.element(tabbed).toBeVisible();
    await expect.element(tab('trip').show).toHaveFocus();
    await tab('trip').close.click();

    focus(listed('trip'));
    await userEvent.keyboard('{Enter}');
    await expect.element(title).toHaveTextContent('The trip');
    await expect.element(listed('trip')).toHaveFocus();
    await send.click();
    sent.resolve();
    await expect.element(tabbed).not.toBeInTheDocument();
    await expect.element(line).not.toBeInTheDocument();
    await expect.element(listed('trip')).toHaveFocus();
  });
});
