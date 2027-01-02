/**
 * The page around this one's frame (page-around.ts), which Vitest's own is here, with a bar in it: a press there closes
 * whatever closes at a press outside it, and does there what it does. Nothing closes at a press on a toast there, nor as
 * the focus leaves this page with nothing pressed. A modal dialog is told to that page, and a press there is one beside
 * it. What the two pages make of it together is an app's to test.
 */

import { useState, type ReactNode } from 'react';
import { Flag, Square } from 'lucide-react';
import { beforeEach, describe, expect, onTestFinished, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { AskPop } from './ask';
import { ConfirmDialog } from './dialog';
import { Menu } from './menu';
import { shareDialogs } from './page-around';
import { PopSheet } from './pop-sheet';
import { Popover } from './popover';
import { barAround } from './testing/page-around';
import { useAsk } from './use-ask';

function Stop({ pending = false, onPressAway }: { pending?: boolean; onPressAway?: () => void }) {
  const ask = useAsk();
  const { anchor } = ask;
  return (
    <>
      <button ref={anchor} type="button" {...ask.trigger}>
        Open
      </button>
      <AskPop ask={ask} label="Stop" icon={Square} tone="danger" title="Stops the work" pending={pending} onAct={() => {}} onPressAway={onPressAway} testId="thing" />
    </>
  );
}

function Map() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>
        Open
      </button>
      {open && (
        <PopSheet className="map" titles={<h2>North</h2>} onClose={() => setOpen(false)} testId="thing">
          <input aria-label="Find" />
        </PopSheet>
      )}
    </>
  );
}

const opener = ({ toggle }: { toggle: () => void }) => (
  <button type="button" onClick={toggle}>
    Open
  </button>
);

const THINGS: [what: string, thing: ReactNode][] = [
  [
    'a menu',
    <Menu label="The project’s menu" testId="thing" trigger={opener}>
      <button type="button" role="menuitem">
        Finish
      </button>
    </Menu>,
  ],
  [
    'a popover',
    <Popover label="The plan" className="steps" testId="thing" trigger={opener}>
      Pack the car
    </Popover>,
  ],
  ['a question', <Stop />],
  ['a sheet', <Map />],
];

/** `thing` under the bar, opened by a press on its button. */
async function opened(thing: ReactNode) {
  const screen = await render(<div style={{ paddingTop: 100 }}>{thing}</div>);
  const button = screen.getByRole('button', { name: 'Open' });
  await button.click();
  const it = page.getByTestId('thing');
  await expect.element(it).toBeVisible();
  return { it, button, bar: barAround() };
}

describe.each(THINGS)('%s', (_, thing) => {
  test.each(['Pilot', 'Chat'] as const)('closes at a press in the page around, on “%s”, which does what it does there', async (words) => {
    const { it, button, bar } = await opened(thing);
    await bar.press(words);
    await expect.element(it).not.toBeInTheDocument();
    expect(bar.pressed).toEqual([words]);

    // The press took no click that is this page's own.
    await button.click();
    await expect.element(it).toBeVisible();
  });

  test('takes the focus out of nothing that was pressed there as it closes, however soon the press gives it', async () => {
    const { it, bar } = await opened(thing);
    const pressed = bar.part('Chat');
    pressed.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
    pressed.focus();
    await expect.element(it).not.toBeInTheDocument();
    expect(window.parent.document.activeElement).toBe(pressed);
  });

  test('stays at a press on a toast there or on its cross, and where nothing is pressed: as somebody leaves the page by the keyboard, as the page around takes the focus, and as they go to another program', async () => {
    const { it, bar } = await opened(thing);
    const left = vi.fn();
    window.addEventListener('blur', left);
    onTestFinished(() => window.removeEventListener('blur', left));
    const leaves = async (leave: () => unknown) => {
      left.mockClear();
      await leave();
      await expect.poll(() => left).toHaveBeenCalled();
      await expect.element(it).toBeVisible();
      window.focus();
    };
    await leaves(() => bar.press('Rain at noon'));
    await leaves(() => bar.press('Close'));
    await leaves(() => bar.part('Chat').focus());
    await leaves(async () => {
      for (let step = 0; step < 4 && document.hasFocus() && left.mock.calls.length === 0; step += 1) await userEvent.keyboard('{Shift>}{Tab}{/Shift}');
    });
    // Headless there is no other program: what the browser then says of the focus.
    vi.spyOn(window.parent.document, 'hasFocus').mockReturnValue(false);
    await leaves(() => window.dispatchEvent(new FocusEvent('blur')));
    expect(bar.pressed).toEqual(['Rain at noon', 'Close']);
  });
});

test('a page in no frame has none around it: a press in the popover itself, which is one in that page too, leaves it open', async () => {
  vi.spyOn(window, 'parent', 'get').mockReturnValue(window);
  const { it } = await opened(THINGS[1][1]);
  await it.click();
  await expect.element(it).toBeVisible();
});

test('a question whose act is on its way stays; else its caller hears that a press dropped it', async () => {
  const pressedAway = vi.fn();
  const asking = (pending: boolean) => (
    <div style={{ paddingTop: 100 }}>
      <Stop pending={pending} onPressAway={pressedAway} />
    </div>
  );
  const bar = barAround();
  const screen = await render(asking(false));
  const ask = page.getByTestId('thing');
  await screen.getByRole('button', { name: 'Open' }).click();
  await expect.element(ask).toBeVisible();

  await screen.rerender(asking(true));
  await bar.press('Chat');
  await expect.poll(() => bar.pressed).toEqual(['Chat']);
  await expect.element(ask).toBeVisible();
  expect(pressedAway).not.toHaveBeenCalled();

  await screen.rerender(asking(false));
  await bar.press('Chat');
  await expect.element(ask).not.toBeInTheDocument();
  expect(pressedAway).toHaveBeenCalledOnce();
});

describe('A modal dialog', () => {
  /** What the page around was told: the presses beside each dialog that is open. */
  const open = new Set<() => void>();
  beforeEach(() => {
    open.clear();
    shareDialogs((pressedBeside) => {
      open.add(pressedBeside);
      return () => open.delete(pressedBeside);
    });
    return () => shareDialogs(() => () => {});
  });
  const pressBeside = () => [...open].at(-1)!();

  const finishing = (pending: boolean, onCancel: () => void) => (
    <ConfirmDialog
      title="Finish the project?"
      lines={['Its open items close.']}
      act={{ label: 'Finish', icon: Flag }}
      pending={pending}
      onConfirm={() => {}}
      onCancel={onCancel}
      testId="finish"
    />
  );

  test('is told to the page around for as long as it is open, and a press there closes it as one beside it does, which none does while its act is on its way', async () => {
    const [first, now] = [vi.fn(), vi.fn()];
    const screen = await render(finishing(true, first));
    await expect.element(page.getByTestId('finish')).toBeVisible();
    expect(open.size).toBe(1);
    pressBeside();
    await screen.rerender(finishing(false, now));
    expect(open.size).toBe(1);
    pressBeside();
    expect([first.mock.calls.length, now.mock.calls.length]).toEqual([0, 1]);
    await screen.rerender(<p>Finished</p>);
    expect(open.size).toBe(0);
  });
});
