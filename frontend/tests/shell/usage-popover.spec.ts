/**
 * The usage ring's popover (F196.3, F196.4): it holds the plan's limits and the week by product off the
 * usage endpoint's answer, and an open one follows the figures, a stale reading's under their age. What
 * each line says and looks like, and how the popover opens, stands and closes, is
 * src/components/shell/usage-popover.browser.test.tsx's. The answers are invented (`usage-answer.ts`).
 */

import { expect, test } from '../support/fixtures';
import { fromNow, usageAnswer } from '../support/usage-answer';

test.describe('The usage ring’s popover', () => {
  test('holds the plan’s limits and the week by product off the endpoint’s answer, and follows the figures as they move and as they turn stale', { tag: ['@core', '@live'] }, async ({
    people,
    controller,
    shell,
    usage,
    deploymentSse,
  }) => {
    await people.signIn();
    const answer = (percent: number, product: number) => {
      const limits = [{ kind: 'weekly_scoped', percent, resets_at: fromNow(72 * 60 * 60_000).toISOString(), scope: { model: { display_name: 'Heron' } } }];
      return { answer: usageAnswer({}, { limits, products: [{ display_name: 'Workbench', percent: product }] }) };
    };
    await controller.usage({ seven_day: 0.62, five_hour: 0.12 }, answer(62, 91));
    await shell.open('/profile');
    await deploymentSse.ensureConnected();
    await usage.ring.click();

    await expect(usage.limits).toHaveCount(1);
    await expect(usage.limit(0).name).toHaveText('Week, Heron');
    await expect(usage.limit(0).resets).toHaveText(/^resets /);
    await expect(usage.limit(0).share).toHaveText('62%');
    await expect(usage.products).toHaveCount(1);
    await expect(usage.product(0).name).toHaveText('Workbench');
    await expect(usage.product(0).share).toHaveText('91%');

    // The next poll's figures, in the popover as it stands open.
    await controller.usage({ seven_day: 0.76, five_hour: 0.12 }, answer(76, 100));
    await expect(usage.limit(0).share).toHaveText('76%');
    await expect(usage.product(0).share).toHaveText('100%');

    // And one the controller could not refresh: the same figures, under their age.
    await expect(usage.limitsHeading).toHaveText('The plan’s limits');
    await controller.usageStale();
    await expect(usage.limitsHeading).toContainText('as of');
    await expect(usage.limit(0).share).toHaveText('76%');
  });
});
