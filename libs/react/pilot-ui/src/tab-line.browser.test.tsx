/**
 * The tab line at the foot of a phone's page (tab-line.tsx; F98.3): the one showing on its pill, in the primary's
 * tint; a tab's dot on its icon's corner, in the primary, and its count; the line on the side's tint in either
 * theme; and gone while the page says that the keyboard is up, the page taking its room (P-378 §7).
 */

import { CalendarDays, Files, MessageSquareText } from 'lucide-react';
import { expect, test, vi } from 'vitest';
import { commands, page } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { TabLine } from './tab-line';
import { boxOf } from './testing/boxes';
import { cssColour } from './testing/colours';

const PHONE = { width: 390, height: 844 };

/** A phone's page with the line at its foot, Chat's tab with its dot and Files' with its count. */
const Page = ({ shown = 'days', onTab = () => {}, keyboardUp = false }: { shown?: 'days' | 'chat' | 'files'; onTab?: (tab: string) => void; keyboardUp?: boolean }) => (
  <div style={{ display: 'flex', flexDirection: 'column', height: '100dvh' }}>
    <div style={{ flex: 1 }} data-testid="page" />
    <TabLine
      label="The camp"
      tabs={[
        { key: 'days', name: 'Days', icon: CalendarDays },
        { key: 'chat', name: 'Chat', icon: MessageSquareText, dot: 'a reply unread' },
        { key: 'files', name: 'Files', icon: Files, count: 2 },
      ]}
      shown={shown}
      onTab={onTab}
      keyboardUp={keyboardUp}
      testId="tabs"
    />
  </div>
);

async function drawn() {
  await page.viewport(PHONE.width, PHONE.height);
  const onTab = vi.fn();
  const screen = await render(<Page onTab={onTab} />);
  return { screen, onTab, tabs: screen.getByRole('tablist') };
}

const colourOf = (element: Element) => getComputedStyle(element).backgroundColor;

test('stands across the page’s foot, each tab its icon over its name, the one showing on its pill in the primary’s tint; a press names its tab', async () => {
  const { screen, onTab, tabs } = await drawn();
  await expect.element(tabs).toHaveAccessibleName('The camp');
  expect(boxOf(tabs)).toMatchObject({ left: 0, width: PHONE.width, bottom: PHONE.height });
  const [days, chat] = ['days', 'chat'].map((key) => screen.getByTestId(`tabs.${key}`));
  expect(boxOf(chat.css('svg')).bottom).toBeLessThan(boxOf(chat).bottom - 10);

  await chat.click();
  expect(onTab.mock.calls).toEqual([['chat']]);
  await expect.element(days).toHaveAttribute('aria-selected', 'true');
  await screen.rerender(<Page shown="chat" onTab={onTab} />);
  await expect.element(days).toHaveAttribute('aria-selected', 'false');
  await expect.element(chat).toHaveAttribute('aria-selected', 'true');
  expect(colourOf(chat.css('.pill').element())).toBe(cssColour('hsl(var(--primary-muted-strong))'));
  expect(getComputedStyle(chat.element()).color).toBe(cssColour('hsl(var(--primary-muted-foreground))'));
  expect(colourOf(days.css('.pill').element())).toBe('rgba(0, 0, 0, 0)');
});

test('a tab’s dot stands on its icon’s corner in the primary, its name saying what the dot does; a tab with none has none', async () => {
  const { screen } = await drawn();
  const chat = screen.getByRole('tab').nth(1);
  await expect.element(chat).toHaveAccessibleName('Chat, a reply unread');
  await expect.element(screen.getByRole('tab').nth(0)).toHaveAccessibleName('Days');

  const dot = screen.getByTestId('tabs.chat.unread');
  await expect.element(dot).toBeVisible();
  expect(colourOf(dot.element())).toBe(cssColour('hsl(var(--primary))'));
  const [at, pill] = [boxOf(dot), boxOf(chat.css('.pill'))];
  expect([at.width, at.height]).toEqual([8, 8]);
  expect(at.y).toBeLessThan(pill.y + pill.height / 2);
  expect(at.x).toBeGreaterThan(pill.x + pill.width / 2);
  await expect.element(screen.getByTestId('tabs.days.unread')).not.toBeInTheDocument();
});

test('a tab’s count stands over its icon’s corner in a pill 17px high; a tab with none has none', async () => {
  const { screen } = await drawn();
  const count = screen.getByTestId('tabs.files.count');
  await expect.element(count).toHaveTextContent('2');
  const [at, pill] = [boxOf(count), boxOf(screen.getByTestId('tabs.files').css('.pill'))];
  expect(at.height).toBe(17);
  expect(at.y).toBeLessThan(pill.y);
  expect(at.x).toBeGreaterThan(pill.x + pill.width / 2);
  expect(colourOf(count.element())).toBe(cssColour('hsl(var(--muted))'));
  await expect.element(screen.getByTestId('tabs.chat.count')).not.toBeInTheDocument();
});

test('the line is the side’s tint in either theme', async () => {
  const { tabs } = await drawn();
  const seen: string[] = [];
  for (const theme of ['light', 'dark'] as const) {
    await commands.emulateMedia({ colorScheme: theme });
    const tint = cssColour('hsl(var(--side))');
    expect(colourOf(tabs.element())).toBe(tint);
    seen.push(tint);
  }
  expect(seen[0]).not.toBe(seen[1]);
});

test('gives way while the keyboard is up, the page taking its room, and is back as it goes', async () => {
  const { screen, tabs } = await drawn();
  const foot = () => boxOf(screen.getByTestId('page')).bottom;
  const over = foot();
  expect(over).toBeLessThan(PHONE.height);
  await screen.rerender(<Page keyboardUp />);
  await expect.element(tabs).not.toBeInTheDocument();
  expect(foot()).toBe(PHONE.height);
  await screen.rerender(<Page />);
  await expect.element(tabs).toBeVisible();
  expect(foot()).toBe(over);
});
