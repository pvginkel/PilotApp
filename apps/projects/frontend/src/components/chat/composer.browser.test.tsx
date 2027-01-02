/**
 * A chat's composer (composer.tsx). Its box (F44.2): the field over a foot inside one border, the box
 * taking the field's frame and its focus ring, at the foot's right the model and effort the chat
 * runs on and 8 px clear of them Send, 30 px, or Stop in its place; over the empty field "At your
 * service" and Pilot's mark in salute in the placeholder's place, a press on it reaching the field.
 * The field grows to five lines and then scrolls whole ones (F115). With nowhere to send to the box
 * stands disabled whole (F179.2). Which key sends is the person's pick for its kind of chat, at once as
 * they make it, and Send's tooltip names it (D508). The words not sent are kept in the browser by the chat until the
 * server takes them, and a send it refuses puts them back over what was typed since (F133, D171).
 */

import { useRef } from 'react';
import { describe, expect, test, vi } from 'vitest';
import { userEvent, type Locator } from 'vitest/browser';
import { Composer, NOWHERE } from '@/components/chat/composer';
import { PILOT } from '@/components/chat/party';
import { chatPeople } from '@/components/chat/people';
import { StandIns } from '@/components/chat/person-message';
import { RunsOnMenu } from '@/components/chat/runs-on-menu';
import { useStandIns } from '@/hooks/use-stand-ins';
import { DEFAULTS, type Offer } from '@/lib/chat/runs-on';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { Box } from '@/testing/chat';
import { cssColour } from 'pilot-ui/testing/colours';
import { pickEnter } from '@/testing/enter';
import { held } from 'pilot-ui/testing/held';
import { mount } from '@/testing/mount';
import { own } from '@/testing/own';

const HINT = 'At your service';
/** The salute's arm, its hand at the cap: the path Pilot's mark at rest draws as its shoulders. */
const SALUTE_ARM = 'M20 21v-2a4 4 0 0 0-4-4h-6l-6-4 3-4H4.5l-3 5 4.5 5v4';

const styleOf = (part: Locator) => getComputedStyle(part.element());

/** The composer's box drawn in the side panel's width, away from the window's edges. */
async function boxed(props: Parameters<typeof Box>[0] = {}) {
  const screen = await mount(
    <div style={{ width: 420, paddingTop: 200 }}>
      <Box {...props} />
    </div>,
  );
  const part = (name: string) => screen.getByTestId(`chat.composer.${name}`);
  return { screen, box: part('box'), field: part('field'), hint: part('hint'), foot: part('foot'), runsOn: part('runs-on'), send: part('send'), stop: part('stop') };
}

describe('The composer’s box', () => {
  test('holds the field over a foot inside one border, its frame and focus ring the box’s; at the foot’s right the model and effort in muted text, neither bold, then Send, 30 px, 8 px clear of them; nothing at its left', async () => {
    const { box, field, foot, runsOn, send } = await boxed();
    expect(styleOf(box).borderTopWidth).toBe('1px');
    expect(styleOf(box).borderTopColor).toBe(cssColour('hsl(var(--input))'));
    expect(styleOf(field).outlineStyle).toBe('none');
    await expect.element(runsOn).toHaveTextContent('Opus · Extra');
    await expect.element(runsOn).toHaveAttribute('title', 'The model and effort of your next message');
    expect(styleOf(runsOn).color).toBe(cssColour('hsl(var(--muted-foreground))'));
    expect(styleOf(runsOn).fontWeight).toBe('400');

    const [around, over, run, button] = [box, field, runsOn, send].map(boxOf);
    // The field across the box's top, the foot under it.
    expect(over.left).toBeCloseTo(around.left + 1, 0);
    expect(over.width).toBeCloseTo(around.width - 2, 0);
    expect(over.top).toBeCloseTo(around.top + 1, 0);
    expect(button.top).toBeGreaterThanOrEqual(over.bottom - 1);
    // Send inside the border at the foot's right, the model and effort 8 px before it.
    expect(button.width).toBeCloseTo(30, 0);
    expect(button.height).toBeCloseTo(30, 0);
    expect(button.right).toBeCloseTo(around.right - 1 - 6, 0);
    expect(button.bottom).toBeCloseTo(around.bottom - 1 - 6, 0);
    expect(button.left - run.right).toBeCloseTo(8, 0);
    // Nothing at the foot's left: the model and effort are its first and only words.
    expect(foot.element().children).toHaveLength(2);

    // The focus in the field rings the box.
    await field.click();
    await expect.element(field).toHaveFocus();
    await expect.poll(() => styleOf(box).borderTopColor).toBe(cssColour('hsl(var(--ring))'));
    expect(styleOf(box).boxShadow).not.toBe('none');
    expect(styleOf(field).boxShadow).toBe('none');
  });

  test('stands “At your service” and Pilot’s salute over the empty field in its placeholder’s place, at the text’s size, a press on it reaching the field; the words typed take it away and an empty field brings it back', async () => {
    const { screen, field, hint } = await boxed();
    await expect.element(hint).toHaveTextContent(HINT);
    await expect.element(hint).toBeVisible();
    expect([...hint.element().querySelectorAll('svg path')].at(-1)!.getAttribute('d')).toBe(SALUTE_ARM);
    expect(styleOf(hint).color).toBe(cssColour('hsl(var(--muted-foreground))'));
    // The field's own placeholder unseen, its name for a screen reader Pilot's.
    await expect.element(field).toHaveAccessibleName('Message Pilot');
    await expect.element(field).toHaveAttribute('aria-placeholder', HINT);
    expect(getComputedStyle(field.element(), '::before').content).toBe('none');

    const style = styleOf(field);
    const size = parseFloat(style.fontSize);
    const [over, words, salute] = [boxOf(field), boxOf(hint), boxOf(hint.css('svg'))];
    // Where the field's first line of text stands, in its font.
    expect(words.left).toBeCloseTo(over.left + parseFloat(style.paddingLeft), 0);
    expect(words.top).toBeCloseTo(over.top + parseFloat(style.borderTopWidth), 0);
    expect(styleOf(hint).fontSize).toBe(style.fontSize);
    expect(salute.width).toBeCloseTo(size, 0);
    expect(salute.height).toBeCloseTo(size, 0);

    // A press on the hint is the field's.
    await userEvent.pointer({ coords: { x: words.left + words.width / 2, y: words.top + words.height / 2 }, keys: '[MouseLeft]' });
    await expect.element(field).toHaveFocus();

    await userEvent.keyboard('Which tent?');
    await expect.element(screen.getByText('Which tent?')).toBeVisible();
    await expect.element(hint).not.toBeVisible();
    await field.fill('');
    await expect.element(hint).toBeVisible();
  });

  test('has Stop in Send’s place at the foot’s right, 30 px, while Pilot answers, beside the model and effort', async () => {
    const onStop = vi.fn();
    const { box, runsOn, send, stop } = await boxed({ stop: { pending: false, onStop } });
    await expect.element(stop).toBeVisible();
    await expect.element(send).not.toBeInTheDocument();
    await expect.element(runsOn).toHaveTextContent('Opus · Extra');
    const [around, run, button] = [box, runsOn, stop].map(boxOf);
    expect(button.width).toBeCloseTo(30, 0);
    expect(button.height).toBeCloseTo(30, 0);
    expect(button.right).toBeCloseTo(around.right - 1 - 6, 0);
    expect(button.left - run.right).toBeCloseTo(8, 0);
    await stop.click();
    expect(onStop).toHaveBeenCalledOnce();
  });

  test('shows whole lines once it scrolls past five: its window five lines tall, the line typed past it leaving none cut at its top', async () => {
    const { field } = await boxed();
    await userEvent.type(field, Array.from({ length: 6 }, () => 'A').join('{Enter}'));
    const { scrollTop, clientHeight } = field.element();
    const line = parseFloat(styleOf(field).lineHeight);
    const leading = (line - parseFloat(styleOf(field).fontSize)) / 2;
    expect(clientHeight).toBe(5 * line);
    expect(scrollTop).toBeGreaterThan(0);
    // The caret's text is brought into view, not its line's leading: the window's top lies within
    // the leading between two lines of text, cutting none.
    const into = scrollTop % line;
    expect(Math.min(into, line - into)).toBeLessThanOrEqual(leading);
  });

  test('with nowhere to send to is disabled whole, on the muted tint, Send’s tooltip saying why, its field taking no text and no focus; with somewhere it takes text, and Send with it', async () => {
    const offer: Offer = {
      default_model: 'opus',
      default_reasoning_effort: 'xhigh',
      models: ['sonnet', 'opus', 'fable'],
      reasoning_efforts: ['low', 'medium', 'high', 'xhigh', 'max'],
    };
    const drawn = (off?: string) => <Box off={off} menu={<RunsOnMenu offer={offer} picked={DEFAULTS} onPick={vi.fn()} disabled={off !== undefined} />} />;
    const screen = await mount(drawn(NOWHERE));
    const part = (name: string) => screen.getByTestId(`chat.composer.${name}`);
    const [box, field, hint, runsOn, send, menu] = ['box', 'field', 'hint', 'runs-on', 'send', 'menu.button'].map(part);

    await expect.element(box).toHaveAttribute('aria-disabled', 'true');
    expect(styleOf(box).backgroundColor).toBe(cssColour('hsl(var(--muted))'));
    expect(styleOf(hint).opacity).toBe('0.55');
    await expect.element(runsOn).toHaveTextContent('Opus · Extra');
    expect(styleOf(runsOn).opacity).toBe('0.55');
    await expect.element(send).toBeDisabled();
    await expect.element(send).toHaveAttribute('title', 'Pick an environment first');
    await expect.element(menu).toBeDisabled();
    // The field takes no text and no focus.
    await expect.element(field).toHaveAttribute('contenteditable', 'false');
    await expect.element(field).toHaveAttribute('aria-disabled', 'true');
    await field.click({ force: true });
    await expect.element(field).not.toHaveFocus();
    await userEvent.keyboard('Lost');
    expect(textsOf(field)).toEqual(['']);

    await screen.rerender(drawn());
    await expect.element(box).not.toHaveAttribute('aria-disabled');
    expect(styleOf(box).backgroundColor).toBe(cssColour('hsl(var(--background))'));
    expect(styleOf(hint).opacity).toBe('1');
    await expect.element(menu).toBeEnabled();
    await expect.element(send).toHaveAttribute('title', 'Send (Ctrl+Enter)');
    await userEvent.type(field, 'Where do we camp?');
    await expect.element(field).toHaveTextContent('Where do we camp?');
    await expect.element(send).toBeEnabled();
  });
});

test.each(['project', 'chat'] as const)('goes by the person’s pick for Enter in its kind of chat, “%s”, and not by the other’s: at once in the open page, Send’s tooltip naming the key', async (enter) => {
  const other = enter === 'project' ? 'chat' : 'project';
  const onSend = vi.fn();
  const { field, send } = await boxed({ enter, onSend });
  await expect.element(send).toHaveAttribute('title', 'Send (Ctrl+Enter)');
  await field.click();
  await userEvent.keyboard('Tent');

  pickEnter({ [enter]: true });
  await expect.element(send).toHaveAttribute('title', 'Send (Enter)');
  await userEvent.keyboard('{Enter}');
  expect(onSend).toHaveBeenCalledTimes(1);
  await userEvent.keyboard('{Control>}{Enter}{/Control}peg');
  expect((field.element() as HTMLElement).innerText).toBe('Tent\npeg');

  pickEnter({ [enter]: false, [other]: true });
  await expect.element(send).toHaveAttribute('title', 'Send (Ctrl+Enter)');
  await userEvent.keyboard('{Enter}');
  expect(onSend).toHaveBeenCalledTimes(1);
  await userEvent.keyboard('{Control>}{Enter}{/Control}');
  expect(onSend).toHaveBeenCalledTimes(2);
});

test('keeps the words not sent in the browser by the chat until the server takes them; a send the server refuses puts its words back over what was typed since', async () => {
  const people = chatPeople({ handle: 'ada', name: 'Ada Example', initials: 'AE', avatar_slot: 1 }, []);
  const send = vi.fn<(message: string) => Promise<boolean>>();
  /** The composer of one chat, under the messages it sent that no record shows yet. */
  function Chat({ chatKey }: { chatKey: string }) {
    const field = useRef<HTMLDivElement>(null);
    return (
      <>
        <StandIns standIns={useStandIns(chatKey)} people={people} after={null} />
        <Composer
          chatKey={chatKey}
          home="panel"
          party={PILOT}
          runsOn={undefined}
          answering={false}
          send={send}
          stop={{ act: () => Promise.resolve(), pending: false }}
          onSent={() => {}}
          field={field}
          enter="project"
        />
      </>
    );
  }
  const [stove, pan] = [own('chats/stove'), own('chats/pan')];
  const drawn = (chatKey: string) => <Chat key={chatKey} chatKey={chatKey} />;
  const kept = () => JSON.parse(localStorage.getItem('pilot.unsent') ?? '{}') as Record<string, string>;
  let screen = await mount(drawn(stove));
  const parts = () => ({ field: screen.getByTestId('chat.composer.field'), button: screen.getByTestId('chat.composer.send'), sent: screen.getByTestId('chat.person.text') });
  const words = () => (parts().field.element() as HTMLElement).innerText;

  // Kept by the chat: another chat's field holds its own; the field drawn anew finds them.
  await parts().field.fill('And the matches?');
  expect(kept()).toEqual({ [stove]: 'And the matches?' });
  await screen.rerender(drawn(pan));
  expect(words()).toBe('');
  await screen.rerender(drawn(stove));
  expect(words()).toBe('And the matches?');
  await screen.unmount();
  screen = await mount(drawn(stove));
  expect(words()).toBe('And the matches?');

  // Taken by the server, the words leave the browser.
  const taken = held();
  send.mockReturnValueOnce(taken.promise.then(() => true));
  await parts().button.click();
  expect(send).toHaveBeenLastCalledWith('And the matches?');
  expect(words()).toBe('');
  await expect.element(parts().sent).toHaveTextContent('And the matches?');
  expect(kept()).toEqual({ [stove]: 'And the matches?' });
  taken.resolve();
  await expect.poll(kept).toEqual({});
  await expect.element(parts().sent).toHaveTextContent('And the matches?');

  // Refused, they stand in the field again, what was typed meanwhile under them, and their stand-in goes.
  const refused = held();
  send.mockReturnValueOnce(refused.promise.then(() => false));
  await parts().field.fill('And the lighter?');
  await parts().button.click();
  await expect.poll(() => textsOf(parts().sent)).toEqual(['And the matches?', 'And the lighter?']);
  expect(words()).toBe('');
  expect(kept()).toEqual({ [stove]: 'And the lighter?' });
  await userEvent.type(parts().field, 'And the fuel?');
  expect(kept()).toEqual({ [stove]: 'And the lighter?\nAnd the fuel?' });
  await expect.element(parts().button).toBeDisabled();
  refused.resolve();
  await expect.poll(words).toBe('And the lighter?\nAnd the fuel?');
  expect(textsOf(parts().sent)).toEqual(['And the matches?']);
  expect(kept()).toEqual({ [stove]: 'And the lighter?\nAnd the fuel?' });
});
