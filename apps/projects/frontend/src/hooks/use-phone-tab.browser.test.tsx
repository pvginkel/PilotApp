/**
 * The scroll a phone's view is found at (use-phone-tab.ts), told by the moves of the browser's history
 * alone: it goes with the view as its entry gives way to the document's link, and with no other view. The
 * views an entry shows are views-kept.browser.test.ts's; that Back from an attachment shows its document
 * where it was read, and one opened afresh or after a reload at its top, on the real page, is
 * tests/projects/phone-views.spec.ts's.
 */

import { useState } from 'react';
import { useMatches, useRouter, type RouterHistory } from '@tanstack/react-router';
import { expect, test } from 'vitest';
import { usePhoneTab } from '@/hooks/use-phone-tab';
import { ShownProjectContext } from '@/hooks/use-project-address';
import { mount } from '@/testing/mount';

const PROJECT = { id: '00000000-0000-4000-8000-0000000000a1', address: 'camping', archived: false, autopilotOff: false };
const AT = '/projects/camping';
const TRIP = `${AT}/documents/00000000-0000-4000-8000-000000000001`;
/** The trip's address once its link is read. */
const LINK = `${AT}/items/1-the-trip`;
const NOTES = `${TRIP}/attachments/00000000-0000-4000-8000-0000000000c1`;
const MENU = `${AT}/documents/00000000-0000-4000-8000-000000000002`;

/** A view as it is first drawn, at the scroll it is given then, as an overlay takes it (overlay.tsx). */
function ViewAt({ name, scroll, onRead }: { name: string; scroll: number; onRead: () => void }) {
  const [opened] = useState(scroll);
  return (
    <button type="button" onClick={onRead}>
      {`${name} at ${opened}`}
    </button>
  );
}

const NAMES: Record<string, string> = { [TRIP]: 'The trip', [NOTES]: 'Tent notes', [MENU]: 'The menu' };

/** The project's screen on a phone: the view on top, a press on which reads it down to 300, else its Timeline. */
function Phone({ onHistory }: { onHistory: (history: RouterHistory) => void }) {
  const router = useRouter();
  const at = useMatches({ select: (matches) => matches.at(-1)!.pathname });
  const { views, scroll, keep } = usePhoneTab(false, at !== AT);
  const view = views.at(-1);
  return (
    <>
      <button type="button" onClick={() => onHistory(router.history)}>
        The history
      </button>
      {view === undefined ? <p>Timeline</p> : <ViewAt key={view} name={NAMES[`${AT}/${view}`]} scroll={scroll} onRead={() => keep(300)} />}
    </>
  );
}

/** The phone on the project's Timeline, and its history. */
async function onTimeline() {
  let history: RouterHistory | null = null;
  const screen = await mount(
    <ShownProjectContext value={PROJECT}>
      <Phone onHistory={(its) => (history = its)} />
    </ShownProjectContext>,
    { at: AT },
  );
  await screen.getByRole('button', { name: 'The history' }).click();
  await expect.element(screen.getByText('Timeline')).toBeInTheDocument();
  return { screen, history: history! as RouterHistory };
}

/** The trip opened from the Timeline and read down. */
async function readingTheTrip() {
  const { screen, history } = await onTimeline();
  history.push(TRIP);
  const trip = screen.getByRole('button', { name: 'The trip at 0' });
  await trip.click();
  await expect.poll(() => history.location.state.phoneViews).toHaveLength(1);
  return { screen, history, trip };
}

test('A view read before its document’s link took its entry’s place is found where it was read as Back takes off what lay over it', async () => {
  const { screen, history, trip } = await readingTheTrip();
  history.replace(LINK, { ...history.location.state, itemDocument: 'trip' });
  await expect.poll(() => history.location.pathname).toBe(LINK);
  await expect.element(trip).toBeInTheDocument();
  history.push(NOTES);
  await expect.element(screen.getByRole('button', { name: 'Tent notes at 0' })).toBeInTheDocument();
  history.back();
  await expect.element(screen.getByRole('button', { name: 'The trip at 300' })).toBeInTheDocument();
});

test('Another view that takes a view’s entry’s place starts at its top', async () => {
  const { screen, history } = await readingTheTrip();
  history.replace(MENU, { phoneViews: [MENU] });
  await expect.element(screen.getByRole('button', { name: 'The menu at 0' })).toBeInTheDocument();
});
