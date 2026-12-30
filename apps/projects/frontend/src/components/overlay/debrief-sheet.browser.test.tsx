/**
 * A done work item's debrief off a phone (F26.9), in the session log's popover: "Debrief" over the item's
 * title and the time its turn ended, the stage session's words as prose the frame's full width, and
 * Full debrief in its head, in reach however long the debrief runs. The full debrief (F26.10) takes its
 * place in the same frame, taller, its head's arrow back to the debrief: first its sections as a table,
 * a row each in the order given, a name on one line, cut short with an ellipsis, a row going to its
 * section; then the sections, each entry with its role and its time and nothing that labels it, its words as
 * prose, a pass or a fail as a muted line, the fail in the warning's colour, an entry with neither
 * muted, and one with a why opening its round with it. The way there and back, its reads and the focus
 * are tests/work/full-debrief.spec.ts's.
 */

import { describe, expect, test } from 'vitest';
import { commands, page, userEvent, type Locator } from 'vitest/browser';
import { boxOf, scrolled, textsOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { debriefOf, LONG, RUN, SECTIONS } from '@/testing/debrief';
import { AT_PROJECT } from '@/testing/on-timeline';

const NAMES = SECTIONS.map(({ name }) => name);
const colourOf = (part: Locator) => getComputedStyle(part.element()).color;

describe('The debrief', () => {
  test('is “Debrief” over the item’s title and the time its turn ended, the session’s words as prose the frame’s full width', async () => {
    const { title, item, ended, back, body, text } = await debriefOf({ words: 'It went **well**, if slowly.\n\nThe second review was worth it.\n' });
    await expect.element(title).toHaveTextContent('Debrief');
    await expect.element(title.css('svg.lucide-notebook-pen')).toBeVisible();
    await expect.element(item).toHaveTextContent(RUN.title!);
    await expect.element(ended).toHaveTextContent('11:20');
    expect(back.query()).toBeNull();
    expect(textsOf(text.css('p'))).toEqual(['It went well, if slowly.', 'The second review was worth it.']);
    await expect.element(text.css('strong')).toHaveTextContent('well');
    // In from the frame's sides by the body's padding alone.
    expect(boxOf(text).width).toBeCloseTo(boxOf(body.css('.column')).width - 32, 0);
  });

  test('has Full debrief in its head, a link in reach at the end of a debrief longer than its frame', async () => {
    const { head, body, text, full } = await debriefOf({ words: Array.from({ length: 40 }, (_, at) => `Paragraph ${at + 1} of how it went.`).join('\n\n') });
    await expect.element(full).toHaveTextContent('Full debrief');
    await expect.element(full).toHaveAttribute('href', `${AT_PROJECT}/sessions/${RUN.id}/debrief/full`);
    await expect.element(full.css('svg.lucide-chevron-right')).toBeVisible();
    expect(scrolled(body).furthest).toBeGreaterThan(0);
    body.element().scrollTo({ top: body.element().scrollHeight, behavior: 'instant' });
    await expect.element(text.css('p').last()).toBeInViewport();
    expect(boxOf(full).top).toBeGreaterThanOrEqual(boxOf(head).top);
    expect(boxOf(full).bottom).toBeLessThanOrEqual(boxOf(head).bottom);
  });
});

describe('The full debrief', () => {
  test('takes the debrief’s place in the same frame, 640 px high to its 560, from its top: “Full debrief” over the item’s title, the arrow back to the debrief left of the titles, the cross at the head’s end', async () => {
    // Tall enough that its frame stands taller than the debrief's.
    await page.viewport(1280, 1000);
    const words = Array.from({ length: 40 }, (_, at) => `Paragraph ${at + 1} of how it went.`).join('\n\n');
    const { redraw, overlay, title, item, ended, back, close, body, text, full, rows } = await debriefOf({ words });
    await expect.element(text).toBeVisible();
    const frame = boxOf(overlay);
    expect(frame.height).toBe(560);
    body.element().scrollTo({ top: body.element().scrollHeight, behavior: 'instant' });

    await redraw({ words, full: true });
    await expect.element(title).toHaveTextContent('Full debrief');
    await expect.element(title.css('svg.lucide-notebook-pen')).toBeVisible();
    await expect.element(item).toHaveTextContent(RUN.title!);
    for (const gone of [ended, full, text]) expect(gone.query()).toBeNull();
    await expect.element(rows).toHaveLength(NAMES.length);
    expect(scrolled(body).top).toBe(0);
    const tall = boxOf(overlay);
    expect([tall.left, tall.width, tall.height]).toEqual([frame.left, frame.width, 640]);
    await expect.element(back).toHaveAttribute('title', 'Back to the debrief');
    await expect.element(back).toHaveAccessibleName('Back');
    await expect.element(back).toHaveAttribute('href', `${AT_PROJECT}/sessions/${RUN.id}/debrief`);
    await expect.element(back.css('svg.lucide-arrow-left')).toBeVisible();
    expect(boxOf(back).right).toBeLessThanOrEqual(boxOf(title).left);
    expect(boxOf(close).left).toBeGreaterThan(boxOf(title).right);
  });

  test('starts with its sections as a table, a row each in the order given, a name twice in two rows: its name on one line, cut short with an ellipsis, whole in its tooltip; its rounds, more than one in bold; its time', async () => {
    const { body, index, rows, rowNames, rowRounds, rowTimes, sections } = await debriefOf({ full: true });
    expect(textsOf(index.css('th'))).toEqual(['Section', 'Rounds', 'Time']);
    expect(textsOf(rowNames)).toEqual(NAMES);
    expect(textsOf(rowRounds)).toEqual(['1', '2', '1', '2', '1', '1']);
    expect(textsOf(rowRounds.css('b'))).toEqual(['2', '2']);
    expect(textsOf(rowTimes)).toEqual(['17m', '55m', '1h 40m', '52m', '15m', '<1m']);
    // The table goes before the sections.
    expect(boxOf(index).bottom).toBeLessThanOrEqual(boxOf(sections.first()).top);

    const long = rowNames.nth(1);
    await expect.element(rows.nth(1).css('td').first()).toHaveAttribute('title', LONG);
    const { textOverflow, whiteSpace } = getComputedStyle(long.element());
    expect({ textOverflow, whiteSpace }).toEqual({ textOverflow: 'ellipsis', whiteSpace: 'nowrap' });
    expect(long.element().scrollWidth).toBeGreaterThan(long.element().clientWidth);
    // One line, as high as a short name's.
    expect(boxOf(long).height).toBe(boxOf(rowNames.first()).height);
    // The table fits the frame: the numbers' columns stand in it.
    expect(boxOf(index).right).toBeLessThanOrEqual(boxOf(body).right);
  });

  test('goes to a section from its row, by its time’s cell as by its name, from the keyboard too', async () => {
    const { body, rowNames, rowTimes, sections } = await debriefOf({ full: true });
    const under = (section: number) => boxOf(sections.nth(section)).top - boxOf(body).top;
    await rowTimes.nth(1).click();
    await expect.poll(() => under(1)).toBeCloseTo(8, 0);
    body.element().scrollTo({ top: 0, behavior: 'instant' });
    (rowNames.first().element() as HTMLElement).focus();
    await userEvent.keyboard('{Enter}');
    await expect.poll(() => under(0)).toBeCloseTo(8, 0);
  });

  test('then shows its sections, each entry in the order given with its role and its time: its words as prose, a pass or a fail as a line, or neither; the entry with a why opens its round with it', async () => {
    const { sections } = await debriefOf({ full: true });
    expect(textsOf(sections.getByTestId('debrief.section.name'))).toEqual(NAMES);
    const [preparer, phase, silent, check, appended, again] = NAMES.map((_, at) => sections.nth(at)) as [Locator, Locator, Locator, Locator, Locator, Locator];
    /** A section's lines in their order, each an entry or a round's why. */
    const lines = (section: Locator) => section.css('ol > li').elements().map((line) => line.getAttribute('data-testid')!.replace('debrief.', ''));
    const partsOf = (section: Locator, name: string) => textsOf(section.getByTestId(`debrief.entry.${name}`));
    const entry = (section: Locator, at: number) => section.getByTestId('debrief.entry').nth(at);
    const who = (section: Locator) => textsOf(section.css('.db-who'));

    expect(lines(preparer)).toEqual(['entry']);
    expect([partsOf(preparer, 'role'), partsOf(preparer, 'time')]).toEqual([['plan-preparer'], ['17m']]);

    // Words: the role in bold, then the time, then the words as prose.
    expect(lines(phase)).toEqual(['entry', 'entry', 'round', 'entry']);
    expect(partsOf(phase, 'role')).toEqual(['code-writer', 'code-reviewer', 'code-writer']);
    expect(partsOf(phase, 'time')).toEqual(['40m', '10m', '5m']);
    expect(partsOf(phase, 'result')).toEqual([]);
    expect(who(phase)[0]).toBe('code-writer40m');
    expect(getComputedStyle(entry(phase, 0).getByTestId('debrief.entry.role').element()).fontWeight).toBe('700');
    expect(textsOf(entry(phase, 0).css('.db-text p'))).toEqual(['The migration went in cleanly.', 'The review found one thing.']);
    expect(textsOf(entry(phase, 0).css('.db-text strong'))).toEqual(['cleanly']);
    // Round 2's why stands before the entry that opens it, and only there.
    expect(textsOf(phase.getByTestId('debrief.round'))).toEqual(['Round 2The reviewer found the downgrade kept the column']);
    expect(textsOf(phase.getByTestId('debrief.round.why'))).toEqual(['The reviewer found the downgrade kept the column']);

    // Neither words nor a result: its role and its time alone.
    expect(who(silent)).toEqual(['code-writer1h 40m']);
    expect(silent.css('.db-text').query()).toBeNull();

    // A check: results and words, round 2 opened by its why.
    expect(lines(check)).toEqual(['entry', 'entry', 'round', 'entry', 'entry']);
    expect(who(check)).toEqual(['sweep9mpassed', 'consult<1m', 'sweep19mfailed', 'test-fixer23m']);
    expect(partsOf(check, 'result')).toEqual(['passed', 'failed']);
    expect(entry(check, 0).css('.db-text').query()).toBeNull();
    expect(textsOf(check.getByTestId('debrief.round.why'))).toEqual(['The consult committed a fix, so the sweep runs again']);

    expect(textsOf(appended.css('.db-text'))).toEqual(['Quick and plain.']);
    // The same name further on is a section of its own, its round as given.
    expect(lines(again)).toEqual(['round', 'entry']);
    expect(textsOf(again.getByTestId('debrief.round'))).toEqual(['Round 4Red again: the consult added P3']);
    expect(who(again)).toEqual(['sweep<1mpassed']);
  });

  test('mutes a time, a pass and an entry with no words, a fail alone in the warning’s colour, a why and a role with words in the text’s, in both themes', async () => {
    const { sections } = await debriefOf({ full: true });
    const [phase, silent, check] = [sections.nth(1), sections.nth(2), sections.nth(3)];
    const inEntry = (section: Locator, at: number, name: string) => section.getByTestId('debrief.entry').nth(at).getByTestId(`debrief.entry.${name}`);
    for (const scheme of ['light', 'dark'] as const) {
      await commands.emulateMedia({ colorScheme: scheme });
      await expect.poll(() => document.documentElement.dataset.theme).toBe(scheme);
      const [foreground, muted, warning] = ['--foreground', '--muted-foreground', '--warning-text'].map((token) => cssColour(`hsl(var(${token}))`));
      expect(muted).not.toBe(warning);
      const drawn = {
        role: inEntry(phase, 0, 'role'),
        time: inEntry(phase, 0, 'time'),
        'a role with no words': inEntry(silent, 0, 'role'),
        'a check’s role': inEntry(check, 0, 'role'),
        pass: inEntry(check, 0, 'result'),
        fail: inEntry(check, 2, 'result'),
        why: phase.getByTestId('debrief.round.why'),
        round: phase.getByTestId('debrief.round').css('.round-n'),
      };
      expect(Object.fromEntries(Object.entries(drawn).map(([name, part]) => [name, colourOf(part)])), scheme).toEqual({
        role: foreground,
        time: muted,
        'a role with no words': muted,
        'a check’s role': muted,
        pass: muted,
        fail: warning,
        why: foreground,
        round: muted,
      });
    }
  });
});
