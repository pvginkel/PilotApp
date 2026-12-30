/**
 * The popover frame (F69.1), a session log's over a timeline of done work items, whose Open shows
 * only under the mouse or with the focus (F13.8): it closes on its cross, on Esc and on a press
 * outside it, the press doing what it does, and on what opened it pressed again; it takes the focus as it
 * opens, and gives it back as it closes to what had it, the timeline under it staying where it was
 * scrolled. The session log in it is tests/work/session-log/'s.
 */

import type { ReactNode } from 'react';
import { Link, useLocation, useRouter } from '@tanstack/react-router';
import { describe, expect, test } from 'vitest';
import { userEvent, type Locator } from 'vitest/browser';
import { PopSheet } from '@/components/shared/pop-sheet';
import { Item } from '@/components/timeline/item';
import type { TimelineItem } from '@/hooks/use-timeline';
import { boxOf, scrolled } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { AT_PROJECT, OnTimeline } from '@/testing/on-timeline';
import { ShellKeys } from '@/testing/shell-keys';
import { done, item, work } from '@/testing/timeline';
import { writes } from '@/testing/writes';

const surveyed = (id: string, title: string) =>
  item({ id, kind: 'work', form: 'work', title, work: work({ state: 'idle' }), done: done({ cause: 'turn_ended' }) });
const STYLES = surveyed('00000000-0000-4000-8000-000000000011', 'Surveying the stylesheets');
const SCRIPTS = surveyed('00000000-0000-4000-8000-000000000012', 'Surveying the scripts');
const ITEMS = [STYLES, SCRIPTS];

const logAddress = ({ id }: TimelineItem) => `${AT_PROJECT}/sessions/${id}`;

/** The log of the work item at whose address the page stands, over the timeline, as the project's route has it. */
function Log() {
  const { pathname } = useLocation();
  const { history } = useRouter();
  const shown = ITEMS.find((each) => logAddress(each) === pathname);
  if (shown === undefined) return null;
  return (
    <PopSheet
      className="sheet pop"
      titles={<h2 data-testid="log.item">{shown.title}</h2>}
      onClose={() => history.push(AT_PROJECT)}
      opener={(target) => target.closest('a[href]')?.getAttribute('href') === pathname}
      showing={pathname}
      testId="log"
    >
      <p>The log.</p>
    </PopSheet>
  );
}

const drawn = (which: TimelineItem) => <Item key={which.id} item={which} fresh={false} flash={false} onFlashed={() => undefined} writes={writes()} />;

/** The timeline with its done items at its foot, `above` over them and `under` them, beside a tab of the side panel's. */
async function project({ above = null, under = null }: { above?: ReactNode; under?: ReactNode } = {}) {
  const screen = await mount(
    <div className="flex h-window flex-col">
      <ShellKeys />
      <button type="button" role="tab">
        Documents
      </button>
      <div className="stage">
        <OnTimeline>
          {above}
          {ITEMS.map(drawn)}
          {under}
        </OnTimeline>
        <Log />
      </div>
    </div>,
    { at: AT_PROJECT },
  );
  const row = ({ title }: TimelineItem) => screen.getByTestId('timeline.item').filter({ hasText: title! });
  const at = (address: string) => expect.element(screen.getByTestId('address')).toHaveTextContent(address);
  return {
    screen,
    at,
    line: (which: TimelineItem) => row(which).getByTestId('timeline.line'),
    title: (which: TimelineItem) => row(which).getByTestId('timeline.line.title'),
    opener: (which: TimelineItem) => row(which).getByTestId('timeline.line.open'),
    feed: screen.getByTestId('timeline'),
    documents: screen.getByRole('tab', { name: 'Documents' }),
    log: screen.getByTestId('log'),
    shown: screen.getByTestId('log.item'),
    cross: screen.getByTestId('log.close'),
  };
}

type Project = Awaited<ReturnType<typeof project>>;

async function press({ line, opener }: Project, which: TimelineItem) {
  await line(which).hover();
  await opener(which).click();
}

/** The opener has the focus and shows, the mouse being nowhere on its line. */
async function backOn(opener: Locator) {
  await expect.element(opener).toHaveFocus();
  expect(boxOf(opener).width).toBeGreaterThan(20);
}

describe('A popover over the timeline', () => {
  test('gives the focus back to the Open that opened it, from the keyboard or the mouse, an action shown only while it has it', async () => {
    const at = await project();
    const [opener, title] = [at.opener(STYLES), at.title(STYLES)];
    expect(boxOf(opener).width).toBe(0);
    (title.element() as HTMLElement).focus();
    await userEvent.tab();
    await expect.element(opener).toHaveFocus();
    await userEvent.keyboard('{Enter}');
    await expect.element(at.log).toHaveFocus();
    await userEvent.keyboard('{Escape}');
    await expect.element(at.log).not.toBeInTheDocument();
    await backOn(opener);

    await press(at, STYLES);
    await expect.element(at.log).toHaveFocus();
    await at.documents.hover();
    await userEvent.keyboard('{Escape}');
    await expect.element(at.log).not.toBeInTheDocument();
    await backOn(opener);
  });

  test('closes on a press outside it, the press doing what it does, and on its own opener; another’s shows its own in its place; Esc gives the focus back to the one that opened it', async () => {
    const at = await project({ above: <div style={{ flex: 'none', height: 640 }} /> });
    at.feed.element().scrollTo({ top: 10_000 });
    await press(at, STYLES);
    await expect.element(at.shown).toHaveTextContent(STYLES.title!);
    await press(at, SCRIPTS);
    await at.at(logAddress(SCRIPTS));
    await expect.element(at.shown).toHaveTextContent(SCRIPTS.title!);
    await press(at, SCRIPTS);
    await expect.element(at.log).not.toBeInTheDocument();
    await at.at(AT_PROJECT);

    await press(at, STYLES);
    await expect.element(at.log).toBeVisible();
    await at.documents.click();
    await expect.element(at.log).not.toBeInTheDocument();
    await at.at(AT_PROJECT);
    await expect.element(at.documents).toHaveFocus();

    await press(at, STYLES);
    await expect.element(at.log).toHaveFocus();
    await userEvent.keyboard('{Escape}');
    await expect.element(at.log).not.toBeInTheDocument();
    await expect.element(at.opener(STYLES)).toHaveFocus();
  });

  test('leaves the timeline where it was scrolled under it, closed by its cross, Esc or a press outside it, and a press on a link there goes where it goes', async () => {
    const at = await project({
      above: (
        <>
          <Link to="/projects/$address/documents/$documentId" params={{ address: 'camping', documentId: 'the-trip' }}>
            The trip
          </Link>
          <div style={{ flex: 'none', height: 2_000 }} />
        </>
      ),
    });
    const { feed, log } = at;
    const opener = at.opener(STYLES);
    /** Opened, then the timeline scrolled to its top under it, its opener off the stage. */
    const openedAtTop = async () => {
      feed.element().scrollTo({ top: 10_000 });
      await press(at, STYLES);
      await expect.element(log).toBeVisible();
      feed.element().scrollTo({ top: 0 });
      await expect.element(opener).not.toBeInViewport();
    };
    for (const close of [() => at.cross.click(), () => userEvent.keyboard('{Escape}')]) {
      await openedAtTop();
      await close();
      await expect.element(log).not.toBeInTheDocument();
      await expect.element(opener).toHaveFocus();
      expect(scrolled(feed).top).toBe(0);
    }

    await openedAtTop();
    const trip = at.screen.getByRole('link', { name: 'The trip' });
    expect(boxOf(trip).bottom).toBeLessThan(boxOf(log).top);
    await trip.click();
    await expect.element(log).not.toBeInTheDocument();
    await at.at(`${AT_PROJECT}/documents/the-trip`);
    expect(scrolled(feed).top).toBe(0);
  });
});
