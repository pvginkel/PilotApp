/** The desktop's tab line (use-doc-tabs.ts; F28.8), drawn whole in components/projects/doc-tabs.browser.test.tsx: an attachment's one tab at each of its addresses. That an attachment opens in a tab on the page is tests/timeline/attachments.spec.ts's. */

import { useLocation } from '@tanstack/react-router';
import { expect, test } from 'vitest';
import { useDocTabs } from '@/hooks/use-doc-tabs';
import { ShownProjectContext } from '@/hooks/use-project-address';
import type { DocTab } from '@/lib/browser-state';
import { mount } from '@/testing/mount';

const PROJECT = { id: 'project-tab-line', address: 'camping', archived: false, autopilotOff: false };
const TRIP: DocTab = { key: 'document trip', kind: 'document', id: 'trip', path: 'documents/trip' };
/** The document's attachment as its chip in the document's tab names it, and as its chip on the document's card does. */
const IN_ITS_TAB: DocTab = { key: 'attachment notes', kind: 'attachment', id: 'notes', documentId: 'trip', path: 'documents/trip/attachments/notes' };
const ON_ITS_CARD: DocTab = { key: 'attachment notes', kind: 'attachment', id: 'notes', path: 'items/trip/attachments/notes' };

/** The line with `showing` the address's tab: a button each, the tab showing pressed. */
function Line({ showing }: { showing: DocTab | null }) {
  const { tabs, on, show } = useDocTabs(showing);
  return (
    <>
      {tabs.map((tab) => (
        <button key={tab.key} type="button" aria-pressed={tab.key === on} onClick={() => show(tab)}>
          {tab.key}
        </button>
      ))}
      <output data-testid="address">{useLocation().href}</output>
    </>
  );
}

test('an attachment reached at another of its addresses is the one tab it was, at the newer', async () => {
  const drawn = (showing: DocTab | null) => (
    <ShownProjectContext value={PROJECT}>
      <Line showing={showing} />
    </ShownProjectContext>
  );
  const screen = await mount(drawn(TRIP), { at: '/projects/camping' });
  const names = () => screen.getByRole('button').elements().map((tab) => tab.textContent);
  const attachment = screen.getByRole('button', { name: 'attachment notes' });
  const address = screen.getByTestId('address');

  await screen.rerender(drawn(IN_ITS_TAB));
  await expect.element(attachment).toHaveAttribute('aria-pressed', 'true');
  expect(names()).toEqual(['document trip', 'attachment notes']);
  await attachment.click();
  await expect.element(address).toHaveTextContent('/projects/camping/documents/trip/attachments/notes');

  // The timeline, then its chip on the card.
  await screen.rerender(drawn(null));
  await expect.element(attachment).toHaveAttribute('aria-pressed', 'false');
  await screen.rerender(drawn(ON_ITS_CARD));
  await expect.element(attachment).toHaveAttribute('aria-pressed', 'true');
  expect(names()).toEqual(['document trip', 'attachment notes']);
  await attachment.click();
  await expect.element(address).toHaveTextContent('/projects/camping/items/trip/attachments/notes');
});
