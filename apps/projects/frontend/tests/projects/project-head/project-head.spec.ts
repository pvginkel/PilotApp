/**
 * A project's head (F2) on the record: its ticket, linked by the deployment's settings, and its repo,
 * read again when the window comes back into focus; the auto pilot switch, its flip on the record
 * and what a refused one does (F4.1); everything it opens closed on another project (F1.6). What the
 * head draws of a project, whole, is src/components/projects/project-head.browser.test.tsx's, and in a
 * tight page tight-head.browser.test.tsx's beside it; its step button's reading is
 * src/lib/utils/status-labels.test.ts's; its plan, whose steps' notes are plan-steps.spec.ts's, and
 * the plan's notes (F2.7) are plan-popover.browser.test.tsx's and plan-notes.browser.test.tsx's.
 */

import type { Page } from '@playwright/test';
import type { FormTestEvent } from '@/lib/test/test-events';
import type { ProjectHeadPage } from '../../support/page-objects/project-head-page';
import { test, expect } from '../../support/fixtures';
import { makeUnique, waitTestEvent } from '../../support/helpers';
import { projectAddress } from '../../support/projects';
import { note, step } from './support';

/** The switch's flip answered, by the server's yes or its refusal: each in turn, as they come. */
const flipAnswered = (page: Page) =>
  waitTestEvent<FormTestEvent>(page, 'form', (event) => event.formId === 'project.autopilot' && event.phase !== 'submit');

/** Flips the switch through the page once it is answered, and gives the page's sender, which every write of the page names. */
async function flipThrough(page: Page, projectHead: ProjectHeadPage, id: string): Promise<string> {
  const flipped = page.waitForRequest((request) => request.method() === 'POST' && request.url().endsWith(`/api/projects/ui/projects/${id}/transitions`));
  await projectHead.autopilot.click();
  await flipAnswered(page);
  return (await flipped).headers()['x-sender'];
}

/**
 * A transition behind the page's back: naming the page as its sender, it is one the page takes for
 * its own write, which reads nothing on its event.
 */
async function behind(page: Page, backendUrl: string, id: string, kind: string, sender: string): Promise<void> {
  const response = await page.request.post(`${backendUrl}/api/projects/ui/projects/${id}/transitions`, { data: { kind }, headers: { 'X-Sender': sender } });
  expect(response.status(), await response.text()).toBe(201);
}

test.describe('The head', () => {
  test('reads the record again when the window comes back into focus', { tag: '@cache' }, async ({
    page,
    backendUrl,
    people,
    projects,
    projectHead,
    links,
  }) => {
    await links.set({ ticket_url_template: `${backendUrl}/tickets/{id}` });
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Focus'), ticket: 'PL-7', repo: 'pvginkel/Example', members: [me.handle!] });
    await projectHead.open(id);
    // The record as first read: its ticket, linked by the deployment's settings, and its repo.
    await expect(projectHead.ticket.getByRole('link', { name: 'PL-7' })).toHaveAttribute('href', `${backendUrl}/tickets/PL-7`);
    await expect(projectHead.repo).toHaveText('pvginkel/Example');
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'false');

    // Behind the page's back, so that its return to focus alone has it read.
    const sender = await flipThrough(page, projectHead, id);
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'true');
    await behind(page, backendUrl, id, 'autopilot_off', sender);
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'true');
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange', { bubbles: true })));
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'false');

    // Archived, its switch is not to be flipped.
    await behind(page, backendUrl, id, 'archived', sender);
    await expect(projectHead.archived).toHaveCount(0);
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange', { bubbles: true })));
    await expect(projectHead.archived).toBeVisible();
    await expect(projectHead.autopilot).toBeDisabled();
  });
});

test.describe('Auto pilot', () => {
  test('the switch flips auto pilot on the record, each way', { tag: ['@core', '@wire'] }, async ({ people, projects, projectHead }) => {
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

  test('a page left stale behind its back reads the project again on the refusal, and where it stands as asked toasts nothing', { tag: '@wire' }, async ({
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

  test('a refusal after which the project does not stand as asked toasts the server’s words once, the head read again', { tag: '@wire' }, async ({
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
});

test.describe('Switching projects', () => {
  test('closes the plan and the plan’s notes', { tag: '@flow' }, async ({ page, people, projects, projectHead, projectList }) => {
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
