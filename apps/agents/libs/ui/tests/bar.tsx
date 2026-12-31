/** The ring in the bar of a page, on the usage that a test gives, by its parts. */

import type { ReactNode } from 'react';
import { LAYERS } from 'pilot-ui';
import { render } from 'vitest-browser-react';
import type { Usage } from '../src/usage';
import { UsageButton } from '../src/usage-ring';

interface BarProps {
  usage: Usage | undefined;
  /** What the page has under its bar. */
  children?: ReactNode;
}

/** Its popover stands under a sheet in Esc's order, as an app may have it. */
function Bar({ usage, children }: BarProps) {
  return (
    <>
      <div className="bar" data-testid="bar">
        <UsageButton usage={usage} onPress={() => undefined} held={null} layer={LAYERS.sheet - 1} />
      </div>
      {children}
    </>
  );
}

/** The bar drawn, its ring and the ring's popover by their parts; `show` draws the next usage in it. */
export async function barOf(usage: Usage | undefined, children?: ReactNode) {
  const screen = await render(<Bar usage={usage}>{children}</Bar>);
  const ring = screen.getByTestId('shell.usage');
  const popover = screen.getByTestId('shell.usage.popover');
  const limits = popover.getByTestId('shell.usage.limit');
  const products = popover.getByTestId('shell.usage.product');
  return {
    screen,
    show: (next: Usage) => screen.rerender(<Bar usage={next}>{children}</Bar>),
    bar: screen.getByTestId('bar'),
    ring,
    track: ring.css('.track'),
    arc: ring.getByTestId('shell.usage.arc'),
    edge: ring.css('.edge'),
    notch: ring.getByTestId('shell.usage.notch'),
    popover,
    heading: popover.getByTestId('shell.usage.limits.heading'),
    none: popover.getByTestId('shell.usage.none'),
    limits,
    names: popover.getByTestId('shell.usage.limit.name'),
    resets: popover.getByTestId('shell.usage.limit.resets'),
    shares: popover.getByTestId('shell.usage.limit.share'),
    limitBars: limits.getByTestId('shell.usage.bar'),
    byProduct: popover.getByTestId('shell.usage.products'),
    products,
    productNames: popover.getByTestId('shell.usage.product.name'),
    productShares: popover.getByTestId('shell.usage.product.share'),
    productBars: products.getByTestId('shell.usage.bar'),
    ahead: popover.getByTestId('shell.usage.ahead'),
  };
}
