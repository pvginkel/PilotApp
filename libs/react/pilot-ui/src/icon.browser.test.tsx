/** An icon: at the size of its text, centred on its capitals, in a line of text and in a flex row. */

import type { ReactNode } from 'react';
import { expect, test } from 'vitest';
import { render } from 'vitest-browser-react';
import { boxOf } from './testing/boxes';

/** As tall as the capitals of its line, on whose baseline it stands. */
const Capitals = () => <span data-testid="capitals" style={{ display: 'inline-block', width: 1, height: '1cap' }} />;

test.each<{ where: string; name: string; row: (parts: ReactNode) => ReactNode }>([
  { where: 'in a line of text', name: 'icon', row: (parts) => <p>{parts}</p> },
  { where: 'in a flex row', name: 'icon-cap', row: (parts) => <p style={{ display: 'flex', alignItems: 'baseline' }}>{parts}</p> },
])('$where an icon has the text’s size and stands at the middle of its capitals', async ({ name, row }) => {
  const screen = await render(
    row(
      <>
        <svg className={name} data-testid="icon" />
        The camp
        <Capitals />
      </>,
    ),
  );
  const middle = ({ top, height }: DOMRect) => top + height / 2;
  const [icon, capitals] = [boxOf(screen.getByTestId('icon')), boxOf(screen.getByTestId('capitals'))];
  expect([icon.width, icon.height]).toEqual([15, 15]);
  expect(Math.abs(middle(icon) - middle(capitals))).toBeLessThan(0.6);
});
