/** Which of the screens shows (use-screens.ts; F160.1, F160.9), as a window with the dashboard showing gets a phone's size. */

import { useRouter, useRouterState } from '@tanstack/react-router';
import { expect, test } from 'vitest';
import { useScreens } from '@/hooks/use-screens';
import { mount } from '@/testing/mount';

const VIEW = '#dash/a1/t=all&by=project&m=cost.sum';

function Shell({ phone }: { phone: boolean }) {
  const { shown, drawn, href } = useScreens(phone, true);
  const at = useRouterState({ select: (state) => state.location.href });
  const { history } = useRouter();
  return <pre data-testid="screens">{JSON.stringify({ shown, dashboard: drawn.dashboard, tab: href.dashboard, at, entries: history.length })}</pre>;
}

test('keeps the dashboard drawn, out of sight, and shows the app at its address, the hash taken off in place', async () => {
  const screen = await mount(<Shell phone={false} />, { at: `/projects/camping${VIEW}` });
  const screens = () => JSON.parse(screen.getByTestId('screens').element().textContent!) as object;
  await expect.poll(screens).toEqual({ shown: 'dashboard', dashboard: true, tab: `/projects/camping${VIEW}`, at: `/projects/camping${VIEW}`, entries: 1 });

  await screen.rerender(<Shell phone />);
  // Its tab, off a phone again, goes back to the view it was left on.
  await expect.poll(screens).toEqual({ shown: 'projects', dashboard: true, tab: `/projects/camping${VIEW}`, at: '/projects/camping', entries: 1 });
});
