/** The environment picker's keys (F176.11), the find field's: over its lists in the modal, and Esc on the page form. */

import { expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { ModalPicker, PagePicker, pickerIn } from '@/testing/env-picker';
import { environment } from '@/testing/fleet';
import { mount } from '@/testing/mount';

const FLEET = [environment('camp-1'), environment('camp-2'), environment('store', { managed_by: 'pilot' })];

test('↓ and ↑ move over the Pilot row, the environments and the swap row; Enter picks or swaps', async () => {
  const onPick = vi.fn();
  const screen = await mount(<ModalPicker environments={FLEET} onPick={onPick} />);
  const picker = pickerIn(screen);
  await screen.getByTestId('opener').click();

  expect(picker.highlighted.query()).toBeNull();
  await userEvent.keyboard('{ArrowUp}');
  await expect.element(picker.highlighted).toHaveTextContent('Chat with Pilot');
  await userEvent.keyboard('{ArrowDown}');
  await expect.element(picker.highlighted).toHaveAttribute('data-env-id', 'camp-1');
  // To the swap row at the list's end and no further, and Enter swaps.
  await userEvent.keyboard('{ArrowDown}{ArrowDown}{ArrowDown}{ArrowDown}');
  await expect.element(picker.managed).toHaveClass('hl');
  await userEvent.keyboard('{Enter}');
  await expect.element(picker.title).toHaveTextContent('Managed environments');
  await expect.element(picker.find).toHaveFocus();
  expect(picker.highlighted.query()).toBeNull();

  // Typed text highlights the first row; Enter on the Pilot row picks it.
  await picker.back.click();
  await expect.element(picker.find).toHaveFocus();
  await userEvent.keyboard('camp-2');
  await expect.element(picker.highlighted).toHaveAttribute('data-env-id', 'camp-2');
  await picker.find.fill('chat with');
  await expect.element(picker.highlighted).toHaveTextContent('Chat with Pilot');
  expect(onPick).not.toHaveBeenCalled();
  await userEvent.keyboard('{Enter}');
  await expect.element(picker.root).not.toBeInTheDocument();
  expect(onPick.mock.calls).toEqual([[{ pilot: true }]]);
});

test('Esc on the page clears the text, then goes back from the managed ones to yours', async () => {
  const picker = pickerIn(await mount(<PagePicker environments={FLEET} />));

  await picker.managed.click();
  await picker.find.click();
  await userEvent.keyboard('xyz');
  await expect.element(picker.title).toHaveTextContent('Environment');
  await userEvent.keyboard('{Escape}');
  await expect.element(picker.find).toHaveValue('');
  await expect.element(picker.title).toHaveTextContent('Managed environments');
  await userEvent.keyboard('{Escape}');
  await expect.element(picker.title).toHaveTextContent('Environment');
  await expect.element(picker.managed).toBeVisible();
  await expect.element(picker.root).toBeVisible();
  await expect.element(picker.find).toHaveFocus();
});
