/**
 * Where a row's menu in the Environments popup stands under the UI's size: at 110 % at a right-click's
 * point, under its row by a key, and its question under the verb, the question's pointer at the verb's
 * middle; on a phone, at 107 %, under the row a tap pressed, at the row's right end. What the menu
 * offers and what its verbs do is tests/chats/popup-menu.spec.ts's.
 */

import { useState } from 'react';
import { expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import type { MenuAt } from '@/components/environments/env-menu';
import { Row } from '@/components/environments/env-popup';
import { PopSheet } from '@/components/shared/pop-sheet';
import type { EnvActs } from '@/hooks/use-env-acts';
import { boxOf } from '@/testing/boxes';
import { environment } from '@/testing/fleet';
import { mount } from '@/testing/mount';
import { ShellKeys } from '@/testing/shell-keys';
import { pickSize } from '@/testing/size';

/** The last step's zoom, 110 %. */
const ZOOM = 33 / 30;
/** A phone's zoom until a size is picked, 107 % (src/lib/zoom.ts). */
const PHONE_ZOOM = 32 / 30;

const FLEET = [environment('lab-1'), environment('lab-2')];

/** What the rows read and write: the fleet as it stands, no warning on an act, and no act sent. */
const ACTS: EnvActs = {
  fleetNow: () => ({ read: true, environments: FLEET }),
  warnings: () => Promise.resolve([]),
  send: (verb) => Promise.reject(new Error(`${verb} was sent`)),
  rename: () => Promise.reject(new Error('a rename was sent')),
};

/** The popup over its screen (env-popup.tsx), its two rows, and the one menu open. */
function Popup({ phone }: { phone: boolean }) {
  const [menu, setMenu] = useState<{ id: string; at: MenuAt } | null>(null);
  return (
    <div className="relative h-window">
      <ShellKeys />
      <PopSheet className={phone ? 'envpop phone' : 'envpop'} titles={<h2>Environments</h2>} testId="envs">
        <div className="ek-body">
          <div role="list">
            {FLEET.map((each) => (
              <Row
                key={each.env_id}
                environment={each}
                acts={ACTS}
                phone={phone}
                starting={false}
                onStart={() => undefined}
                menu={menu?.id === each.env_id ? menu.at : null}
                onMenu={(at) => setMenu({ id: each.env_id, at })}
                onToggleMenu={(anchor) => setMenu(menu?.id === each.env_id ? null : { id: each.env_id, at: { anchor } })}
                onCloseMenu={() => setMenu(null)}
                renaming={false}
                onRename={() => undefined}
                onRenameEnd={() => undefined}
                popupOf={() => null}
                testId="envs"
              />
            ))}
          </div>
        </div>
      </PopSheet>
    </div>
  );
}

async function opened({ phone = false } = {}) {
  const screen = await mount(<Popup phone={phone} />);
  // The menu and its question stand in the page's body.
  const menu = page.getByTestId('envs.env.menu');
  return {
    row: screen.css('[data-testid="envs.env"][data-env-id="lab-2"]'),
    menu,
    restart: menu.getByTestId('envs.env.menu.restart'),
    ask: page.getByTestId('envs.env.menu.restart.ask'),
    cancel: page.getByTestId('envs.env.menu.restart.ask.cancel'),
  };
}

/** A place within the pixel a layout snaps it to. */
const near = (received: number, expected: number) => expect(Math.abs(received - expected)).toBeLessThanOrEqual(1);

test('at 110 % a row’s menu stands at a right-click’s point and under its row by a key, and its question under the verb, its pointer at the verb’s middle', async () => {
  await page.viewport(1600, 800);
  pickSize(4);
  const { row, menu, restart, ask, cancel } = await opened();

  const at = boxOf(row);
  const point = { x: at.x + 60, y: at.y + 10 };
  await userEvent.pointer({ coords: point, keys: '[MouseRight]' });
  await expect.element(menu).toBeVisible();
  // The pointer's event stands at the whole pixel.
  near(boxOf(menu).x, point.x);
  near(boxOf(menu).y, point.y);
  await userEvent.keyboard('{Escape}');
  await expect.element(menu).not.toBeInTheDocument();

  // Shift+F10 on its Stop: under the row, 40 px of the page's from its left.
  (row.getByTestId('envs.env.stop').element() as HTMLElement).focus();
  await userEvent.keyboard('{Shift>}{F10}{/Shift}');
  await expect.element(menu).toBeVisible();
  const under = boxOf(row);
  near(boxOf(menu).x, under.x + 40 * ZOOM);
  near(boxOf(menu).y, under.bottom);

  // The question 9 px of the page's under its verb, its pointer at the verb's middle.
  await restart.click();
  await expect.element(ask).toBeVisible();
  const [verb, pop] = [boxOf(restart), boxOf(ask)];
  near(pop.y, verb.bottom + 9 * ZOOM);
  const arrow = parseFloat(getComputedStyle(ask.element()).getPropertyValue('--arrow-x'));
  near(pop.x + arrow * ZOOM, verb.x + verb.width / 2);
  await cancel.click();
  await expect.element(ask).not.toBeInTheDocument();
});

test('on a phone, at 107 %, a row’s menu stands under the row a tap pressed, at its right end', async () => {
  await page.viewport(390, 844);
  const { row, menu } = await opened({ phone: true });
  await row.getByTestId('envs.env.name').click();
  await expect.element(menu).toBeVisible();
  const [own, drawn] = [boxOf(row), boxOf(menu)];
  near(drawn.right, Math.min(own.right, 390 - 8 * PHONE_ZOOM));
  near(drawn.y, own.bottom + 4 * PHONE_ZOOM);
});
