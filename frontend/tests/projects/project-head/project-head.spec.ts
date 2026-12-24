/**
 * A project's head (F2): the name, the ticket and the repo, linked; its controls, with no Discuss,
 * Documents or handbook button (F2.3); the step button, its reading
 * src/lib/utils/status-labels.test.ts's, its donut and the plan popover
 * src/components/shared/steps-button.browser.test.tsx's and src/components/projects/plan-popover.browser.test.tsx's
 * (F2.2, F3), and the plan's notes (F2.7) plan-notes.browser.test.tsx's beside it; the members (F2.5); the auto pilot switch, the Finished chip in
 * its place (F2.6, F4.1); a draft's head, its menu its one control (F46.2; its panel in
 * draft-panel.spec.ts), and an archived project's head (D012); the unattended flag's icon just
 * before the step button, a draft's before its members (F151.1); everything it opens closed on
 * another project (F1.6). The head stands on the project list's tint, its members ringed in it.
 */

import type { Page } from '@playwright/test';
import type { FormTestEvent } from '@/lib/test/test-events';
import type { People } from '../../support/people';
import type { ProjectHeadPage } from '../../support/page-objects/project-head-page';
import type { TimelinePage } from '../../support/page-objects/timeline-page';
import { lift } from '../../support/chips';
import { cssColour } from '../../support/contrast';
import { test, expect } from '../../support/fixtures';
import { makeUnique, waitTestEvent } from '../../support/helpers';
import { PageFetches } from '../../support/network';
import { projectAddress, type Projects } from '../../support/projects';
import { heardClicks } from '../../support/steps';
import { note, UNATTENDED, step, draftChipAgainstShared, boxOf } from './support';

type Spec = Partial<Parameters<Projects['make']>[0]>;

test.describe('The head', () => {
  test('links the name, the ticket and the repo as links that open a new tab, in the colour of the text around them', async ({
    page,
    backendUrl,
    people,
    projects,
    projectHead,
    links,
  }) => {
    await links.set({ ticket_url_template: `${backendUrl}/tickets/{id}` });
    const me = await people.signIn();
    const name = `${makeUnique('Port')} to pvginkel/Example`;
    const id = await projects.make({ name, ticket: 'PL-7', repo: 'pvginkel/Example', members: [me.handle!] });
    await projectHead.open(id);

    await expect(projectHead.name).toHaveText(name);
    await expect(projectHead.ticket).toHaveText('PL-7');
    await expect(projectHead.repo).toHaveText('pvginkel/Example');
    const ticket = projectHead.ticket.getByRole('link', { name: 'PL-7' });
    await expect(ticket).toHaveAttribute('href', `${backendUrl}/tickets/PL-7`);
    await expect(ticket).toHaveAttribute('target', '_blank');
    for (const repo of [projectHead.repo.getByRole('link'), projectHead.name.getByRole('link', { name: 'pvginkel/Example' })]) {
      await expect(repo).toHaveAttribute('href', 'https://github.com/pvginkel/Example');
      await expect(repo).toHaveAttribute('target', '_blank');
    }

    const style = (property: string) => ticket.evaluate((element, name) => getComputedStyle(element).getPropertyValue(name), property);
    expect(await style('color')).toBe(await projectHead.ticket.evaluate((element) => getComputedStyle(element).color));
    expect(await style('text-decoration-line')).toBe('none');
    await ticket.hover();
    await expect.poll(() => style('text-decoration-line')).toBe('underline');

    // A click opens the ticket in a new tab, the project staying on screen.
    const opened = page.waitForEvent('popup');
    await ticket.click();
    expect((await opened).url()).toBe(`${backendUrl}/tickets/PL-7`);
    await expect(page).toHaveURL(projectAddress(id));
  });

  test('has no Discuss, Documents or handbook button: its controls are the switch, the step button, the plan’s notes and the menu, the icons after the members', async ({
    people,
    projects,
    projectHead,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Controls'), members: [me.handle!], tasks: [step('a', 'in_progress')], notes: [note('one')] });
    await projectHead.open(id);

    expect(await projectHead.controls()).toEqual(['project.autopilot', 'project.step', 'project.notes.button', 'project.menu.button']);
    const [members, notes, menu] = await Promise.all(
      [projectHead.members, projectHead.notesButton, projectHead.menuButton].map(async (locator) => (await locator.boundingBox())!),
    );
    expect(notes.x).toBeGreaterThan(members.x + members.width);
    // Icon buttons side by side touch.
    expect(menu.x).toBeCloseTo(notes.x + notes.width, 0);
  });

  test('stands 10 px above and below its tallest part, the step button, its name at the scale’s large size', async ({ page, people, projects, projectHead }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Size'), members: [me.handle!], tasks: [step('a', 'in_progress')] });
    await projectHead.open(id);

    // The step button, 32 px, the head's rule 1 px under its padding.
    const [head, button] = await Promise.all([projectHead.root, projectHead.step].map(boxOf));
    expect(button.height).toBe(32);
    expect(button.y - head.y).toBe(10);
    expect(head.y + head.height - 1 - (button.y + button.height)).toBe(10);
    const large = await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--text-lg').trim());
    expect(large).toBe('16px');
    await expect(projectHead.name).toHaveCSS('font-size', large);
  });

  test('reads the record again when the window comes back into focus', async ({ page, people, projects, projectHead }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Focus'), members: [me.handle!] });
    await projectHead.open(id);
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'false');

    await projects.transition(id, 'autopilot_on');
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange', { bubbles: true })));
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'true');
  });
});

test.describe('The step button', () => {
});

test.describe('The plan popover', () => {
  test('a press outside it that closes it does nothing else, on a button or a link, a menu’s the same; a press that ends in no click leaves the next one its own', async ({
    page,
    people,
    projects,
    projectHead,
    projectList,
    shell,
  }) => {
    const me = await people.signIn();
    const other = makeUnique('Other');
    const next = await projects.make({ name: other, members: [me.handle!] });
    const id = await projects.make({ name: makeUnique('Closing'), members: [me.handle!], tasks: [step('a', 'in_progress')] });
    await projectHead.open(id);
    const clicks = await heardClicks(page);

    // The popover's closing press, on the menu's button: the menu stays shut until the next.
    await projectHead.step.click();
    await expect(projectHead.plan).toBeVisible();
    expect(await clicks()).toBe(1);
    await projectHead.menuButton.click();
    await expect(projectHead.plan).toHaveCount(0);
    expect(await clicks()).toBe(1);
    await expect(projectHead.menuButton).toHaveAttribute('aria-expanded', 'false');
    await projectHead.menuButton.click();
    await expect(projectHead.menu).toBeVisible();
    expect(await clicks()).toBe(2);

    // The menu's closing press, on a link: the address stays until the next.
    await projectList.tab(other).click();
    await expect(projectHead.menu).toHaveCount(0);
    expect(await clicks()).toBe(2);
    await expect(page).toHaveURL(projectAddress(id));
    await projectList.tab(other).click();
    await expect(page).toHaveURL(projectAddress(next));
    await page.goBack();
    await expect(page).toHaveURL(projectAddress(id));

    // The right button's press closes the popover and has no click: the next press is heard, a
    // key's on a focused button too, which comes with no press before its click.
    await projectHead.step.click();
    await expect(projectHead.plan).toBeVisible();
    await shell.centre.click({ button: 'right', position: { x: 300, y: 400 } });
    await expect(projectHead.plan).toHaveCount(0);
    await projectHead.menuButton.focus();
    await page.keyboard.press('Enter');
    await expect(projectHead.menu).toBeVisible();
  });
});

test.describe('The members', () => {
  // Room for the three whole beside the side panel and the lists' 300 px: a tighter head folds them (tight-head.spec.ts).
  test.use({ viewport: { width: 1320, height: 720 } });

  test('show as avatars in the order they joined, overlapping by 2px, each ringed in the head’s colour, the project list’s tint', async ({
    page,
    people,
    projects,
    projectHead,
  }) => {
    const me = await people.signIn({ name: 'Test Person' });
    const id = await projects.make({ name: makeUnique('Members'), members: ['ben', me.handle!, 'ada'] });
    await projectHead.open(id);

    const avatars = projectHead.members.locator('.avatar');
    await expect(avatars).toHaveText(['BE', 'TP', 'AE']);
    expect(await avatars.evaluateAll((elements) => elements.map((element) => element.getAttribute('title')))).toEqual([
      'Ben Example',
      'Test Person',
      'Ada Example',
    ]);
    expect(await avatars.evaluateAll((elements) => elements.map((element) => element.getAttribute('data-colour')))).toEqual([
      '2',
      String(((me.avatar_slot! - 1) % 6) + 1),
      '1',
    ]);
    const [first, second] = [(await avatars.nth(0).boundingBox())!, (await avatars.nth(1).boundingBox())!];
    expect(second.x).toBeCloseTo(first.x + first.width - 2, 1);

    for (const scheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await expect(page.locator('html')).toHaveAttribute('data-theme', scheme);
      const tint = await cssColour(page, 'hsl(var(--side))');
      await expect(projectHead.root).toHaveCSS('background-color', tint);
      await expect(avatars.nth(1)).toHaveCSS('box-shadow', `${tint} 0px 0px 0px 2px`);
    }
  });
});

/**
 * The chips the Draft chip's lift leaves alone, a work item's env chip and an urgent item's Urgent:
 * their words against a "for" chip's on the same timeline, where the shared style puts them.
 */
async function sharedChipsUnmoved(people: People, projects: Projects, timeline: TimelinePage): Promise<void> {
  const me = await people.signIn();
  const id = await projects.makeWithSession({ name: makeUnique('Chips'), members: [me.handle!, 'ada'] });
  const notice = await projects.place(id, { kind: 'notice', title: 'For Ada', text: '---\nfor: ada\nurgent: true\n---\n\nA note for Ada.\n' });
  const work = await projects.startWork(id, { title: 'Surveying the stylesheets', brief: 'Survey.', cwd: '/work/Example' });
  await projects.environment(id, work);
  await timeline.open(id);
  const shared = await lift(timeline.item(notice).forUser);
  for (const chip of [timeline.item(notice).urgent, timeline.item(work).work.environment]) {
    const own = await lift(chip);
    expect(own.lift).toBeCloseTo(shared.lift, 1);
    expect(own.height).toBeCloseTo(shared.height, 1);
  }
}

/** The switch's flip answered, by the server's yes or its refusal: each in turn, as they come. */
const flipAnswered = (page: Page) =>
  waitTestEvent<FormTestEvent>(page, 'form', (event) => event.formId === 'project.autopilot' && event.phase !== 'submit');

/** Flips the switch through the page once it is answered, and gives the page's sender, which every write of the page names. */
async function flipThrough(page: Page, projectHead: ProjectHeadPage, id: string): Promise<string> {
  const flipped = page.waitForRequest((request) => request.method() === 'POST' && request.url().endsWith(`/api/projects/${id}/transitions`));
  await projectHead.autopilot.click();
  await flipAnswered(page);
  return (await flipped).headers()['x-sender'];
}

/**
 * A transition behind the page's back: naming the page as its sender, it is one the page takes for
 * its own write, which reads nothing on its event.
 */
async function behind(page: Page, backendUrl: string, id: string, kind: string, sender: string): Promise<void> {
  const response = await page.request.post(`${backendUrl}/api/projects/${id}/transitions`, { data: { kind }, headers: { 'X-Sender': sender } });
  expect(response.status(), await response.text()).toBe(201);
}

test.describe('Auto pilot', () => {
  test('the switch flips auto pilot on the record, each way', { tag: '@core' }, async ({ people, projects, projectHead }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Switch'), members: [me.handle!] });
    await projectHead.open(id);

    await expect(projectHead.autopilot).toHaveText('Auto pilot');
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'false');
    await projectHead.autopilot.click();
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'true');
    expect((await projects.head(id)).autopilot).toBe(true);

    await projectHead.autopilot.click();
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'false');
    expect((await projects.head(id)).autopilot).toBe(false);
  });

  test('a fast double tap turns it on once: the second tap, while the first waits, does nothing, and nothing is toasted', async ({
    page,
    people,
    projects,
    projectHead,
    appShell,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Double'), members: [me.handle!] });
    await projectHead.open(id);
    const flips: string[] = [];
    page.on('request', (request) => {
      if (request.method() === 'POST' && request.url().endsWith(`/api/projects/${id}/transitions`)) flips.push(request.postDataJSON().kind);
    });
    const fetches = new PageFetches(page);

    await projectHead.autopilot.dblclick();
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'true');
    await fetches.landed();
    // One press that writes at a time (F148).
    expect(flips).toEqual(['autopilot_on']);
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'true');
    await expect(appShell.toastItems).toHaveCount(0);
    expect((await projects.head(id)).autopilot).toBe(true);
  });

  test('a page left stale behind its back reads the project again on the refusal, and where it stands as asked toasts nothing', async ({
    page,
    backendUrl,
    people,
    projects,
    projectHead,
    appShell,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Stale'), members: [me.handle!] });
    await projectHead.open(id);
    const sender = await flipThrough(page, projectHead, id);
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'true');

    for (const [kind, shown] of [
      ['autopilot_off', 'false'],
      ['autopilot_on', 'true'],
    ] as const) {
      await behind(page, backendUrl, id, kind, sender);
      await expect(projectHead.autopilot).not.toHaveAttribute('aria-checked', shown);
      await projectHead.autopilot.click();
      expect((await flipAnswered(page)).phase).toBe('success');
      await expect(projectHead.autopilot).toHaveAttribute('aria-checked', shown);
      await expect(appShell.toastItems).toHaveCount(0);
    }
  });

  test('a refusal after which the project does not stand as asked toasts the server’s words once, the head read again', async ({
    page,
    backendUrl,
    people,
    projects,
    projectHead,
    appShell,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Refused');
    const id = await projects.make({ name, members: [me.handle!] });
    await projectHead.open(id);
    const sender = await flipThrough(page, projectHead, id);
    await projectHead.autopilot.click();
    await flipAnswered(page);
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'false');
    await behind(page, backendUrl, id, 'finished', sender);
    await expect(projectHead.autopilot).toBeVisible();

    await projectHead.autopilot.click();
    expect((await flipAnswered(page)).phase).toBe('error');
    await expect(projectHead.finished).toBeVisible();
    await expect(appShell.toastItems).toHaveCount(1);
    await expect(appShell.toastItems).toContainText(`Cannot turn auto pilot on for ${name} because it is finished`);
  });

  test('a finished project shows the Finished chip in the switch’s place', async ({ people, projects, projectHead }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Done'), state: 'finished', members: [me.handle!], tasks: [step('a', 'done')] });
    await projectHead.open(id);

    await expect(projectHead.finished).toHaveText('Finished');
    await expect(projectHead.autopilot).toHaveCount(0);
    await expect(projectHead.step).toHaveText('All steps done');
  });
});

test.describe('A draft’s head', () => {
  test('has its name, the Draft chip, its members and its menu, its one control: no switch, step or toggle; its side panel stands on the Draft tab on a wide window', async ({
    people,
    projects,
    projectHead,
    panel,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Draft');
    const named = await projects.make({ name, state: 'draft', members: [me.handle!] });
    const untitled = await projects.make({ state: 'draft', members: [me.handle!] });

    await projectHead.open(named);
    await expect(projectHead.name).toHaveText(name);
    await expect(projectHead.draft).toHaveText('Draft');
    await expect(projectHead.members.locator('.avatar')).toHaveCount(1);
    await expect(projectHead.autopilot).toHaveCount(0);
    await expect(projectHead.step).toHaveCount(0);
    expect(await projectHead.controls()).toEqual(['project.menu.button']);
    await expect(panel.draftTab).toHaveAttribute('aria-selected', 'true');

    await projectHead.open(untitled);
    await expect(projectHead.name).toHaveText('New project');
  });

  test('its Draft chip’s word stands a pixel higher in its pill than a shared chip’s, the pill as high', async ({ people, projects, projectHead, timeline }) => {
    await draftChipAgainstShared(people, projects, projectHead, timeline);
  });

  test('the env chip’s and the Urgent chip’s words stand in their pills where a shared chip’s do, a pill as high: the Draft chip’s lift is its own', async ({
    people,
    projects,
    timeline,
  }) => {
    await sharedChipsUnmoved(people, projects, timeline);
  });
});

test.describe('An archived project’s head', () => {
  test('reads as it was left, marked archived, its switch not to be flipped', async ({ people, projects, projectHead }) => {
    const me = await people.signIn();
    const id = await projects.make({
      name: makeUnique('Archived'),
      archived: true,
      autopilot: true,
      members: [me.handle!],
      tasks: [step('a', 'done'), step('b', 'in_progress')],
      notes: [note('kept')],
    });
    await projectHead.open(id);

    await expect(projectHead.archived).toHaveText('Archived');
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'true');
    await expect(projectHead.autopilot).toBeDisabled();
    await expect(projectHead.step).toHaveText('Step b');
    await expect(projectHead.notesButton).toBeVisible();
  });
});

test.describe('The unattended flag', () => {
  test('is an icon in the primary’s blue just before the step button, in every standing while it is on, its tooltip saying what it means, never a control; an attended project has none', async ({
    page,
    people,
    projects,
    projectHead,
  }) => {
    const me = await people.signIn();
    const parts = { members: [me.handle!], tasks: [step('a', 'in_progress')], notes: [note('one')] };
    const cases: [Spec, string[]][] = [
      [{}, ['project.autopilot', 'project.step', 'project.notes.button', 'project.menu.button']],
      [{ autopilot: true, paused: true }, ['project.autopilot', 'project.step', 'project.notes.button', 'project.menu.button']],
      [{ state: 'finished' }, ['project.step', 'project.notes.button', 'project.menu.button']],
      [{ archived: true }, ['project.autopilot', 'project.step', 'project.notes.button', 'project.menu.button']],
    ];
    for (const [spec, controls] of cases) {
      await projectHead.open(await projects.make({ name: makeUnique('Unattended'), unattended: true, ...parts, ...spec }));
      await expect(projectHead.unattended).toHaveAttribute('title', UNATTENDED);
      await expect(projectHead.unattended).toHaveAccessibleName(UNATTENDED);
      await expect(projectHead.unattended).toHaveText('');
      await expect(projectHead.unattended).toHaveCSS('color', await cssColour(page, 'hsl(var(--primary))'));
      await expect(projectHead.unattended.locator('svg.lucide-bot')).toBeVisible();
      expect(await projectHead.controls()).toEqual(controls);
      // In one row or two (an archived head's at this width), the icon stands just before the step
      // button, nothing between them but the row's gap, level with its ring.
      const [icon, step, ring] = await Promise.all([projectHead.unattended, projectHead.step, projectHead.ring].map(boxOf));
      expect(step.x - (icon.x + icon.width)).toBeCloseTo(12, 0);
      expect(icon.y + icon.height / 2).toBeCloseTo(ring.y + ring.height / 2, 0);
    }

    await projectHead.open(await projects.make({ name: makeUnique('Attended'), ...parts }));
    await expect(projectHead.step).toBeVisible();
    await expect(projectHead.unattended).toHaveCount(0);
  });

  test('a draft’s icon stands in the step button’s place, just before its members, its menu still its one control', async ({ people, projects, projectHead }) => {
    const me = await people.signIn();
    await projectHead.open(await projects.make({ name: makeUnique('Unattended draft'), state: 'draft', unattended: true, members: [me.handle!] }));

    await expect(projectHead.unattended).toHaveAttribute('title', UNATTENDED);
    expect(await projectHead.controls()).toEqual(['project.menu.button']);
    const [chip, icon, members] = await Promise.all([projectHead.draft, projectHead.unattended, projectHead.members].map(boxOf));
    expect(icon.x).toBeGreaterThan(chip.x + chip.width);
    expect(members.x - (icon.x + icon.width)).toBeCloseTo(12, 0);
    expect(icon.y + icon.height / 2).toBeCloseTo(members.y + members.height / 2, 0);
  });
});

test.describe('Switching projects', () => {
  test('closes the plan and the plan’s notes', async ({ page, people, projects, projectHead, projectList }) => {
    const me = await people.signIn();
    const spec = { members: [me.handle!], tasks: [step('a', 'in_progress')], notes: [note('one')] };
    const a = await projects.make({ name: makeUnique('A'), ...spec });
    const b = makeUnique('B');
    const bId = await projects.make({ name: b, ...spec });
    await projectHead.open(a);
    await projectList.tab(b).click();
    await expect(page).toHaveURL(projectAddress(bId));
    await expect(projectHead.name).toHaveText(b);

    // Back and Forward press nothing on the page: only another project closes what is open.
    await projectHead.step.click();
    await expect(projectHead.plan).toBeVisible();
    await page.goBack();
    await expect(page).toHaveURL(projectAddress(a));
    await expect(projectHead.step).toBeVisible();
    await expect(projectHead.plan).toHaveCount(0);

    await projectHead.notesButton.click();
    await expect(projectHead.notes).toBeVisible();
    await page.goForward();
    await expect(page).toHaveURL(projectAddress(bId));
    await expect(projectHead.step).toBeVisible();
    await expect(projectHead.notes).toHaveCount(0);
    await expect(projectHead.plan).toHaveCount(0);
  });
});
