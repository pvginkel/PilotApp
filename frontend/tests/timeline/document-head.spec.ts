/**
 * A document's head in three lines (F28.2), in its tab and on a phone in its view alike. The first
 * is the title, two lines at most, ellipsized, its whole words its tooltip, with the head's buttons
 * level with its first line, on a phone on the arrow back's middle. The second is the plan step, in
 * the sans and muted, two lines at most, ellipsized. The third is the segment bar, then the status,
 * *Unsent* and *Edited <time>* (F28.7), whole, under the bar where the line has no room for it, a bar
 * alone still too wide shrinking its segments. The second and the third run under the buttons, from
 * the title's left edge to the head's right, and a line with nothing on it is left out; the head
 * says no project, no dot and no role. The project's own documents have the title alone, led by
 * their icon. Off a phone Pilot's job stands on the first line however long its words; on a phone its
 * row stands under the three lines, over Pilot's alert, the head's last line (F28.10, F168.6).
 */

import type { Locator } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { PROJECT_DOCUMENT_ICONS, type OverlayPage } from '../support/page-objects/overlay-page';
import type { Projects } from '../support/projects';
import { PHONE_ZOOM, setDesktopViewport } from '../support/screen';

const LONG_TITLE =
  'The survey of the northern shore, with every campsite walked, each pitch measured, the water tested at both ends of the lake, the ferry times checked against the summer table and the farmer’s word on fires written down for whoever comes next year';
// 25 words, the most a plan's save takes, longer than two lines of any head.
const LONG_STEP = `Walk the northern shore ${Array.from({ length: 21 }, (_, index) => `wordwordword${index}`).join(' ')}`;
const STEPS = [
  { id: 'long', title: LONG_STEP, status: 'in_progress' as const },
  { id: 'short', title: 'Walk the shore', status: 'pending' as const },
];
/** The job an offer's taking places (backend/app/services/job_service.py). */
const OFFERED = 'Starting the work offered on A1';

const asks = (count: number) =>
  Array.from({ length: count }, (_, index) => `## Ask ${index + 1}\n\n\`\`\`decision id=D${index + 1}\noptions:\n  - Yes\n  - No\nrecommend: Yes\n\`\`\`\n`).join('\n');

/** A document's text at the plan's step, with so many asks, and with a van to book. */
function textOf({ title, step, count = 0, van = false }: { title: string; step?: 'long' | 'short'; count?: number; van?: boolean }): string {
  const at = step === undefined ? '' : `step: ${step}\n`;
  return `---\ntitle: ${title}\n${at}---\n\nWe leave on Friday.\n\n${asks(count)}${van ? '\n## Book the van\n\n```action id=A1\n```\n' : ''}`;
}

const place = (projects: Projects, project: string, spec: Parameters<typeof textOf>[0]) =>
  projects.place(project, { kind: 'document', title: spec.title, text: textOf(spec) });

const box = async (locator: Locator) => (await locator.boundingBox())!;
const middle = (at: { y: number; height: number }) => at.y + at.height / 2;
const right = (at: { x: number; width: number }) => at.x + at.width;
const bottom = (at: { y: number; height: number }) => at.y + at.height;

/** How many lines an element shows, and whether its text is cut. */
const linesOf = (element: Locator) =>
  element.evaluate((shown) => ({
    lines: Math.round(shown.clientHeight / parseFloat(getComputedStyle(shown).lineHeight)),
    cut: shown.scrollHeight > shown.clientHeight,
  }));

const styleOf = (element: Locator) =>
  element.evaluate((shown) => {
    const { fontFamily, fontSize, color, webkitLineClamp } = getComputedStyle(shown);
    return { fontFamily, fontSize, color, webkitLineClamp };
  });

const WIDTHS = [
  // The window's own zoom, and how many whole segments a line holds that has no room for the status after them.
  { where: 'A document’s head in its tab', phone: false, zoom: 1, filling: 17 },
  { where: 'A document’s head on a phone, in its view', phone: true, zoom: PHONE_ZOOM, filling: 10 },
];

for (const { where, phone, zoom, filling } of WIDTHS) {
  /** The head's buttons, and a phone's arrow back, stand on the middle of the title's first line, right of it. */
  const expectLevelWithTitle = async (overlay: OverlayPage, buttons: Locator[]) => {
    const line = await overlay.title.evaluate((title) => parseFloat(getComputedStyle(title).lineHeight));
    const title = await box(overlay.title);
    const first = title.y + (line * zoom) / 2;
    for (const button of buttons) {
      const at = await box(button);
      expect(Math.abs(middle(at) - first)).toBeLessThanOrEqual(1);
      expect(at.x).toBeGreaterThanOrEqual(right(title));
    }
    if (phone) expect(Math.abs(middle(await box(overlay.back)) - first)).toBeLessThanOrEqual(1);
  };

  /** The line starts at the title's left edge and ends at the last button's right one. */
  const expectAcross = async (overlay: OverlayPage, line: Locator) => {
    const [at, title, last] = await Promise.all([box(line), box(overlay.title), box(overlay.discuss)]);
    expect(Math.abs(at.x - title.x)).toBeLessThanOrEqual(1);
    expect(right(at)).toBeGreaterThanOrEqual(right(last) - 1);
    expect(at.y).toBeGreaterThanOrEqual(bottom(title) - 1);
    expect(at.y).toBeGreaterThanOrEqual(bottom(last) - 6);
  };

  test.describe(where, () => {
    test.use(phone ? { viewport: { width: 390, height: 844 }, hasTouch: true } : {});

    test('the title takes two lines at most, ellipsized, its whole words its tooltip, the buttons level with its first line; a short one takes one', async ({
      people,
      projects,
      overlay,
    }) => {
      const me = await people.signIn();
      const project = await projects.makeWithSession({ name: makeUnique('Titles'), members: [me.handle!], tasks: STEPS });
      const long = await place(projects, project, { title: LONG_TITLE, step: 'short', count: 2 });
      const short = await place(projects, project, { title: 'The trip', step: 'short', count: 2 });
      const buttons = [overlay.copy, overlay.link, overlay.discuss];

      await overlay.open(project, long);
      await expect(overlay.title).toHaveText(LONG_TITLE);
      await expect(overlay.title).toHaveAttribute('title', LONG_TITLE);
      expect(await linesOf(overlay.title)).toEqual({ lines: 2, cut: true });
      expect((await styleOf(overlay.title)).webkitLineClamp).toBe('2');
      await expectLevelWithTitle(overlay, buttons);

      await overlay.open(project, short);
      await expect(overlay.title).toHaveText('The trip');
      expect(await linesOf(overlay.title)).toEqual({ lines: 1, cut: false });
      await expectLevelWithTitle(overlay, buttons);
      // The three lines and no more: no project and no dot.
      await expect(overlay.head).toHaveText('The tripWalk the shore');
    });

    test('the plan step stands under the title and the buttons, across the head, in the sans and muted, two lines at most, ellipsized; with no step the bar stands there, and with nothing to say the title is alone', async ({
      people,
      projects,
      overlay,
    }) => {
      const me = await people.signIn();
      const project = await projects.makeWithSession({ name: makeUnique('Steps'), members: [me.handle!], tasks: STEPS });
      const long = await place(projects, project, { title: 'The trip', step: 'long', count: 2 });
      const short = await place(projects, project, { title: 'The trip', step: 'short', count: 2 });
      const none = await place(projects, project, { title: 'The trip', count: 2 });
      const bare = await place(projects, project, { title: 'The trip' });

      await overlay.open(project, long);
      await expect(overlay.step).toHaveText(LONG_STEP);
      await expect(overlay.step).toHaveAttribute('title', LONG_STEP);
      expect(await linesOf(overlay.step)).toEqual({ lines: 2, cut: true });
      const [step, title, copy] = await Promise.all([styleOf(overlay.step), styleOf(overlay.title), styleOf(overlay.copy)]);
      expect(step.webkitLineClamp).toBe('2');
      expect(step.fontFamily).toBe(title.fontFamily);
      expect(step.fontFamily).not.toContain('monospace');
      expect(parseFloat(step.fontSize)).toBeLessThan(parseFloat(title.fontSize));
      // Muted as the head's icons are, which the title is not.
      expect(step.color).toBe(copy.color);
      expect(step.color).not.toBe(title.color);
      await expectAcross(overlay, overlay.step);
      const [stepAt, stateAt] = await Promise.all([box(overlay.step), box(overlay.state)]);
      expect(stateAt.y).toBeGreaterThanOrEqual(bottom(stepAt));

      await overlay.open(project, short);
      await expect(overlay.step).toHaveText('Walk the shore');
      expect(await linesOf(overlay.step)).toEqual({ lines: 1, cut: false });

      await overlay.open(project, none);
      await expect(overlay.segments).toHaveCount(2);
      await expect(overlay.step).toHaveCount(0);
      await expectAcross(overlay, overlay.state);
      expect((await box(overlay.state)).y - bottom(await box(overlay.title))).toBeLessThanOrEqual(8 * zoom);

      await overlay.open(project, bare);
      await expect(overlay.head).toHaveText('The trip');
      await expect(overlay.step).toHaveCount(0);
      await expect(overlay.state).toHaveCount(0);
    });

    test('the status follows the segment bar, whole, and wraps under it where the line has no room for it; a bar alone still too wide shrinks its segments to fit', async ({
      people,
      projects,
      overlay,
    }) => {
      const me = await people.signIn();
      const project = await projects.makeWithSession({ name: makeUnique('Bars'), members: [me.handle!], tasks: STEPS });
      const answered = async (count: number) => {
        const document = await place(projects, project, { title: 'The trip', step: 'short', count });
        await projects.answer(document, 'D1', 'Yes');
        await overlay.open(project, document);
        await expect(overlay.segments).toHaveCount(count);
        await expect(overlay.unsent).toHaveText('Unsent');
        await expectAcross(overlay, overlay.state);
        const [bar, segment, status, line] = await Promise.all([overlay.segmentBar, overlay.segments.first(), overlay.status, overlay.state].map(box));
        expect(Math.abs(bar.x - line.x)).toBeLessThanOrEqual(1);
        expect(right(await box(overlay.segments.last()))).toBeLessThanOrEqual(right(line) + 1);
        return { bar, segment, status, line };
      };

      const few = await answered(3);
      expect(few.segment.width).toBeCloseTo(26 * zoom, 0);
      expect(Math.abs(middle(few.status) - middle(few.bar))).toBeLessThanOrEqual(1);
      expect(few.status.x - right(few.bar)).toBeCloseTo(10 * zoom, 0);

      const full = await answered(filling);
      expect(full.segment.width).toBeCloseTo(26 * zoom, 0);
      expect(full.status.y).toBeGreaterThanOrEqual(bottom(full.bar));
      expect(Math.abs(full.status.x - full.bar.x)).toBeLessThanOrEqual(1);
      expect(full.status.width).toBeCloseTo(few.status.width, 0);

      const many = await answered(45);
      expect(many.segment.width).toBeLessThan(20 * zoom);
      expect(right(many.bar)).toBeCloseTo(right(many.line), 0);
      expect(many.status.y).toBeGreaterThanOrEqual(bottom(many.bar));
      expect(many.status.width).toBeCloseTo(few.status.width, 0);
    });

    test('Edited <time> stands beside the status, and wraps under the bar with it', async ({ people, projects, overlay }) => {
      const me = await people.signIn();
      const project = await projects.makeWithSession({ name: makeUnique('Edited'), members: [me.handle!], tasks: STEPS });
      const edited = async (count: number) => {
        const spec = { title: 'The trip', step: 'short' as const, count };
        const document = await place(projects, project, spec);
        await projects.answer(document, 'D1', 'Yes');
        await projects.save(document, `${textOf(spec)}\nWe pack light.\n`);
        return document;
      };
      const few = await edited(3);
      const long = await edited(filling);
      await projects.endTurn(project);

      for (const { document, wrapped } of [
        { document: few, wrapped: false },
        { document: long, wrapped: true },
      ]) {
        await overlay.open(project, document);
        await expect(overlay.edited).toHaveText(/^Edited \d\d:\d\d$/);
        await expect(overlay.status).toHaveText(/^UnsentEdited \d\d:\d\d$/);
        const [bar, unsent, stamp, line] = await Promise.all([overlay.segmentBar, overlay.unsent, overlay.edited, overlay.state].map(box));
        expect(stamp.x).toBeGreaterThan(right(unsent));
        expect(right(stamp)).toBeLessThanOrEqual(right(line) + 1);
        expect(Math.abs(middle(stamp) - middle(unsent))).toBeLessThanOrEqual(3);
        if (wrapped) {
          expect(Math.min(unsent.y, stamp.y)).toBeGreaterThanOrEqual(bottom(bar));
          expect(Math.abs(unsent.x - bar.x)).toBeLessThanOrEqual(1);
        } else {
          expect(unsent.x).toBeGreaterThan(right(bar));
          expect(Math.abs(middle(unsent) - middle(bar))).toBeLessThanOrEqual(2);
        }
      }
    });

    test('the project’s own documents’ heads are the title alone, led by their icon, two lines at most, the buttons level with its first', async ({
      people,
      projects,
      overlay,
    }) => {
      const me = await people.signIn();
      const project = await projects.makeWithSession({ name: makeUnique('Own'), members: [me.handle!] });
      const buttons = [overlay.link, overlay.discuss];

      for (const [role, icon] of [
        ['handbook', PROJECT_DOCUMENT_ICONS.handbook],
        ['journal', PROJECT_DOCUMENT_ICONS.journal],
        ['draft', PROJECT_DOCUMENT_ICONS.project],
      ] as const) {
        await projects.saveProjectDocument(project, role, `# ${LONG_TITLE}\n\nWe leave no trace.\n`);
        await overlay.openProjectDocument(project, role);
        await expect(overlay.head).toHaveText(LONG_TITLE);
        await expect(overlay.title).toHaveAttribute('title', LONG_TITLE);
        await expect(overlay.icon).toHaveClass(icon);
        expect(await linesOf(overlay.title)).toEqual({ lines: 2, cut: true });
        await expectLevelWithTitle(overlay, buttons);
      }
    });
  });
}

/** A document of the person's with a job of Pilot's on it, the work offered on its action started, and Pilot's alert. */
async function workedOn({ projects, overlay, handle, title }: { projects: Projects; overlay: OverlayPage; handle: string; title: string }): Promise<void> {
  const project = await projects.makeWithSession({ name: makeUnique('Worked on'), members: [handle], tasks: STEPS, paused: true });
  const field = await projects.place(project, { kind: 'decision', title: 'Which field?', text: '```decision id=D1\noptions:\n  - North\n  - South\n```\n' });
  const trip = await place(projects, project, { title, step: 'short', count: 2, van: true });
  await projects.answer(trip, 'D1', 'Yes');
  await projects.note(trip, { block: 'A1', text: 'The club’s van is booked that weekend.', offer: 'Book the van online' });
  await projects.alert(trip, { text: 'Answer **Which field?** first: sending this books the gear for the field it names.', awaits: `${field}/D1` });
  await overlay.open(project, trip);
  await overlay.blockAt('A1').pilotsNote.start.click();
  await expect(overlay.job.root).toHaveAttribute('data-form', 'running');
  await expect(overlay.job.root).toHaveText(OFFERED);
}

test.describe('Pilot’s job and its alert in a document’s head', () => {
  test('in its tab the job stands on the first line with the buttons, its words cut short once the title is down to its least width, the line never wrapping, the alert under the segment bar', async ({
    page,
    people,
    projects,
    overlay,
  }) => {
    const me = await people.signIn();
    await workedOn({ projects, overlay, handle: me.handle!, title: LONG_TITLE });
    const { root, pulse } = overlay.job;
    const words = root.locator('.job-title');

    for (const { width, cut } of [
      { width: 1280, cut: false },
      { width: 760, cut: true },
    ]) {
      await setDesktopViewport(page, { width, height: 720 });
      await expect.poll(() => words.evaluate((shown) => shown.scrollWidth > shown.clientWidth)).toBe(cut);
      const [title, job, copy, discuss, step, state, alert, head] = await Promise.all(
        [overlay.title, root, overlay.copy, overlay.discuss, overlay.step, overlay.state, overlay.alert.root, overlay.head].map(box),
      );
      await expect(pulse).toBeVisible();
      for (const each of [job, discuss]) expect(Math.abs(middle(each) - middle(copy))).toBeLessThanOrEqual(1);
      expect(Math.abs(middle(copy) - (title.y + title.height / 4))).toBeLessThanOrEqual(1);
      expect(title.width).toBeGreaterThan(80);
      expect(job.x).toBeGreaterThanOrEqual(right(title));
      expect(copy.x).toBeGreaterThanOrEqual(right(job));
      expect(right(discuss)).toBeLessThanOrEqual(right(head));
      expect(step.y).toBeGreaterThanOrEqual(bottom(title));
      expect(alert.y).toBeGreaterThan(bottom(state));
    }
  });

  test.describe('on a phone', () => {
    test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

    test('the running job’s button takes a row under the head’s three lines, its dot level with the title, over the alert, the head’s last line', async ({
      people,
      projects,
      overlay,
    }) => {
      const me = await people.signIn();
      await workedOn({ projects, overlay, handle: me.handle!, title: 'The trip' });

      const [title, step, state, job, dot, alert, head, copy] = await Promise.all(
        [overlay.title, overlay.step, overlay.state, overlay.job.root, overlay.job.pulse, overlay.alert.root, overlay.head, overlay.copy].map(box),
      );
      expect(step.y).toBeGreaterThanOrEqual(bottom(title));
      expect(state.y).toBeGreaterThanOrEqual(bottom(step));
      expect(job.y).toBeGreaterThanOrEqual(bottom(state));
      expect(alert.y).toBeGreaterThanOrEqual(bottom(job));
      expect(bottom(head) - bottom(alert)).toBeLessThanOrEqual(12 * PHONE_ZOOM);
      expect(Math.abs(dot.x - title.x)).toBeLessThanOrEqual(1);
      expect(Math.abs(middle(copy) - middle(title))).toBeLessThanOrEqual(1);
    });
  });
});
