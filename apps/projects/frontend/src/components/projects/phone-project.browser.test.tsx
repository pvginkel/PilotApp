/**
 * The tabs at the bottom of a project's screen on a phone (F98.3): Timeline, Chat, Plan and
 * Documents, each its icon over its name, the one showing in the primary's tint, its icon on a
 * pill, across the foot of the screen, the page filling the space over them. What a tab shows, and
 * Back between them, is tests/projects/phone-tabs.spec.ts's.
 */

import { expect, test } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { PhoneTabs } from '@/components/projects/phone-project';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { mount } from '@/testing/mount';

const PHONE = { width: 390, height: 844 };

/** Where the tab's name, its last line of text, stands. */
function nameBox(tab: Element): DOMRect {
  const range = document.createRange();
  range.selectNode(tab.lastChild!);
  return range.getBoundingClientRect();
}

const middle = ({ left, width }: DOMRect) => left + width / 2;

test('a project’s tabs end the screen, each its icon over its name, the Timeline showing in the primary’s tint on its pill', async () => {
  await page.viewport(PHONE.width, PHONE.height);
  const screen = await mount(
    <div className="flex h-window flex-col">
      <div className="project-main">
        <header className="feed-head phone-head" data-testid="head" />
        <div className="phone-page" data-tab="timeline" data-testid="page" />
        <PhoneTabs draft={false} tab="timeline" count={0} unread={false} onTab={() => undefined} keyboardUp={false} />
      </div>
    </div>,
  );
  const tabs = screen.getByRole('tab');
  expect(textsOf(tabs)).toEqual(['Timeline', 'Chat', 'Plan', 'Documents']);
  expect(tabs.elements().map((tab) => tab.getAttribute('aria-selected'))).toEqual(['true', 'false', 'false', 'false']);

  const bar = boxOf(screen.getByTestId('project.tabs'));
  expect(bar.left).toBe(0);
  expect(bar.width).toBeCloseTo(PHONE.width, 1);
  expect(bar.bottom).toBeCloseTo(PHONE.height, 1);
  const [own, head] = [boxOf(screen.getByTestId('page')), boxOf(screen.getByTestId('head'))];
  expect(own.left).toBe(0);
  expect(own.width).toBeCloseTo(PHONE.width, 0);
  expect(own.top).toBeCloseTo(head.bottom, 0);
  expect(own.bottom).toBeCloseTo(bar.top, 0);

  for (const tab of tabs.elements()) {
    const [box, pill, name] = [tab.getBoundingClientRect(), tab.querySelector('.pill')!.getBoundingClientRect(), nameBox(tab)];
    expect(pill.bottom, tab.textContent!).toBeLessThanOrEqual(name.top + 0.5);
    expect(middle(pill), tab.textContent!).toBeCloseTo(middle(box), 0);
    expect(middle(name), tab.textContent!).toBeCloseTo(middle(box), 0);
    await expect.element(tab.querySelector<SVGElement>('.pill svg.icon')).toBeVisible();
  }

  const [showing, chat] = [tabs.nth(0), tabs.nth(1)];
  const styleOf = (tab: Locator) => getComputedStyle(tab.element());
  expect(styleOf(showing).color).toBe(cssColour('hsl(var(--primary-muted-foreground))'));
  expect(styleOf(showing.css('.pill')).backgroundColor).toBe(cssColour('hsl(var(--primary-muted-strong))'));
  expect(styleOf(chat).color).toBe(cssColour('hsl(var(--muted-foreground))'));
  expect(styleOf(chat.css('.pill')).backgroundColor).toBe('rgba(0, 0, 0, 0)');
});
