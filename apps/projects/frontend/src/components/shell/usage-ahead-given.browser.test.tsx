/**
 * What may be pre-approved for the week's next halt as it is given and taken back (F196.5,
 * usage-ahead.tsx): its heading names the halt, the one given is drawn as given, with a check, and a
 * press on either says which, in whatever state they stand; the two are equal halves, and nothing
 * moves over any of it. A press that waits is usage-ahead.browser.test.tsx's, and what a press writes,
 * on every person's page, tests/shell/usage-ahead.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import type { Locator } from 'vitest/browser';
import { UsageAhead } from '@/components/shell/usage-ahead';
import type { Ahead } from '@/hooks/use-usage-ahead';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';

type Kind = Ahead['offers'][number]['kind'];

/** The week's next halt, at the first limit, with what is given for it. */
const halt = (given: Kind | null): Ahead => ({
  ahead_of: 0.9,
  offers: [
    { kind: 'allowance', target: 0.95 },
    { kind: 'run_out', target: null },
  ],
  given: given === null ? null : { id: 1, kind: given },
});

/** Where each part stands, to the hundredth of a pixel. */
const places = (...parts: Locator[]) =>
  parts.map(boxOf).map(({ x, y, width, height }) => [x, y, width, height].map((length) => Math.round(length * 100) / 100));

/** Whether a button is drawn as given: pressed, in the muted primary, its check before its label. */
async function expectGiven(button: Locator, given: boolean): Promise<void> {
  await expect.element(button).toHaveAttribute('aria-pressed', String(given));
  await expect.element(button).toHaveClass(given ? 'btn btn-sm btn-soft' : 'btn btn-sm', { exact: true });
  expect(button.css('.lucide-check').elements()).toHaveLength(given ? 1 : 0);
}

test('under the halt it names are its extension and running the quota out, two equal halves with no mark of Pilot’s; each is given, taken back and given in the other’s place, a check on it alone, and nothing moves', async () => {
  const onPress = vi.fn<(ahead: Ahead, kind: Kind) => void>();
  const drawn = (given: Kind | null) => (
    <div className="popover usage-pop" style={{ position: 'static' }} data-testid="popover">
      <div className="popover-body">
        <UsageAhead ahead={halt(given)} held={null} onPress={onPress} />
      </div>
    </div>
  );
  const screen = await mount(drawn(null));
  const [heading, extension, runOut] = [screen.getByTestId('shell.usage.ahead.heading'), screen.getByTestId('shell.usage.ahead.allowance'), screen.getByTestId('shell.usage.ahead.run_out')];
  await expect.element(heading).toHaveTextContent('When the week reaches 90%');
  await expect.element(screen.getByRole('group')).toHaveAccessibleName('When the week reaches 90%');
  await expect.element(extension).toHaveTextContent('Go on to 95%');
  await expect.element(runOut).toHaveTextContent('Run it out');
  // A press starts no work: neither carries Pilot's mark (F59.3).
  expect(screen.getByTestId('shell.usage.ahead').css('.job-glyph').query()).toBeNull();

  const parts = [extension, runOut, screen.getByTestId('popover'), heading, extension.getByText('Go on to 95%'), runOut.getByText('Run it out')];
  const at = places(...parts);
  const [[left, top, width], [right, beside, same]] = at;
  expect([beside, same]).toEqual([top, width]);
  expect(right).toBeCloseTo(left + width + 8, 1);

  const states: (Kind | null)[] = [null, 'allowance', 'run_out', 'allowance', null, 'run_out', null];
  for (const given of states) {
    await screen.rerender(drawn(given));
    await expectGiven(extension, given === 'allowance');
    await expectGiven(runOut, given === 'run_out');
    for (const button of [extension, runOut]) await expect.element(button).toBeEnabled();
    expect(places(...parts)).toEqual(at);
    await extension.click();
    await runOut.click();
    expect(onPress.mock.calls.splice(0)).toEqual([
      [halt(given), 'allowance'],
      [halt(given), 'run_out'],
    ]);
  }
});
