/**
 * The text field every answer and message is typed into (F115): one line at rest, growing with what
 * is typed to eight, then scrolling, its window whole lines, none cut at its top; sized again as its
 * width changes, with the column beside it or the window, its wrapped lines never cut off and none
 * left empty under them; and the row it stands in kept in view while it has the focus.
 */

import { useState } from 'react';
import { describe, expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { TextField } from '@/components/shared/text-field';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';

/** A field and its Send in an item at the foot of a timeline that scrolls, `width` wide, `above` high over it. */
function Answer({ width = '100%', above = 0 }: { width?: number | string; above?: number }) {
  const [text, setText] = useState('');
  return (
    <div className="feed" style={{ width, height: '100vh' }} data-testid="feed">
      <div className="feed-inner">
        <div style={{ flex: 'none', height: above }} />
        <article className="item open">
          <div className="item-body">
            <div className="field-row">
              <TextField value={text} onChange={setText} label="Your answer" placeholder="Your answer" testId="field" />
              <button type="button" className="btn" data-testid="send">
                Send
              </button>
            </div>
          </div>
        </article>
      </div>
    </div>
  );
}

async function drawn(ui = <Answer />) {
  const screen = await mount(ui);
  const field = screen.getByTestId('field');
  const own = () => field.element() as HTMLTextAreaElement;
  /**
   * The field as it is drawn: its width, its height, a line's, the lines its window shows, how much
   * of its text lies past it, and how many lines it leaves empty under them.
   */
  const look = () => {
    const element = own();
    const style = getComputedStyle(element);
    const line = parseFloat(style.lineHeight);
    // The height its text takes, read as the field reads it to size itself, its own put back before
    // anything is drawn.
    const { height } = element.style;
    element.style.height = 'auto';
    const needed = element.scrollHeight;
    element.style.height = height;
    return {
      width: element.offsetWidth,
      height: element.offsetHeight,
      line,
      shown: Math.round(element.clientHeight / line),
      cut: element.scrollHeight - element.clientHeight,
      empty: Math.round((element.clientHeight - needed) / line),
      overflow: style.overflowY,
    };
  };
  return { screen, field, own, look };
}

describe('A text field', () => {
  test('grows from one line to eight, then scrolls, and keeps its Send in view at the foot of the timeline', async () => {
    const { screen, field, look } = await drawn(<Answer above={2_000} />);
    await field.click();
    const rest = look();
    expect(rest).toMatchObject({ shown: 1, overflow: 'hidden', cut: 0 });

    await field.fill('One\nTwo\nThree');
    await expect.poll(() => look().height).toBeCloseTo(rest.height + 2 * rest.line, 0);
    expect(look()).toMatchObject({ overflow: 'hidden', cut: 0 });

    await field.fill(Array.from({ length: 12 }, (_, index) => `Line ${index + 1}`).join('\n'));
    await expect.poll(() => look().height).toBeCloseTo(rest.height + 7 * rest.line, 0);
    expect(look().overflow).toBe('auto');
    expect(look().cut).toBeGreaterThan(0);

    const [feed, send] = [boxOf(screen.getByTestId('feed')), boxOf(screen.getByTestId('send'))];
    expect(send.bottom).toBeLessThanOrEqual(feed.bottom);
    expect(send.top).toBeGreaterThanOrEqual(feed.top);
  });

  test('shows whole lines once it scrolls past eight: its window eight lines tall, the lines typed past it leaving none cut at its top', async () => {
    const { field, own } = await drawn();
    await field.click();
    await userEvent.keyboard(Array.from({ length: 10 }, () => 'A').join('{Enter}'));
    await expect.element(field).toHaveValue(Array.from({ length: 10 }, () => 'A').join('\n'));
    const element = own();
    const style = getComputedStyle(element);
    const line = parseFloat(style.lineHeight);
    expect(element.clientHeight).toBe(8 * line);
    expect(element.scrollTop).toBeGreaterThan(line);
    // The caret's text is brought into view, not its line's leading: the window's top lies within
    // the leading between two lines of text, cutting none.
    const into = element.scrollTop % line;
    expect(Math.min(into, line - into)).toBeLessThanOrEqual((line - parseFloat(style.fontSize)) / 2);
  });

  test('is sized again when its width changes, as the panel beside it widens, its wrapped lines never cut off', async () => {
    const { screen, field, look } = await drawn(<Answer width={740} />);
    await field.fill('The lake with the shortest drive of the three, a shop at the gate and room for the van. '.repeat(2).trim());
    await expect.poll(look).toMatchObject({ cut: 0, empty: 0 });
    const wide = look();
    await screen.rerender(<Answer width={440} />);
    await expect.poll(() => look().shown).toBeGreaterThan(wide.shown);
    const narrow = look();
    expect(narrow).toMatchObject({ cut: 0, empty: 0 });
    expect(narrow.width).toBeLessThan(wide.width);
  });

  test('is sized again when the window is made narrower and when a phone is turned, its wrapped lines never cut off and no line left empty under them', async () => {
    await page.viewport(700, 720);
    const { field, look } = await drawn();
    /**
     * The field once it is `narrower` or wider than `than` and holds its lines whole, none empty
     * under them: a field made wider keeps its height until the next frame sizes it.
     */
    const sized = async (narrower: boolean, than: { width: number }) => {
      await expect.poll(() => Math.sign(look().width - than.width)).toBe(narrower ? -1 : 1);
      await expect.poll(look).toMatchObject({ cut: 0, empty: 0 });
      return look();
    };
    await field.fill('The lake with the shortest drive of the three, a shop at the gate, room for the van and a pier. '.repeat(2).trim());
    await expect.poll(look).toMatchObject({ cut: 0, empty: 0 });
    const wide = look();
    await page.viewport(560, 720);
    const narrow = await sized(true, wide);
    expect(narrow.shown).toBeGreaterThan(wide.shown);

    // A phone lying on its side, turned upright and back.
    await page.viewport(844, 390);
    const lying = await sized(false, narrow);
    expect(lying.shown).toBeLessThan(narrow.shown);
    await page.viewport(390, 844);
    const upright = await sized(true, lying);
    expect(upright.shown).toBeGreaterThan(lying.shown);
    await page.viewport(844, 390);
    expect(await sized(false, upright)).toEqual(lying);
  });
});
