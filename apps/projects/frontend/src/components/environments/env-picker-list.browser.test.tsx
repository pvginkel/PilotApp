/**
 * The environment picker's lists (F176.3, F176.5), New chat's: your environments in KubeCoder's
 * order, the managed ones behind the swap row with their count, the find field over both, and the
 * rows following the fleet while it shows, the highlight and the scroll kept. That the fleet itself
 * comes live is tests/chats/popup.spec.ts's.
 */

import { expect, test } from 'vitest';
import { userEvent } from 'vitest/browser';
import { boxOf } from 'pilot-ui/testing/boxes';
import { ModalPicker, PagePicker, pickerIn } from '@/testing/env-picker';
import { environment } from '@/testing/fleet';
import { mount } from '@/testing/mount';

/** One a client of KubeCoder's manages. */
const managed = (id: string, over: Parameters<typeof environment>[1] = {}) => environment(id, { managed_by: 'pilot', ...over });

test('yours stand in KubeCoder’s order, one line each, the glyph saying whether it runs', async () => {
  const environments = [
    environment('camp-a', { name: 'camp-10' }),
    environment('camp-b', { name: 'camp-2', status: 'stopped' }),
    environment('camp-c', { name: 'CAMP-3' }),
    environment('camp-d', { name: null }),
  ];
  const picker = pickerIn(await mount(<PagePicker environments={environments} />));
  const glyph = (id: string) => picker.env(id).css('svg.env-glyph');

  // By the label, its numbers as numbers and case-blind, then the id: the unnamed one's label is its id.
  expect(picker.ids()).toEqual(['camp-b', 'camp-c', 'camp-a', 'camp-d']);
  await expect.element(picker.env('camp-a')).toHaveTextContent('camp-10');
  await expect.element(picker.env('camp-a')).toHaveAttribute('title', 'camp-a');
  await expect.element(picker.env('camp-a').css('.ep-name')).not.toHaveClass('mono');
  await expect.element(picker.env('camp-d')).toHaveTextContent('camp-d');
  await expect.element(picker.env('camp-d')).not.toHaveAttribute('title');
  await expect.element(picker.env('camp-d').css('.ep-name')).toHaveClass('mono');

  // The glyph, the server with a play where it runs and a square where it does not, with no words.
  await expect.element(glyph('camp-a')).toHaveClass('running');
  await expect.element(glyph('camp-b')).not.toHaveClass('running');
  await expect.element(picker.env('camp-b')).toHaveTextContent('camp-2');
  expect(boxOf(picker.env('camp-a')).height).toBe(28);
});

test('the managed ones stand behind the swap row, with their count, the arrow back to yours', async () => {
  const environments = [environment('camp'), managed('store', { name: 'pilot-store' })];
  const screen = await mount(<PagePicker environments={environments} />);
  const picker = pickerIn(screen);

  await expect.element(picker.env('camp')).toBeVisible();
  expect(picker.ids()).toEqual(['camp']);
  await expect.element(picker.count).toHaveTextContent('1');
  await screen.rerender(<PagePicker environments={[...environments, managed('lab', { status: 'stopped' })]} />);
  await expect.element(picker.count).toHaveTextContent('2');

  await picker.managed.click();
  await expect.element(picker.title).toHaveTextContent('Managed environments');
  await expect.element(picker.back).toHaveAttribute('aria-label', 'Back to your environments');
  expect(picker.managed.query()).toBeNull();
  expect(picker.pilot.query()).toBeNull();
  await expect.element(picker.env('store')).toHaveTextContent('pilot-store');
  await expect.element(picker.env('lab')).toBeVisible();
  expect(picker.ids()).toEqual(['lab', 'store']);

  await picker.back.click();
  await expect.element(picker.title).toHaveTextContent('Environment');
  expect(picker.back.query()).toBeNull();
  await expect.element(picker.pilot).toBeVisible();
  expect(picker.ids()).toEqual(['camp']);
  // The arrow goes as the managed ones do: the field takes the focus it had.
  await expect.element(picker.find).toHaveFocus();
});

test('the find field matches the name and the id over both lists, the managed ones under their heading', async () => {
  const environments = [environment('camp-one', { name: 'Alpha-camp' }), environment('camp-two', { name: null }), managed('camp-three', { name: 'alpha-managed' }), environment('lab')];
  const picker = pickerIn(await mount(<PagePicker environments={environments} />));
  await picker.managed.click();

  // By the name, case-blind, yours first and the managed ones under their heading, from either list.
  await picker.find.fill('ALPHA-CAMP');
  await expect.element(picker.title).toHaveTextContent('Environment');
  expect(picker.back.query()).toBeNull();
  expect(picker.managed.query()).toBeNull();
  expect(picker.ids()).toEqual(['camp-one']);
  expect(picker.managedHead.query()).toBeNull();
  await picker.find.fill('camp');
  expect(picker.ids()).toEqual(['camp-one', 'camp-two', 'camp-three']);
  await expect.element(picker.managedHead).toHaveTextContent('Managed environments');
  expect(boxOf(picker.managedHead).y).toBeGreaterThan(boxOf(picker.env('camp-two')).y);
  expect(boxOf(picker.managedHead).y).toBeLessThan(boxOf(picker.env('camp-three')).y);
  // By the id.
  await picker.find.fill('camp-TWO');
  expect(picker.ids()).toEqual(['camp-two']);
  expect(picker.pilot.query()).toBeNull();

  // "Chat with Pilot" is matched as a name is, and stands first.
  await picker.find.fill('with pil');
  await expect.element(picker.first).toHaveTextContent('Chat with Pilot');
  expect(picker.none.query()).toBeNull();

  // No match.
  await picker.find.fill('camp-nothing');
  expect(picker.ids()).toEqual([]);
  await expect.element(picker.none).toHaveTextContent('No environment matches “camp-nothing”');
});

test('the rows follow the fleet while the picker shows, the highlight kept', async () => {
  const camp = environment('camp-1', { status: 'stopped' });
  const lab = environment('camp-0');
  const screen = await mount(<ModalPicker environments={[camp]} />);
  const picker = pickerIn(screen);
  await screen.getByTestId('opener').click();
  await picker.find.fill('camp');
  await userEvent.keyboard('{ArrowDown}');
  await expect.element(picker.highlighted).toHaveAttribute('data-env-id', 'camp-1');

  // Created, then coming to run, renamed and deleted elsewhere.
  await screen.rerender(<ModalPicker environments={[camp, lab]} />);
  expect(picker.ids()).toEqual(['camp-0', 'camp-1']);
  await expect.element(picker.highlighted).toHaveAttribute('data-env-id', 'camp-1');
  const running = { ...camp, status: 'running' as const };
  await screen.rerender(<ModalPicker environments={[running, lab]} />);
  await expect.element(picker.env('camp-1').css('svg.env-glyph')).toHaveClass('running');
  await screen.rerender(<ModalPicker environments={[running, { ...lab, name: 'camp-9' }]} />);
  await expect.element(picker.env('camp-0')).toHaveTextContent('camp-9');
  expect(picker.ids()).toEqual(['camp-1', 'camp-0']);
  await screen.rerender(<ModalPicker environments={[running]} />);
  expect(picker.ids()).toEqual(['camp-1']);
  await expect.element(picker.highlighted).toHaveAttribute('data-env-id', 'camp-1');
});

test('the scroll is kept as the fleet changes', async () => {
  const environments = Array.from({ length: 30 }, (_, n) => environment(`camp-${n + 10}`));
  const screen = await mount(<PagePicker environments={environments} />);
  const picker = pickerIn(screen);
  const list = picker.list.element();
  const landed = new Promise((done) => list.addEventListener('scroll', done, { once: true }));
  list.scrollTop = 200;
  await landed;
  await screen.rerender(<PagePicker environments={[...environments, environment('camp-50')]} />);
  expect(picker.ids()).toHaveLength(31);
  expect(picker.list.element().scrollTop).toBe(200);
});
