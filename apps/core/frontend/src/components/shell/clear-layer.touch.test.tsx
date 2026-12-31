/** A finger's press on the clear layer (clear-layer.tsx): its click comes once the finger is up, in a task of its own, and the app under the layer gets none of it though the menu closes at the press. */

import { Menu } from 'pilot-ui';
import { tapOn } from 'pilot-ui/testing/touch';
import { expect, test } from 'vitest';
import { render } from 'vitest-browser-react';
import { ClearLayer } from '@/components/shell/clear-layer';
import { WindowFrame } from '@/components/shell/window-frame';
import { AppPage, insideOf } from '@/testing/app-page';

test('a tap on it closes the menu and does nothing else', async () => {
  const { getByRole, getByTestId, getByTitle } = await render(
    <WindowFrame>
      <Menu
        label="Profile"
        testId="menu"
        trigger={({ toggle }) => (
          <button type="button" onClick={toggle}>
            AE
          </button>
        )}
      >
        Ada Example
      </Menu>
      <main className="screen">
        <AppPage />
        <ClearLayer />
      </main>
    </WindowFrame>,
  );
  const app = await insideOf(getByTitle('Harbour'));
  await tapOn(getByRole('button', { name: 'AE' }));
  await expect.element(getByTestId('menu')).toBeVisible();
  await tapOn(getByTestId('shell.clear-layer'));
  await expect.element(getByTestId('menu')).not.toBeInTheDocument();
  await expect.element(getByTestId('shell.clear-layer')).not.toBeInTheDocument();
  expect(app.heard).toEqual([]);
});
