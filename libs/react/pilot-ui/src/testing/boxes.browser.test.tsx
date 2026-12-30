import { expect, test } from 'vitest';
import { render } from 'vitest-browser-react';
import { boxOf, FILLED, fromTheWindow, scrolled, textsOf, underMiddle } from './boxes';

test('a box is plain figures, and a step stands so far under the middle of what it scrolls in', async () => {
  const screen = await render(
    <div data-testid="list" style={{ position: 'fixed', left: 40, top: 20, width: 200, height: 100, overflow: 'auto' }}>
      {['Pack', 'Drive', 'Pitch'].map((step) => <p key={step} style={{ height: 60, margin: 0 }}>{step}</p>)}
    </div>,
  );
  const list = screen.getByTestId('list');
  expect(boxOf(list)).toEqual({ x: 40, y: 20, left: 40, top: 20, right: 240, bottom: 120, width: 200, height: 100 });
  expect(underMiddle(list, screen.getByText('Drive'))).toBe(40);

  list.element().scrollTop = 40;
  expect(underMiddle(list, screen.getByText('Drive'))).toBe(0);
  expect(scrolled(list)).toEqual({ top: 40, furthest: 80 });
  expect(textsOf(screen.css('p'))).toEqual(['Pack', 'Drive', 'Pitch']);
});

test('a frame fills the window, or is so far from its edges', async () => {
  const at = (inset: string) => <div data-testid="frame" style={{ position: 'fixed', inset }} />;
  const screen = await render(at('0'));
  expect(fromTheWindow(screen.getByTestId('frame'))).toEqual(FILLED);
  await screen.rerender(at('10px 0 0 30px'));
  expect(fromTheWindow(screen.getByTestId('frame'))).toEqual({ ...FILLED, top: 10, left: 30 });
});
