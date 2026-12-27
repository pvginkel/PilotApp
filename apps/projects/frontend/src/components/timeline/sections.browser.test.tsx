/** The sections opened on a page (F31.5), as the timeline and the overlay keep them. */

import { expect, test } from 'vitest';
import { useSections } from '@/components/timeline/sections';
import { mount } from '@/testing/mount';

/** The page's sections, opened and folded by name. */
function Page({ at }: { at: string | null }) {
  const { opened, open, close } = useSections(at);
  return (
    <>
      <output data-testid="opened">{[...opened].join(' ')}</output>
      <button type="button" onClick={() => open('trip/Q1')}>Open</button>
      <button type="button" onClick={() => close('trip/Q1')}>Fold</button>
    </>
  );
}

test('a section opens at its block’s address and folds back there, the address standing, and stays folded as the page is drawn again', async () => {
  const screen = await mount(<Page at="trip/Q1" />);
  const opened = screen.getByTestId('opened');
  await expect.element(opened).toHaveTextContent('trip/Q1');

  await screen.getByRole('button', { name: 'Fold' }).click();
  await expect.element(opened).toBeEmptyDOMElement();
  await screen.rerender(<Page at="trip/Q1" />);
  await expect.element(opened).toBeEmptyDOMElement();

  await screen.getByRole('button', { name: 'Open' }).click();
  await expect.element(opened).toHaveTextContent('trip/Q1');
});
