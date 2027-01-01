/**
 * What the pre-ruling pass asked a registered document's writer, and the writer's reply (F52.2),
 * over a real clarification run: the mark comes to the asked block's head, live, and opens the
 * document at the address of the box over its text, which holds the question, awaiting the reply
 * until the run's turn ends and the reply joins it, live. The box's address, a cold load at it among
 * them, gives way in the bar to the item's link once the box is gone to, the entry keeping the
 * document, which a reload leaves for the timeline at the item. While the clarification run runs the
 * document is Pilot's line, "Asking the writer" (F13.7), under the strip once opened (F28.9), and the
 * run's continuation, placed meanwhile on the same conversation, waits for it: "Waiting for the run
 * before it" (DB 183). The document takes nothing from the app's controls then (DB 295), so its
 * answers come through the project's chat, and Pilot's Done closes it. Where the mark stands is
 * src/components/timeline/writer-asked.browser.test.tsx's, what the box shows, a reply per question
 * or whole, and the mark in the overlay src/components/overlay/clarification-box.browser.test.tsx's,
 * and Pilot's line and the strip item-pilots.browser.test.tsx's and pilot-strip.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import type { Chats } from '../support/chats';
import type { Controller } from '../support/controller';
import { holdFlashes } from '../support/flash';
import { makeUnique } from '../support/helpers';
import type { People } from '../support/people';
import type { Projects } from '../support/projects';
import { clarificationAddress, documentAddress } from '../support/page-objects/overlay-page';
import { setDesktopViewport } from '../support/screen';

// An invented line in `claude`'s shape (backend/tests/fixtures/raw/), naming its conversation, as
// every line `claude` prints does, so that the runs after it resume it.
const CONVERSATION = '4b8e2d17-9c3f-4a61-b5e0-7d2a9f1c6e38';
const text = (id: string, words: string) =>
  JSON.stringify({
    type: 'assistant',
    message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] },
    parent_tool_use_id: null,
    session_id: CONVERSATION,
  });

/** A decision block of the DSL, its options as given. */
const decision = (id: string, ...options: string[]) =>
  ['```decision id=' + id, 'options:', ...options.map((option) => `  - ${option}`), '```', ''].join('\n');
const KIT_PATH = '/work/Example/kit.md';
const KIT = `# The kit\n\n${decision('D1', 'Dome', 'Tunnel')}\n${decision('D2', 'Gas', 'Wood')}\n${decision('D3', 'Two', 'Four')}\n${decision('D4', 'Rope', 'Chain')}`;
// The kit under a summary long enough to run past the overlay's body in a short window, so that
// only the go-to puts the box under it in view; a summary is none of a document's own words.
const KIT_SUMMED = `---\nsummary: ${'We pack for four nights by the lake, the stove and its gas, the tent and its pegs, the rope for the boat. '.repeat(12).trim()}\n---\n${KIT}`;
const CHAIN = 'Does “chain” mean the lock or the tow chain?';
const SPLIT = '## D2\nThe camping stove, not the van’s.\n\n## D4\nThe tow chain.';
const STOVES_PATH = '/work/Example/stoves.md';
const STOVES = `# The stoves\n\n${decision('D1', 'Gas', 'Wood')}\n${decision('D2', 'One', 'Two')}`;
const STOVE = 'Which stove does “gas” mean?';
const CAMPING = 'The camping stove, not the van’s.';

interface Fixtures {
  people: People;
  projects: Projects;
  controller: Controller;
  chats: Chats;
}

/**
 * A work item's run in a project of the signed-in person's, which wrote and registered the
 * documents at `files` in its environment and ended, each document read and the pass after it
 * ended; answers their ids.
 */
async function written({ people, projects, controller, chats }: Fixtures, files: [string, string][]) {
  const me = await people.signIn();
  const project = await projects.make({ name: makeUnique('Clarified'), members: [me.handle!] });
  const work = await projects.startWork(project, { title: 'Packing the camp', brief: 'Pack the camp.', cwd: '/work/Example' });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
  const { id: environment } = await projects.environment(project, work);
  const documents: string[] = [];
  for (const [path, content] of files) {
    await controller.putFile(environment, path, content);
    documents.push(await projects.register(work, path));
  }
  const passed = await chats.passing(project);
  await controller.play(environment, 'claude-1', [text('wrote', 'The document is written.')]);
  await controller.finish(environment, 'claude-1');
  for (const document of documents) await expect.poll(async () => (await projects.item(project, document)).awaiting_read).toBe(false);
  await passed();
  return { project, work, environment, documents, handle: me.handle! };
}

test.describe('Pilot asking the writer', () => {
  test('marks the asked block’s head, live, and the mark opens the document at the box of its question, flashed, the bar then holding the item’s link', { tag: '@flow' }, async ({
    people,
    projects,
    controller,
    chats,
    timeline,
    overlay,
    deploymentSse,
    page,
  }) => {
    const {
      project,
      documents: [stoves],
    } = await written({ people, projects, controller, chats }, [[STOVES_PATH, STOVES]]);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const gas = timeline.item(stoves).blockAt('D1');
    await expect(gas.head).toBeVisible();
    await expect(gas.writerAsked).toHaveCount(0);

    await projects.askWriter(stoves, [{ block: 'D1', question: STOVE }]);
    await expect(gas.writerAsked).toHaveText('Pilot asked the writer');
    await holdFlashes(page);
    await gas.writerAsked.click();
    // Gone to the box, the bar holds the item's link.
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(project, stoves)));
    await expect(overlay.clarificationBox).toHaveClass(/\bflash\b/);
    await expect(overlay.clarification().question('D1').text).toHaveText(STOVE);
    await expect(overlay.blockAt('D1').writerAsked).toHaveText('Pilot asked the writer');
  });

  test('opened cold at the box’s address goes to the box, flashed, and the bar then holds the item’s link, its entry keeping the document: Forward finds it shown, a reload the timeline at the item', { tag: '@flow' }, async ({
    people,
    projects,
    controller,
    chats,
    timeline,
    overlay,
    page,
  }) => {
    const {
      project,
      documents: [kit],
    } = await written({ people, projects, controller, chats }, [[KIT_PATH, KIT_SUMMED]]);
    await projects.askWriter(kit, [{ block: 'D4', question: CHAIN }]);
    await projects.clarify(kit, SPLIT);
    const link = await projects.linkAt(documentAddress(project, kit));
    // Short enough a window that the kit's summary runs past the overlay's body, the box under it.
    await setDesktopViewport(page, { width: 1280, height: 480 });
    await page.goto('/projects/draft-new');

    await holdFlashes(page);
    await page.goto(clarificationAddress(project, kit));
    await expect(overlay.clarificationBox).toHaveClass(/\bflash\b/);
    await expect(overlay.clarificationBox).toBeInViewport();
    await expect(page).toHaveURL(link);
    await expect(overlay.clarification().question('D4').text).toHaveText(CHAIN);

    await page.goBack();
    await expect(page).toHaveURL('/projects/draft-new');
    await page.goForward();
    await expect(page).toHaveURL(link);
    await expect(overlay.title).toHaveText('The kit');
    await expect(overlay.clarification().question('D4').text).toHaveText(CHAIN);

    await page.reload();
    await expect(page).toHaveURL(link);
    await expect(timeline.item(kit).root).toHaveClass(/\bflash\b/);
    await expect(overlay.root).toHaveCount(0);
  });

  test('holds the question, the reply awaited, until the clarification run’s turn ends, the reply joining it live, the document Pilot’s meanwhile; the run’s continuation, placed meanwhile through the chat, reads “Waiting for the run before it” and starts after it', { tag: '@live' }, async ({
    people,
    projects,
    controller,
    chats,
    timeline,
    overlay,
    deploymentSse,
  }) => {
    const {
      project,
      work,
      environment,
      documents: [stoves],
      handle,
    } = await written({ people, projects, controller, chats }, [[STOVES_PATH, STOVES]]);
    await projects.askWriter(stoves, [{ block: 'D1', question: STOVE }]);
    const clarifying = await projects.clarify(stoves);
    await expect.poll(async () => (await projects.work(project, clarifying)).state).toBe('running');
    const [run] = (await controller.sessions(environment)).filter((name) => name !== 'claude-1');

    await overlay.open(project, stoves);
    await deploymentSse.ensureConnected();
    const section = overlay.clarification();
    await expect(section.question('D1').awaited).toHaveText('Awaiting the writer’s reply');
    await expect(overlay.strip.root).toHaveAttribute('data-doing', 'asking_writer');
    await expect(timeline.item(stoves).pilots.root).toHaveText('Asking the writer');

    await chats.start(project, 'Answer the stoves for me.');
    await chats.answer(project, `${stoves}/D1`, 'Gas', handle);
    await chats.answer(project, `${stoves}/D2`, 'One', handle);
    await projects.doneByPilot(stoves);
    // The run's continuation: its other work item but the clarification run, Pilot's own jobs aside.
    const others = async () =>
      (await projects.timeline(project)).items.filter(
        (item) => item.kind === 'work' && ![work, clarifying].includes(item.id) && !item.work?.pilots_own,
      );
    await expect.poll(async () => (await others()).length).toBe(1);
    const continuation = (await others())[0].id;
    const held = timeline.item(continuation).work;
    await expect(held.line).toHaveAttribute('data-state', 'held');
    await expect(held.cue).toHaveText('Waiting for the run before it');

    await controller.finish(environment, run, 'success', `## D1\n${CAMPING}`);
    await expect(section.question('D1').reply).toHaveText(CAMPING);
    await expect(section.question('D1').awaited).toHaveCount(0);
    await expect(section.replied).toBeVisible();
    await expect.poll(async () => (await projects.work(project, continuation)).state).toBe('running');
    await expect(held.line).not.toHaveAttribute('data-state', 'held');
  });
});
