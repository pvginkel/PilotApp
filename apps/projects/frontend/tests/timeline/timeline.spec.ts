/**
 * A project's timeline (F8): its items in their order under their date and step dividers (F9);
 * opened at its end on each project it switches to, following what arrives there (F8.2, F1.6). What
 * it draws of what it read, and where it stands as items arrive and the reader opens one, are the
 * unit tests' beside it: timeline.browser.test.tsx, rows.test.ts, item-prose-open.browser.test.tsx
 * and item-line-answered.browser.test.tsx, in src/components/timeline.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { projectAddress, type Projects } from '../support/projects';
import type { components } from '@/lib/api/generated/types';

type TimelineItem = components['schemas']['TimelineSchema.1fdd8ae.TimelineItemSchema'];

// The browser's time zone, which every time on the timeline is shown in.
const ZONE = 'Europe/Amsterdam';
test.use({ timezoneId: ZONE });

const DAY = new Intl.DateTimeFormat('en-GB', { weekday: 'long', day: 'numeric', month: 'long', timeZone: ZONE });
const day = (at: string) => DAY.format(new Date(at));

const QUESTION = '```question id=Q1\n```\n';

/** A day divider wherever the day changes, from what the API says the items were placed. */
function days(items: TimelineItem[]): string[] {
  return items.map((item) => day(item.created_at)).filter((label, index, labels) => label !== labels[index - 1]);
}

test.describe('The rows', () => {
  test('are the items in their order, the opening first, under a divider for the day they were placed', { tag: ['@core', '@wire'] }, async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const tasks = [{ id: 'build', title: 'Build the card', status: 'in_progress' as const }];
    const id = await projects.makeWithSession({ name: makeUnique('Order'), members: [me.handle!], tasks });
    await projects.place(id, { kind: 'notice', title: 'First notice', text: 'One.\n' });
    await projects.place(id, { kind: 'question', title: 'Second ask', text: QUESTION });
    await projects.place(id, { kind: 'notice', title: 'Built one', text: '---\nstep: build\n---\n\nOne.\n' });
    await timeline.open(id);

    const { items } = await projects.timeline(id);
    const rows = await timeline.rowsRead();
    expect(rows.filter(([kind]) => kind === 'timeline.divider.day').map(([, text]) => text)).toEqual(days(items));
    expect(rows.filter(([kind]) => kind !== 'timeline.divider.day')).toEqual([
      ['timeline.opening', expect.stringContaining('You started this project')],
      ['timeline.item', expect.stringContaining('First notice')],
      ['timeline.item', expect.stringContaining('Second ask')],
      // The divider of the plan's task the item after it serves.
      ['timeline.divider.step', 'Build the card'],
      ['timeline.item', expect.stringContaining('Built one')],
    ]);
    expect(rows[0][0]).toBe('timeline.divider.day');
  });
});

test.describe('Anchored to its end', () => {
  const NOTICE = 'A notice that takes\n\na few lines\n\nof the timeline.\n';

  async function longProject(projects: Projects, member: string, name: string): Promise<string> {
    const id = await projects.makeWithSession({ name, members: [member] });
    for (let index = 0; index < 8; index += 1) {
      await projects.place(id, { kind: 'notice', title: `Notice ${index + 1}`, text: NOTICE });
    }
    return id;
  }

  test('stands at its end on every project it switches to', { tag: '@flow' }, async ({ page, people, projects, projectList, timeline }) => {
    const me = await people.signIn();
    const first = makeUnique('First');
    const second = makeUnique('Second');
    const firstId = await longProject(projects, me.handle!, first);
    const secondId = await longProject(projects, me.handle!, second);
    await timeline.open(firstId);
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);
    await timeline.scrollToTop();

    await projectList.tab(second).click();
    await expect(page).toHaveURL(projectAddress(secondId));
    await expect(timeline.items).toHaveCount(8);
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);
    await timeline.scrollToTop();

    await projectList.tab(first).click();
    await expect(page).toHaveURL(projectAddress(firstId));
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);

    // What arrives there it follows.
    const arrived = await projects.place(firstId, { kind: 'notice', title: 'Arrived', text: NOTICE });
    await timeline.refocus();
    await expect(timeline.item(arrived).root).toBeInViewport();
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);
  });
});
