/**
 * Motion under the reduced-motion setting, which Remote Desktop reports (D2): what moves goes
 * instant — the chat's fades, a streamed text's included, the toast's slide-in, the transitions
 * such as a step line's chevron — and no reply is left
 * hidden. What says that something runs keeps moving: the chat's dancing dots,
 * a running call's spinner and the loading bar's stretch. Under no preference everything moves as
 * before. The unit suite has the rest: the switch's knob and a smooth scroll in
 * src/lib/motion.browser.test.tsx, an item's flash in src/components/timeline/item.browser.test.tsx
 * and a run's pulse in work.browser.test.tsx beside it. The suite's pages reduce motion (fixtures-infrastructure.ts), so each test here sets the
 * setting itself, both ways.
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { slowNetwork } from '../support/network';

// Invented lines in `claude`'s shapes (backend/tests/fixtures/raw/), each naming its conversation.
const CONVERSATION = '6d3a9e1f-2c7b-4a85-9f0e-8b4c1d6a2e57';
const line = (value: object) => JSON.stringify({ ...value, session_id: CONVERSATION });
const text = (id: string, words: string) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] }, parent_tool_use_id: null });
const blockStart = () =>
  line({ type: 'stream_event', event: { type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } }, parent_tool_use_id: null });
const delta = (words: string) =>
  line({ type: 'stream_event', event: { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: words } }, parent_tool_use_id: null });
const toolUse = (id: string, name: string, input: object) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'tool_use', id, name, input }] }, parent_tool_use_id: null });
const toolResult = (id: string, content: string) =>
  line({ type: 'user', message: { role: 'user', content: [{ tool_use_id: id, type: 'tool_result', content }] }, parent_tool_use_id: null });

const reduce = (page: Page, reduced: boolean) => page.emulateMedia({ reducedMotion: reduced ? 'reduce' : 'no-preference' });

/** Whether anything in the element, its pseudo-elements included, runs an animation, a style's or a script's. */
const moving = (locator: Locator) =>
  locator.evaluate((element) => element.getAnimations({ subtree: true }).some((animation) => animation.playState === 'running'));

/** Each fade's duration and where its opacity stands. */
const fades = (within: Locator) =>
  within
    .locator('.animate-fade-in')
    .evaluateAll((elements) => elements.map((element) => [getComputedStyle(element).animationDuration, getComputedStyle(element).opacity]));

test.describe('Under reduced motion', () => {
  test('a reply in the chat stands at once, its fades and its chevron’s turn instant, while the cue’s dots and a running call’s spinner move; under no preference they fade and turn', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Motion'), members: [me.handle!] });
    await timeline.open(project);
    const { session } = await chats.start(project, 'Where is the tent?');
    await expect(chat.messageTexts).toHaveText(['Where is the tent?']);
    await controller.play(chats.store, session, [
      text('look', 'Looking.'),
      toolUse('read', 'Read', { file_path: '/work/Example/README.md' }),
    ]);
    const spinner = chat.root.locator('.animate-spin');
    await expect(spinner).toBeVisible();
    await expect(chat.texts).toHaveText(['Looking.']);
    const chevron = chat.root.getByTestId('chat.tool').locator('svg.lucide-chevron-right');

    // The text and the call, and the message where it came by the stream: each on its last frame
    // from the start, shown whole.
    const instant = await fades(chat.root);
    expect(instant.length).toBeGreaterThanOrEqual(2);
    expect(instant).toEqual(instant.map(() => ['0s', '1']));
    await expect(chevron).toHaveCSS('transition-duration', '0s');
    await expect(spinner).toHaveCSS('animation-duration', '1s');
    expect(await moving(spinner)).toBe(true);
    await expect.poll(() => moving(chat.dots)).toBe(true);

    await reduce(page, false);
    // A fade the switch finds under way runs on to its end.
    await expect.poll(() => fades(chat.root)).toEqual(instant.map(() => ['0.2s', '1']));
    await expect(chevron).toHaveCSS('transition-duration', '0.15s');
    expect(await moving(spinner)).toBe(true);
    await expect.poll(() => moving(chat.dots)).toBe(true);

    // A streamed text's latest delta stays fresh until the next comes.
    await controller.play(chats.store, session, [toolResult('read', '# Example'), blockStart(), delta('The tent ')]);
    await expect(chat.phantom).toHaveText('The tent');
    const fresh = chat.phantom.locator('.delta-fresh');
    await expect(fresh).toHaveCSS('animation-duration', '0.3s');
    await reduce(page, true);
    await expect(fresh).toHaveCSS('animation-duration', '0s');
    await expect(fresh).toHaveCSS('opacity', '1');
  });

  test('a toast stands at once, while the loading bar’s stretch keeps moving; under no preference the toast slides in', async ({
    page,
    people,
    projects,
    projectList,
    projectHead,
    timeline,
    shell,
  }) => {
    const me = await people.signIn();
    const a = makeUnique('A');
    const aId = await projects.makeWithSession({ name: a, members: [me.handle!] });
    const b = makeUnique('B');
    await projects.makeWithSession({ name: b, members: [me.handle!] });
    await timeline.open(aId);

    const toast = async (message: string) => {
      await page.evaluate((words) => {
        window.dispatchEvent(new CustomEvent('app:testing:show-exception', { detail: { message: words, error: new Error(words) } }));
      }, message);
      const item = page.getByTestId('app-shell.toast.item').filter({ hasText: message });
      await expect(item).toBeVisible();
      return item;
    };
    const still = await toast('Standing');
    await expect(still).toHaveCSS('animation-duration', '0s');
    await expect(still).toHaveCSS('transition-duration', '0s');
    await reduce(page, false);
    const sliding = await toast('Sliding');
    await expect(sliding).toHaveCSS('animation-duration', '0.15s');
    await expect(sliding).toHaveCSS('transition-duration', '0.15s');

    await reduce(page, true);
    const restore = await slowNetwork(page, 800);
    await projectList.tab(b).click();
    await expect(shell.loading).toBeVisible();
    expect(await shell.loading.evaluate((bar) => getComputedStyle(bar, '::before').animationDuration)).toBe('1.2s');
    expect(await moving(shell.loading)).toBe(true);
    await expect(projectHead.name).toHaveText(b);
    await restore();
  });
});
