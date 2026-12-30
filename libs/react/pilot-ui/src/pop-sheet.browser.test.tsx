/**
 * The popover frame (F69.1, pop-sheet.tsx): its head, in both themes; one that closes does so on its cross, on
 * Esc, on a press outside it, which does what it does, and on what opened it, but not on a press on a toast; it
 * takes the focus as it opens and as what it shows changes, and gives it back as it closes. One that doesn't
 * close stands on its page with none of these.
 */

import { useState } from 'react';
import { describe, expect, test, vi } from 'vitest';
import { commands, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { focusLost, PopSheet } from './pop-sheet';
import { boxOf } from './testing/boxes';
import { cssColour } from './testing/colours';
import { ToastComponent, ToastStack } from './toast';

const place = { position: 'fixed', top: 200, left: 300, width: 400 } as const;

/** A map in a sheet, which its button opens and closes again, beside another button and a toast. */
function Camp({ heard = () => {} }: { heard?: (what: string) => void }) {
  const [open, setOpen] = useState(false);
  const [showing, setShowing] = useState('north');
  return (
    <>
      <button type="button" onClick={() => (heard('map'), setOpen(true))} data-testid="opener">
        Map
      </button>
      <button type="button" onClick={() => heard('pitch')}>
        Pitch
      </button>
      {open && (
        <div style={place}>
          <PopSheet
            className="map"
            titles={<h2>{showing}</h2>}
            onClose={() => setOpen(false)}
            opener={(target) => target.closest('[data-testid="opener"]') !== null}
            showing={showing}
            testId="sheet"
          >
            <input aria-label="Find" />
            <button type="button" onClick={(event) => (event.currentTarget.blur(), setShowing('south'))}>
              Turn
            </button>
          </PopSheet>
        </div>
      )}
      <ToastStack>
        <ToastComponent toast={{ id: 'rain', type: 'info', message: 'Rain at noon' }} onRemove={() => {}} exposeInternals={false} />
      </ToastStack>
    </>
  );
}

async function camp() {
  const heard = vi.fn();
  const screen = await render(<Camp heard={heard} />);
  return { screen, heard, opener: screen.getByTestId('opener'), sheet: screen.getByTestId('sheet') };
}

describe('One that closes', () => {
  test('is a dialog by its titles, which takes the focus as it opens and gives it back as its cross or Esc closes it', async () => {
    const { screen, opener, sheet } = await camp();
    for (const close of [() => screen.getByTestId('sheet.close').click(), () => userEvent.keyboard('{Escape}')]) {
      await opener.click();
      await expect.element(screen.getByRole('dialog', { name: 'north' })).toHaveFocus();
      await close();
      await expect.element(sheet).not.toBeInTheDocument();
      await expect.element(opener).toHaveFocus();
    }
  });

  test('closes on a press outside it, which does what it does and has the focus, and stays on one in it or on a toast', async () => {
    const { screen, heard, opener, sheet } = await camp();
    const pitch = screen.getByRole('button', { name: 'Pitch' });
    await opener.click();
    await screen.getByLabelText('Find').click();
    await screen.getByText('Rain at noon').click();
    await expect.element(sheet).toBeVisible();
    heard.mockClear();
    await pitch.click();
    await expect.element(sheet).not.toBeInTheDocument();
    expect(heard.mock.calls).toEqual([['pitch']]);
    await expect.element(pitch).toHaveFocus();
  });

  test('closes on what opened it, which doesn’t hear that press; with a modifier held it does', async () => {
    const { heard, opener, sheet } = await camp();
    await opener.click();
    await opener.click();
    await expect.element(sheet).not.toBeInTheDocument();
    expect(heard).toHaveBeenCalledTimes(1);
    await opener.click();
    await opener.click({ modifiers: ['Shift'] });
    await expect.element(sheet).toBeVisible();
    expect(heard).toHaveBeenCalledTimes(3);
  });

  test('takes the focus again as what it shows changes, where the focus was lost', async () => {
    const { screen, opener, sheet } = await camp();
    await opener.click();
    await screen.getByRole('button', { name: 'Turn' }).click();
    await expect.element(screen.getByRole('heading', { name: 'south' })).toBeVisible();
    await expect.element(sheet).toHaveFocus();
    expect(focusLost()).toBe(false);
  });
});

test('one that stands on its page is no dialog, has no cross, takes no focus and doesn’t hear Esc or a press outside it', async () => {
  const screen = await render(
    <>
      <PopSheet className="map" titles={<h2>North</h2>} testId="sheet">
        <p>A map</p>
      </PopSheet>
      <button type="button">Pitch</button>
    </>,
  );
  expect([focusLost(), screen.getByRole('dialog').query(), screen.getByTestId('sheet.close').query()]).toEqual([true, null, null]);
  await userEvent.keyboard('{Escape}');
  await screen.getByRole('button', { name: 'Pitch' }).click();
  await expect.element(screen.getByText('A map')).toBeVisible();
});

test.each(['light', 'dark'] as const)('in the %s theme it stands on the side’s tint, its buttons and its cross level with the title’s line', async (theme) => {
  await commands.emulateMedia({ colorScheme: theme });
  const screen = await render(
    <div style={place}>
      <PopSheet
        className="map"
        back={<button type="button" className="btn btn-sm btn-icon" aria-label="Back" />}
        titles={
          <>
            <h2>North</h2>
            <p className="sub">Two tents</p>
          </>
        }
        acts={<button type="button" className="btn btn-sm">Turn</button>}
        onClose={() => {}}
        testId="sheet"
      >
        <p>A map</p>
      </PopSheet>
    </div>,
  );
  await expect.element(screen.getByTestId('sheet')).toHaveStyle({ backgroundColor: cssColour('hsl(var(--side))'), borderTopColor: cssColour('hsl(var(--border))'), outlineStyle: 'none' });
  await expect.element(screen.getByTestId('sheet.head')).toHaveStyle({ padding: '8px 8px 8px 16px', borderBottomWidth: '1px' });
  const title = screen.getByRole('heading', { name: 'North' });
  await expect.element(title).toHaveStyle({ fontSize: '15px', fontWeight: '600' });
  await expect.element(screen.getByText('Two tents')).toHaveStyle({ fontSize: '13.5px', color: cssColour('hsl(var(--muted-foreground))') });
  const middle = ({ top, bottom }: DOMRect) => (top + bottom) / 2;
  for (const button of ['Back', 'Turn', 'Close']) expect(middle(boxOf(screen.getByRole('button', { name: button })))).toBeCloseTo(middle(boxOf(title)), 0);
});
