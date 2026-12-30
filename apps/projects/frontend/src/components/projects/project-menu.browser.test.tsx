/**
 * What a project's menu offers by the project's standing (F2.4): Join or Leave, Finish or Reopen, Take
 * the project over while it is unattended, and Archive; on an archived project Bring back alone
 * (D012). A Leave's toast says what it changed (F127). What the dialogs ask is
 * project-menu-dialogs.browser.test.tsx's, a phone's menu autopilot-row.touch.test.tsx's, and that each
 * press reaches the record tests/projects/project-menu.spec.ts's.
 */

import { describe, expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import type { ProjectHead } from '@/hooks/use-projects';
import { textsOf } from 'pilot-ui/testing/boxes';
import { held } from 'pilot-ui/testing/held';
import { mount, newToasts } from '@/testing/mount';
import { projectHead } from '@/testing/project';
import { WholeProjectHead } from '@/testing/project-head';

const TAKE_OVER = 'Take the project over';

const CASES: { of: string; project: Partial<ProjectHead>; items: string[] }[] = [
  { of: 'the person’s open project', project: {}, items: ['Leave the project', 'Finish the project…', 'Archive the project'] },
  { of: 'an open project of others', project: { member: false }, items: ['Join the project', 'Finish the project…', 'Archive the project'] },
  { of: 'the person’s finished project', project: { state: 'finished' }, items: ['Leave the project', 'Reopen the project', 'Archive the project'] },
  { of: 'a draft of others', project: { member: false, state: 'draft' }, items: ['Join the project', 'Archive the project'] },
  { of: 'an archived project', project: { archived: true }, items: ['Bring back'] },
  { of: 'an archived project of others that is finished', project: { member: false, state: 'finished', archived: true }, items: ['Bring back'] },
  { of: 'an unattended project', project: { unattended: true }, items: ['Leave the project', 'Finish the project…', TAKE_OVER, 'Archive the project'] },
  { of: 'an unattended draft of others', project: { member: false, state: 'draft', unattended: true }, items: ['Join the project', TAKE_OVER, 'Archive the project'] },
  { of: 'an unattended finished project', project: { state: 'finished', unattended: true }, items: ['Leave the project', 'Reopen the project', TAKE_OVER, 'Archive the project'] },
  { of: 'an unattended archived project', project: { archived: true, unattended: true }, items: ['Bring back'] },
];

describe('What the project’s menu offers', () => {
  test.each(CASES)('of $of', async ({ project, items }) => {
    await page.viewport(1600, 720);
    const screen = await mount(<WholeProjectHead project={projectHead(project)} width={900} />);
    const menu = screen.getByTestId('project.menu');
    expect(menu.query()).toBeNull();
    await screen.getByTestId('project.menu.button').click();
    await expect.element(menu).toBeVisible();
    expect(textsOf(menu.css('[role="menuitem"], [role="menuitemcheckbox"]'))).toEqual(items);
  });
});

test('Leave on a finished project, once written, only says that the person left', async () => {
  await page.viewport(1600, 720);
  const write = held();
  const onLeave = vi.fn(() => write.promise);
  const toasts = newToasts();
  const screen = await mount(<WholeProjectHead project={projectHead({ state: 'finished' })} width={900} onLeave={onLeave} />, { toasts });
  await screen.getByTestId('project.menu.button').click();
  await screen.getByTestId('project.menu.leave').click();
  expect(onLeave).toHaveBeenCalledOnce();
  expect(toasts.showSuccess).not.toHaveBeenCalled();
  write.resolve();
  await expect.poll(() => toasts.showSuccess.mock.calls).toEqual([['You left Camping.']]);
});
