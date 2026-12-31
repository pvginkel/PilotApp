/** The text field's classes, on the elements a page puts them on: one line at rest, its button beside it, and its frame at rest and with the focus. */

import { expect, test } from 'vitest';
import { render } from 'vitest-browser-react';
import { boxOf } from './testing/boxes';
import { cssColour } from './testing/colours';

test.each([
  { what: 'an input', field: <input className="field" aria-label="Lake" /> },
  { what: 'a textarea', field: <textarea className="field" aria-label="Lake" rows={1} /> },
])('$what is one line, as high as the button beside it, which it leaves its width', async ({ field }) => {
  const screen = await render(
    <form className="field-row" style={{ width: 400 }}>
      {field}
      <button type="button" className="btn">
        Send
      </button>
    </form>,
  );
  const [lake, send] = [boxOf(screen.getByLabelText('Lake')), boxOf(screen.getByRole('button'))];
  expect([lake.height, send.height]).toEqual([38, 38]);
  expect(send.y).toBe(lake.y);
  expect(send.x).toBe(lake.right + 8);
  expect(lake.width + 8 + send.width).toBeCloseTo(400, 1);
});

test('its frame is the input’s edge at rest, and with the focus the ring’s colour in its glow', async () => {
  const field = (await render(<input className="field" aria-label="Lake" />)).getByLabelText('Lake');
  await expect.element(field).toHaveStyle({ outlineColor: cssColour('hsl(var(--input))'), outlineOffset: '-1px', boxShadow: 'none' });
  await field.click();
  await expect.element(field).toHaveStyle({ outlineColor: cssColour('hsl(var(--ring))') });
  expect(getComputedStyle(field.element()).boxShadow).toMatch(/ 0px 0px 0px 3px$/);
});
