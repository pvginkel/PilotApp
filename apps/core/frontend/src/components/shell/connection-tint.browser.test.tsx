/**
 * The tint of a dropped or slow connection (connection-tint.tsx; F149): when it comes and goes, what it says, and that
 * it takes every press over what is open, an open dialog and an open menu standing as they stood once it lifts. That
 * the stream and the calls bring it, over an app's frame too, is tests/shell/connection.spec.ts's.
 */

import { useState } from 'react';
import { Dialog } from 'pilot-ui';
import { boxOf } from 'pilot-ui/testing/boxes';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { expect, onTestFinished, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { AvatarMenu } from '@/components/shell/avatar-menu';
import { ConnectionTint } from '@/components/shell/connection-tint';
import { person } from '@/testing/people';

/** Its words, or null while it isn't there. */
const badge = () => document.querySelector('[data-testid="shell.connection.badge"]')?.textContent ?? null;

/** Beside the dialog and the menu alike, in the window's corner. */
const BESIDE = { x: 4, y: 4 };

/** The test id of what a press at the place lands on. */
const landsOn = ({ x, y }: { x: number; y: number }) => document.elementFromPoint(x, y)?.closest('[data-testid]')?.getAttribute('data-testid');

test('it comes 3 seconds after the stream went, says so once an attempt has failed, and goes as the stream is back', async () => {
  stopClock();
  const screen = await render(<ConnectionTint stream="connecting" slow={false} />);
  // As the page is opened too.
  await advance(2999);
  expect(badge()).toBeNull();
  await advance(1);
  expect(badge()).toBe('Connecting…');
  await screen.rerender(<ConnectionTint stream="retrying" slow={false} />);
  expect(badge()).toBe('Retrying…');
  await screen.rerender(<ConnectionTint stream="stands" slow={false} />);
  expect(badge()).toBeNull();

  // An attempt that fails begins no new wait.
  await screen.rerender(<ConnectionTint stream="connecting" slow={false} />);
  await advance(2000);
  await screen.rerender(<ConnectionTint stream="retrying" slow={false} />);
  await advance(999);
  expect(badge()).toBeNull();
  await advance(1);
  expect(badge()).toBe('Retrying…');
});

test('one that is back within that time brings none', async () => {
  stopClock();
  const screen = await render(<ConnectionTint stream="connecting" slow={false} />);
  await advance(2500);
  await screen.rerender(<ConnectionTint stream="stands" slow={false} />);
  await advance(60_000);
  expect(badge()).toBeNull();
});

test('it is there at once for a slow call and for a browser that is offline, while the stream stands', async () => {
  const online = vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true);
  onTestFinished(() => online.mockRestore());
  const screen = await render(<ConnectionTint stream="stands" slow />);
  expect(badge()).toBe('Connecting…');
  await screen.rerender(<ConnectionTint stream="stands" slow={false} />);
  expect(badge()).toBeNull();

  online.mockReturnValue(false);
  window.dispatchEvent(new Event('offline'));
  await expect.poll(badge).toBe('Connecting…');
  online.mockReturnValue(true);
  window.dispatchEvent(new Event('online'));
  await expect.poll(badge).toBeNull();
});

/** A dialog as a page opens and closes it, under the tint while the page is `down`. */
function Asked({ down }: { down: boolean }) {
  const [open, setOpen] = useState(true);
  return (
    <>
      {open && (
        <Dialog title="Leave the harbour?" onClose={() => setOpen(false)} testId="ask">
          The tide is out.
        </Dialog>
      )}
      <ConnectionTint stream="stands" slow={down} />
    </>
  );
}

test('it takes every press over an open dialog, in it and beside it, and the dialog stands as it stood', async () => {
  const screen = await render(<Asked down={false} />);
  const dialog = screen.getByTestId('ask');
  await expect.element(dialog).toBeVisible();
  const { left, top } = boxOf(dialog);

  await screen.rerender(<Asked down />);
  const tint = screen.getByTestId('shell.connection');
  for (const position of [{ x: left + 4, y: top + 4 }, BESIDE]) {
    expect(landsOn(position)).toBe('shell.connection');
    await tint.click({ position });
  }
  await expect.element(dialog).toBeVisible();

  await screen.rerender(<Asked down={false} />);
  await expect.element(tint).not.toBeInTheDocument();
  await expect.element(dialog).toBeVisible();
  await userEvent.keyboard('{Escape}');
  await expect.element(dialog).not.toBeInTheDocument();
});

test('it takes a press over an open menu, which stands as it stood', async () => {
  const menuUnder = (down: boolean) => (
    <>
      <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
        <AvatarMenu self={person()} onProfile={vi.fn()} onSignOut={vi.fn()} />
      </div>
      <ConnectionTint stream="stands" slow={down} />
    </>
  );
  const screen = await render(menuUnder(false));
  await screen.getByTestId('app-shell.topbar.user').click();
  const menu = screen.getByTestId('app-shell.topbar.user.dropdown');
  await expect.element(menu).toBeVisible();

  await screen.rerender(menuUnder(true));
  const tint = screen.getByTestId('shell.connection');
  expect(landsOn(BESIDE)).toBe('shell.connection');
  await tint.click({ position: BESIDE });
  await expect.element(menu).toBeVisible();

  await screen.rerender(menuUnder(false));
  await expect.element(tint).not.toBeInTheDocument();
  await expect.element(menu).toBeVisible();
});
