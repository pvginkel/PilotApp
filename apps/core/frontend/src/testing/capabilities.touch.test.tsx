/** What a test on a page with a touch screen can lean on: what its media read, a tap, and the mouse beside it; and what holds on every page. */

import { boxOf } from 'pilot-ui/testing/boxes';
import { tap } from 'pilot-ui/testing/touch';
import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-react';
import { onEveryPage } from '@/testing/every-page';

test('the page reads a finger for its pointer and no hover', () => {
  const media = ['hover: none', 'pointer: coarse', 'any-hover: hover', 'any-pointer: fine'];
  expect(media.filter((feature) => matchMedia(`(${feature})`).matches)).toEqual(['hover: none', 'pointer: coarse']);
});

test('a finger taps, and the mouse clicks beside it', async () => {
  const onClick = vi.fn((event: React.MouseEvent) => (event.nativeEvent as PointerEvent).pointerType);
  const send = (await render(<button type="button" className="btn" onClick={onClick}>Send</button>)).getByRole('button');
  const { x, y } = boxOf(send);
  await tap({ x: x + 4, y: y + 4 });
  await send.click();
  expect(onClick.mock.results.map(({ value }) => value)).toEqual(['touch', 'mouse']);
});

onEveryPage();
