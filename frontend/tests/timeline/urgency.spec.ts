/**
 * Urgent items (F10.1, F10.2): tinted where they were placed, the first open one with a banner pinned
 * to the top, "+<n>" on it for the others, the next one's live once the first is answered. The
 * banner's parts, its Show, and the "N open above" chip (F11) are
 * src/components/timeline/timeline-urgent.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

const QUESTION = '```question id=Q1\n```\n';
const URGENT_QUESTION = `---\nurgent: true\n---\n\n${QUESTION}`;

test.describe('An urgent item', () => {
  test('is tinted where it was placed, one banner pinned to the top for the first one open, “+n” on it for the others', { tag: ['@core', '@live'] }, async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Urgent'), members: [me.handle!] });
    const calm = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION });
    const storm = await projects.place(id, { kind: 'question', title: 'Storm coming?', text: URGENT_QUESTION });
    const flood = await projects.place(id, { kind: 'notice', title: 'Flood', text: '---\nurgent: true\n---\n\nThe river rises.\n' });
    const answered = await projects.place(id, { kind: 'question', title: 'Answered already', text: URGENT_QUESTION });
    await projects.answer(answered, 'Q1', 'Yes');
    await projects.place(id, { kind: 'question', title: 'Drought?', text: URGENT_QUESTION });
    await timeline.open(id);

    await expect(timeline.item(storm).root).toHaveClass(/\burgent\b/);
    await expect(timeline.item(flood).root).toHaveClass(/\burgent\b/);
    await expect(timeline.item(calm).root).not.toHaveClass(/\burgent\b/);
    await expect(timeline.item(answered).line).toBeVisible();
    await expect(timeline.item(answered).root).not.toHaveClass(/\burgent\b/);

    await expect(timeline.banners).toHaveCount(1);
    expect(await timeline.bannerItems()).toEqual([storm]);
    // No dot on either side of the title.
    await expect(timeline.banner(storm)).toHaveText(/^Urgent\s*Storm coming\?\s*\+2\s*Show\s*$/);

    // The first one answered, the banner is the next one's, live.
    await projects.answer(storm, 'Q1', 'Inside');
    await expect(timeline.banner(flood)).toHaveText(/^Urgent\s*Flood\s*\+1\s*Show\s*$/);
    expect(await timeline.bannerItems()).toEqual([flood]);
  });
});
