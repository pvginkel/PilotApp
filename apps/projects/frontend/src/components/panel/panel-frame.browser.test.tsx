/**
 * The side panel off a phone (F38.1), beside a project's page as the app lays the two out
 * (project-frame.tsx): always open, its tabs Chat, the one it opens on, and Documents with its
 * count, a draft's Draft in Chat's place (F46.3), with no button in its head to close it; its head
 * as tall as the project's and level with it, at the wide width and the narrow one alike, where it
 * lies beside the page too, nothing over it and nothing past the window, Esc leaving it (F98.1,
 * F98.2), and in a page that is hidden and shown again. Discuss on a draft's ask leaves it on its tab. That a project's panel is there on the real
 * page, each on the tab it was left on after a reload, is tests/projects/panel.spec.ts's; its widths
 * are panel-divider.browser.test.tsx's and panel-divider-share.browser.test.tsx's.
 */

import { useState, type ReactNode } from 'react';
import { expect, test, vi } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { DraftSheet } from '@/components/panel/draft-tab';
import { PanelFrame, ScrollingBody } from '@/components/panel/panel';
import { PanelDivider } from '@/components/panel/panel-divider';
import { ProjectFrame } from '@/components/projects/project-frame';
import { ProjectHeadFrame } from '@/components/projects/project-head';
import { documentsIn, usePanel } from '@/hooks/use-panel';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { Box } from '@/testing/chat';
import { CAMP, DocumentsOn } from '@/testing/documents-tab';
import { draftOf, draftWrites, SLEEP_LINK } from '@/testing/draft';
import { mount } from '@/testing/mount';
import { InProject, PROJECT_ID } from '@/testing/on-timeline';
import { projectHead } from '@/testing/project';
import { timeline } from '@/testing/timeline';

/** The project list's width off a phone (F175.7), which the narrow width leaves to the project. */
const LIST = 300;

interface PageProps {
  draft?: boolean;
  /** What is left of the page, the project list's width. */
  list?: number;
  discuss?: (link: string) => void;
}

/** A project's page, or a draft's: its head, what stands in its stage, the divider and the panel on the tab it is left on. */
function Page({ draft = false, list = 0, discuss }: PageProps) {
  const [frame, setFrame] = useState<HTMLElement | null>(null);
  const [head, setHead] = useState<HTMLElement | null>(null);
  const { tab, show } = usePanel(PROJECT_ID, draft);
  const read = draft ? timeline([]) : CAMP;
  const { count } = documentsIn({ data: read, error: null }, { data: draftOf(), error: null });
  const bodies: Record<typeof tab, ReactNode> = {
    chat: 'The chat',
    draft: <DraftSheet projectId={PROJECT_ID} data={draftOf()} error={null} writes={draftWrites()} />,
    documents: <DocumentsOn timeline={read} projectDocument={draftOf()} draft={draft} />,
  };
  return (
    <InProject discuss={discuss}>
      <div className="flex h-window flex-col" style={{ marginLeft: list }}>
        <ProjectFrame
          ref={setFrame}
          head={<ProjectHeadFrame ref={setHead} project={projectHead({ state: draft ? 'draft' : 'open' })} autopilot={null} menu={<button type="button">Menu</button>} />}
          side={
            <>
              <PanelDivider project={frame} draft={draft} />
              <PanelFrame draft={draft} tab={tab} count={count} dot={null} head={head} onTab={show}>
                <ScrollingBody>{bodies[tab]}</ScrollingBody>
              </PanelFrame>
            </>
          }
        >
          <div className="flex flex-1 flex-col justify-end" data-testid="beside">
            <Box home="feed" />
          </div>
        </ProjectFrame>
      </div>
    </InProject>
  );
}

async function paged(given: PageProps = {}) {
  const screen = await mount(<Page {...given} />);
  const part = (name: string) => screen.getByTestId(name);
  return {
    screen,
    root: part('panel'),
    head: part('panel.head'),
    tabs: part('panel.head').getByRole('tab'),
    tab: (name: string) => part(`panel.tab.${name}`),
    count: part('panel.tab.documents.count'),
    projectHead: part('project.head'),
    beside: part('beside'),
    headings: screen.css('h3'),
    find: part('panel.documents.find'),
    body: part('panel.body'),
    draft: part('panel.draft'),
    ask: part('timeline.block').first(),
    discuss: part('timeline.block').first().getByTestId('timeline.block.discuss'),
  };
}

/** That the panel stands at the window's right edge, `wide`, what the stage holds and the project's head to its left, its own head level with that one and as tall. */
async function expectBeside({ root, head, projectHead: own, beside }: Awaited<ReturnType<typeof paged>>, wide: number) {
  await expect.poll(() => boxOf(root).width).toBeCloseTo(wide, 0);
  expect(boxOf(root).right).toBeCloseTo(innerWidth, 0);
  expect(boxOf(beside).right).toBeLessThanOrEqual(boxOf(root).left + 1);
  expect(boxOf(own).right).toBeLessThanOrEqual(boxOf(root).left + 1);
  expect(boxOf(head).top).toBeCloseTo(boxOf(own).top, 0);
  expect(boxOf(head).height).toBeCloseTo(boxOf(own).height, 0);
}

/** Whether nothing lies over the middle of it. */
function onTop(locator: Locator): boolean {
  const { left, top, width, height } = boxOf(locator);
  return locator.element().contains(document.elementFromPoint(left + width / 2, top + height / 2));
}

test('stands open beside the project’s page, on its Chat tab, its head lined up with the project’s, no button in it; its second tab, Documents, carries the count and shows them once pressed', async () => {
  const at = await paged({ list: LIST });

  await expect.element(at.root).toHaveAttribute('aria-label', 'The project’s chat and documents');
  await expect.element(at.tab('chat')).toHaveAttribute('aria-selected', 'true');
  await expect.element(at.tab('documents')).toHaveAttribute('aria-selected', 'false');
  await expect.element(at.count).toHaveTextContent('8');
  expect(textsOf(at.tabs)).toEqual(['Chat', 'Documents8']);
  expect(at.head.getByRole('button').query()).toBeNull();
  await expectBeside(at, 420);

  await at.tab('documents').click();
  await expect.element(at.tab('documents')).toHaveAttribute('aria-selected', 'true');
  await expect.element(at.tab('chat')).toHaveAttribute('aria-selected', 'false');
  expect(textsOf(at.headings)).toEqual(['Attachments', 'In the timeline']);
});

test.each([
  { width: 744, wide: 320 },
  { width: 1100, wide: 420 },
  { width: 1199, wide: 420 },
])('stands beside the page at the narrow width too, $wide px at $width, nothing over it and nothing past the window, Esc leaving it', async ({ width, wide }) => {
  await page.viewport(width, 800);
  const at = await paged();
  await expectBeside(at, wide);
  expect(onTop(at.root)).toBe(true);
  await expect.element(at.root).not.toHaveAttribute('inert');
  expect(document.documentElement.scrollWidth).toBe(width);

  await userEvent.keyboard('{Escape}');
  await expect.element(at.root).toBeVisible();
});

test('its head is as tall as the project’s and level with it in a page hidden and shown again, also where the project’s took another height meanwhile or the two came then', async () => {
  const at = await paged({ list: LIST });
  await expectBeside(at, 420);
  const own = at.head.element() as HTMLElement;
  /** How far the tab's words stand under the project's name's, by their boxes' feet. */
  const offName = () => boxOf(at.tab('chat')).bottom - boxOf(at.projectHead.getByRole('heading')).bottom;
  const [height, off] = [own.style.height, offName()];
  await hidePage();
  expect(own.style.height).toBe(height);
  const taller = at.projectHead.element() as HTMLElement;
  taller.style.minHeight = '140px';
  await showPage();
  await expectBeside(at, 420);
  expect(boxOf(at.head).height).toBeGreaterThan(130);
  taller.style.minHeight = '';
  await expect.poll(() => own.style.height).toBe(height);
  await at.screen.unmount();

  await hidePage();
  const later = await paged({ list: LIST });
  await showPage();
  await expectBeside(later, 420);
  expect(boxOf(later.tab('chat')).bottom - boxOf(later.projectHead.getByRole('heading')).bottom).toBeCloseTo(off, 1);
});

test('a draft’s opens on its Draft tab, Documents its second, with no count while nothing is attached; Documents opens on its find field, the Attachments heading under it', async () => {
  await page.viewport(1600, 720);
  const at = await paged({ draft: true, list: LIST });

  await expect.element(at.root).toHaveAttribute('aria-label', 'The draft and its documents');
  expect(textsOf(at.tabs)).toEqual(['Draft', 'Documents']);
  await expect.element(at.tab('draft')).toHaveAttribute('aria-selected', 'true');
  expect(at.head.getByRole('button').query()).toBeNull();
  await expectBeside(at, 800);

  await at.tab('documents').click();
  await expect.element(at.tab('documents')).toHaveAttribute('aria-selected', 'true');
  const field = at.find.element().parentElement!.getBoundingClientRect();
  expect(field.top - boxOf(at.body).top).toBeCloseTo(14, 0);
  expect(boxOf(at.headings).top - field.bottom).toBeCloseTo(14, 0);
  await at.tab('draft').click();
  await expect.element(at.tab('draft')).toHaveAttribute('aria-selected', 'true');
});

test('a draft’s stands beside its definition chat at the narrow width, the draft on top; Discuss on an ask quotes it and leaves the panel on its Draft tab', async () => {
  await page.viewport(1000, 700);
  const discuss = vi.fn();
  const at = await paged({ draft: true, discuss });
  await expectBeside(at, 500);
  expect(onTop(at.draft)).toBe(true);

  await at.ask.hover();
  await at.discuss.click();
  expect(discuss.mock.calls).toEqual([[SLEEP_LINK]]);
  await expect.element(at.root).toBeVisible();
  await expect.element(at.tab('draft')).toHaveAttribute('aria-selected', 'true');
});
