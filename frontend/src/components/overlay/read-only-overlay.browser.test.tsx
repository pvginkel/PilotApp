/**
 * The project's own documents opened, the handbook (F129.4), the journal (F169.4) and the project
 * document, `project.md` (F37.4), each on its read: rendered and read only, its head its icon and
 * its title alone, or what it is where its text gives no title, with no foot; *Empty* before its
 * first save, Pilot's dots while a turn saves it (F35), and "The document did not load" for a read
 * that fails (F113). Its asks stand in their places, read only (D1): an answered one closed, its
 * answer and who gave it showing, an open one open, and nothing in either to press. That the app gives
 * each its own role is tests/timeline/project-documents.spec.ts's, its own icon
 * tests/projects/doc-tabs.spec.ts's; its links to the project's attached material are
 * material-link.browser.test.tsx's.
 */

import { describe, expect, test } from 'vitest';
import { BookText, FileText, NotebookText } from 'lucide-react';
import { ReadOnlyOverlay } from '@/components/overlay/read-only-overlay';
import { DocTabContext } from '@/hooks/use-doc-tabs';
import type { ProjectDocument } from '@/hooks/use-document';
import { DEFERRED, type BodyPart } from '@/hooks/use-timeline';
import { textsOf } from '@/testing/boxes';
import { blockIn } from '@/testing/item-box';
import { mount } from '@/testing/mount';
import { ADA, InProject, PROJECT_ID } from '@/testing/on-timeline';
import { block, confirmation, option, PILOT, prose } from '@/testing/timeline';

const OWN = {
  handbook: { showing: 'handbook', path: 'handbook.md', role: 'Handbook', icon: NotebookText },
  journal: { showing: 'journal', path: 'journal.md', role: 'Journal', icon: BookText },
  project: { showing: 'project-document', path: 'project.md', role: 'Project document', icon: FileText },
} as const;

const AT = '2026-10-20T09:00:00Z';
/** What takes a click or a word. */
const CONTROLS = 'input, textarea, select, button, [contenteditable]';
const PRESSABLE = 'button:enabled, input:enabled, textarea:enabled, select:enabled, [contenteditable]';

const readOf = (over: Partial<ProjectDocument>): ProjectDocument => ({ link: 'https://pilot.example.com/projects/camping/own', title: null, body: [], writing: false, ...over });

/** One of the project's own documents in its tab, by its parts: as read, or its read failed. */
async function opened(which: keyof typeof OWN, read: Partial<ProjectDocument> | Error) {
  const failed = read instanceof Error;
  const screen = await mount(
    <InProject>
      <div className="flex h-window flex-col">
        <div className="stage">
          <DocTabContext value={{ close: () => undefined, scroll: 0, keep: () => undefined }}>
            <ReadOnlyOverlay
              projectId={PROJECT_ID}
              read={failed ? { data: undefined, error: read } : { data: readOf(read), error: null }}
              materialLink={({ children }) => <>{children}</>}
              {...OWN[which]}
            />
          </DocTabContext>
        </div>
      </div>
    </InProject>,
  );
  const part = (name: string) => screen.getByTestId(`overlay.${name}`);
  return {
    head: part('head'),
    title: part('title'),
    body: part('body'),
    document: part('document'),
    empty: part('empty'),
    failed: part('failed'),
    foot: part('foot'),
    writing: screen.getByTestId('timeline.writing'),
    blocks: screen.getByTestId('timeline.block'),
    block: (id: string) => blockIn(screen.css(`[data-testid="timeline.block"][data-block-id="${id}"]`)),
  };
}

test.each([
  {
    which: 'handbook',
    title: 'Handbook',
    text: 'How the trip is planned.\n\n- We **always** pack light.\n- The van is booked a week ahead.',
    icon: 'lucide-notebook-text',
    drawn: { p: ['How the trip is planned.'], li: ['We always pack light.', 'The van is booked a week ahead.'], strong: ['always'] },
  },
  {
    which: 'journal',
    title: 'How the runs go',
    text: 'What Pilot is watching.\n\n- Reviews take **two** rounds: slices 12 and 14.\n- The suite ran red once.\n\n## 19 November, slice 14, the run\n\nThe run took 1h 40m.',
    icon: 'lucide-book-text',
    drawn: {
      p: ['What Pilot is watching.', 'The run took 1h 40m.'],
      li: ['Reviews take two rounds: slices 12 and 14.', 'The suite ran red once.'],
      strong: ['two'],
      h2: ['19 November, slice 14, the run'],
    },
  },
  {
    which: 'project',
    title: 'Recipes',
    text: 'A box for the family’s recipes, *searchable* by what is in the fridge.',
    icon: 'lucide-file-text',
    drawn: { p: ['A box for the family’s recipes, searchable by what is in the fridge.'], em: ['searchable'] },
  },
] as const)('the $which opens rendered and read only: its icon and its title alone in its head, its prose, no foot', async ({ which, title, text, icon, drawn }) => {
  const at = await opened(which, { title, body: [prose(text)] });
  await expect.element(at.head).toHaveTextContent(title);
  await expect.element(at.title.css('svg')).toHaveClass(icon);
  for (const [tag, texts] of Object.entries(drawn)) expect(textsOf(at.document.css(tag))).toEqual(texts);
  expect(at.body.css(CONTROLS).query()).toBeNull();
  for (const absent of [at.foot, at.empty, at.writing]) expect(absent.query()).toBeNull();
});

test.each([
  { which: 'handbook', title: null, reads: 'Handbook' },
  { which: 'journal', title: null, reads: 'Journal' },
  // The project document is born with its project's name for its title.
  { which: 'project', title: 'Recipes', reads: 'Recipes' },
] as const)('the $which reads Empty before its first save, titled $reads', async ({ which, title, reads }) => {
  const at = await opened(which, { title });
  await expect.element(at.head).toHaveTextContent(reads);
  await expect.element(at.empty).toHaveTextContent('Empty');
  for (const absent of [at.document, at.foot, at.writing]) expect(absent.query()).toBeNull();
});

test('Pilot’s dots stand under its text while a turn saves it', async () => {
  const at = await opened('handbook', { title: 'Handbook', body: [prose('How the trip is planned.')], writing: true });
  await expect.element(at.document).toHaveTextContent('How the trip is planned.');
  await expect.element(at.writing.css('.avatar')).toHaveAttribute('title', 'Pilot');
});

test('a read that fails, a draft’s journal’s for one, reads “The document did not load”, with no title and no foot', async () => {
  const at = await opened('journal', new Error('Journal was not found'));
  await expect.element(at.failed).toHaveTextContent('The document did not load.');
  for (const absent of [at.title, at.foot, at.empty]) expect(absent.query()).toBeNull();
});

describe('Its asks', () => {
  test('stand each in its place, read only: an answer closed with who gave it and when, an open ask open, nothing to press', async () => {
    const body: BodyPart[] = [
      prose('How the trip is planned.'),
      {
        type: 'block',
        block: block({ options: [option('Train', { text: 'the night train to Vienna', recommended: true }), option('Car')], answer: 'Car', by: PILOT, at: AT }),
      },
      prose('How long we stay.'),
      { type: 'block', block: block({ id: 'Q1', kind: 'question', default: 'Two weeks', answer: 'Ten days', by: ADA, at: AT }) },
      { type: 'block', block: block({ id: 'A1', kind: 'action' }) },
    ];
    const at = await opened('handbook', { title: 'Handbook', body });

    // A part is its prose's words, or its block's id.
    await expect.element(at.blocks).toHaveLength(3);
    const parts = [...at.document.element().children];
    expect(parts.map((part) => part.getAttribute('data-block-id') ?? part.textContent)).toEqual(['How the trip is planned.', 'D1', 'How long we stay.', 'Q1', 'A1']);
    expect(at.empty.query()).toBeNull();

    // Pilot's answer, closed: the chosen row alone, which opens nothing, Pilot's avatar and the time.
    const pilots = at.block('D1');
    await expect.element(pilots.root).toHaveAttribute('data-closed', 'true');
    await expect.element(pilots.kind).toHaveTextContent('Decision');
    await expect.element(pilots.answered).toBeVisible();
    await expect.element(pilots.options).toHaveLength(1);
    await expect.element(pilots.option('Car')).toBeDisabled();
    await expect.element(pilots.option('Car')).not.toHaveAttribute('title');
    await expect.element(pilots.who.css('.avatar')).toHaveAttribute('title', 'Pilot');
    await expect.element(pilots.time).toBeVisible();

    // The person's answer, closed: the words, the person's avatar.
    const persons = at.block('Q1');
    await expect.element(persons.root).toHaveAttribute('data-closed', 'true');
    await expect.element(persons.answered).toBeVisible();
    await expect.element(persons.said).toHaveTextContent('Ten days');
    await expect.element(persons.who.css('.avatar')).toHaveAttribute('title', ADA.name);
    expect(persons.field.query()).toBeNull();

    // Open: its controls stand, disabled.
    const open = at.block('A1');
    await expect.element(open.root).toHaveAttribute('data-closed', 'false');
    await expect.element(open.root).toHaveClass('open');
    await expect.element(open.kind).toHaveTextContent('Action');
    expect(open.answered.query()).toBeNull();
    await expect.element(open.paste).toBeDisabled();
    await expect.element(open.done).toBeDisabled();

    for (const { root, toggle } of [pilots, persons, open]) {
      expect(toggle.query()).toBeNull();
      expect(root.getByTestId('timeline.block.discuss').query()).toBeNull();
    }
    expect(at.body.css(PRESSABLE).query()).toBeNull();
  });

  test('alone are drawn, not Empty: a confirmation and a question left open stand open, a decision Pilot settled and a deferral read closed', async () => {
    const asks = [
      confirmation({ proposal: 'Book the night train' }),
      block({ id: 'Q1', kind: 'question', default: 'Two weeks' }),
      block({ id: 'D1', proposal: 'Pack light', answer: 'Agree', by: PILOT }),
      block({ id: 'D2', options: [option('Dome'), option('Tunnel')], answer: DEFERRED, deferral: { to: 'plan', title: null }, by: PILOT }),
    ];
    const at = await opened('project', { title: 'Only asks', body: asks.map((each) => ({ type: 'block', block: each })) });

    await expect.element(at.title).toHaveTextContent('Only asks');
    await expect.element(at.blocks).toHaveLength(4);
    expect(at.empty.query()).toBeNull();
    expect(at.document.css('.prose').query()).toBeNull();

    const confirm = at.block('C1');
    await expect.element(confirm.root).toHaveAttribute('data-closed', 'false');
    await expect.element(confirm.kind).toHaveTextContent('Confirm');
    await expect.element(confirm.root.getByTestId('timeline.confirm.proposal')).toHaveTextContent('Book the night train');
    await expect.element(confirm.yes).toBeDisabled();
    await expect.element(confirm.no).toBeDisabled();

    const question = at.block('Q1');
    await expect.element(question.root).toHaveAttribute('data-closed', 'false');
    await expect.element(question.field).toBeDisabled();
    await expect.element(question.field).toHaveAttribute('placeholder', 'Default: Two weeks');
    await expect.element(question.send).toBeDisabled();

    const agreed = at.block('D1');
    await expect.element(agreed.root).toHaveAttribute('data-closed', 'true');
    await expect.element(agreed.options).toHaveTextContent('Pack light');
    await expect.element(agreed.options).toBeDisabled();
    await expect.element(agreed.who.css('.avatar')).toHaveAttribute('title', 'Pilot');

    const deferred = at.block('D2');
    await expect.element(deferred.root).toHaveAttribute('data-closed', 'true');
    await expect.element(deferred.deferred).toMatchTextContent("Deferred to the project's end");
    expect(deferred.options.query()).toBeNull();

    expect(at.body.css(PRESSABLE).query()).toBeNull();
  });
});
