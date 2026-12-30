/**
 * A document's view on a phone (F98.4), over its project's screen as the app frames it: the whole
 * screen over the head and the tabs, drawn at once in its place, its arrow back where the head's arrow
 * to the home stands however tall its own head, and no cross. That it opens over the tab, which stays
 * as it was under it, and that the arrow shows that tab again are tests/projects/phone-views.spec.ts's.
 */

import { useState } from 'react';
import { expect, test } from 'vitest';
import { commands, page } from 'vitest/browser';
import { DocumentSheet } from '@/components/overlay/document-overlay';
import { PhoneHeadFrame } from '@/components/projects/phone-head';
import { PhoneTabs } from '@/components/projects/phone-project';
import { HomeArrow } from '@/components/shell/home-head';
import { PhoneBody } from '@/components/shell/phone-frame';
import { WindowFrame } from '@/components/shell/window-frame';
import { PhoneViewContext } from '@/hooks/use-phone-tab';
import { boxOf } from 'pilot-ui/testing/boxes';
import { trip } from '@/testing/document';
import { mount } from '@/testing/mount';
import { InProject, PROJECT_ID } from '@/testing/on-timeline';
import { projectHead } from '@/testing/project';
import { documentOf } from '@/testing/sheet';
import { writes } from '@/testing/writes';

const PHONE = { width: 390, height: 844 };
const TRIP = documentOf({ title: 'The trip', body: trip() });
const nothing = () => undefined;

/** The project's screen on its Documents tab, whose row opens the document's view. */
function Screen() {
  const [open, setOpen] = useState(false);
  return (
    <div className="project">
      <div className="project-main" inert={open}>
        <PhoneHeadFrame
          project={projectHead()}
          home={<HomeArrow tinted={false} onHome={nothing} />}
          warning={null}
          menu={<button type="button" aria-label="The project’s menu" />}
          onPlan={nothing}
        />
        <div className="phone-page" data-tab="documents">
          <button type="button" onClick={() => setOpen(true)}>
            Open the trip
          </button>
        </div>
        <PhoneTabs draft={false} tab="documents" count={1} unread={false} onTab={nothing} />
      </div>
      {open && (
        <PhoneViewContext value={{ back: () => setOpen(false), under: null, scroll: 0, keep: nothing }}>
          <DocumentSheet projectId={PROJECT_ID} documentId={TRIP.id} block={null} attachment={null} box={false} data={TRIP} error={null} writes={writes()} />
        </PhoneViewContext>
      )}
    </div>
  );
}

/** The view as it stands on the frame it shows on, read before the page paints once it is drawn. */
const viewAsDrawn = () =>
  new Promise<Record<string, number | string>>((resolve) => {
    const observer = new MutationObserver(() => {
      const view = document.querySelector('[data-testid="overlay"]');
      if (view === null) return;
      observer.disconnect();
      const { x, y, width } = view.getBoundingClientRect();
      const { opacity, animationName } = getComputedStyle(view);
      resolve({ x, y, width, opacity, animationName });
    });
    observer.observe(document.body, { childList: true, subtree: true });
  });

test('lies over the head and the tabs, drawn at once in its place, its arrow back where the arrow to the home stands and at the top however tall its head, with no cross', async () => {
  await page.viewport(PHONE.width, PHONE.height);
  await commands.emulateMedia({ reducedMotion: 'no-preference' });
  const screen = await mount(
    <WindowFrame>
      <div className="screen-stack">
        <PhoneBody conditions={[]} onOverrule={() => Promise.reject(new Error('An overrule was made'))} away={false}>
          <InProject>
            <Screen />
          </InProject>
        </PhoneBody>
      </div>
    </WindowFrame>,
  );
  const part = (name: string) => screen.getByTestId(`overlay.${name}`);
  const [home, head, tabs] = ['shell.home-button', 'project.head', 'project.tabs'].map((name) => boxOf(screen.getByTestId(name)));

  const drawn = viewAsDrawn();
  await screen.getByRole('button', { name: 'Open the trip' }).click();
  await expect.element(part('title')).toHaveTextContent('The trip');
  expect(await drawn).toEqual({ x: 0, y: head.y, width: PHONE.width, opacity: '1', animationName: 'none' });
  const view = boxOf(screen.getByTestId('overlay'));
  expect(view).toMatchObject({ x: 0, y: head.y, width: PHONE.width });
  expect(view.bottom).toBe(tabs.bottom);

  const arrow = boxOf(part('back'));
  expect(arrow.x).toBeCloseTo(home.x, 0);
  expect(arrow.y).toBeCloseTo(home.y, 0);
  expect(arrow.width).toBe(home.width);
  expect(arrow.height).toBe(home.height);
  expect(boxOf(part('head')).height).toBeGreaterThan(head.height);
  await expect.element(part('back')).toHaveAccessibleName('Back');
  expect(part('close').query()).toBeNull();
  await expect.element(part('discuss')).toBeVisible();
});
