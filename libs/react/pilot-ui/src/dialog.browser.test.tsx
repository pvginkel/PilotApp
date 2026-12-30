/**
 * A dialog over the page (dialog.tsx): it stands in the page's body, over whichever screen shows, so
 * that Esc closes one its own screen, out of sight, left open; Tab and Shift+Tab stay inside a confirm
 * dialog, Cancel having the focus first; and on a phone it is 32 px of its own short of the window,
 * whatever the page's zoom, a width in vw being zoomed as any length is. Its look is there in both themes.
 */

import { useRef, useState } from 'react';
import { Flag } from 'lucide-react';
import { describe, expect, test, vi } from 'vitest';
import { commands, page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { ConfirmDialog, Dialog } from './dialog';
import { InView } from './escape';
import { boxOf } from './testing/boxes';
import { advance, stopClock } from './testing/clock';
import { cssColour } from './testing/colours';
import { zoomPage } from './zoom';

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
  function Screen() {
    const [open, setOpen] = useState(true);
    return open ? (
      <Dialog title="Finish the project?" onClose={() => setOpen(false)} testId="finish">
        <p>Its open items close.</p>
      </Dialog>
    ) : null;
  }
  const screen = await render(
    <>
      <div hidden data-testid="screen">
        <InView value={false}>
          <Screen />
        </InView>
      </div>
      <div>Another screen</div>
    </>,
  );
  const dialog = page.getByTestId('finish');
  await expect.element(dialog).toBeVisible();
  expect(screen.getByTestId('screen').element().contains(dialog.element())).toBe(false);
  await userEvent.keyboard('{Escape}');
  await expect.element(dialog).not.toBeInTheDocument();
});

describe('A confirm dialog', () => {
  test('keeps Tab and Shift+Tab inside it', async () => {
    await render(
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

  for (const [size, zoom] of [
    ['100 %', 1],
    ['110 %', 33 / 30],
  ] as const) {
    test(`on a phone is 32 px of its own short of the window, at ${size}`, async () => {
      await page.viewport(PHONE.width, PHONE.height);
      zoomPage(zoom);
      await render(finishing);
      const box = boxOf(page.getByTestId('finish'));
      expect(box.width).toBeCloseTo(PHONE.width - 32 * zoom, 0);
      expect(box.left).toBeGreaterThanOrEqual(0);
      expect(box.right).toBeLessThanOrEqual(PHONE.width);
    });
  }
});

test('A click beside a dialog closes it, the focus back on what had it, or on what its user says', async () => {
  function Camp({ back }: { back: boolean }) {
    const [open, setOpen] = useState(false);
    const other = useRef<HTMLButtonElement>(null);
    return (
      <>
        <button type="button" onClick={() => setOpen(true)}>
          Strike
        </button>
        <button ref={other} type="button">
          Pitch
        </button>
        {open && (
          <Dialog title="Strike the camp?" onClose={() => setOpen(false)} returnFocus={back ? other : undefined} testId="strike">
            <p>The tents come down.</p>
          </Dialog>
        )}
      </>
    );
  }
  const screen = await render(<Camp back={false} />);
  for (const [back, name] of [
    [false, 'Strike'],
    [true, 'Pitch'],
  ] as const) {
    await screen.rerender(<Camp back={back} />);
    await screen.getByRole('button', { name: 'Strike' }).click();
    const dialog = page.getByRole('dialog', { name: 'Strike the camp?' });
    await dialog.getByText('The tents come down.').click();
    await expect.element(dialog).toBeVisible();
    await userEvent.pointer({ coords: { x: 4, y: 4 }, keys: '[MouseLeft]' });
    await expect.element(dialog).not.toBeInTheDocument();
    await expect.element(screen.getByRole('button', { name })).toHaveFocus();
  }
});

test('A confirm dialog whose act is on its way shows its spinner, and nothing but the answer closes it', async () => {
  stopClock();
  const [onCancel, onConfirm] = [vi.fn(), vi.fn()];
  const ui = (pending: boolean) => (
    <ConfirmDialog title="Strike the camp?" lines={['The tents come down.']} note="It rains." act={{ label: 'Strike', icon: Flag }} pending={pending} onConfirm={onConfirm} onCancel={onCancel} testId="strike" />
  );
  const screen = await render(ui(false));
  const confirm = page.getByTestId('strike.confirm');
  await expect.element(page.getByTestId('strike.note')).toHaveTextContent('It rains.');
  await confirm.click();
  expect(onConfirm).toHaveBeenCalledOnce();

  await screen.rerender(ui(true));
  await advance(333);
  await expect.element(confirm).toBeDisabled();
  await expect.element(confirm.css('.spinner')).toBeInTheDocument();
  await userEvent.keyboard('{Escape}');
  await userEvent.pointer({ coords: { x: 4, y: 4 }, keys: '[MouseLeft]' });
  expect(onCancel).not.toHaveBeenCalled();
  await screen.rerender(ui(false));
  await userEvent.keyboard('{Escape}');
  expect(onCancel).toHaveBeenCalledOnce();
});

test.each(['light', 'dark'] as const)('In the %s theme a dialog stands in the window’s middle on the page’s ground, the page darkened behind it', async (theme) => {
  await commands.emulateMedia({ colorScheme: theme });
  await render(finishing);
  const dialog = page.getByTestId('finish');
  await expect.element(dialog).toHaveStyle({ backgroundColor: cssColour('hsl(var(--background))'), borderTopColor: cssColour('hsl(var(--border))') });
  await expect.element(page.getByTestId('finish.title')).toHaveStyle({ fontSize: '16px', fontWeight: '700' });
  const [box, behind] = [boxOf(dialog), page.getByTestId('finish.backdrop')];
  expect([box.left + box.width / 2, box.top + box.height / 2]).toEqual([innerWidth / 2, expect.closeTo(innerHeight / 2, 0)]);
  await expect.element(behind).toHaveStyle({ backgroundColor: 'rgba(0, 0, 0, 0.35)' });
  expect(boxOf(behind)).toMatchObject({ width: innerWidth, height: innerHeight });
});
