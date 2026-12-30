/**
 * A transcript kept at its end (use-sticky-bottom.ts), the same for each that scrolls so, a chat's,
 * a conversation's and a work item's session log: it follows what arrives, a reply longer than its
 * view too, until the reader scrolls up, by the wheel, by a drag of its drawn bar or by the wheel
 * over the bar, and again once they scroll back down; a key moving up lets go of it too, while its
 * screen is in view alone (F160.5); a list of steps opened at its end grows
 * downward, the view standing where it stood and the end let go, and closed again it gives the end
 * back; a view that gets shorter stays at its end, and one scrolled away keeps its place; and so do the
 * two in a page that is hidden and shown again.
 */

import { describe, expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { InView } from 'pilot-ui';
import { PersonMessage } from '@/components/chat/person-message';
import { chatPeople } from '@/components/chat/people';
import { ReplyBody } from '@/components/chat/reply';
import type { ClaudeLine } from '@/lib/chat/claude-lines';
import { boxOf } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { answered, called, said, STARTED, Transcript, turnOf } from '@/testing/chat';
import { mount } from '@/testing/mount';

/** A reply longer than the view, its last line `<name> 60.` */
const long = (name: string) => said(Array.from({ length: 60 }, (_, index) => `${name} ${index + 1}.`).join('\n\n'));

const READS = ['a', 'b', 'c'].flatMap((name) => [called(name, 'Read', { file_path: `/work/Example/${name}.md` }), answered(name, `Stage ${name}.`)]);

const reply = (lines: ClaudeLine[], width?: string) => (
  <Transcript width={width}>
    <ReplyBody turn={turnOf(lines)} phantom={null} liveFrom={null} />
  </Transcript>
);

type Screen = Awaited<ReturnType<typeof mount>>;

const viewOf = (screen: Screen) => {
  const { clientHeight, scrollTop, scrollHeight } = screen.getByTestId('chat.body').element();
  return { height: clientHeight, top: scrollTop, fromBottom: scrollHeight - scrollTop - clientHeight };
};
const fromBottom = (screen: Screen) => () => viewOf(screen).fromBottom;
/**
 * The view at its end, and the page told of the pin that put it there: the pin's scroll event comes with
 * the next frame, before that frame's callbacks. The hook takes it for a scroll down into the end, so a
 * key pressed ahead of it is undone.
 */
const atEnd = async (screen: Screen) => {
  await expect.poll(fromBottom(screen)).toBeLessThanOrEqual(1);
  await new Promise((told) => requestAnimationFrame(told));
};
const stuck = (screen: Screen, now: boolean) => expect.element(screen.getByTestId('transcript')).toHaveAttribute('data-stuck', String(now));
const wheel = (screen: Screen, y: number) => userEvent.wheel(screen.getByTestId('chat.body'), { delta: { y } });

describe('A transcript', () => {
  test('sticks to its end while it grows, lets go when the reader scrolls up, and sticks again once they scroll back down', async () => {
    const screen = await mount(reply([long('Tent')]));
    await atEnd(screen);

    await wheel(screen, -600);
    await stuck(screen, false);
    await screen.rerender(reply([long('Tent'), long('Stove')]));
    // Not pinned: the reply grew under the view.
    await expect.poll(fromBottom(screen)).toBeGreaterThan(1_000);

    await wheel(screen, 100_000);
    await stuck(screen, true);
    await screen.rerender(reply([long('Tent'), long('Stove'), long('Boat')]));
    await expect.element(screen.getByText('Boat 60.')).toBeVisible();
    await atEnd(screen);
  });

  test('stays at the end of a reply longer than its view as the reply comes in, the message before it scrolled away above', async () => {
    const people = chatPeople({ handle: 'ada', name: 'Ada Example', initials: 'AE', avatar_slot: 1 }, []);
    const message = <PersonMessage record={{ message: 'Walk me through the fix.', author: 'ada', at: STARTED }} fresh={false} people={people} />;
    const screen = await mount(<Transcript>{message}</Transcript>);
    await expect.element(screen.getByText('Walk me through the fix.')).toBeInViewport();

    await screen.rerender(
      <Transcript>
        {message}
        <ReplyBody turn={turnOf([long('Step')])} phantom={null} liveFrom={null} />
      </Transcript>,
    );
    await expect.element(screen.getByText('Step 60.')).toBeInViewport();
    await expect.element(screen.getByText('Walk me through the fix.')).not.toBeInViewport();
  });

  test('lets go of its end on a drag of its drawn bar and under the wheel over the bar, what arrives after growing under the view; the bar runs down to the composer', async () => {
    const screen = await mount(reply([long('Tent')]));
    await atEnd(screen);
    const body = screen.getByTestId('chat.body').element() as HTMLElement;
    const bar = screen.getByTestId('chat.scrollbar');
    const thumb = screen.getByTestId('chat.scrollbar.thumb');
    // The browser's own bar hidden, no gutter kept for it, the drawn one beside the transcript.
    expect(getComputedStyle(body).scrollbarWidth).toBe('none');
    expect(body.offsetWidth - body.clientWidth).toBe(0);
    expect(body.parentElement!.querySelectorAll(':scope > .scrollbar')).toHaveLength(1);
    // It is drawn a frame after the transcript, its thumb at its foot.
    await expect.poll(() => boxOf(bar).bottom).toBeCloseTo(boxOf(screen.getByTestId('chat.composer')).top, 0);
    await expect.poll(() => boxOf(thumb).bottom).toBeCloseTo(boxOf(bar).bottom, 0);

    await screen.getByTestId('chat.body').hover();
    const grip = boxOf(thumb);
    const [x, y] = [grip.left + grip.width / 2, grip.top + grip.height / 2];
    await userEvent.pointer([{ coords: { x, y }, keys: '[MouseLeft>]' }, { coords: { x, y: y - 80 } }, { keys: '[/MouseLeft]' }]);
    await stuck(screen, false);
    await screen.rerender(reply([long('Tent'), long('Stove')]));
    await expect.poll(fromBottom(screen)).toBeGreaterThan(1_000);

    await wheel(screen, 100_000);
    await stuck(screen, true);
    await userEvent.wheel(bar, { delta: { y: -600 } });
    await stuck(screen, false);
    await screen.rerender(reply([long('Tent'), long('Stove'), long('Boat')]));
    await expect.poll(fromBottom(screen)).toBeGreaterThan(1_000);
  });

  test('keeps its end at a key moving up while its screen is out of view, and lets go of it once that is in view', async () => {
    const inView = (shown: boolean, ...names: string[]) => <InView value={shown}>{reply(names.map(long))}</InView>;
    const screen = await mount(inView(false, 'Tent'));
    await atEnd(screen);

    await userEvent.keyboard('{ArrowUp}{PageUp}{Home}');
    expect(screen.getByTestId('transcript').element().getAttribute('data-stuck')).toBe('true');
    await screen.rerender(inView(false, 'Tent', 'Stove'));
    await expect.element(screen.getByText('Stove 60.')).toBeVisible();
    await atEnd(screen);

    await screen.rerender(inView(true, 'Tent', 'Stove'));
    await userEvent.keyboard('{PageUp}');
    await stuck(screen, false);
  });

  test('at its end, opens a run of calls downward: the run’s line and the view stay where they stood, the end is let go, and what arrives after grows under the view', async () => {
    const lines = [long('Tent'), ...READS, said('The lake route it is.')];
    const screen = await mount(reply(lines));
    const run = screen.getByTestId('chat.run');
    await expect.element(run.getByRole('button', { expanded: false })).toHaveTextContent('Read 3 files · 3 steps');
    await expect.element(run).toBeInViewport();
    await atEnd(screen);
    const [view, line] = [viewOf(screen), boxOf(run)];

    await run.getByRole('button', { expanded: false }).click();
    await stuck(screen, false);
    await expect.element(run.getByRole('button', { expanded: true })).toBeVisible();
    await expect.element(run.getByTestId('chat.tool')).toHaveLength(3);
    expect(viewOf(screen).top).toBe(view.top);
    expect(Math.abs(boxOf(run).top - line.top)).toBeLessThan(1);
    expect(viewOf(screen).fromBottom).toBeGreaterThan(32);

    await screen.rerender(reply([...lines, long('Stove')]));
    await expect.poll(fromBottom(screen)).toBeGreaterThan(1_000);
    expect(viewOf(screen).top).toBe(view.top);
    expect(Math.abs(boxOf(run).top - line.top)).toBeLessThan(1);
  });

  test('is at its end again once the reader closes the run of calls they opened there, and follows the reply on', async () => {
    const screen = await mount(reply([long('Tent'), ...READS]));
    const run = screen.getByTestId('chat.run');
    await expect.element(run.getByRole('button', { expanded: false })).toHaveTextContent('Read 3 files · 3 steps');
    await expect.element(run).toBeInViewport();
    await atEnd(screen);

    await run.getByRole('button', { expanded: false }).click();
    await stuck(screen, false);
    await run.getByRole('button', { expanded: true }).click();
    await expect.element(run.getByRole('button', { expanded: false })).toBeVisible();
    await stuck(screen, true);
    expect(viewOf(screen).fromBottom).toBeLessThanOrEqual(1);

    await screen.rerender(reply([long('Tent'), ...READS, long('Camp')]));
    await expect.element(screen.getByText('Camp 60.')).toBeVisible();
    await atEnd(screen);
  });

  // The keyboard opens under a phone's page, whose zoom makes its lengths 32/30 of the window's; a desktop's window is made shorter.
  for (const { where, width, height, shorter, zoom } of [
    { where: 'as under a phone’s keyboard', width: 390, height: 844, shorter: 300, zoom: 32 / 30 },
    { where: 'in a window made shorter', width: 1280, height: 800, shorter: 100, zoom: 1 },
  ]) {
    test(`stays at its end when its view gets shorter, ${where}, its last line still in view; a reader who scrolled away keeps their place`, async () => {
      await page.viewport(width, height);
      const screen = await mount(reply([long('Tent')], '100%'));
      await atEnd(screen);
      const tall = viewOf(screen).height;
      const less = shorter / zoom;
      const shortened = () => expect.poll(() => Math.abs(viewOf(screen).height - (tall - less))).toBeLessThanOrEqual(1);

      await page.viewport(width, height - shorter);
      await shortened();
      await atEnd(screen);
      const last = screen.getByText('Tent 60.');
      await expect.element(last).toBeInViewport({ ratio: 1 });
      expect(boxOf(last).bottom).toBeLessThanOrEqual(boxOf(screen.getByTestId('chat.composer')).top);
      await page.viewport(width, height);
      await expect.poll(() => viewOf(screen).height).toBe(tall);
      await atEnd(screen);

      await wheel(screen, -500);
      await stuck(screen, false);
      await expect.poll(fromBottom(screen)).toBeGreaterThan(300);
      const before = viewOf(screen);
      await page.viewport(width, height - shorter);
      await shortened();
      await new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn)));
      const after = viewOf(screen);
      expect(after.top).toBe(before.top);
      expect(Math.abs(after.fromBottom - (before.fromBottom + less))).toBeLessThanOrEqual(1);
    });
  }

  describe('in a page hidden and shown again', () => {
    const body = (screen: Screen) => screen.getByTestId('chat.body').element();

    test('is at its end as the page is shown, on what came meanwhile, and follows on', async () => {
      const screen = await mount(reply([long('Tent')]));
      await atEnd(screen);
      await hidePage();
      await stuck(screen, true);
      await screen.rerender(reply([long('Tent'), long('Stove')]));
      await showPage();
      expect(fromBottom(screen)()).toBeLessThanOrEqual(1);
      await expect.element(screen.getByText('Stove 60.')).toBeInViewport();

      await screen.rerender(reply([long('Tent'), long('Stove'), long('Boat')]));
      await expect.element(screen.getByText('Boat 60.')).toBeVisible();
      await atEnd(screen);
    });

    test('one that came meanwhile opens at its end', async () => {
      await hidePage();
      const screen = await mount(reply([long('Tent')]));
      await showPage();
      expect(viewOf(screen).top).toBeGreaterThan(100);
      expect(fromBottom(screen)()).toBeLessThanOrEqual(1);
    });

    test('stands where the reader dragged it to right before, its end let go', async () => {
      const screen = await mount(reply([long('Tent')]));
      await atEnd(screen);
      const { top } = viewOf(screen);
      const { left, top: from } = boxOf(screen.getByTestId('chat.body'));
      // A selection dragged up scrolls the view with the mouse down, which is up again before the page is shown.
      await userEvent.pointer({ coords: { x: left + 4, y: from + 40 }, keys: '[MouseLeft>]' });
      body(screen).scrollTop = top - 400;
      await hidePage();
      await userEvent.pointer('[/MouseLeft]');
      await showPage();
      await stuck(screen, false);
      expect(viewOf(screen).top).toBe(top - 400);

      await hidePage();
      await screen.rerender(reply([long('Tent'), long('Stove')]));
      await showPage();
      expect(viewOf(screen).top).toBe(top - 400);
      expect(fromBottom(screen)()).toBeGreaterThan(1_000);
    });

    test('follows its end again that the reader scrolled back down to right before', async () => {
      const screen = await mount(reply([long('Tent')]));
      await atEnd(screen);
      await wheel(screen, -600);
      await stuck(screen, false);
      await expect.poll(fromBottom(screen)).toBeGreaterThan(300);
      await new Promise((told) => requestAnimationFrame(told));

      body(screen).scrollTop = body(screen).scrollHeight;
      await hidePage();
      await showPage();
      await stuck(screen, true);
      await screen.rerender(reply([long('Tent'), long('Stove')]));
      await expect.element(screen.getByText('Stove 60.')).toBeVisible();
      await atEnd(screen);
    });

    test('is at its end in a window made shorter meanwhile', async () => {
      const screen = await mount(reply([long('Tent')], '100%'));
      await atEnd(screen);
      await hidePage();
      await page.viewport(1280, 500);
      await showPage();
      await atEnd(screen);
      await stuck(screen, true);
    });
  });
});
