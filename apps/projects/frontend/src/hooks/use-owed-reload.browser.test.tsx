/**
 * The reload a new version owes the page (use-owed-reload.ts): it waits while a field holds words the
 * reload would put out of sight, though the focus is elsewhere, and while a field has the focus, but
 * as the tab comes back into view.
 */

import { expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { useOwedReload } from '@/hooks/use-owed-reload';
import { Box } from '@/testing/chat';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { boxOfItem } from '@/testing/item-box';
import { mount } from '@/testing/mount';
import { own } from '@/testing/own';
import { block, item, option } from '@/testing/timeline';

/** A newer version deployed on the page as it stands, none of its writes on its way: the reload it owes. */
async function deployed() {
  const reload = vi.fn();
  const isWriting = () => false;
  function Page() {
    useOwedReload(true, isWriting, reload);
    return null;
  }
  await mount(<Page />);
  return reload;
}

test('it waits while a console holds words, its field without the focus, and comes once they are gone', async () => {
  const asked = item({ id: own('tent'), body: [{ type: 'block', block: block({ options: [option('Dome'), option('Tunnel')] }) }] });
  const { block: tent } = await boxOfItem(asked);
  await tent.other.click();
  await tent.consoleField.fill('Neither: the van');
  // To the console's cross, a button.
  await userEvent.tab();
  await expect.element(tent.consoleCancel).toHaveFocus();
  stopClock();
  const reload = await deployed();

  await advance(5_000);
  expect(reload).not.toHaveBeenCalled();
  await expect.element(tent.consoleField).toHaveValue('Neither: the van');

  await tent.consoleCancel.click();
  await expect.element(tent.console).not.toBeInTheDocument();
  await advance(1_000);
  expect(reload).toHaveBeenCalledOnce();
});

test('it waits while a field has the focus, its words kept in the browser, and comes once it loses it', async () => {
  await mount(<Box />);
  const field = page.getByTestId('chat.composer.field');
  await field.fill('Shall we go after all?');
  stopClock();
  const reload = await deployed();

  await advance(5_000);
  expect(reload).not.toHaveBeenCalled();
  await expect.element(field).toHaveFocus();

  await userEvent.tab();
  await advance(1_000);
  expect(reload).toHaveBeenCalledOnce();
});

test('it comes as the tab comes back into view, the focus in a field aside', async () => {
  await mount(<Box />);
  const field = page.getByTestId('chat.composer.field');
  await field.click();
  stopClock();
  const reload = await deployed();
  const view = (state: DocumentVisibilityState) => {
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue(state);
    document.dispatchEvent(new Event('visibilitychange'));
  };

  view('hidden');
  expect(reload).not.toHaveBeenCalled();
  await expect.element(field).toHaveFocus();
  view('visible');
  expect(reload).toHaveBeenCalledOnce();
});
