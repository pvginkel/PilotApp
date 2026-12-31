/**
 * What may be pre-approved for the week's next halt as it is given and taken back (F196.5,
 * usage-ahead.tsx): its heading names the halt, the one given is drawn as given, with a check, and a
 * press on either says which, in whatever state they stand; the two are equal halves, and nothing
 * moves over any of it. A press that waits is usage-ahead.browser.test.tsx's.
 */

import { expect, test, vi } from 'vitest';
import type { Locator } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { InPopover, expectGiven, places } from '../tests/ahead';
import type { Ahead, OverruleKind } from './usage';
import { UsageAhead } from './usage-ahead';

/** The week's next halt, at the first limit, with what is given for it. */
const halt = (given: OverruleKind | null): Ahead => ({
  ahead_of: 0.9,
  offers: [
    { kind: 'allowance', target: 0.95 },
    { kind: 'run_out', target: null },
  ],
  given: given === null ? null : { id: 1, kind: given },
});

test('under the halt it names are its extension and running the quota out, two equal halves with no mark of Pilot’s; each is given, taken back and given in the other’s place, a check on it alone, and nothing moves', async () => {
  const onPress = vi.fn<(ahead: Ahead, kind: OverruleKind) => void>();
  const drawn = (given: OverruleKind | null) => (
    <InPopover>
      <UsageAhead ahead={halt(given)} held={null} onPress={onPress} />
    </InPopover>
  );
  const screen = await render(drawn(null));
  const [heading, extension, runOut] = ['shell.usage.ahead.heading', 'shell.usage.ahead.allowance', 'shell.usage.ahead.run_out'].map((testId) => screen.getByTestId(testId));
  await expect.element(heading).toHaveTextContent('When the week reaches 90%');
  await expect.element(screen.getByRole('group')).toHaveAccessibleName('When the week reaches 90%');
  await expect.element(extension).toHaveTextContent('Go on to 95%');
  await expect.element(runOut).toHaveTextContent('Run it out');
  // A press starts no work: neither carries Pilot's mark (F59.3).
  expect(screen.getByTestId('shell.usage.ahead').css('.job-glyph').query()).toBeNull();

  const parts: Locator[] = [extension, runOut, screen.getByTestId('popover'), heading, extension.getByText('Go on to 95%'), runOut.getByText('Run it out')];
  const at = places(...parts);
  const [[left, top, width], [right, beside, same]] = at;
  expect([beside, same]).toEqual([top, width]);
  expect(right).toBeCloseTo(left + width + 8, 1);

  const states: (OverruleKind | null)[] = [null, 'allowance', 'run_out', 'allowance', null, 'run_out', null];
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
