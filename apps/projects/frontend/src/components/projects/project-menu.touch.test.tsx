/** A project's menu and the dialog it asks in on a phone (F2.4, F98.3), at the end of its head: each stands within the window, across. */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { projectHead } from '@/testing/project';
import { WholePhoneHead } from '@/testing/project-head';
import { tapOn } from 'pilot-ui/testing/touch';

test('the menu and its dialog stand within a phone’s window', async () => {
  await page.viewport(390, 844);
  const screen = await mount(<WholePhoneHead project={projectHead()} />);
  await tapOn(screen.getByTestId('project.menu.button'));
  const menu = screen.getByTestId('project.menu');
  await expect.element(menu).toBeVisible();
  expect(boxOf(menu).left).toBeGreaterThanOrEqual(0);
  expect(boxOf(menu).right).toBeLessThanOrEqual(390);

  await tapOn(menu.getByTestId('project.menu.archive'));
  const dialog = page.getByTestId('project.archive-dialog');
  await expect.element(dialog).toBeVisible();
  expect(boxOf(dialog).left).toBeGreaterThanOrEqual(0);
  expect(boxOf(dialog).right).toBeLessThanOrEqual(390);
});
