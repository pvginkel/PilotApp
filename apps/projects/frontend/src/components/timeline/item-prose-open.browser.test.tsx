/** An open item's prose on its timeline: whole, however long (F29.1, F23), and as last published while its latest save is held, a concept (F78). */

import { describe, expect, test } from 'vitest';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { feedOf } from '@/testing/feed';
import { boxOfItem } from '@/testing/item-box';
import { item, prose, timeline } from '@/testing/timeline';

describe('An open item', () => {
  test('shows a long text whole, with no Show more, a notice’s Read alone under it', async () => {
    const long = Array.from({ length: 30 }, (_, index) => `Paragraph ${index + 1}.`).join('\n\n');
    const { root, item: box } = await feedOf({ data: timeline([item({ id: 'long', kind: 'notice', title: 'Long', body: [prose(long)] })]) });
    const text = box('long').getByTestId('timeline.item.text');

    await expect.element(text.css('p')).toHaveLength(30);
    expect(root.getByRole('button', { name: 'Show more' }).query()).toBeNull();
    // Nothing of it is cut: its last paragraph is there to read, and its first once scrolled to.
    expect(text.element().scrollHeight - text.element().clientHeight).toBe(0);
    const [first, last] = ['Paragraph 1.', 'Paragraph 30.'].map((words) => text.getByText(words, { exact: true }));
    await expect.element(last).toBeInViewport();
    // Read stands alone, right under the text, the one button of the item's body.
    const body = box('long').css('.item-body');
    const read = box('long').getByTestId('timeline.item.read');
    expect(textsOf(body.css('.item-actions button'))).toEqual(['Read']);
    expect(Math.abs(boxOf(read).top - boxOf(last).bottom - 12)).toBeLessThan(1);
    expect(Math.abs(boxOf(read).left - boxOf(last).left)).toBeLessThan(1);
    expect(Math.abs(boxOf(body).bottom - boxOf(read).bottom - 14)).toBeLessThan(1);
    first.element().scrollIntoView();
    await expect.element(first).toBeInViewport();
  });

  test('shows its last published text with a dashed border, a concept, while its latest save is held', async () => {
    const held = item({ kind: 'notice', title: 'Palette', body: [prose('Blue and green.')], concept: true });
    const { root, text, redraw } = await boxOfItem(held);
    const border = () => getComputedStyle(root.element()).borderTopStyle;

    await expect.element(root).toHaveAttribute('data-concept', 'true');
    expect(border()).toBe('dashed');
    await expect.element(text).toHaveTextContent('Blue and green.');

    await redraw({ ...held, body: [prose('Red.')], concept: false });
    await expect.element(text).toHaveTextContent('Red.');
    await expect.element(root).toHaveAttribute('data-concept', 'false');
    expect(border()).toBe('solid');
  });
});
