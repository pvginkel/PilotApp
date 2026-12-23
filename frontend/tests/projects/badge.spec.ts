/**
 * A tab's badge (F1.4): the items waiting on the signed-in person, as the API counts them — a
 * notice only when urgent, none for the other person — in the mockup's orange when one is urgent,
 * and a blue ring while the only item it counts is folded on the timeline, the timeline's "N open
 * above" muted then (F11, F12.3).
 */

import { test, expect } from '../support/fixtures';
import { coloursOf, coloursOver, cssColour } from '../support/contrast';
import { makeUnique } from '../support/helpers';
import { createDeploymentSseHelper } from '../support/helpers/deployment-sse';
import { ProjectListPage } from '../support/page-objects/project-list-page';
import { TimelinePage } from '../support/page-objects/timeline-page';
import { projectAddress } from '../support/projects';

const QUESTION = '```question id=Q1\n```\n';
const DECISION = '```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n';

test.describe('A tab’s badge', () => {
  test('counts the items waiting on you: not a notice, nor an item for the other person', { tag: '@core' }, async ({
    people,
    projects,
    projectList,
  }) => {
    const ben = makeUnique('ben', 8);
    await people.other(ben, 'Ben Example');
    const me = await people.signIn();
    const name = makeUnique('Badge');
    const id = await projects.makeWithSession({ name, members: [me.handle!, ben] });
    await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION });
    await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    await projects.place(id, { kind: 'notice', title: 'News', text: 'One.\n' });
    await projects.place(id, { kind: 'question', title: 'Hers', text: `---\nfor: ${ben}\n---\n\n${QUESTION}` });
    await projectList.open(id);

    const badge = projectList.badge(name);
    await expect(badge).toHaveText('2');
    await expect(badge).toHaveAttribute('title', '2 waiting on you');
    await expect(badge).toHaveAttribute('data-urgent', 'false');
    expect((await projects.list()).find((tab) => tab.id === id)!.badge).toEqual({ count: 2, urgent: false, folded: 0 });
  });

  test('stands on no tab with nothing waiting', async ({ people, projects, projectList }) => {
    const me = await people.signIn();
    const name = makeUnique('Calm');
    const id = await projects.makeWithSession({ name, members: [me.handle!] });
    await projects.place(id, { kind: 'notice', title: 'News', text: 'One.\n' });
    await projectList.open(id);

    await expect(projectList.tab(name)).toBeVisible();
    await expect(projectList.badge(name)).toHaveCount(0);
  });

  test('is orange when one of the items is urgent, an urgent notice counted, readable in light and dark', async ({
    page,
    people,
    projects,
    projectList,
  }) => {
    const me = await people.signIn();
    const calmName = makeUnique('Calm');
    const urgentName = makeUnique('Urgent');
    const calm = await projects.makeWithSession({ name: calmName, members: [me.handle!] });
    await projects.place(calm, { kind: 'question', title: 'Which lake?', text: QUESTION });
    const urgent = await projects.makeWithSession({ name: urgentName, members: [me.handle!] });
    await projects.place(urgent, { kind: 'question', title: 'Which lake?', text: QUESTION });
    await projects.place(urgent, { kind: 'notice', title: 'Storm', text: '---\nurgent: true\n---\n\nA storm comes.\n' });

    for (const scheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await projectList.open(calm);
      await expect(page.locator('html')).toHaveAttribute('data-theme', scheme);
      const urgentBadge = projectList.badge(urgentName);
      await expect(urgentBadge).toHaveText('2');
      await expect(urgentBadge).toHaveAttribute('data-urgent', 'true');
      await expect(projectList.badge(calmName)).toHaveAttribute('data-urgent', 'false');

      const orange = await coloursOf(urgentBadge);
      const blue = await coloursOf(projectList.badge(calmName));
      const [red, green, b] = orange.background;
      expect(red > green && green > b, `orange in ${scheme}: ${orange.background}`).toBe(true);
      expect(blue.background[2], `blue in ${scheme}: ${blue.background}`).toBeGreaterThan(blue.background[0]);
      expect(orange.ratio, `the urgent badge's contrast in ${scheme}`).toBeGreaterThanOrEqual(4.5);
      expect(blue.ratio, `the badge's contrast in ${scheme}`).toBeGreaterThanOrEqual(4.5);
    }
  });

  test('is a blue ring while the only item it counts is folded, urgent or not, and the timeline’s “N open above” muted, live on another page; an unfold or a second item fills it again', async ({
    context,
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Ring');
    const id = await projects.makeWithSession({ name, members: [me.handle!] });
    const storm = await projects.place(id, { kind: 'question', title: 'Move the camp?', text: `---\nurgent: true\n---\n\n${QUESTION}` });
    // Answered asks after it, enough to scroll it out above the timeline's end.
    for (let index = 0; index < 14; index += 1) {
      const answered = await projects.place(id, { kind: 'question', title: `Answered ${index + 1}`, text: QUESTION });
      await projects.answer(answered, 'Q1', 'Yes');
    }
    // The other page writes nothing: what it shows comes live.
    const other = await context.newPage();
    const otherTimeline = new TimelinePage(other);
    const badge = new ProjectListPage(other).badge(name);
    const chip = otherTimeline.openAbove;
    await other.goto(projectAddress(id));
    await createDeploymentSseHelper(other).ensureConnected();
    await expect.poll(() => otherTimeline.fromEnd()).toBeLessThan(2);
    await expect(badge).toHaveText('1');
    await expect(badge).toHaveAttribute('data-ring', 'false');
    await expect(badge).toHaveAttribute('data-urgent', 'true');
    await expect(chip).toHaveText('1 open above');
    await expect(chip).toHaveAttribute('data-muted', 'false');
    const filled = await badge.evaluate((each) => getComputedStyle(each).backgroundColor);
    const soft = await chip.evaluate((each) => getComputedStyle(each).color);
    await timeline.open(id);
    const item = timeline.item(storm);

    await item.kind.click();
    await expect(item.root).toHaveAttribute('data-folded', 'true');

    await expect(badge).toHaveAttribute('data-ring', 'true');
    await expect(badge).toHaveText('1');
    await expect(chip).toHaveAttribute('data-muted', 'true');
    await expect(chip).toHaveText('1 open above');
    for (const scheme of ['light', 'dark'] as const) {
      await other.emulateMedia({ colorScheme: scheme });
      await expect(other.locator('html')).toHaveAttribute('data-theme', scheme);
      const ring = await badge.evaluate((each) => {
        const style = getComputedStyle(each);
        return { background: style.backgroundColor, shadow: style.boxShadow, colour: style.color };
      });
      expect(ring.background).toBe('rgba(0, 0, 0, 0)');
      expect(ring.shadow).toBe(`${ring.colour} 0px 0px 0px 1.5px inset`);
      const blue = (await coloursOver(badge)).text;
      expect(blue[2], `the ring's blue in ${scheme}: ${blue}`).toBeGreaterThan(blue[0]);
      if (scheme === 'light') expect(ring.colour).toBe(await cssColour(other, 'hsl(var(--primary-strong))'));
      expect((await coloursOver(badge)).ratio, `the ring's contrast in ${scheme}`).toBeGreaterThanOrEqual(4.5);
      expect(await chip.evaluate((each) => getComputedStyle(each).color)).toBe(await cssColour(other, 'hsl(var(--muted-foreground))'));
      expect((await coloursOver(chip)).ratio, `the muted chip's contrast in ${scheme}`).toBeGreaterThanOrEqual(4.5);
    }
    await other.emulateMedia({ colorScheme: 'light' });

    // An unfold fills it again, orange as its item is urgent.
    await item.root.click();
    await expect(item.root).toHaveAttribute('data-folded', 'false');
    await expect(badge).toHaveAttribute('data-ring', 'false');
    await expect(chip).toHaveAttribute('data-muted', 'false');
    expect(await badge.evaluate((each) => getComputedStyle(each).backgroundColor)).toBe(filled);
    expect(await chip.evaluate((each) => getComputedStyle(each).color)).toBe(soft);

    // A second item counted, the first folded again, fills it too.
    await item.kind.click();
    await expect(item.root).toHaveAttribute('data-folded', 'true');
    await expect(badge).toHaveAttribute('data-ring', 'true');
    await projects.place(id, { kind: 'question', title: 'Which tent?', text: QUESTION });
    await expect(badge).toHaveText('2');
    await expect(badge).toHaveAttribute('data-ring', 'false');
    await expect(chip).toHaveAttribute('data-muted', 'false');
    expect((await projects.list()).find((tab) => tab.id === id)!.badge).toEqual({ count: 2, urgent: true, folded: 1 });
  });
});
