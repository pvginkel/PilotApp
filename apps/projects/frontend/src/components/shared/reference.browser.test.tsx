/**
 * A link of Pilot's own as it is drawn (F186), from what it was read to name: the thing's icon and its
 * name, cut at 80 where its words are the link, or its own words; a broken link to what is gone or to
 * nothing; and as written where it names no thing and until it is read. How it wraps, in the markup of
 * the text around it; and off a phone its popover (F186.4), where it stands, what it holds and what
 * takes it away, an Esc before what lies under it (F110). When a link's words are its thing's name is
 * src/lib/permalinks.test.ts's; which texts draw one, its read and its landing are
 * tests/timeline/references.spec.ts's and tests/projects/landing.spec.ts's.
 */

import { useState, type ComponentProps, type ReactNode } from 'react';
import { Link } from '@tanstack/react-router';
import { describe, expect, test } from 'vitest';
import { commands, page, userEvent, type Locator } from 'vitest/browser';
import { chatPeople } from '@/components/chat/people';
import { PersonMessage } from '@/components/chat/person-message';
import { PhantomReply } from '@/components/chat/phantom-reply';
import { Markdown } from '@/components/shared/markdown';
import { PopSheet } from '@/components/shared/pop-sheet';
import { Reference } from '@/components/shared/reference';
import type { Thing } from '@/hooks/use-permalink';
import { linker } from '@/lib/links';
import { pathOf } from '@/lib/permalinks';
import { boxOf } from 'pilot-ui/testing/boxes';
import { STARTED, Transcript } from '@/testing/chat';
import { cssColour } from 'pilot-ui/testing/colours';
import { mount } from '@/testing/mount';
import { InProject, OnTimeline } from '@/testing/on-timeline';
import { ShellKeys } from '@/testing/shell-keys';
import { CAMPING, itemOf, linkTo, readOf, TENT, TENT_CUT, thing, WOOD } from '@/testing/things';

const FIREWOOD = { ...thing('item', 'items/2-firewood', 'Firewood for the whole week by the lake, split and stacked', { item: itemOf(2, 'notice') }), link: linkTo('items/2-firewood', WOOD) };
const PITCH = thing('task', 'plan/t1-pitch-the-tent', 'Pitch the tent', {
  task: { id: 't1', status: 'in_progress' },
  excerpt: 'Mind the slope. The ground falls to the lake.',
});
const COOK = thing('task', 'plan/t2-cook', 'Cook', { task: { id: 't2', status: 'pending' }, gone: true });
const SLOPE = thing('note', 'plan/notes/n1-mind-the-slope', 'Mind the slope', { note: { id: 'n1', step: 't1' }, excerpt: 'It falls to the lake.', gone: true });
const DROPPED = thing('block', 'project/blocks/D1', 'D1', { block: { id: 'D1', kind: null, confirmation: false }, role: 'draft', gone: true });
const MAP = thing('attachment', 'attachments/1/route.pdf', 'Route map', { item: itemOf(3, 'notice'), attachment: { id: 'a1', content_type: 'application/pdf', size: 2048 } });
/** A name of one word, wider than a phone's column and the side panel's least width. */
const ONE_WORD = 'firewood_for_the_whole_week_by_the_lake_split_and_stacked_under_the_tarp.md';
const NOTHING = linkTo('items/999');
/** A link to nothing whose first word is as wide. */
const LONG_NOTHING = linkTo('items/999-the-slug-of-an-item-that-was-never-placed-in-this-project');

interface ToProps extends Partial<Omit<ComponentProps<typeof Reference>, 'read'>> {
  /** What the link was read to name, null for nothing. */
  named: Thing | null;
  project?: typeof CAMPING | null;
}

/** A link as read, its words the link itself unless given, at an address that names a thing or none of the app's. */
function To({ named, project, href = named!.link, words = href, brokenAt = () => true, ...over }: ToProps) {
  return <Reference href={href} words={words} read={readOf(named, href, project)} brokenAt={brokenAt} {...over} />;
}

/** The lines of an open item's text on its timeline. */
function ItemText({ children }: { children: ReactNode }) {
  return (
    <OnTimeline>
      <article className="item open">
        <div className="item-body">
          <div data-testid="text">
            <div className="prose">{children}</div>
          </div>
        </div>
      </article>
    </OnTimeline>
  );
}

/** A person's message in the chat, in person-message.tsx's markup. */
function Message({ children }: { children: ReactNode }) {
  return (
    <section className="flex max-w-(--person-width,91%) min-w-0 flex-col items-end self-end">
      <div className="rounded-[14px_14px_4px] bg-bubble px-3 py-2">
        <div className="prose wrap-anywhere [&_a:not(.ref)]:underline">{children}</div>
      </div>
    </section>
  );
}

const styleOf = (locator: Locator) => getComputedStyle(locator.element());
const colourOf = (token: string) => cssColour(`hsl(var(--${token}))`);

/** That `drawn` is the thing's icon, then `words`. */
async function expectIconed(drawn: Locator, words: string) {
  await expect.element(drawn).toHaveTextContent(words);
  await expect.element(drawn).toHaveClass('ref');
  expect(styleOf(drawn.css('.ref-lead')).whiteSpace).toBe('nowrap');
  await expect.element(drawn.css('.ref-lead svg.ref-icon')).toHaveLength(1);
}

/** That `drawn` is a broken link, `words` in the theme's destructive red after `Link2Off`. */
async function expectBroken(drawn: Locator, words: string) {
  await expect.element(drawn).toHaveTextContent(words);
  await expect.element(drawn).toHaveAttribute('data-broken', 'true');
  await expect.element(drawn).toHaveAttribute('data-named', 'false');
  await expect.element(drawn).toHaveClass('broken');
  expect(styleOf(drawn).color).toBe(colourOf('destructive-text'));
  await expect.element(drawn.css('.ref-lead svg.ref-icon')).toHaveClass('lucide-link2-off');
}

/** The block `reference` stands in, whose width its lines wrap at. */
function blockOf(reference: Element): HTMLElement {
  let block = reference.parentElement!;
  while (getComputedStyle(block).display.startsWith('inline')) block = block.parentElement!;
  return block;
}

/** The box of the character of `text` at `at`. */
function rectAt(text: Text, at: number): DOMRect {
  const range = document.createRange();
  range.setStart(text, at);
  range.setEnd(text, at + 1);
  return range.getBoundingClientRect();
}

/** A link's words, which stand after its icon. */
const wordsOf = (reference: Element) => reference.querySelector('.ref-lead')!.nextSibling as Text;

interface Line {
  left: number;
  right: number;
  top: number;
  bottom: number;
}

/** `reference`'s lines in the window, top to bottom: its rects joined where they share a line, which the browser may give several. */
function linesOf(reference: Locator): Line[] {
  const lines: Line[] = [];
  for (const { left, right, top, bottom } of reference.element().getClientRects()) {
    const middle = (top + bottom) / 2;
    const line = lines.find((one) => one.top <= middle && middle <= one.bottom);
    if (line === undefined) lines.push({ left, right, top, bottom });
    else Object.assign(line, { left: Math.min(line.left, left), right: Math.max(line.right, right), top: Math.min(line.top, top), bottom: Math.max(line.bottom, bottom) });
  }
  return lines;
}

/** That `reference` wraps inside `within`, each of its lines within its left and right edges. */
function expectHeldIn(reference: Locator, within: Locator) {
  const box = boxOf(within);
  const lines = linesOf(reference);
  expect(lines.length).toBeGreaterThan(1);
  for (const line of lines) {
    expect(line.left).toBeGreaterThanOrEqual(box.left - 0.5);
    expect(line.right).toBeLessThanOrEqual(box.right + 0.5);
  }
}

describe('A link of Pilot’s own', () => {
  test('is the thing’s icon and its name, cut at 80, in the link colour; its own words are kept with the icon; another project’s thing is drawn the same way', async () => {
    const screen = await mount(
      <ItemText>
        <p>
          Read <To named={TENT} href={linkTo('items/3')} />. <To named={TENT} href={linkTo('items/3-a-wrong-slug')} words="As you ruled" />, and <To named={FIREWOOD} project={WOOD} />, then{' '}
          <To named={PITCH} />.
        </p>
      </ItemText>,
    );
    const drawn = screen.getByTestId('reference');

    await expect.element(drawn).toHaveLength(4);
    for (const [index, words] of [TENT_CUT, 'As you ruled', FIREWOOD.name, 'Pitch the tent'].entries()) {
      await expectIconed(drawn.nth(index), words);
      await expect.element(drawn.nth(index)).toHaveAttribute('data-named', 'true');
      await expect.element(drawn.nth(index)).toHaveAttribute('data-broken', 'false');
    }
    // The thing's full link, however the text writes it.
    await expect.element(drawn.first()).toHaveAttribute('href', TENT.link);
    const { color, fontSize } = styleOf(drawn.first());
    expect(color).toBe(colourOf('link'));
    expect(boxOf(drawn.first().css('svg')).width).toBeCloseTo(parseFloat(fontSize) * 0.8, 1);
  });

  test('alone is one: any other link is an ordinary one in a new tab, another stage’s among them, and nothing else links', async () => {
    const tickets = linker({ ticket_id_pattern: '[A-Z]+-\\d+', ticket_url_template: 'https://tracker.example.com/issue/{id}', environment_link_base_url: null, environments: [] });
    const others = ['https://example.com/elsewhere', 'https://pilot.other-stage.example/projects/camp/items/1'];
    const screen = await mount(<Markdown text={`See ${others.join(' and ')}, P3 and T1.`} />, { link: tickets });

    await expect.element(screen.css('a')).toHaveLength(2);
    for (const [index, link] of others.entries()) {
      await expect.element(screen.css('a').nth(index)).toHaveTextContent(link);
      await expect.element(screen.css('a').nth(index)).toHaveAttribute('target', '_blank');
    }
    await expect.element(screen.getByTestId('reference')).not.toBeInTheDocument();
    await expect.element(screen.css('p')).toMatchTextContent('P3 and T1.');
  });

  test('inside a link is a span that goes to its own thing, with the icon; where a ticket id is plain text, the name alone', async () => {
    const screen = await mount(
      <OnTimeline>
        <article className="item collapsed">
          <div className="line">
            <Link to="/projects/$address/documents/$documentId" params={{ address: CAMPING.address, documentId: 'packing' }} className="title" data-testid="title">
              Pack for <To named={TENT} as="nested" />
            </Link>
          </div>
        </article>
        <button type="button" className="btn btn-sm">
          <span className="step-name" data-testid="step">
            Settle <To named={TENT} as="plain" />
          </span>
        </button>
      </OnTimeline>,
    );
    const title = screen.getByTestId('title');
    const nested = title.getByTestId('reference');

    await expect.element(title).toHaveTextContent(`Pack for ${TENT_CUT}`);
    await expect.element(nested).toHaveAttribute('role', 'link');
    await expectIconed(nested, TENT_CUT);

    const step = screen.getByTestId('step');
    await expect.element(step).toHaveTextContent(`Settle ${TENT_CUT}`);
    await expect.element(step.getByTestId('reference')).not.toBeInTheDocument();
    await expect.element(step.css('svg')).not.toBeInTheDocument();

    await nested.click();
    await expect.element(screen.getByTestId('address')).toHaveTextContent(pathOf(TENT.link));
  });

  for (const theme of ['light', 'dark'] as const) {
    test(`to what is gone is a broken link by the thing’s name, to nothing by its words, one with words of its own keeping them, in a link and in a span alike, underlined under the mouse in the same red, ${theme}`, async () => {
      await commands.emulateMedia({ colorScheme: theme });
      const nowhere = 'https://pilot.example.com/projects/no-such-camp/items/1';
      const screen = await mount(
        <ItemText>
          <p>
            Not <To named={COOK} />, <To named={SLOPE} href={linkTo('plan/notes/n1')} />, <To named={DROPPED} href={linkTo('project/blocks/D1-where-do-we-sleep')} />,{' '}
            <To named={null} href={NOTHING} /> nor <To named={null} href={nowhere} project={null} />. <To named={COOK} words="The cooking" /> is off.
          </p>
          <button type="button">
            Take <To named={COOK} as="nested" />
          </button>
        </ItemText>,
      );
      const drawn = screen.getByTestId('reference');

      const words = ['Cook', 'Mind the slope', 'D1', NOTHING, nowhere, 'The cooking', 'Cook'];
      await expect.element(drawn).toHaveLength(words.length);
      for (const [index, each] of words.entries()) await expectBroken(drawn.nth(index), each);
      await expect.element(drawn.last()).toHaveAttribute('role', 'link');

      await drawn.first().hover();
      await expect.poll(() => styleOf(drawn.first()).textDecorationLine).toBe('underline');
      expect(styleOf(drawn.first()).textDecorationColor).toBe(colourOf('destructive-text'));
      expect(screen.getByTestId('reference.popover').query()).toBeNull();
    });
  }

  test.each([
    { which: 'to an address of the app’s that names no thing', read: readOf(null, NOTHING), broken: false },
    { which: 'until it is read', read: undefined, broken: true },
  ])('$which stays as written', async ({ read, broken }) => {
    const screen = await mount(
      <ItemText>
        <p>
          See <Reference href={NOTHING} words={NOTHING} read={read} brokenAt={() => broken} />.
        </p>
      </ItemText>,
    );
    const drawn = screen.getByTestId('reference');

    await expect.element(drawn).toHaveTextContent(NOTHING);
    await expect.element(drawn).toHaveAttribute('data-broken', 'false');
    await expect.element(drawn).toHaveAttribute('data-named', 'false');
    await expect.element(drawn).not.toHaveClass('ref');
    await expect.element(drawn.css('svg')).not.toBeInTheDocument();
  });

  test('which a reply that streams in ends on is its words alone', async () => {
    const text = `Take ${window.location.origin}/projects/camping/items/3`;
    const screen = await mount(<PhantomReply phantom={{ index: 0, block: 'text', text, deltas: [{ at: 0, t: 0 }] }} />);

    await expect.element(screen.getByTestId('chat.phantom')).toHaveTextContent(text);
    await expect.element(screen.getByTestId('reference')).not.toBeInTheDocument();
  });
});

describe('A link of Pilot’s own, as its text wraps,', () => {
  test.each([
    { where: 'an item’s text', Around: ItemText, named: PITCH },
    { where: 'a broken link in an item’s text', Around: ItemText, named: COOK },
    { where: 'a chat message', Around: Message, named: PITCH },
  ])('never parts from a "(" written against it, at any width: $where', async ({ Around, named }) => {
    const screen = await mount(
      <InProject>
        <Around>
          <p>
            Mind the poles (<To named={named} />) before dark.
          </p>
        </Around>
      </InProject>,
    );
    const drawn = screen.getByTestId('reference');
    await expect.element(drawn).toHaveTextContent(named.name);

    // Its block at every width from its own down to the least that still holds the "(", the icon and the first word.
    const link = drawn.element();
    const block = blockOf(link);
    const [before, words, icon] = [link.previousSibling as Text, wordsOf(link), link.querySelector('.ref-icon')!];
    const mark = before.data.length - 1;
    expect(before.data[mark]).toBe('(');
    const least = Math.ceil(rectAt(words, words.data.search(/\s|$/) - 1).right - rectAt(before, mark).left) + 2;
    const parted: number[] = [];
    let carried = false;
    for (let width = Math.floor(boxOf(page.elementLocator(block)).width); width >= least; width -= 1) {
      block.style.width = `${width}px`;
      const [bracket, word] = [rectAt(before, mark), rectAt(before, mark - 2)];
      if ([icon.getBoundingClientRect(), rectAt(words, 0)].some((rect) => rect.top > bracket.top + bracket.height / 2)) parted.push(width);
      if (bracket.top > word.top + word.height / 2) carried = true;
    }
    expect(parted).toEqual([]);
    // At one of them the line breaks right before the "(".
    expect(carried).toBe(true);
  });

  const oneWord = thing('item', 'items/4-firewood', ONE_WORD, { item: itemOf(4, 'notice') });
  const long = (
    <p>
      See <To named={null} href={LONG_NOTHING} /> and <To named={oneWord} /> today.
    </p>
  );

  test('stays inside a person’s message at the side panel’s least width, however long its first word, as any other link there does', async () => {
    const people = chatPeople({ handle: 'ada', name: 'Ada Example', initials: 'AE', avatar_slot: 1 }, []);
    const other = 'https://example.com/the-slug-of-a-page-that-was-never-written-on-any-other-site';
    const screen = await mount(
      <Transcript width={320}>
        <Message>{long}</Message>
        <PersonMessage record={{ message: `See ${other} today.`, author: 'ada', at: STARTED }} fresh={false} people={people} />
      </Transcript>,
    );
    const drawn = screen.getByTestId('reference');

    await expectBroken(drawn.first(), LONG_NOTHING);
    await expectIconed(drawn.nth(1), ONE_WORD);
    for (const each of [drawn.first(), drawn.nth(1), screen.getByRole('link', { name: other })]) expectHeldIn(each, screen.getByTestId('transcript'));
  });

  test('stays inside an item’s text on a phone, however long its first word', async () => {
    await page.viewport(390, 844);
    const screen = await mount(<ItemText>{long}</ItemText>);
    const drawn = screen.getByTestId('reference');

    await expectBroken(drawn.first(), LONG_NOTHING);
    await expectIconed(drawn.nth(1), ONE_WORD);
    for (const each of [drawn.first(), drawn.nth(1)]) expectHeldIn(each, screen.getByTestId('text'));
  });
});

describe('The popover of a link of Pilot’s own', () => {
  const WORDS = `${Array.from({ length: 43 }, (_, index) => `word${index + 1}`).join(' ')}…`;
  /** The tent, its title longer than the popover shows. */
  const LONG = { ...TENT, title: `${TENT.title}, which keeps us dry through the storms the forecast promises for the second week, and how we carry it down the trail`, excerpt: WORDS };

  type Screen = Awaited<ReturnType<typeof mount>>;
  const popover = (screen: Screen) => ({
    pop: screen.getByTestId('reference.popover'),
    title: screen.getByTestId('reference.popover.title'),
    text: screen.getByTestId('reference.popover.text'),
    project: screen.getByTestId('reference.popover.project'),
  });

  /** An item's text after a button, the links it holds in order. */
  async function texted(text: ReactNode) {
    const screen = await mount(
      <>
        <button type="button">Before</button>
        <ItemText>{text}</ItemText>
      </>,
    );
    return { screen, drawn: screen.getByTestId('reference'), before: screen.getByRole('button', { name: 'Before' }), ...popover(screen) };
  }

  /** Where `pop` stands against `reference`, the link it shows for: under its last line, its left edge at the left of its longest. */
  function placeOf(reference: Locator, pop: Locator) {
    const lines = linesOf(reference);
    const longest = lines.reduce((widest, line) => (line.right - line.left > widest.right - widest.left ? line : widest));
    return { box: boxOf(pop), lines, left: longest.left, top: lines[0]!.top, bottom: lines[lines.length - 1]!.bottom };
  }

  /** `pop` stands so, 416px wide, kept 8px inside the window, over the link where the room under it is short. */
  function expectUnder(reference: Locator, pop: Locator) {
    const { box, left, top, bottom } = placeOf(reference, pop);
    expect(box.width).toBe(416);
    expect(box.x).toBeCloseTo(Math.max(8, Math.min(innerWidth - 8 - box.width, left)), 0);
    const below = bottom + 6 + box.height <= innerHeight - 8;
    expect(box.y).toBeCloseTo(below ? bottom + 6 : top - 6 - box.height, 0);
  }

  test('stands under it while the mouse is on it: the thing’s icon and title, three lines at most, over its first words', async () => {
    const { drawn, pop, title, text, project } = await texted(
      <p>
        Read <To named={LONG} />.
      </p>,
    );

    await drawn.hover();
    await expect.element(pop).toBeVisible();
    await expect.element(pop).toHaveAttribute('role', 'tooltip');
    await expect.element(drawn).toHaveAttribute('aria-describedby', pop.element().id);
    expectUnder(drawn, pop);
    await expect.element(title).toHaveTextContent(LONG.title);
    await expect.element(text).toHaveTextContent(WORDS);
    await expect.element(project).not.toBeInTheDocument();
    // The icon, 15px, in the softer blue of an item's kind in its head; the title semibold.
    const icon = title.css('svg');
    expect(boxOf(icon).width).toBeCloseTo(15, 0);
    expect(styleOf(icon).color).toBe(colourOf('primary-muted-foreground'));
    expect(styleOf(title.css('b')).fontWeight).toBe('600');
    const { clientHeight, scrollHeight } = title.element();
    expect(clientHeight).toBeCloseTo(3 * parseFloat(styleOf(title).lineHeight), 0);
    expect(scrollHeight).toBeGreaterThan(clientHeight);
    expect(styleOf(text).color).toBe(colourOf('muted-foreground'));

    await userEvent.unhover(drawn);
    await expect.element(pop).not.toBeInTheDocument();
    await expect.element(drawn).not.toHaveAttribute('aria-describedby');
  });

  test('is a link’s with words of its own too; names another project over its thing; has a task’s words, and an attachment’s type and size where it has none; what is gone and nothing have none', async () => {
    const { drawn, pop, title, text, project } = await texted(
      <p>
        <To named={LONG} words="As you ruled" />, <To named={FIREWOOD} project={WOOD} /> and <To named={PITCH} />, not <To named={COOK} /> nor <To named={null} href={NOTHING} />, but{' '}
        <To named={MAP} />.
      </p>,
    );

    await drawn.nth(0).hover();
    await expect.element(title).toHaveTextContent(LONG.title);
    await drawn.nth(1).hover();
    await expect.element(title).toHaveTextContent(FIREWOOD.title);
    await expect.element(project).toHaveTextContent('Wood');
    await expect.element(project.css('svg')).toHaveLength(1);
    await drawn.nth(2).hover();
    await expect.element(title).toHaveTextContent('Pitch the tent');
    await expect.element(text).toHaveTextContent('Mind the slope. The ground falls to the lake.');
    await expect.element(project).not.toBeInTheDocument();
    await drawn.nth(5).hover();
    await expect.element(title).toHaveTextContent('Route map');
    await expect.element(text).toHaveTextContent('application/pdf · 2 KB');
    for (const index of [3, 4]) {
      await drawn.nth(index).hover();
      await expect.poll(() => drawn.nth(index).element().matches(':hover')).toBe(true);
      await expect.element(pop).not.toBeInTheDocument();
    }
  });

  test('shows with the keyboard’s focus, and goes as the focus leaves it and as the page scrolls under it; one shows at a time, the one under the mouse; a press goes to the thing and takes it away', async () => {
    const { screen, drawn, before, pop, title } = await texted(
      <p>
        <To named={LONG} />, <To named={LONG} words="as you ruled" /> and <To named={FIREWOOD} project={WOOD} />.
      </p>,
    );

    (before.element() as HTMLElement).focus();
    await userEvent.tab();
    await expect.element(drawn.nth(0)).toHaveFocus();
    await expect.element(title).toHaveTextContent(LONG.title);
    expectUnder(drawn.nth(0), pop);
    await userEvent.tab();
    await expect.element(drawn.nth(1)).toHaveFocus();
    await expect.element(title).toHaveTextContent(LONG.title);
    expectUnder(drawn.nth(1), pop);
    await userEvent.tab();
    await expect.element(title).toHaveTextContent(FIREWOOD.title);

    (drawn.nth(2).element() as HTMLElement).blur();
    await expect.element(pop).not.toBeInTheDocument();
    (drawn.nth(1).element() as HTMLElement).focus();
    await userEvent.tab();
    await expect.element(title).toHaveTextContent(FIREWOOD.title);
    screen.getByTestId('timeline').element().dispatchEvent(new Event('scroll'));
    await expect.element(pop).not.toBeInTheDocument();

    await userEvent.tab({ shift: true });
    await expect.element(pop).toBeVisible();
    await drawn.nth(2).hover();
    await expect.element(title).toHaveTextContent(FIREWOOD.title);
    await expect.element(pop).toHaveLength(1);

    await drawn.nth(2).click();
    await expect.element(screen.getByTestId('address')).toHaveTextContent(pathOf(FIREWOOD.link));
    await expect.element(pop).not.toBeInTheDocument();
  });

  test('stands at the left of a wrapped link’s longest line, under its last, never at its short first line’s start', async () => {
    const { drawn, pop } = await texted(
      <p>
        We talked it over by the fire until late, and the one thing left to settle is <To named={TENT} />.
      </p>,
    );
    await expect.element(drawn).toHaveTextContent(TENT_CUT);
    // Its block narrowed till the link's first line holds its icon and first word alone, at that line's end.
    const link = drawn.element();
    const [block, lead, words] = [blockOf(link), link.querySelector('.ref-lead')!, wordsOf(link)];
    const next = words.data.indexOf(' ') + 1;
    let width = Math.floor(boxOf(page.elementLocator(block)).width);
    do {
      expect(width, 'a width that leaves the link its icon and first word alone on its first line').toBeGreaterThan(300);
      width -= 1;
      block.style.width = `${width}px`;
    } while (rectAt(words, next).top <= lead.getBoundingClientRect().top + lead.getBoundingClientRect().height / 2);

    await drawn.hover();
    await expect.element(pop).toBeVisible();
    expectUnder(drawn, pop);
    const { box, lines, left } = placeOf(drawn, pop);
    expect(lines.length).toBeGreaterThan(1);
    expect(lines[0]!.left).toBeGreaterThan(left + 100);
    expect(box.x).toBeCloseTo(left, 0);
  });

  test('keeps inside the window in the side panel, moved left', async () => {
    const screen = await mount(
      <div className="flex justify-end">
        <Transcript>
          <div className="reply-text">
            <div className="prose">
              <p>
                Take <To named={TENT} /> first.
              </p>
            </div>
          </div>
        </Transcript>
      </div>,
    );
    const drawn = screen.getByTestId('reference');
    const { pop } = popover(screen);

    await drawn.hover();
    await expect.element(pop).toBeVisible();
    expectUnder(drawn, pop);
    const { box, left } = placeOf(drawn, pop);
    expect(left + box.width).toBeGreaterThan(innerWidth - 8);
    expect(box.right).toBeCloseTo(innerWidth - 8, 0);
  });

  /** A debrief over the page, a link in it, which its cross and Esc close. */
  function Debrief() {
    const [open, setOpen] = useState(true);
    if (!open) return null;
    return (
      <PopSheet className="sheet pop" titles={<h2>Debrief</h2>} onClose={() => setOpen(false)} testId="debrief">
        <div className="prose">
          <p>
            It went well; <To named={PITCH} /> is done.
          </p>
        </div>
      </PopSheet>
    );
  }

  test('is hidden by an Esc before what lies under it, the link keeping the focus, till it is focused or hovered anew; the next Esc closes the sheet it stands in', async () => {
    const screen = await mount(
      <InProject>
        <ShellKeys />
        <Debrief />
      </InProject>,
    );
    const [debrief, drawn] = [screen.getByTestId('debrief'), screen.getByTestId('reference')];
    const { pop } = popover(screen);
    await expect.element(debrief).toHaveFocus();

    // With the keyboard's focus.
    (screen.getByTestId('debrief.close').element() as HTMLElement).focus();
    await userEvent.tab();
    await expect.element(drawn).toHaveFocus();
    await expect.element(pop).toBeVisible();
    await userEvent.keyboard('{Escape}');
    await expect.element(pop).not.toBeInTheDocument();
    await expect.element(drawn).not.toHaveAttribute('aria-describedby');
    await expect.element(debrief).toBeVisible();
    await expect.element(drawn).toHaveFocus();
    // Focused anew, it shows again.
    await userEvent.tab({ shift: true });
    await userEvent.tab();
    await expect.element(drawn).toHaveFocus();
    await expect.element(pop).toBeVisible();

    // Under the mouse, a move over the link once it is hidden leaves it hidden; hovered anew, it shows.
    await drawn.hover();
    await userEvent.keyboard('{Escape}');
    await expect.element(pop).not.toBeInTheDocument();
    await drawn.hover({ position: { x: 2, y: boxOf(drawn).height / 2 } });
    expect(pop.query()).toBeNull();
    await userEvent.unhover(drawn);
    await drawn.hover();
    await expect.element(pop).toBeVisible();
    await userEvent.keyboard('{Escape}');
    await expect.element(pop).not.toBeInTheDocument();
    await expect.element(debrief).toBeVisible();

    // The next Esc closes what lies under it.
    await userEvent.keyboard('{Escape}');
    await expect.element(debrief).not.toBeInTheDocument();
  });
});
