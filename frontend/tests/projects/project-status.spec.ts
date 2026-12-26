/**
 * A tab's status icon (F1.3, F141.1) and the pause (F141.2): the project's status as one icon in
 * the live dot's place, on no draft and no finished project, the running glyph pulsing as the dot
 * did; a click, a key or a tap on the phone asks first, in the app's one question under the icon
 * (F67.1; ask.browser.test.tsx), its act Pause on a project that is not paused and Resume on one paused or
 * pausing, in the primary with its glyph and no mark of Pilot's work (F59.3), the icon holding
 * that glyph on its hover's tint while it asks, the pause glyph under the pointer before a pause
 * and the play glyph before a resume; the act pauses or resumes, the question dropped once the list
 * is read again, the focus back on the icon; Cancel, Esc and a press outside, on the desktop and
 * the phone, only dismiss it, the tab not opened; on a touch screen, the phone's home and the side
 * column alike, a tap acts only where its own point lies inside the icon, one beside it that
 * Chromium hands the icon opening the project; a pause while work runs is pausing until its turn
 * ends; a work item started while paused is held until the resume; an archived project's icon is
 * its status alone.
 */

import type { Locator, Page } from '@playwright/test';
import { cssColour } from '../support/contrast';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';
import { heardClicks } from '../support/steps';

const step = (id: string, status: 'pending' | 'in_progress' | 'done') => ({ id, title: `Step ${id}`, status });
const QUESTION = '```question id=Q1\n```\n';

interface Fixtures {
  people: People;
  projects: Projects;
}

/** A project, signed in as its member, with a work item running in the environment its start created. */
async function running({ people, projects }: Fixtures) {
  const me = await people.signIn();
  const name = makeUnique('Running');
  const project = await projects.make({ name, members: [me.handle!], tasks: [step('a', 'in_progress')] });
  const work = await projects.startWork(project, {
    title: 'Surveying the stylesheets',
    brief: 'Survey the stylesheets.',
    cwd: '/work/Example',
  });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
  const { id: environment } = await projects.environment(project, work);
  return { name, project, environment, work };
}

/** Hears the page's clicks from here on: what it returns answers whether the browser gave the last one to a status icon. */
async function lastOnIcon(page: Page): Promise<() => Promise<boolean | null>> {
  await page.evaluate(() => {
    const heard = window as unknown as { clickOnIcon: boolean | null };
    heard.clickOnIcon = null;
    const onClick = (event: MouseEvent) => {
      heard.clickOnIcon = (event.target as Element).closest('[data-testid="projects.tab.status-icon"]') !== null;
    };
    window.addEventListener('click', onClick, { capture: true });
  });
  return () => page.evaluate(() => (window as unknown as { clickOnIcon: boolean | null }).clickOnIcon);
}

/** The points `by` pixels off the icon's box on each side, at its middle; a `by` below zero is inside it. */
async function besideIcon(icon: Locator, by: number) {
  const box = (await icon.boundingBox())!;
  const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
  return {
    right: { x: box.x + box.width + by, y },
    left: { x: box.x - by, y },
    above: { x, y: box.y - by },
    below: { x, y: box.y + box.height + by },
  };
}

test.describe('A tab’s status icon', () => {
  test('is the project’s status, on no draft and no finished project', async ({ people, projects, projectList }) => {
    const me = await people.signIn();
    const member = { members: [me.handle!] };
    const idle = makeUnique('Idle');
    const idleId = await projects.make({ name: idle, tasks: [step('a', 'done'), step('b', 'pending')], ...member });
    const done = makeUnique('Done');
    await projects.make({ name: done, tasks: [step('a', 'done')], ...member });
    const paused = makeUnique('Paused');
    await projects.make({ name: paused, tasks: [step('a', 'pending')], paused: true, ...member });
    const waiting = makeUnique('Waiting');
    const waitingId = await projects.makeWithSession({ name: waiting, ...member });
    await projects.place(waitingId, { kind: 'question', title: 'Which lake?', text: QUESTION });
    const draft = makeUnique('Draft');
    await projects.make({ name: draft, state: 'draft', ...member });
    const finished = makeUnique('Finished');
    await projects.make({ name: finished, state: 'finished', ...member });
    await projectList.open(idleId);

    const listed = await projects.list();
    const statusOf = (name: string) => listed.find((tab) => tab.name === name)!.status;
    for (const [name, status, label] of [
      [idle, 'idle', 'Idle · Pause the project'],
      [done, 'done', 'Every step done · Pause the project'],
      [paused, 'paused', 'Paused · Resume the project'],
      [waiting, 'waiting_on_you', 'Waiting on you · Pause the project'],
    ] as const) {
      expect(statusOf(name)).toBe(status);
      const icon = projectList.statusIcon(name);
      await expect(icon.root).toHaveAttribute('data-status', status);
      await expect(icon.root).toHaveAttribute('role', 'button');
      await expect(icon.root).toHaveAttribute('aria-label', label);
      await expect(icon.rest).toHaveAttribute('data-glyph', status);
      await expect(icon.rest).toBeVisible();
      await expect(icon.hover).toBeHidden();
    }
    // The badge stands beside it.
    await expect(projectList.badge(waiting)).toHaveText('1');
    // The status line is the tab's text as before.
    await expect(projectList.tab(idle).getByTestId('projects.tab.status')).toHaveText('1 of 2 done');

    await expect(projectList.statusIcon(draft).root).toHaveCount(0);
    await projectList.row('finished').root.click();
    await expect(projectList.tab(finished)).toBeVisible();
    await expect(projectList.statusIcon(finished).root).toHaveCount(0);
    expect(statusOf(draft)).toBeNull();
    expect(statusOf(finished)).toBeNull();
  });

  test('a click asks first, its act Pause in the primary with the pause glyph and no mark, the icon holding that glyph on its hover’s tint; the act pauses, the question dropped and the focus back on the icon; a click asks Resume, the play glyph there; the tab is not opened', { tag: '@core' }, async ({
    page,
    people,
    projects,
    projectList,
  }) => {
    const me = await people.signIn();
    const shownId = await projects.make({ name: makeUnique('Shown'), members: [me.handle!] });
    const name = makeUnique('Pause');
    const id = await projects.make({ name, members: [me.handle!], tasks: [step('a', 'pending')] });
    await projectList.open(shownId);
    const icon = projectList.statusIcon(name);
    const ask = projectList.pauseAsk;
    await expect(icon.root).toHaveAttribute('data-status', 'idle');
    const rest = await icon.root.evaluate((element) => getComputedStyle(element).backgroundColor);

    await icon.root.hover();
    await expect(icon.hover).toBeVisible();
    await expect(icon.hover).toHaveAttribute('data-glyph', 'pause');
    await expect(icon.rest).toBeHidden();

    await icon.root.click();
    await expect(ask.root).toHaveText('PauseCancel');
    await expect(ask.yes).toHaveClass(/\bbtn-primary\b/);
    await expect(ask.yes).toHaveAttribute('title', 'Pause the project');
    await expect(ask.yes.locator('svg')).toHaveClass(/\blucide-pause\b/);
    await ask.yes.hover();
    await expect(ask.yes.locator('.job-glyph')).toHaveCount(0);
    await expect(ask.cancel).toBeFocused();
    await expect(icon.root).toHaveAttribute('aria-expanded', 'true');
    // The mouse is on the question, not on the icon, which holds the glyph it asks for on its hover's tint.
    await expect(icon.hover).toBeVisible();
    await expect(icon.rest).toBeHidden();
    await expect(icon.root).toHaveCSS('background-color', await cssColour(page, 'hsl(var(--muted-foreground) / 0.15)'));
    expect(rest).not.toBe(await cssColour(page, 'hsl(var(--muted-foreground) / 0.15)'));
    expect((await projects.head(id)).status).toBe('idle');

    const paused = projectList.written(id, 'paused');
    await ask.yes.click();
    await paused;
    await expect(ask.root).toHaveCount(0);
    await expect(icon.root).toBeFocused();
    await expect(icon.root).toHaveAttribute('data-status', 'paused');
    await expect(icon.root).toHaveAttribute('aria-busy', 'false');
    await expect(icon.hover).toHaveAttribute('data-glyph', 'play');
    await expect(page).toHaveURL(projectAddress(shownId));
    await expect(page.getByRole('dialog')).toHaveCount(0);
    expect((await projects.head(id)).status).toBe('paused');

    await icon.root.click();
    await expect(ask.root).toHaveText('ResumeCancel');
    await expect(ask.yes).toHaveClass(/\bbtn-primary\b/);
    await expect(ask.yes).toHaveAttribute('title', 'Resume the project');
    await expect(ask.yes.locator('svg')).toHaveClass(/\blucide-play\b/);
    await expect(icon.hover).toHaveAttribute('data-glyph', 'play');
    await expect(icon.hover).toBeVisible();
    const resumed = projectList.written(id, 'resumed');
    await ask.yes.click();
    await resumed;
    await expect(ask.root).toHaveCount(0);
    await expect(icon.root).toHaveAttribute('data-status', 'idle');
    await expect(icon.hover).toHaveAttribute('data-glyph', 'pause');
    await expect(page).toHaveURL(projectAddress(shownId));
    expect((await projects.head(id)).status).toBe('idle');

    // Away from the pointer, the status's own glyph.
    await page.mouse.move(0, 0);
    await expect(icon.rest).toBeVisible();
    await expect(icon.rest).toHaveAttribute('data-glyph', 'idle');
    await expect(icon.hover).toBeHidden();
  });

  test('Cancel, Esc, the icon again and a press outside only dismiss the question: nothing is paused, nothing under it acts, the tab is not opened, and the focus is back on the icon', async ({
    page,
    people,
    projects,
    projectList,
  }) => {
    const me = await people.signIn();
    const shownId = await projects.make({ name: makeUnique('Shown'), members: [me.handle!] });
    const name = makeUnique('Dismiss');
    const id = await projects.make({ name, members: [me.handle!] });
    await projectList.open(shownId);
    const icon = projectList.statusIcon(name);
    const ask = projectList.pauseAsk;

    const clicks = await heardClicks(page);
    for (const dismiss of [
      () => ask.cancel.click(),
      () => page.keyboard.press('Escape'),
      () => icon.root.click({ force: true }),
      // The tab's name, its link to the project, under the layer.
      () => projectList.tabName(name).click({ force: true }),
    ]) {
      await icon.root.click();
      await expect(ask.cancel).toBeFocused();
      const heard = await clicks();
      await dismiss();
      await expect(ask.root).toHaveCount(0);
      await expect(icon.root).toBeFocused();
      await expect(icon.root).toHaveAttribute('aria-expanded', 'false');
      expect(await clicks()).toBe(heard);
      await expect(page).toHaveURL(projectAddress(shownId));
    }
    expect((await projects.head(id)).status).toBe('idle');
  });

  test('Enter asks to pause and Space to resume, the tab not opened', async ({ page, people, projects, projectList }) => {
    const me = await people.signIn();
    const shownId = await projects.make({ name: makeUnique('Shown'), members: [me.handle!] });
    const name = makeUnique('Keys');
    const id = await projects.make({ name, members: [me.handle!] });
    await projectList.open(shownId);
    const icon = projectList.statusIcon(name);
    const ask = projectList.pauseAsk;

    await icon.root.focus();
    await page.keyboard.press('Enter');
    await expect(ask.yes).toHaveText('Pause');
    await expect(ask.cancel).toBeFocused();
    const paused = projectList.written(id, 'paused');
    await ask.yes.press('Enter');
    await paused;
    await expect(icon.root).toHaveAttribute('data-status', 'paused');
    await expect(icon.root).toBeFocused();

    await page.keyboard.press(' ');
    await expect(ask.yes).toHaveText('Resume');
    const resumed = projectList.written(id, 'resumed');
    await ask.yes.press(' ');
    await resumed;
    await expect(icon.root).toHaveAttribute('data-status', 'idle');
    await expect(page).toHaveURL(projectAddress(shownId));
  });

  test('running, the glyph pulses; a pause is pausing until the turn ends, then paused; a resume while pausing cancels it', async ({
    page,
    people,
    projects,
    controller,
    projectList,
  }) => {
    const { name, project, environment } = await running({ people, projects });
    await projectList.open(project);
    const icon = projectList.statusIcon(name);
    await expect(icon.root).toHaveAttribute('data-status', 'running');
    await expect(icon.rest).toHaveAttribute('data-glyph', 'running');
    expect(await icon.rest.evaluate((element) => getComputedStyle(element).animationName)).toBe('live-pulse');

    const paused = projectList.written(project, 'paused');
    await icon.root.click();
    await projectList.pauseAsk.yes.click();
    await paused;
    await expect(icon.root).toHaveAttribute('data-status', 'pausing');
    await expect(icon.root).toHaveAttribute('aria-label', 'Pausing · Resume the project');

    const resumed = projectList.written(project, 'resumed');
    await icon.root.click();
    await expect(projectList.pauseAsk.yes).toHaveText('Resume');
    await projectList.pauseAsk.yes.click();
    await resumed;
    await expect(icon.root).toHaveAttribute('data-status', 'running');

    const pausedAgain = projectList.written(project, 'paused');
    await icon.root.click();
    await projectList.pauseAsk.yes.click();
    await pausedAgain;
    await expect(icon.root).toHaveAttribute('data-status', 'pausing');
    // The turn runs to its end; the tab follows without a read of its own.
    await page.mouse.move(0, 0);
    await controller.finish(environment, 'claude-1');
    await expect(icon.root).toHaveAttribute('data-status', 'paused');
    await expect(icon.rest).toHaveAttribute('data-glyph', 'paused');
  });

  test('a work item started while paused is held, its line saying so, and runs once the icon resumes the project', async ({
    people,
    projects,
    projectList,
    timeline,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Held');
    const project = await projects.make({ name, members: [me.handle!] });
    await timeline.open(project);
    const icon = projectList.statusIcon(name);
    const paused = projectList.written(project, 'paused');
    await icon.root.click();
    await projectList.pauseAsk.yes.click();
    await paused;

    const work = await projects.startWork(project, {
      title: 'Surveying the stylesheets',
      brief: 'Survey the stylesheets.',
      cwd: '/work/Example',
    });
    const item = timeline.item(work).work;
    await expect(item.line).toHaveAttribute('data-state', 'held');
    await expect(item.cue).toHaveText('Paused');

    const resumed = projectList.written(project, 'resumed');
    await icon.root.click();
    await projectList.pauseAsk.yes.click();
    await resumed;
    await expect(item.line).toHaveAttribute('data-state', 'running');
    await expect(icon.root).toHaveAttribute('data-status', 'running');
  });

  test('on an archived project is its status alone, not the pause', async ({ people, projects, projectList }) => {
    const me = await people.signIn();
    const name = makeUnique('Archived');
    await projects.make({ name, members: [me.handle!], archived: true, paused: true });
    const shownId = await projects.make({ name: makeUnique('Shown'), members: [me.handle!] });
    await projectList.open(shownId);
    await projectList.row('archived').root.click();

    const icon = projectList.statusIcon(name, projectList.view('archived').root);
    await expect(icon.root).toHaveAttribute('data-status', 'paused');
    await expect(icon.root).toHaveAttribute('role', 'img');
    await expect(icon.root).toHaveAttribute('aria-label', 'Paused');
    await expect(icon.hover).toHaveCount(0);
  });
});

test.describe('A tab’s status icon on the phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test('a tap on a row of the home asks to pause, its act pausing, and a tap asks to resume, its act resuming, the home staying where it is', async ({
    page,
    people,
    projects,
    projectList,
    shell,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Tap');
    const id = await projects.make({ name, members: [me.handle!] });
    await shell.open('/');
    await expect(shell.home).toBeVisible();
    const icon = projectList.statusIcon(name);
    const ask = projectList.pauseAsk;

    await icon.root.tap();
    await expect(ask.yes).toHaveText('Pause');
    await expect(ask.root).toBeInViewport({ ratio: 1 });
    const paused = projectList.written(id, 'paused');
    await ask.yes.tap();
    await paused;
    await expect(ask.root).toHaveCount(0);
    await expect(icon.root).toHaveAttribute('data-status', 'paused');
    await expect(shell.home).toBeVisible();
    await expect(page).toHaveURL('/');

    await icon.root.tap();
    await expect(ask.yes).toHaveText('Resume');
    const resumed = projectList.written(id, 'resumed');
    await ask.yes.tap();
    await resumed;
    await expect(icon.root).toHaveAttribute('data-status', 'idle');
    await expect(page).toHaveURL('/');
  });

  test('a tap outside the question only dismisses it: the row under it opens nothing, nothing is paused, the home staying where it is', async ({
    page,
    people,
    projects,
    projectList,
    shell,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Outside');
    const id = await projects.make({ name, members: [me.handle!] });
    await shell.open('/');
    await expect(shell.home).toBeVisible();
    const icon = projectList.statusIcon(name);
    const ask = projectList.pauseAsk;

    await icon.root.tap();
    await expect(ask.cancel).toBeFocused();
    const clicks = await heardClicks(page);
    // The row's name, its link to the project, under the layer.
    const row = (await projectList.tabName(name).boundingBox())!;
    await page.touchscreen.tap(row.x + 4, row.y + row.height / 2);
    await expect(ask.root).toHaveCount(0);
    await expect(icon.root).toBeFocused();
    expect(await clicks()).toBe(0);
    await expect(shell.home).toBeVisible();
    await expect(page).toHaveURL('/');
    expect((await projects.head(id)).status).toBe('idle');
  });

  test('a tap a few pixels beside the icon, which the browser hands the icon, opens the project and asks nothing; one at its edge inside it asks', async ({
    page,
    people,
    projects,
    projectList,
    shell,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Beside');
    const id = await projects.make({ name, members: [me.handle!] });
    await shell.open('/');
    await expect(shell.home).toBeVisible();
    const icon = projectList.statusIcon(name).root;
    const ask = projectList.pauseAsk;
    const onIcon = await lastOnIcon(page);

    for (const side of ['right', 'left', 'above', 'below'] as const) {
      const at = (await besideIcon(icon, 3))[side];
      await page.touchscreen.tap(at.x, at.y);
      await expect(page, side).toHaveURL(projectAddress(id));
      expect(await onIcon(), side).toBe(true);
      await expect(ask.root).toHaveCount(0);
      await page.goBack();
      await expect(shell.home).toBeVisible();
    }
    expect((await projects.head(id)).status).toBe('idle');

    const inside = (await besideIcon(icon, -2)).right;
    await page.touchscreen.tap(inside.x, inside.y);
    await expect(ask.yes).toHaveText('Pause');
    await expect(page).toHaveURL('/');
  });

  test('shows the status, not the next action’s glyph, under the hover a phone keeps after a tap', async ({ page, people, projects, projectList, shell }) => {
    const me = await people.signIn();
    const name = makeUnique('Sticky');
    await projects.make({ name, members: [me.handle!] });
    await shell.open('/');
    await expect(shell.home).toBeVisible();
    const icon = projectList.statusIcon(name);

    // A phone cannot hover, and keeps :hover on what it tapped until the next tap elsewhere.
    expect(await page.evaluate(() => window.matchMedia('(hover: hover)').matches)).toBe(false);
    await icon.root.hover();
    await expect(icon.rest).toBeVisible();
    await expect(icon.hover).toBeHidden();
  });
});

test.describe('A tab’s status icon in the side column on a touch screen', () => {
  test.use({ hasTouch: true });

  test('a tap at the icon asks; one a few pixels beside it opens the project; after it a click no pointer made, as a screen reader’s, asks, and so do a key and the mouse at the icon’s edge', async ({
    page,
    people,
    projects,
    projectList,
  }) => {
    const me = await people.signIn();
    const shownId = await projects.make({ name: makeUnique('Shown'), members: [me.handle!] });
    const name = makeUnique('Column');
    const id = await projects.make({ name, members: [me.handle!] });
    await projectList.open(shownId);
    const icon = projectList.statusIcon(name).root;
    const ask = projectList.pauseAsk;
    const onIcon = await lastOnIcon(page);

    await icon.tap();
    await expect(ask.yes).toHaveText('Pause');
    await expect(page).toHaveURL(projectAddress(shownId));
    await ask.cancel.tap();
    await expect(ask.root).toHaveCount(0);

    const beside = (await besideIcon(icon, 3)).right;
    await page.touchscreen.tap(beside.x, beside.y);
    await expect(page).toHaveURL(projectAddress(id));
    expect(await onIcon()).toBe(true);
    await expect(ask.root).toHaveCount(0);

    const edge = (await besideIcon(icon, -1)).right;
    const click = () => icon.evaluate((element: HTMLElement) => element.click());
    for (const press of [click, () => icon.press('Enter'), () => page.mouse.click(edge.x, edge.y)]) {
      await press();
      await expect(ask.yes).toHaveText('Pause');
      await page.keyboard.press('Escape');
      await expect(ask.root).toHaveCount(0);
    }
    expect((await projects.head(id)).status).toBe('idle');
  });
});
