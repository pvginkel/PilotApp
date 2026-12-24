/** The banner's Retry (banner.tsx; F160.8): the banner shows the latest failure of those given, and its Retry asks again every read of them that failed. */

import { describe, expect, test, vi } from 'vitest';
import { Banner } from '@/components/dashboard/banner';
import { Dash } from '@/testing/dash';
import { mount } from '@/testing/mount';

describe('Retry asks again every read refused, whichever the banner shows', () => {
  for (const { shown, rowsAt, lookupAt } of [
    { shown: 'The rows ran past the timeout', rowsAt: 2, lookupAt: 1 },
    { shown: 'The lookup ran past the timeout', rowsAt: 1, lookupAt: 2 },
  ]) {
    test(shown, async () => {
      const [rows, lookup] = [vi.fn(), vi.fn()];
      const screen = await mount(
        <Dash>
          <Banner
            failures={[{ error: new Error('The rows ran past the timeout'), at: rowsAt, retry: rows }, null, { error: new Error('The lookup ran past the timeout'), at: lookupAt, retry: lookup }]}
            onClose={vi.fn()}
          />
        </Dash>,
      );
      await expect.element(screen.getByTestId('dashboard.banner.text')).toHaveTextContent(shown);
      await screen.getByTestId('dashboard.banner.retry').click();
      expect(rows).toHaveBeenCalledOnce();
      expect(lookup).toHaveBeenCalledOnce();
      // Both asked, neither failure stands: one that fails again is a failure of its own.
      await expect.element(screen.getByTestId('dashboard.banner')).not.toBeInTheDocument();
    });
  }
});
