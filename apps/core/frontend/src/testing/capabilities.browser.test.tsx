/** What a test on a page with a mouse can lean on: what its media read, and the mouse; and what holds on every page. */

import { expect, test } from 'vitest';
import { render } from 'vitest-browser-react';
import { onEveryPage } from '@/testing/every-page';

test('the page has a mouse, which hovers', async () => {
  const media = ['hover: hover', 'pointer: fine', 'any-pointer: coarse'];
  expect(media.filter((feature) => matchMedia(`(${feature})`).matches)).toEqual(['hover: hover', 'pointer: fine']);
  const send = (await render(<button type="button" className="btn">Send</button>)).getByRole('button');
  await send.hover();
  expect(send.element().matches(':hover')).toBe(true);
});

onEveryPage();
