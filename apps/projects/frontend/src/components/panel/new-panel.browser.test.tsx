/**
 * The side panel of a new project, before its draft exists (F46.1, F46.3): a draft's tabs, Draft and
 * Documents, with nothing in either. That it stands beside a new project's chat is
 * tests/projects/new-project.spec.ts's.
 */

import { useState } from 'react';
import { expect, test } from 'vitest';
import { NewPanel, type NewPanelTab } from '@/components/panel/panel';
import { textsOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';

const NO_ATTACHMENTS = 'None yet. Pilot attaches here what you point it at in the chat: a card, a handover, a design.';

/** The panel on the tab pressed last, its Draft first, as a new project's screen keeps it. */
function Beside() {
  const [tab, setTab] = useState<NewPanelTab>('draft');
  return (
    <div className="flex h-window">
      <NewPanel tab={tab} head={null} onTab={setTab} />
    </div>
  );
}

test('A new project’s panel stands on an empty Draft, its Documents with nothing attached yet', async () => {
  const screen = await mount(<Beside />);
  const [draft, documents] = [screen.getByTestId('panel.tab.draft'), screen.getByTestId('panel.tab.documents')];
  expect(textsOf(screen.getByRole('tab'))).toEqual(['Draft', 'Documents']);
  await expect.element(draft).toHaveAttribute('aria-selected', 'true');
  await expect.element(screen.getByTestId('panel.draft.empty')).toBeVisible();

  await documents.click();
  await expect.element(documents).toHaveAttribute('aria-selected', 'true');
  await expect.element(screen.getByTestId('panel.attachments.none')).toHaveTextContent(NO_ATTACHMENTS);
  expect(screen.getByTestId('panel.draft.empty').query()).toBeNull();
});
