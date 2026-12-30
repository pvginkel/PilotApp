/**
 * The chat's column (chat-column.tsx): a transcript shorter than it stands at its top, and the
 * composer lies over its foot with no divider, under frosted glass, across it, the transcript padded
 * by its height and kept clear of it at its end as the field grows (mockup M3); in the timeline's
 * place, over the whole width, the column and its glass are the timeline's width alone. In a page that is
 * hidden the padding stays, and is there as the page is shown.
 */

import { describe, expect, test } from 'vitest';
import { DateDivider } from '@/components/chat/session-separator';
import { PersonMessage } from '@/components/chat/person-message';
import { chatPeople } from '@/components/chat/people';
import { ReplyBody } from '@/components/chat/reply';
import { boxOf } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { said, STARTED, Transcript, turnOf } from '@/testing/chat';
import { mount } from '@/testing/mount';

const PEOPLE = chatPeople({ handle: 'ada', name: 'Ada Example', initials: 'AE', avatar_slot: 1 }, []);
const ROUTE = Array.from({ length: 40 }, (_, index) => `Stage ${index + 1}, by the lake.`).join('\n\n');

describe('A chat’s column', () => {
  test('stands at its top while it is shorter than that', async () => {
    const screen = await mount(
      <Transcript>
        <DateDivider label="Tuesday 20 October" />
        <PersonMessage record={{ message: 'Which tent do we take?', author: 'ada', at: STARTED }} fresh={false} people={PEOPLE} />
      </Transcript>,
    );
    const [body, first, message] = ['chat.body', 'chat.day', 'chat.person.text'].map((part) => boxOf(screen.getByTestId(part)));
    expect(first.top - body.top).toBeLessThan(24);
    expect(message.bottom).toBeLessThan(body.top + body.height / 2);
  });

  test('has the composer over its foot with no divider, under frosted glass, across it: the transcript padded by its height, its end clear of it, and kept at its end as the field grows', async () => {
    const screen = await mount(
      <Transcript>
        <ReplyBody turn={turnOf([said(ROUTE)])} phantom={null} liveFrom={null} />
      </Transcript>,
    );
    const composer = screen.getByTestId('chat.composer');
    expect(getComputedStyle(composer.element()).borderTopWidth).toBe('0px');
    // Three blurs stacked, each over its band, a tint under them.
    const blurs = screen.getByTestId('chat.composer.glass').css('i').elements();
    expect(blurs.map((blur) => getComputedStyle(blur).backdropFilter)).toEqual(['blur(1.5px)', 'blur(2px)', 'blur(2px) saturate(1.4)']);

    const measure = () => {
      const body = screen.getByTestId('chat.body').element();
      const transcript = screen.getByTestId('chat').element();
      const [view, over, last] = [body, composer.element(), transcript.lastElementChild!].map((each) => each.getBoundingClientRect());
      return {
        left: over.left - view.left,
        short: view.left + body.clientWidth - over.right,
        foot: view.bottom - over.bottom,
        height: (composer.element() as HTMLElement).offsetHeight,
        padding: parseFloat(getComputedStyle(transcript).paddingBottom),
        toEnd: body.scrollHeight - body.scrollTop - body.clientHeight,
        clear: over.top - last.bottom,
      };
    };
    // The first pin comes a frame after the draw.
    await expect.poll(() => measure().toEnd).toBeLessThan(2);
    const at = measure();
    // Over the transcript's view at its foot, across it.
    expect(at.left).toBeCloseTo(0, 0);
    expect(at.short).toBeCloseTo(0, 0);
    expect(at.foot).toBeCloseTo(0, 0);
    expect(at.padding).toBe(16 + at.height);
    expect(Math.abs(at.clear - 16)).toBeLessThanOrEqual(1);

    // Four lines typed: the composer three lines taller, the transcript's end still clear of it.
    await screen.getByTestId('chat.composer.field').fill('One\nTwo\nThree\nFour');
    await expect.poll(() => measure().height).toBe(at.height + 3 * 24);
    // The padding follows the height through a ResizeObserver, a frame after it, and the end the padding.
    await expect.poll(() => measure().padding).toBe(16 + at.height + 3 * 24);
    await expect.poll(() => measure().toEnd).toBeLessThan(2);
    expect(Math.abs(measure().clear - 16)).toBeLessThanOrEqual(1);
  });

  test('in the timeline’s place is the timeline’s column, the composer across the whole of it, its glass the column’s width alone', async () => {
    const screen = await mount(
      <Transcript home="feed" width="100%">
        <DateDivider label="Tuesday 20 October" />
      </Transcript>,
    );
    const [view, column, composer, glass, box] = ['chat.body', 'chat', 'chat.composer', 'chat.composer.glass', 'chat.composer.box'].map((part) => boxOf(screen.getByTestId(part)));
    expect(column.width).toBeCloseTo(820, 0);
    expect(composer.width).toBeGreaterThan(column.width + 100);
    expect(composer.bottom).toBeCloseTo(view.bottom, 0);
    expect(glass.left).toBeCloseTo(column.left, 0);
    expect(glass.width).toBeCloseTo(column.width, 0);
    // It starts over the box, by as far as the line scrolling down blurs.
    expect(box.top - glass.top).toBeCloseTo(20, 0);
    expect(box.left).toBeCloseTo(column.left + 24, 0);
  });

  test('is padded by the composer’s height in a page hidden and shown again, one that came meanwhile too', async () => {
    const drawn = () =>
      mount(
        <Transcript>
          <ReplyBody turn={turnOf([said(ROUTE)])} phantom={null} liveFrom={null} />
        </Transcript>,
      );
    const partsOf = (screen: Awaited<ReturnType<typeof drawn>>) => ({
      padding: () => (screen.getByTestId('panel.chat').element() as HTMLElement).style.getPropertyValue('--composer-h'),
      height: () => `${(screen.getByTestId('chat.composer').element() as HTMLElement).offsetHeight}px`,
      toEnd: () => {
        const { scrollHeight, scrollTop, clientHeight } = screen.getByTestId('chat.body').element();
        return scrollHeight - scrollTop - clientHeight;
      },
    });
    const first = await drawn();
    const { padding, height, toEnd } = partsOf(first);
    const was = height();
    expect(parseFloat(was)).toBeGreaterThan(50);
    expect(padding()).toBe(was);
    await expect.poll(toEnd).toBeLessThan(2);
    await hidePage();
    expect(padding()).toBe(was);
    await showPage();
    expect([padding(), height()]).toEqual([was, was]);
    expect(toEnd()).toBeLessThan(2);
    await first.unmount();

    await hidePage();
    const later = partsOf(await drawn());
    expect(later.padding()).toBe('');
    await showPage();
    expect([later.padding(), later.height()]).toEqual([was, was]);
    expect(later.toEnd()).toBeLessThan(2);
  });
});
