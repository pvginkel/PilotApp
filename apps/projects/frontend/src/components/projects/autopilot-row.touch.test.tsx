/**
 * Auto pilot on a phone (F4.5): its switch the first row of the project's menu, auto pilot's mark, its
 * name and the switch at the row's end, a press turning it with the menu open and the focus where it
 * is; where it asks first (F4.2) the press opens the head's switch's dialog, the menu closing under it;
 * a draft's, a finished and an archived project's menu without the row. That the press reaches the
 * record is tests/projects/phone-autopilot.spec.ts's; the warning triangle, alone in the head, is
 * autopilot-warning.touch.test.tsx's.
 */

import { describe, expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import type { useFlipPress } from '@/hooks/use-autopilot-flip';
import type { ProjectHead } from '@/hooks/use-projects';
import { expectAutopilotIcon } from '@/testing/autopilot-icon';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { held } from 'pilot-ui/testing/held';
import { mount } from '@/testing/mount';
import { projectHead } from '@/testing/project';
import { WholePhoneHead } from '@/testing/project-head';
import { tap, tapOn } from 'pilot-ui/testing/touch';

type OnFlip = Parameters<typeof useFlipPress>[1];

/** What a phone's size makes of the page's pixels. */
const PHONE_ZOOM = 32 / 30;

/** The head of a project on a phone, its flips the test's call, drawn again with `redraw` as the record's next change leaves it. */
async function drawn(project: Partial<ProjectHead> = {}, written: () => Promise<void> = () => Promise.resolve()) {
  await page.viewport(390, 844);
  const onFlip = vi.fn<OnFlip>(written);
  const head = (over: Partial<ProjectHead>) => <WholePhoneHead project={projectHead({ ...project, ...over })} onFlip={onFlip} />;
  const screen = await mount(head({}));
  const menu = screen.getByTestId('project.menu');
  return {
    screen,
    onFlip,
    menu,
    button: screen.getByTestId('project.menu.button'),
    items: menu.css('[role="menuitem"], [role="menuitemcheckbox"]'),
    row: menu.getByTestId('project.menu.autopilot'),
    redraw: (over: Partial<ProjectHead>) => screen.rerender(head(over)),
  };
}

describe('Auto pilot on a phone', () => {
  test('is the menu’s first row, its mark, its name and the switch at the row’s end, and none in the head; a tap turns it on and off, the menu staying open', async () => {
    const { screen, onFlip, button, menu, items, row, redraw } = await drawn();
    const track = row.css('.track');

    await tapOn(button);
    await expect.element(menu).toBeVisible();
    expect(screen.getByTestId('project.autopilot').query()).toBeNull();
    expect(textsOf(items)).toEqual(['Auto pilot', 'Leave the project', 'Finish the project…', 'Archive the project']);
    expect(items.elements()[0]).toBe(row.element());
    await expect.element(row).toHaveRole('menuitemcheckbox');
    await expect.element(row).toHaveAccessibleName('Auto pilot');
    await expect.element(row).toHaveAttribute('title', 'Auto pilot hands the project to Pilot; it still asks on the held column');
    await expect.element(row).toHaveAttribute('aria-checked', 'false');
    expectAutopilotIcon(row);
    // The mark stands where the other rows' icons do, and the switch ends the row, level with its words.
    const [mark, next] = items.css('svg').elements().map((icon) => icon.getBoundingClientRect());
    const [own, end] = [boxOf(row), boxOf(track)];
    expect(mark!.x).toBeCloseTo(next!.x, 1);
    expect(mark!.width).toBeCloseTo(next!.width, 1);
    expect(own.right - end.right).toBeCloseTo(10 * PHONE_ZOOM, 1);
    expect(end.width).toBeCloseTo(32 * PHONE_ZOOM, 1);
    expect(end.y + end.height / 2).toBeCloseTo(own.y + own.height / 2, -1);

    await tapOn(row);
    expect(onFlip.mock.calls).toEqual([[{ kind: 'autopilot_on' }]]);
    await redraw({ autopilot: true });
    await expect.element(row).toHaveAttribute('aria-checked', 'true');
    await expect.poll(() => getComputedStyle(track.element()).backgroundColor).toBe(cssColour('hsl(var(--primary))'));
    await expect.element(menu).toBeVisible();

    await tapOn(row);
    expect(onFlip.mock.calls.slice(1)).toEqual([[{ kind: 'autopilot_off' }]]);
    await redraw({ autopilot: false });
    await expect.element(row).toHaveAttribute('aria-checked', 'false');
    await expect.element(menu).toBeVisible();

    await tap({ x: 100, y: 600 });
    await expect.element(menu).not.toBeInTheDocument();
  });

  test('takes the focus as the menu opens and turns on Enter, the focus and the menu staying', async () => {
    const write = held();
    const { screen, onFlip, button, row, redraw } = await drawn({}, () => write.promise);
    const leave = screen.getByTestId('project.menu.leave');

    (button.element() as HTMLElement).focus();
    await userEvent.keyboard('{Enter}');
    await expect.element(row).toHaveFocus();
    await userEvent.keyboard('{Enter}');
    expect(onFlip.mock.calls).toEqual([[{ kind: 'autopilot_on' }]]);
    await expect.element(row).toHaveFocus();
    await redraw({ autopilot: true });
    write.resolve();
    await expect.element(row).toHaveAttribute('aria-checked', 'true');
    await expect.element(row).toHaveFocus();
    await userEvent.keyboard('{ArrowDown}');
    await expect.element(leave).toHaveFocus();
    await userEvent.keyboard('{ArrowUp}');
    await expect.element(row).toHaveFocus();
  });

  test('asks first where confirmations it would take are open: the dialog, the menu closing under it, its Yes and its No each turning it on', async () => {
    const { onFlip, button, menu, row, redraw } = await drawn({ autopilot_may_take: 1 });
    const dialog = page.getByTestId('project.autopilot-dialog');
    const [no, yes] = [page.getByTestId('project.autopilot-dialog.no'), page.getByTestId('project.autopilot-dialog.yes')];

    await tapOn(button);
    await tapOn(row);
    await expect.element(dialog).toBeVisible();
    await expect.element(page.getByTestId('project.autopilot-dialog.title')).toHaveTextContent('Answer what auto pilot would take?');
    await expect.element(no).toHaveFocus();
    await expect.element(menu).not.toBeInTheDocument();
    expect(onFlip).not.toHaveBeenCalled();

    await tapOn(no);
    await expect.element(dialog).not.toBeInTheDocument();
    await expect.element(button).toHaveFocus();
    expect(menu.query()).toBeNull();
    expect(onFlip.mock.calls).toEqual([[{ kind: 'autopilot_on' }]]);
    await redraw({ autopilot: true });

    // Turning it off asks nothing, so the menu stays; on again, it asks again.
    await tapOn(button);
    await expect.element(row).toHaveAttribute('aria-checked', 'true');
    await tapOn(row);
    expect(onFlip.mock.calls.slice(1)).toEqual([[{ kind: 'autopilot_off' }]]);
    await redraw({ autopilot: false });
    await expect.element(row).toHaveAttribute('aria-checked', 'false');
    await expect.element(menu).toBeVisible();
    expect(dialog.query()).toBeNull();
    await tapOn(row);
    await expect.element(dialog).toBeVisible();
    await expect.element(menu).not.toBeInTheDocument();

    await tapOn(yes);
    await expect.element(dialog).not.toBeInTheDocument();
    expect(onFlip.mock.calls.slice(2)).toEqual([[{ kind: 'autopilot_on', answer_confirmations: true }]]);
    await redraw({ autopilot: true, autopilot_may_take: 0 });
    await tapOn(button);
    await expect.element(row).toHaveAttribute('aria-checked', 'true');
  });

  test.each<{ of: string; project: Partial<ProjectHead>; items: string[] }>([
    { of: 'a draft', project: { state: 'draft' }, items: ['Leave the project', 'Archive the project'] },
    { of: 'a finished project', project: { state: 'finished' }, items: ['Leave the project', 'Reopen the project', 'Archive the project'] },
    { of: 'an archived project', project: { archived: true }, items: ['Bring back'] },
    { of: 'an archived project that is finished', project: { state: 'finished', archived: true }, items: ['Bring back'] },
  ])('has no row in the menu of $of', async ({ project, items: shown }) => {
    const { button, menu, items } = await drawn(project);
    await tapOn(button);
    await expect.element(menu).toBeVisible();
    expect(textsOf(items)).toEqual(shown);
  });
});
