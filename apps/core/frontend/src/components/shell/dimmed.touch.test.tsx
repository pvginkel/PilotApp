/** A finger's press on the page's dimmed parts (dimmed.tsx), whose click comes once the finger is up: nothing under the layer gets it, though the dialog closes at the press. */

import { useState } from 'react';
import { tapOn } from 'pilot-ui/testing/touch';
import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-react';
import { TopBar } from '@/components/shell/bars';
import { Dimmed } from '@/components/shell/dimmed';
import { WindowFrame } from '@/components/shell/window-frame';

test('a tap on the layer closes the dialog, and the avatar under it hears of nothing', async () => {
  const onMenu = vi.fn();
  function Page() {
    const [open, setOpen] = useState(true);
    return (
      <WindowFrame>
        <div className="own-part">
          <TopBar menu={<button type="button" onClick={onMenu} onFocus={onMenu} data-testid="avatar">AE</button>} />
        </div>
        {open && <Dimmed onPress={() => setOpen(false)} />}
      </WindowFrame>
    );
  }
  const { getByTestId } = await render(<Page />);
  await tapOn(getByTestId('avatar'));
  await expect.element(getByTestId('shell.dimmed')).not.toBeInTheDocument();
  expect(onMenu).not.toHaveBeenCalled();
  await tapOn(getByTestId('avatar'));
  expect(onMenu).toHaveBeenCalled();
});
