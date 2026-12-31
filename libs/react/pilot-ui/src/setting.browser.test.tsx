/** A setting that a page goes by (setting.ts): what a component reads of it, and picks, and who hears of a change. */

import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-react';
import { keptInMemory } from '../tests/kept';
import { followSetting, useSetting, type KeptSetting } from './setting';

function Pick({ name, setting }: { name: string; setting: KeptSetting<string> }) {
  const [value, pick] = useSetting(setting);
  return (
    <button type="button" onClick={() => pick(`${value}!`)}>
      {name}: {value}
    </button>
  );
}

test('a pick is kept, and every part of the page that reads the setting has it', async () => {
  const setting = keptInMemory('Lake');
  const screen = await render(
    <>
      <Pick name="Head" setting={setting} />
      <Pick name="Foot" setting={setting} />
    </>,
  );
  await screen.getByRole('button', { name: 'Head: Lake' }).click();
  await expect.element(screen.getByRole('button', { name: 'Foot: Lake!' })).toBeVisible();
  await expect.element(screen.getByRole('button', { name: 'Head: Lake!' })).toBeVisible();
  expect(setting.read()).toBe('Lake!');
});

test('who follows a setting is called at a change of it, and not for what its page keeps beside it', () => {
  const place = keptInMemory({ lake: 'Eder', tents: 1 });
  const changed = vi.fn();
  followSetting({ read: () => place.read().lake, onChange: place.onChange }, changed);

  place.keep({ lake: 'Eder', tents: 2 });
  expect(changed).not.toHaveBeenCalled();
  place.keep({ lake: 'Möhne', tents: 2 });
  expect(changed).toHaveBeenCalledOnce();
  place.keep({ lake: 'Möhne', tents: 3 });
  expect(changed).toHaveBeenCalledOnce();
  place.keep({ lake: 'Eder', tents: 3 });
  expect(changed).toHaveBeenCalledTimes(2);
});
