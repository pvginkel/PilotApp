/** The focus that something has from the start, in a page that opens in view and in one that the shell shows later (`first-focus.ts`). */

import { useEffect, useRef } from 'react';
import { told } from 'pilot-core-frame';
import { expect, test, vi } from 'vitest';
import { giveFocus, holdFirstFocus } from '@/lib/first-focus';
import { mount } from '@/testing/mount';

/** A field that asks for the focus as it is drawn. */
function Field({ label }: { label: string }) {
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const drawn = field.current!;
    giveFocus(() => drawn.focus());
  }, []);
  return <input ref={field} aria-label={label} />;
}

test('In a page that opens in view a field has the focus as it is drawn', async () => {
  holdFirstFocus(told(true));
  const screen = await mount(<Field label="Tent" />);
  await expect.element(screen.getByLabelText('Tent')).toHaveFocus();
});

test('In a page that opens out of view the field drawn last has it as the page is first shown, and not before', async () => {
  const { tell, ...shown } = told(false);
  holdFirstFocus(shown);
  const screen = await mount(
    <>
      <Field label="Tent" />
      <Field label="Stove" />
    </>,
  );
  await expect.element(screen.getByLabelText('Stove')).toBeVisible();
  await expect.element(document.body).toHaveFocus();
  tell(true);
  await expect.element(screen.getByLabelText('Stove')).toHaveFocus();
});

test('Once it was shown, a page that is hidden and shown again gives the focus to nothing', async () => {
  const { tell, ...shown } = told(false);
  holdFirstFocus(shown);
  const give = vi.fn();
  giveFocus(give);
  tell(true);
  expect(give).toHaveBeenCalledOnce();
  tell(false);
  tell(true);
  expect(give).toHaveBeenCalledOnce();
});
