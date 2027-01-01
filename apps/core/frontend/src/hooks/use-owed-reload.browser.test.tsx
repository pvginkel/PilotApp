/** When an owed reload looks whether it is free (use-owed-reload.ts), and that it is done once. What holds one back is src/lib/reload-hold.browser.test.tsx's. */

import { advance, stopClock } from 'pilot-ui/testing/clock';
import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-react';
import { useOwedReload } from '@/hooks/use-owed-reload';
import type { Hold } from '@/lib/reload-hold';

/** A page with a reload of which `held` says what holds it back, by whether the tab has just come back into view. */
async function drawn(held: (returning: boolean) => Hold | null) {
  const hold = vi.fn(held);
  const reload = vi.fn();
  function Page({ isOwed }: { isOwed: boolean }) {
    useOwedReload({ of: 'page', isOwed, hold, reload });
    return null;
  }
  const { rerender } = await render(<Page isOwed={false} />);
  return { hold, reload, owe: (isOwed = true) => rerender(<Page isOwed={isOwed} />) };
}

test('a reload that nothing holds back comes at once, and once', async () => {
  stopClock();
  const { hold, reload, owe } = await drawn(() => null);
  await advance(5000);
  expect(hold).not.toHaveBeenCalled();
  await owe();
  expect(reload).toHaveBeenCalledOnce();
  await advance(5000);
  expect(reload).toHaveBeenCalledOnce();
});

test('one that is held back looks again each second, and comes once it is free', async () => {
  stopClock();
  let held: Hold | null = 'words';
  const { reload, owe } = await drawn(() => held);
  await owe();
  await advance(3000);
  expect(reload).not.toHaveBeenCalled();
  held = 'focus';
  await advance(3000);
  expect(reload).not.toHaveBeenCalled();
  held = null;
  await advance(999);
  expect(reload).not.toHaveBeenCalled();
  await advance(1);
  expect(reload).toHaveBeenCalledOnce();
});

test('one that is owed no more comes no more', async () => {
  stopClock();
  let held: Hold | null = 'words';
  const { reload, owe } = await drawn(() => held);
  await owe();
  await owe(false);
  held = null;
  await advance(3000);
  expect(reload).not.toHaveBeenCalled();
});

test('as the tab comes back into view it looks at once, and is told so', async () => {
  stopClock();
  const { reload, owe } = await drawn((returning) => (returning ? null : 'focus'));
  await owe();
  const view = (state: DocumentVisibilityState) => {
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue(state);
    document.dispatchEvent(new Event('visibilitychange'));
  };
  view('hidden');
  expect(reload).not.toHaveBeenCalled();
  view('visible');
  expect(reload).toHaveBeenCalledOnce();
});
