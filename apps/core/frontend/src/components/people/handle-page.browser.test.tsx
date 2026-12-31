/**
 * The handle step's page (F137): what a handle is, and the field that takes one, started with the
 * name's first word and focused, its Choose beside it in one line, on a phone under the home's head;
 * empty for a token with no name; and Choose while a handle is on its way. That it stands in the place of
 * all under the bar, and what choosing a handle or a refused one brings, is tests/people/handle-step.spec.ts's.
 */

import { boxOf } from 'pilot-ui/testing/boxes';
import { held } from 'pilot-ui/testing/held';
import { expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { HandlePage } from '@/components/people/handle-page';
import { HomeHead } from '@/components/shell/bars';
import { WindowFrame } from '@/components/shell/window-frame';

/** The page in the window's frame, on a phone under the home's head. */
async function step(prefill: string, { phone = false, choosing = false, onChoose = vi.fn(() => Promise.resolve()) } = {}) {
  if (phone) await page.viewport(390, 800);
  const screen = await render(
    <WindowFrame>
      {phone && <HomeHead menu={null} />}
      <HandlePage prefill={prefill} choosing={choosing} onChoose={onChoose} />
    </WindowFrame>,
  );
  return {
    root: screen.getByTestId('people.handle-step'),
    head: screen.getByTestId('shell.home-head'),
    heading: screen.getByRole('heading'),
    field: screen.getByRole('textbox', { name: 'Handle', exact: true }),
    choose: screen.getByRole('button', { name: 'Choose', exact: true }),
    onChoose,
  };
}

test('The handle step says what a handle is over its field, which starts with the name’s first word and has the focus', async () => {
  const { root, heading, field } = await step('adam');
  await expect.element(heading).toHaveTextContent('Choose your handle');
  await expect.element(root).toMatchTextContent('Lower-case letters, digits and hyphens. Once chosen, it cannot be changed.');
  await expect.element(field).toHaveValue('adam');
  await expect.element(field).toHaveFocus();
});

test('The handle step has the text field’s look: one line, its button beside it', async () => {
  const { field, choose } = await step('ada');
  expect(field.element().tagName).toBe('INPUT');
  const [box, button] = [boxOf(field), boxOf(choose)];
  expect([box.height, button.height]).toEqual([38, 38]);
  expect(button.y).toBe(box.y);
  expect(button.x).toBeGreaterThan(box.right);
});

test('The handle step stands on a phone under the home’s head, its button in view', async () => {
  const { root, head, heading, choose } = await step('ada', { phone: true });
  await expect.element(heading).toHaveTextContent('Choose your handle');
  expect(boxOf(head)).toMatchObject({ x: 0, y: 0, width: 390 });
  await expect.element(head).toHaveTextContent('Pilot');
  expect(boxOf(root).y).toBeGreaterThanOrEqual(boxOf(head).height);
  await expect.element(choose).toBeInViewport({ ratio: 1 });
});

test('The handle step for a token with no name starts empty, with nothing to choose until a handle is typed', async () => {
  const { field, choose, onChoose } = await step('');
  await expect.element(field).toHaveValue('');
  await expect.element(choose).toBeDisabled();
  await field.fill('nameless');
  await choose.click();
  expect(onChoose.mock.calls).toEqual([['nameless']]);
});

test('Choose takes no other press while a handle is on its way', async () => {
  const chosen = held();
  const onChoose = vi.fn(() => chosen.promise);
  const { choose } = await step('ada', { onChoose });
  await choose.click();
  await expect.element(choose).toBeDisabled();
  chosen.resolve();
  await expect.element(choose).toBeEnabled();
  expect(onChoose).toHaveBeenCalledOnce();
});

test('Choose takes no press any more once a handle is chosen, while the person is read again', async () => {
  const { choose } = await step('ada', { choosing: true });
  await expect.element(choose).toBeDisabled();
});
