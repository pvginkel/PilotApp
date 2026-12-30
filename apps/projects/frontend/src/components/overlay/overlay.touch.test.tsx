/** A phone's view (F98.4) in a page that is hidden and shown again: it stands where a finger panned it to, and does so once the view over it is taken off. A page with a mouse is overlay.browser.test.tsx's. */

import { useState } from 'react';
import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { Overlay } from '@/components/overlay/overlay';
import { PhoneViewContext } from '@/hooks/use-phone-tab';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { pan, tapOn } from 'pilot-ui/testing/touch';
import { mount } from '@/testing/mount';

/** The handbook's view, and over it the map's, which its button opens; `scrolls` where each was left. */
function Views({ scrolls }: { scrolls: Map<string, number> }) {
  const [over, setOver] = useState(false);
  const shown = over ? 'Camp map' : 'How we travel';
  return (
    <div className="project h-window">
      <PhoneViewContext key={shown} value={{ back: () => setOver(false), under: null, scroll: scrolls.get(shown) ?? 0, keep: (to) => void scrolls.set(shown, to) }}>
        <Overlay
          showing={shown}
          titles={<h2>{shown}</h2>}
          foot={
            <button type="button" onClick={() => setOver(true)}>
              The map
            </button>
          }
          onClose={() => setOver(false)}
        >
          <div style={{ height: over ? 40 : 3000 }}>The camp is by the lake.</div>
        </Overlay>
      </PhoneViewContext>
    </div>
  );
}

test('stands where a finger panned it to as the page is shown, and as the view over it is taken off', async () => {
  await page.viewport(390, 844);
  const scrolls = new Map<string, number>();
  const screen = await mount(<Views scrolls={scrolls} />);
  const body = screen.getByTestId('overlay.body');
  await pan({ x: 200, y: 600 }, { x: 0, y: -300 });
  await expect.poll(() => body.element().scrollTop).toBeGreaterThan(200);
  // A last pixel or two, whose event comes after the hiding.
  body.element().scrollTop += 2;
  const stood = body.element().scrollTop;
  await hidePage();
  await showPage();
  expect(body.element().scrollTop).toBe(stood);

  await tapOn(screen.getByRole('button', { name: 'The map' }));
  await expect.element(screen.getByRole('heading', { name: 'Camp map' })).toBeVisible();
  await tapOn(screen.getByTestId('overlay.back'));
  await expect.element(screen.getByRole('heading', { name: 'How we travel' })).toBeVisible();
  expect(Math.abs(body.element().scrollTop - stood)).toBeLessThanOrEqual(1);
});
