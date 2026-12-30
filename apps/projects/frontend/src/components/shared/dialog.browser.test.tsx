/**
 * A dialog over the page (dialog.tsx): it stands in the page's body, over whichever screen shows, so
 * that Esc closes one its own screen, out of sight, left open; Tab and Shift+Tab stay inside a confirm
 * dialog, Cancel having the focus first; and on a phone it is 32 px of its own short of the window,
 * at the size it is and at one picked, a width in vw being zoomed as any length is.
 */

import { useState } from 'react';
import { Flag } from 'lucide-react';
import { describe, expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { ConfirmDialog, Dialog } from '@/components/shared/dialog';
import { ScreenInView } from '@/hooks/use-screens';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { ShellKeys } from '@/testing/shell-keys';
import { pickSize } from '@/testing/size';

const PHONE = { width: 390, height: 844 };

const finishing = (
  <ConfirmDialog
    title="Finish the project?"
    lines={['Its open items close.']}
    act={{ label: 'Finish', icon: Flag }}
    pending={false}
    onConfirm={() => undefined}
    onCancel={() => undefined}
    testId="finish"
  />
);

test('A dialog left open stands over the screen that shows in its own’s place, where Esc closes it', async () => {
  function Projects() {
    const [open, setOpen] = useState(true);
    return open ? (
      <Dialog title="Finish the project?" onClose={() => setOpen(false)} testId="finish">
        <p>Its open items close.</p>
      </Dialog>
    ) : null;
  }
  const screen = await mount(
    <>
      <ShellKeys />
      <div hidden data-testid="projects">
        <ScreenInView value={false}>
          <Projects />
        </ScreenInView>
      </div>
      <div data-testid="dashboard">The dashboard</div>
    </>,
  );
  const dialog = page.getByTestId('finish');
  await expect.element(dialog).toBeVisible();
  expect(screen.getByTestId('projects').element().contains(dialog.element())).toBe(false);
  await userEvent.keyboard('{Escape}');
  await expect.element(dialog).not.toBeInTheDocument();
});

describe('A confirm dialog', () => {
  test('keeps Tab and Shift+Tab inside it', async () => {
    await mount(
      <>
        <button type="button">Under it</button>
        {finishing}
      </>,
    );
    const [cancel, confirm] = [page.getByTestId('finish.cancel'), page.getByTestId('finish.confirm')];
    await expect.element(cancel).toHaveFocus();
    await userEvent.tab();
    await expect.element(confirm).toHaveFocus();
    await userEvent.tab();
    await expect.element(cancel).toHaveFocus();
    await userEvent.tab({ shift: true });
    await expect.element(confirm).toHaveFocus();
    await userEvent.tab({ shift: true });
    await expect.element(cancel).toHaveFocus();
  });

  for (const [size, step, zoom] of [
    ['100 %', 1, 1],
    ['110 %', 4, 33 / 30],
  ] as const) {
    test(`on a phone is 32 px of its own short of the window, at ${size}`, async () => {
      await page.viewport(PHONE.width, PHONE.height);
      pickSize(step);
      await mount(finishing);
      const box = boxOf(page.getByTestId('finish'));
      expect(box.width).toBeCloseTo(PHONE.width - 32 * zoom, 0);
      expect(box.left).toBeGreaterThanOrEqual(0);
      expect(box.right).toBeLessThanOrEqual(PHONE.width);
    });
  }
});
