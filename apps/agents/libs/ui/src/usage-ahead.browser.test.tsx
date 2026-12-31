/**
 * What may be pre-approved for the week's next halt (F196.5), in the usage ring's popover, under a
 * heading that names the halt: the week's next extension and running the quota out. A button whose
 * press waits is disabled, the spinner in the check's place, and has the keyboard's focus back once
 * it lands, and nothing moves at a press; at the second limit running the quota out is alone, in its
 * own half, where it stood. That one press of a page waits at a time is the page's.
 */

import { useState } from 'react';
import { expect, test, vi } from 'vitest';
import { userEvent, type Locator } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { held } from 'pilot-ui/testing/held';
import { InPopover, expectGiven, places } from '../tests/ahead';
import type { Ahead, OverruleKind } from './usage';
import { UsageAhead } from './usage-ahead';

/** The halt at the first limit, and one at the second, which offers running the quota out alone. */
const FIRST: Ahead = {
  ahead_of: 0.9,
  offers: [
    { kind: 'allowance', target: 0.95 },
    { kind: 'run_out', target: null },
  ],
  given: null,
};
const SECOND: Ahead = { ahead_of: 0.98, offers: [{ kind: 'run_out', target: null }], given: null };

interface PopoverProps {
  halt: Ahead;
  first?: OverruleKind | null;
  write: (kind: OverruleKind) => Promise<void>;
}

/** The section as the ring keeps it: a press is `write`'s, and what it gives or takes back shows once that lands. */
function Popover({ halt, first = null, write }: PopoverProps) {
  const [given, setGiven] = useState(first);
  const [waits, setWaits] = useState<OverruleKind | null>(null);
  const press = async (kind: OverruleKind) => {
    setWaits(kind);
    await write(kind);
    setGiven((now) => (now === kind ? null : kind));
    setWaits(null);
  };
  return (
    <InPopover>
      <UsageAhead ahead={{ ...halt, given: given === null ? null : { id: 1, kind: given } }} held={waits} onPress={(_, kind) => void press(kind)} />
    </InPopover>
  );
}

async function drawn(props: PopoverProps) {
  const screen = await render(<Popover {...props} />);
  return {
    screen,
    section: screen.getByRole('group'),
    extension: screen.getByRole('button', { name: 'Go on to 95%' }),
    runOut: screen.getByRole('button', { name: 'Run it out' }),
  };
}

/** An icon as it is laid out: the box of one that turns is another at each moment. */
function laidOut(icon: Locator) {
  const { right, top, width } = getComputedStyle(icon.element());
  return [right, top, width];
}

test('is disabled as its press waits, the spinner in the check’s place, the other button left as it was, and has the keyboard’s focus back once it lands', async () => {
  const writes: ReturnType<typeof held>[] = [];
  const write = vi.fn(() => {
    writes.push(held());
    return writes.at(-1)!.promise;
  });
  const { screen, extension, runOut } = await drawn({ halt: FIRST, first: 'allowance', write });
  await expectGiven(extension, true);
  await expectGiven(runOut, false);
  const parts = [screen.getByTestId('popover'), extension, extension.getByText('Go on to 95%'), runOut];
  const at = places(...parts);
  const check = laidOut(extension.css('.lucide-check'));

  (extension.element() as HTMLElement).focus();
  await userEvent.keyboard('{Enter}');
  await expect.element(extension).toBeDisabled();
  const spinner = extension.css('.spinner');
  await expect.element(spinner).toBeVisible();
  expect(extension.css('.lucide-check').query()).toBeNull();
  expect(places(...parts)).toEqual(at);
  expect(laidOut(spinner)).toEqual(check);
  await expect.element(runOut).toBeEnabled();
  await expectGiven(runOut, false);
  expect(write.mock.calls).toEqual([['allowance']]);
  writes[0].resolve();
  await expect.element(extension).toBeEnabled();
  await expectGiven(extension, false);
  await expectGiven(runOut, false);
  expect(spinner.query()).toBeNull();
  expect(places(...parts)).toEqual(at);

  // By the keyboard, there and back, the focus on the button pressed.
  (extension.element() as HTMLElement).focus();
  for (const given of [true, false]) {
    await userEvent.keyboard('{Enter}');
    await expect.element(extension).toBeDisabled();
    expect(document.activeElement).toBe(document.body);
    writes.at(-1)!.resolve();
    await expectGiven(extension, given);
    await expect.element(extension).toHaveFocus();
  }
  expect(write).toHaveBeenCalledTimes(3);
});

test('is running the quota out alone where the next halt is at the second limit, in its own half, where it stood', async () => {
  const write = () => Promise.resolve();
  const first = await drawn({ halt: FIRST, write });
  await expect.element(first.section).toHaveAccessibleName('When the week reaches 90%');
  const [[x, , width, height]] = places(first.runOut);

  await first.screen.rerender(<Popover halt={SECOND} write={write} />);
  const { screen, section, extension, runOut } = first;
  await expect.element(section).toHaveAccessibleName('When the week reaches 98%');
  await expect.element(screen.getByRole('heading')).toHaveTextContent('When the week reaches 98%');
  await expect.element(extension).not.toBeInTheDocument();
  const [alone] = places(runOut);
  expect([alone[0], alone[2], alone[3]]).toEqual([x, width, height]);

  for (const given of [true, false]) {
    await runOut.click();
    await expectGiven(runOut, given);
    expect(places(runOut)).toEqual([alone]);
  }
});
