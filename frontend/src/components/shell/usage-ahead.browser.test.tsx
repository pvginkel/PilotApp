/**
 * What may be pre-approved for the week's next halt (F196.5), in the usage ring's popover, under a
 * heading that names the halt: the week's next extension and running the quota out. A button whose
 * press waits is disabled, the spinner in the check's place, and has the keyboard's focus back once
 * it lands, and nothing moves at a press; at the second limit running the quota out is alone, in its
 * own half, where it stood. What a press writes, and what the ring shows of it, is
 * usage-ahead.spec.ts's.
 */

import { useState } from 'react';
import { expect, onTestFinished, test, vi } from 'vitest';
import { userEvent, type Locator } from 'vitest/browser';
import { UsageAhead } from '@/components/shell/usage-ahead';
import { usePress } from '@/hooks/use-press';
import type { Ahead } from '@/hooks/use-usage-ahead';
import { boxOf } from '@/testing/boxes';
import { held } from '@/testing/held';
import { mount } from '@/testing/mount';

type Kind = Ahead['offers'][number]['kind'];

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

/** The section in its popover, as the ring keeps it: a press is `write`'s, and what it gives or takes back shows once that lands. */
function Popover({ halt, first = null, write }: { halt: Ahead; first?: Kind | null; write: (kind: Kind) => Promise<void> }) {
  const [given, setGiven] = useState(first);
  const press = usePress();
  return (
    <div className="popover usage-pop" style={{ position: 'static' }} data-testid="popover">
      <div className="popover-body">
        <UsageAhead
          ahead={{ ...halt, given: given === null ? null : { id: 1, kind: given } }}
          held={press.held}
          onPress={(_, kind) => {
            press.run(() => write(kind).then(() => setGiven((now) => (now === kind ? null : kind))), kind);
          }}
        />
      </div>
    </div>
  );
}

async function drawn(props: Parameters<typeof Popover>[0]) {
  const screen = await mount(<Popover {...props} />);
  return {
    screen,
    section: screen.getByRole('group'),
    extension: screen.getByRole('button', { name: 'Go on to 95%' }),
    runOut: screen.getByRole('button', { name: 'Run it out' }),
  };
}

/** Where each part stands, to the hundredth of a pixel. */
const places = (...parts: Locator[]) =>
  parts.map(boxOf).map(({ x, y, width, height }) => [x, y, width, height].map((length) => Math.round(length * 100) / 100));

/** Whether a button is drawn as given: pressed, in the muted primary, its check before its label. */
async function expectGiven(button: Locator, given: boolean): Promise<void> {
  await expect.element(button).toHaveAttribute('aria-pressed', String(given));
  await expect.element(button).toHaveClass(given ? 'btn btn-sm btn-soft' : 'btn btn-sm', { exact: true });
  expect(button.css('.lucide-check').elements()).toHaveLength(given ? 1 : 0);
}

/** An icon as it is laid out: the box of one that turns is another at each moment. */
function laidOut(icon: Locator) {
  const { right, top, width } = getComputedStyle(icon.element());
  return [right, top, width];
}

test('is disabled as its press waits, the spinner in the check’s place, another press doing nothing meanwhile, and has the keyboard’s focus back once it lands', async () => {
  const writes: ReturnType<typeof held>[] = [];
  const write = vi.fn(() => {
    writes.push(held());
    return writes.at(-1)!.promise;
  });
  // A press left waiting would hold the app's one press over the tests after it.
  onTestFinished(() => writes.forEach((each) => each.resolve()));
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

  // One press that writes at a time: the other button's does nothing.
  await expect.element(runOut).toBeEnabled();
  await runOut.click();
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
