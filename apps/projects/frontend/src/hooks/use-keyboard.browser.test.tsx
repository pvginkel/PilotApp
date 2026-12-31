/**
 * A phone's keyboard (use-keyboard.ts; P-378 §7) over the app's two tab lines, the home's and a project's: up
 * while a text field has the focus and the window has dropped by a keyboard's height, the line gone and the page
 * taking its room, and back as the keyboard goes, the window growing back, and not before, though the field lose
 * the focus. A drop with no text field focused, or one shorter than a keyboard, leaves the line.
 */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { PhoneTabs } from '@/components/projects/phone-project';
import { HomeTabLine } from '@/components/shell/home-tabs';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';

const PHONE = { width: 390, height: 844 };

/** Two frames, past which what the window's change or the focus's asked for is drawn. */
const settled = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));

test.each([
  { which: 'home’s', line: <HomeTabLine shown="projects" dot={false} /> },
  { which: 'project’s', line: <PhoneTabs draft={false} tab="timeline" count={0} unread={false} onTab={() => undefined} /> },
])('the keyboard takes the $which tab line away while a text field has the focus, the page taking its room, and gives it back as it goes', async ({ line }) => {
  /** What a keyboard takes off the window, and a drop no keyboard makes: the browser's own bar, say. */
  const [KEYBOARD, SHORT] = [320, 100];
  await page.viewport(PHONE.width, PHONE.height);
  const screen = await mount(
    <div className="flex h-window flex-col">
      <div className="phone-page" data-testid="page">
        <input type="text" aria-label="Find" />
      </div>
      {line}
    </div>,
  );
  const tabs = screen.getByRole('tablist');
  const field = screen.getByRole('textbox').element() as HTMLElement;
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
