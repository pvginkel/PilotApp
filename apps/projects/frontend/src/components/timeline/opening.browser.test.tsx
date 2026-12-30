/** The opening (F18.1, F18.2): the words that started the project, verbatim and whole, beside whoever wrote them. */

import { describe, expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import { Opening } from '@/components/timeline/opening';
import type { TimelineItem } from '@/hooks/use-timeline';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { ADA, BEN, OnTimeline } from '@/testing/on-timeline';
import { item } from '@/testing/timeline';

async function opened(over: Partial<TimelineItem>) {
  const opening = item({ kind: 'opening', title: null, author: ADA, words: 'Let us build a recipe box.', ...over });
  const screen = await mount(
    <OnTimeline>
      <Opening item={opening} fresh={false} flash={false} onFlashed={vi.fn()} />
    </OnTimeline>,
  );
  return {
    screen,
    who: screen.getByTestId('timeline.opening.who'),
    words: screen.getByTestId('timeline.opening.words'),
    avatar: screen.css('.avatar'),
    bubble: screen.css('.bubble'),
  };
}

const innerText = (locator: { element: () => Element }) => (locator.element() as HTMLElement).innerText;

describe('The opening', () => {
  test('is the words verbatim, “You started this project · <time>” over them, beside your avatar, with no head', async () => {
    const written = 'Let us build a recipe box.\n\n**Not bold**, and a fence:\n```decision id=D1\nnope: 1\n```';
    const { screen, who, words, avatar } = await opened({ words: written });

    await expect.element(who).toHaveTextContent('You started this project · 11:00');
    // The full stamp, in the browser's own zone.
    await expect.element(who.css('time')).toHaveAttribute('title', expect.stringMatching(/^Tuesday,? 20 October 2026 .*11:00:00/));
    expect(innerText(words)).toBe(written);
    await expect.element(words.css('strong')).not.toBeInTheDocument();
    await expect.element(avatar).toHaveTextContent('AE');
    await expect.element(screen.getByTestId('timeline.item.head')).not.toBeInTheDocument();
  });

  test('carries the second user’s name and avatar when she started the project', async () => {
    const { who, avatar } = await opened({ author: BEN });

    await expect.element(who).toMatchTextContent(/^Ben Example started this project · /);
    await expect.element(avatar).toHaveTextContent('BE');
    await expect.element(avatar).toHaveAttribute('title', 'Ben Example');
  });

  test('shows long words whole, with no Show more', async () => {
    const written = Array.from({ length: 40 }, (_, index) => `Line ${index + 1} of what started it.`).join('\n');
    const { screen, words, bubble } = await opened({ words: written });

    expect(innerText(words)).toBe(written);
    await expect.element(screen.getByRole('button')).not.toBeInTheDocument();
    // Nothing of them is cut: forty lines high, the bubble's end right under the last.
    expect(words.element().scrollHeight - words.element().clientHeight).toBe(0);
    const [said, around] = [boxOf(words), boxOf(bubble)];
    expect(said.height).toBeGreaterThan(40 * 15);
    expect(Math.abs(around.bottom - said.bottom - 10)).toBeLessThan(1);
  });

  test('breaks a long unbroken line within its bubble, the page growing no horizontal scroll', async () => {
    await page.viewport(390, 844);
    // Its name has no place to break at: at a hyphen or a slash the browser breaks a line of itself.
    const path = `example-env:/work/Example/${'a_long_name_of_a_handover_'.repeat(8)}2026.md`;
    const { words, bubble } = await opened({ words: `Start from ${path}` });

    await expect.element(words).toHaveTextContent(`Start from ${path}`);
    expect(boxOf(words).right).toBeLessThanOrEqual(boxOf(bubble).right);
    const root = document.documentElement;
    expect(root.scrollWidth).toBeLessThanOrEqual(root.clientWidth);
    expect(words.element().scrollWidth).toBeLessThanOrEqual(words.element().clientWidth);
  });
});
