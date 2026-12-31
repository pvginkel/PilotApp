/** The keys list (F110): `?` opens it, with Pilot's own keys, and closes it again, as Esc and a click beside it do. */

import { useState } from 'react';
import { textsOf } from 'pilot-ui/testing/boxes';
import { describe, expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { KeysList } from '@/components/shell/keys-list';
import { useKeysListKey } from '@/lib/keys';

/** The list as the shell opens and closes it. */
function Shell() {
  const [open, setOpen] = useState(false);
  useKeysListKey(() => setOpen(!open));
  return open && <KeysList onClose={() => setOpen(false)} />;
}

const list = page.getByRole('dialog', { name: 'Keys' });

describe('The keys list', () => {
  test('opens on ?, with Pilot’s own keys, and closes on it again', async () => {
    await render(<Shell />);
    await userEvent.keyboard('?');
    await expect.element(list).toBeVisible();
    await expect.element(list.getByRole('heading')).toHaveTextContent('Keys');
    expect(textsOf(list.css('dt'))).toEqual(['Ctrl+Enter', 'Esc', '?']);

    await userEvent.keyboard('?');
    await expect.element(list).not.toBeInTheDocument();
  });

  test('closes on Esc and on a click beside it, not on one in it', async () => {
    await render(<Shell />);
    await userEvent.keyboard('?');
    await expect.element(list).toBeVisible();
    await userEvent.keyboard('{Escape}');
    await expect.element(list).not.toBeInTheDocument();

    await userEvent.keyboard('?');
    await list.click();
    await expect.element(list).toBeVisible();
    await page.getByTestId('shell.keys.backdrop').click({ position: { x: 5, y: 5 } });
    await expect.element(list).not.toBeInTheDocument();
  });
});
