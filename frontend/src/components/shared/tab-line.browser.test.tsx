/**
 * The tab line at the foot of a phone's page (F98.3; phone-project.browser.test.tsx has a project's
 * tabs in it): a tab's dot on its icon's corner, in the primary; the line on the side's tint, one
 * colour with the head's in either theme; and where the keyboard is up (P-378 §7), while a text field
 * has the focus and the window has dropped by a keyboard's height, the line gone and the page taking
 * its room, back as the keyboard goes, the window growing back, and not before, though the field lose
 * the focus. A drop with no text field focused, or one shorter than a keyboard, leaves it.
 */

import { CalendarDays, MessageSquareText } from 'lucide-react';
import { expect, test } from 'vitest';
import { commands, page } from 'vitest/browser';
import { TabLine } from '@/components/shared/tab-line';
import { boxOf } from '@/testing/boxes';
import { cssColour } from '@/testing/colours';
import { mount } from '@/testing/mount';

const PHONE = { width: 390, height: 844 };

/** A phone's page with a head, a field and the line at its foot, Chat's tab with its dot. */
async function drawn() {
  await page.viewport(PHONE.width, PHONE.height);
  const screen = await mount(
    <div className="flex h-window flex-col">
      <header className="feed-head phone-head" data-testid="head" />
      <div className="phone-page" data-testid="page">
        <input type="text" aria-label="Find" />
      </div>
      <TabLine
        label="The camp"
        tabs={[
          { key: 'days', name: 'Days', icon: CalendarDays },
          { key: 'chat', name: 'Chat', icon: MessageSquareText, dot: true },
        ]}
        shown="days"
        onTab={() => undefined}
        testId="tabs"
      />
    </div>,
  );
  return { screen, tabs: screen.getByRole('tablist'), field: screen.getByRole('textbox').element() as HTMLElement };
}

const colourOf = (element: Element) => getComputedStyle(element).backgroundColor;

test('a tab’s dot stands on its icon’s corner in the primary, its name saying that a reply is unread; a tab with none has none', async () => {
  const { screen } = await drawn();
  const chat = screen.getByRole('tab').nth(1);
  await expect.element(chat).toHaveAccessibleName('Chat, a reply unread');
  await expect.element(screen.getByRole('tab').nth(0)).toHaveAccessibleName('Days');

  const dot = screen.getByTestId('tabs.chat.unread');
  await expect.element(dot).toBeVisible();
  expect(colourOf(dot.element())).toBe(cssColour('hsl(var(--primary))'));
  const [at, pill] = [boxOf(dot), boxOf(chat.css('.pill'))];
  expect(at.y).toBeLessThan(pill.y + pill.height / 2);
  expect(at.x).toBeGreaterThan(pill.x + pill.width / 2);
  await expect.element(screen.getByTestId('tabs.days.unread')).not.toBeInTheDocument();
});

test('the line is the side’s tint in either theme, one colour with a head’s', async () => {
  const { screen, tabs } = await drawn();
  const seen: string[] = [];
  for (const theme of ['light', 'dark'] as const) {
    await commands.emulateMedia({ colorScheme: theme });
    await expect.poll(() => document.documentElement.dataset.theme).toBe(theme);
    const tint = cssColour('hsl(var(--side))');
    expect(colourOf(tabs.element())).toBe(tint);
    expect(colourOf(screen.getByTestId('head').element())).toBe(tint);
    seen.push(tint);
  }
  expect(seen[0]).not.toBe(seen[1]);
});

test('the keyboard takes the line away while a text field has the focus, the page taking its room, and gives it back as it goes', async () => {
  /** What a keyboard takes off the window, and a drop no keyboard makes: the browser's own bar, say. */
  const [KEYBOARD, SHORT] = [320, 100];
  const { screen, tabs, field } = await drawn();
  const dropBy = (by: number) => page.viewport(PHONE.width, PHONE.height - by);
  const foot = () => boxOf(screen.getByTestId('page')).bottom;
  const over = foot();
  field.focus();
  await expect.element(tabs).toBeVisible();

  await dropBy(KEYBOARD);
  await expect.element(tabs).not.toBeInTheDocument();
  expect(document.activeElement).toBe(field);
  expect(foot()).toBeCloseTo(PHONE.height - KEYBOARD, 0);
  // The focus off the field, the keyboard not yet gone: the page stands as it was.
  field.blur();
  await settled();
  expect(tabs.query()).toBeNull();

  await dropBy(0);
  await expect.element(tabs).toBeVisible();
  expect(foot()).toBeCloseTo(over, 0);

  // A drop shorter than a keyboard leaves it, and so does a keyboard's with no text field focused.
  field.focus();
  await dropBy(SHORT);
  await settled();
  await expect.element(tabs).toBeVisible();
  await dropBy(0);
  field.blur();
  await dropBy(KEYBOARD);
  await settled();
  await expect.element(tabs).toBeVisible();
  field.focus();
  await expect.element(tabs).not.toBeInTheDocument();
});

/** Two frames, past which what the window's change or the focus's asked for is drawn. */
const settled = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
