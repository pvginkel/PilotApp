/**
 * The tab a project's side panel stands on (F1.6, F38.1, F46.3): until the person picks one its
 * first, an open project's Chat and a draft's Draft, then the one they left that project's on, kept
 * in the browser under its id. Whether a panel is open is kept no more: one kept closed reads as its
 * tab alone. That a reload keeps each is tests/projects/panel.spec.ts's.
 */

import { expect, test } from 'vitest';
import { usePanel } from '@/hooks/use-panel';
import { loadPanels } from '@/lib/browser-state';
import { mount } from '@/testing/mount';
import { own } from '@/testing/own';

/** The panel's tab of a project, and what a press on each of its tabs does. */
function Tab({ of, draft }: { of: string; draft: boolean }) {
  const { tab, show } = usePanel(of, draft);
  return (
    <>
      <output>{tab}</output>
      <button type="button" onClick={() => show(draft ? 'draft' : 'chat')}>
        First
      </button>
      <button type="button" onClick={() => show('documents')}>
        Documents
      </button>
    </>
  );
}

test.each([
  { whose: 'an open project’s', first: 'chat', draft: false },
  { whose: 'a draft’s', first: 'draft', draft: true },
])('is $whose first, $first, until the person picks one, then the one left on, each project’s its own', async ({ first, draft }) => {
  const [one, other] = [own(`one/${first}`), own(`other/${first}`)];
  const screen = await mount(<Tab of={one} draft={draft} />);
  const shown = (tab: string) => expect.element(screen.getByRole('status')).toHaveTextContent(tab);
  const press = (name: string) => screen.getByRole('button', { name }).click();
  await shown(first);
  await press('Documents');
  await shown('documents');
  await press('First');
  await shown(first);
  await press('Documents');

  await screen.rerender(<Tab of={other} draft={draft} />);
  await shown(first);
  await screen.rerender(<Tab of={one} draft={draft} />);
  await shown('documents');
  const { panels } = JSON.parse(localStorage.getItem('pilot')!) as { panels: Record<string, unknown> };
  expect(panels[one]).toEqual({ tab: 'documents' });
  expect(panels[other]).toBeUndefined();
});

test('of a panel kept closed, as they once were, is the one it was left on, and nothing of its being closed is read', () => {
  expect(loadPanels({ camping: { open: false, tab: 'documents' }, canoeing: { open: true, tab: 'chat' } })).toEqual({
    camping: { tab: 'documents' },
    canoeing: { tab: 'chat' },
  });
});

test('of a panel left on the Conversations tab, which it no longer has, is Chat', () => {
  expect(loadPanels({ camping: { tab: 'conversations' } })).toEqual({ camping: { tab: 'chat' } });
});
