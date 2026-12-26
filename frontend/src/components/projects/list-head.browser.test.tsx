/**
 * The project list's head as it is sized (F1.8): the find field's text at base size, the one scale's
 * 15px, and New project's icon at 18px, on a phone as off one. That the list draws it, as Chat's
 * list's head is laid out, is tests/projects/list-head.spec.ts's.
 */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { NewProjectButton } from '@/components/projects/project-column';
import { FindField } from '@/components/shared/find-field';
import { mount } from '@/testing/mount';

for (const { where, width, height } of [
  { where: 'off a phone', width: 1280, height: 720 },
  { where: 'on a phone', width: 390, height: 844 },
]) {
  test(`The project list’s head has its find field at base size and New project’s icon at 18px ${where}`, async () => {
    await page.viewport(width, height);
    const screen = await mount(
      <div className="tabs-find">
        <FindField value="" onChange={() => undefined} placeholder="Find a project" testId="find" />
        <NewProjectButton />
      </div>,
    );
    expect(getComputedStyle(screen.getByTestId('find').element()).fontSize).toBe('15px');
    const icon = getComputedStyle(screen.getByRole('link', { name: 'New project' }).css('svg.icon').element());
    expect(parseFloat(icon.width)).toBeCloseTo(18, 1);
    expect(parseFloat(icon.height)).toBeCloseTo(18, 1);
  });
}
