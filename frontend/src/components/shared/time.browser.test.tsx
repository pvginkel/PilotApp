/** A time as every screen shows it (F114): in the browser's time zone, the full stamp its tooltip. */

import { expect, test } from 'vitest';
import { Time } from '@/components/shared/time';
import { mount } from '@/testing/mount';

// The zone the suite runs in (vitest.config.ts), two hours ahead of UTC in October.
const ZONE = 'Europe/Amsterdam';

test('A time reads its day in the browser’s time zone, the full stamp its tooltip', async () => {
  // The day after in Amsterdam, where it is 00:30.
  const at = '2026-10-20T22:30:00Z';
  expect(Intl.DateTimeFormat().resolvedOptions().timeZone).toBe(ZONE);
  const screen = await mount(
    <span data-testid="status">
      Finished <Time at={at} />
    </span>,
  );
  await expect.element(screen.getByTestId('status')).toHaveTextContent('Finished 21 Oct');
  const time = screen.css('time');
  const stamp = new Intl.DateTimeFormat('en-GB', { dateStyle: 'full', timeStyle: 'long', timeZone: ZONE }).format(new Date(at));
  expect(stamp).toMatch(/21 October 2026.*00:30:00.*(CEST|GMT\+2)/);
  await expect.element(time).toHaveAttribute('title', stamp);
  await expect.element(time).toHaveAttribute('datetime', at);
});
