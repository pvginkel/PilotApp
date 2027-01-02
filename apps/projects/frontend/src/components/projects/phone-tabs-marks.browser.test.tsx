/**
 * What the tabs at the bottom of a project's screen on a phone carry (F98.3), Chat the unread dot
 * (F43) and Documents its count (F37.3), each on its icon's corner; their tint, one colour with the
 * head's in either theme (D194); and where the side panel's tab stands (F38.1), between the head and the
 * tabs, without the panel's head, over the Timeline. The tabs themselves are phone-project.browser.test.tsx's; that a reply dots Chat, and that its tap reads it,
 * tests/projects/phone-tabs.spec.ts's.
 */

import { expect, test } from 'vitest';
import { commands, page } from 'vitest/browser';
import { NewPhonePanel } from '@/components/panel/panel';
import { PhoneTabs } from '@/components/projects/phone-project';
import { boxOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { mount } from '@/testing/mount';

const nothing = () => undefined;

test('Chat carries the unread dot and Documents its count on the icon’s top right corner', async () => {
  await page.viewport(390, 844);
  const screen = await mount(<PhoneTabs draft={false} tab="timeline" count={1} unread onTab={nothing} keyboardUp={false} />);
  const [chat, documents] = ['chat', 'documents'].map((key) => screen.getByTestId(`project.tabs.${key}`));
  const [dot, count] = [screen.getByTestId('project.tabs.chat.unread'), screen.getByTestId('project.tabs.documents.count')];
  await expect.element(dot).toBeVisible();
  await expect.element(chat!).toHaveAccessibleName('Chat, a reply unread');
  await expect.element(count).toHaveTextContent('1');

  const [chatPill, at, documentsPill, counted] = [chat!.css('.pill'), dot, documents!.css('.pill'), count].map(boxOf);
  // Within the pill, and the count over its edge.
  expect(at!.x).toBeGreaterThan(chatPill!.x + chatPill!.width / 2);
  expect(at!.bottom).toBeLessThan(chatPill!.y + chatPill!.height / 2);
  expect(counted!.x).toBeGreaterThan(documentsPill!.x + documentsPill!.width / 2 - 1);
  expect(counted!.y).toBeLessThan(documentsPill!.y);
});

test('the tabs are the side’s tint in either theme, one colour with the head’s', async () => {
  await page.viewport(390, 844);
  const screen = await mount(
    <>
      <header className="feed-head phone-head" data-testid="head" />
      <PhoneTabs draft={false} tab="timeline" count={0} unread={false} onTab={nothing} keyboardUp={false} />
    </>,
  );
  const colourOf = (testId: string) => getComputedStyle(screen.getByTestId(testId).element()).backgroundColor;
  const seen: string[] = [];
  for (const theme of ['light', 'dark'] as const) {
    await commands.emulateMedia({ colorScheme: theme });
    const tint = cssColour('hsl(var(--side))');
    expect([colourOf('project.tabs'), colourOf('head')]).toEqual([tint, tint]);
    seen.push(tint);
  }
  expect(seen[0]).not.toBe(seen[1]);
});

test('the side panel’s tab fills the space between the head and the tabs, across the screen, without the panel’s head', async () => {
  await page.viewport(390, 844);
  const screen = await mount(
    <div className="flex h-window flex-col">
      <div className="project-main">
        <header className="feed-head phone-head" data-testid="head" />
        <div className="phone-page" data-tab="documents">
          <div className="scroll-frame feed-frame" data-testid="timeline">
            Which tent?
          </div>
          <NewPhonePanel tab="documents" />
        </div>
        <PhoneTabs draft={false} tab="documents" count={0} unread={false} onTab={nothing} keyboardUp={false} />
      </div>
    </div>,
  );
  const [panel, head, tabs] = ['panel', 'head', 'project.tabs'].map((testId) => boxOf(screen.getByTestId(testId)));
  expect(panel!.left).toBe(0);
  expect(panel!.width).toBeCloseTo(390, 0);
  expect(panel!.top).toBeCloseTo(head!.bottom, 0);
  expect(panel!.bottom).toBeCloseTo(tabs!.top, 0);
  expect(screen.getByTestId('panel.head').query()).toBeNull();
  await expect.element(screen.getByTestId('timeline')).not.toBeVisible();
});
