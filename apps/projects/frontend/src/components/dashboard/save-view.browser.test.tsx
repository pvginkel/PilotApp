/**
 * Save view's pane (save-view.tsx; F161.5, R40) on the views it is given: what saving under the name
 * typed comes to, which it says before the press. That a save replaces the saved view of the name
 * alone, or stands beside a system view, is tests/dashboard/save-view.spec.ts's.
 */

import type { ComponentProps } from 'react';
import { expect, test, vi } from 'vitest';
import { SaveForm } from '@/components/dashboard/save-view';
import { InDash } from '@/testing/dash';
import { savedView } from '@/testing/dashboard';
import { mount } from '@/testing/mount';

const TAKEN = savedView('The week by model', 't=qw&by=model&m=cost.sum&col=none');
const CALLS = savedView('Calls', 't=all&by=call&m=cost.sum&col=none', { system: true });

/** The pane of a tab of the view `of`, or of none. */
async function paneOf(of: ComponentProps<typeof SaveForm>['of']) {
  const screen = await mount(
    <InDash>
      <SaveForm of={of} views={[CALLS, TAKEN]} pending={false} onSave={vi.fn()} />
    </InDash>,
  );
  return { name: screen.getByTestId('dashboard.save.name'), note: screen.getByTestId('dashboard.save.note') };
}

test('a saved view’s name typed says that the save replaces that view', async () => {
  const { name, note } = await paneOf(null);
  await name.fill('The week by model');
  await expect.element(note).toHaveTextContent('Replaces the saved view "The week by model".');
});

test('a tab a system view opened has the field holding the view’s name, and the pane says that the save is saved beside it', async () => {
  const { name, note } = await paneOf({ id: CALLS.id, name: 'Calls' });
  await expect.element(name).toHaveValue('Calls');
  await expect.element(note).toHaveTextContent('A system view has this name: yours is saved beside it, in Saved views.');
});
