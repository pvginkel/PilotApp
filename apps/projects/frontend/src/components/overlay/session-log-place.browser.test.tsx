/**
 * The session log's popover off a phone (F69.1), over a project's timeline in the stage they share: in one
 * place and of one size whichever item it opens from, 90 % of the column's text width, centred on it and
 * between the stage's top and bottom, at most 560 px high, not scrolling with the timeline under it;
 * with no link icon and no Discuss, its title bold and its cross level with it. The cross closes it, and
 * another item's Session log shows that item's in its place. That the project's screen has it in that
 * stage, that what opened it closes it, and that it adds nothing to the browser's history, is
 * tests/work/session-log/scroll-and-popover.spec.ts's.
 */

import { useLocation } from '@tanstack/react-router';
import { expect, test } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { Feed } from '@/components/timeline/timeline';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { AT_PROJECT, InProject } from '@/testing/on-timeline';
import { SessionLog } from '@/testing/session-log';
import { block, item, prose, timeline, work } from '@/testing/timeline';
import { writes } from '@/testing/writes';

const surveying = (id: string, title: string) => item({ id, kind: 'work', form: 'work', title, work: work() });
const STYLES = surveying('00000000-0000-4000-8000-0000000000b1', 'Surveying the stylesheets');
const SCRIPTS = surveying('00000000-0000-4000-8000-0000000000b2', 'Surveying the scripts');
/** What stands over the two work items, more than the window shows. */
const ABOVE = Array.from({ length: 12 }, (_, at) =>
  item({
    id: `00000000-0000-4000-8000-0000000001${at + 10}`,
    title: `Which tent for night ${at + 1}?`,
    body: [prose(Array.from({ length: 8 }, (_, n) => `Paragraph ${n + 1}.`).join('\n\n')), { type: 'block', block: block() }],
  }),
);

/** The log of the work item at whose address the page stands. */
function Log() {
  const { pathname } = useLocation();
  const shown = [STYLES, SCRIPTS].find(({ id }) => pathname === `${AT_PROJECT}/sessions/${id}`);
  return shown === undefined ? null : <SessionLog work={shown.work!} over={{ id: shown.id, title: shown.title }} />;
}

const middle = (locator: Locator) => (boxOf(locator).top + boxOf(locator).bottom) / 2;

test('lies over the timeline in one place and of one size whichever item it opens from, and does not scroll with it; its cross closes it, and another item’s Session log shows that item’s', async () => {
  // Tall enough that the timeline's last items stand clear of the popover over it.
  await page.viewport(1280, 1200);
  const screen = await mount(
    <InProject>
      <div className="flex h-window flex-col">
        <div className="stage" data-testid="stage">
          <Feed
            data={timeline([...ABOVE, STYLES, SCRIPTS])}
            reading={false}
            readAgain={() => Promise.resolve()}
            muted={false}
            writes={writes()}
            address={null}
            inert={false}
          />
          <Log />
        </div>
      </div>
    </InProject>,
    { at: AT_PROJECT },
  );
  const [stage, feed, log, shown] = ['stage', 'timeline', 'overlay', 'session-log.item'].map((testId) => screen.getByTestId(testId)) as [Locator, Locator, Locator, Locator];
  const button = ({ id }: { id: string }) => screen.css(`[data-item-id="${id}"]`).getByTestId('timeline.work.session-log');
  const at = (address: string) => expect.element(screen.getByTestId('address')).toHaveTextContent(address);

  await button(STYLES).click();
  await at(`${AT_PROJECT}/sessions/${STYLES.id}`);
  await expect.element(shown).toHaveTextContent(STYLES.title!);
  for (const none of ['overlay.link', 'overlay.discuss']) expect(screen.getByTestId(none).query()).toBeNull();
  const [box, column] = [boxOf(log), boxOf(feed.css('.feed-inner'))];
  expect(box.width).toBeCloseTo(0.9 * (column.width - 48), 0);
  expect(box.left + box.width / 2).toBeCloseTo(column.left + column.width / 2, 0);
  expect(box.height).toBe(560);
  expect(middle(log)).toBeCloseTo(middle(stage), 0);

  // The timeline scrolls under it, and it stays where it is.
  const before = feed.element().scrollTop;
  expect(before).toBeGreaterThan(200);
  feed.element().scrollTo({ top: 0, behavior: 'instant' });
  expect(feed.element().scrollTop).toBe(0);
  expect(boxOf(log)).toEqual(box);

  const [title, cross] = [screen.getByTestId('overlay.title'), screen.getByTestId('overlay.close')];
  expect(getComputedStyle(title.element()).fontWeight).toBe('600');
  expect(Math.abs(middle(cross) - middle(title))).toBeLessThanOrEqual(1);
  await cross.click();
  await expect.element(log).not.toBeInTheDocument();
  await at(AT_PROJECT);

  await button(SCRIPTS).click();
  await expect.element(shown).toHaveTextContent(SCRIPTS.title!);
  expect(boxOf(log)).toEqual(box);

  // Another item's button shows that item's in its place.
  await button(STYLES).click();
  await at(`${AT_PROJECT}/sessions/${STYLES.id}`);
  await expect.element(shown).toHaveTextContent(STYLES.title!);
  expect(boxOf(log)).toEqual(box);
});
