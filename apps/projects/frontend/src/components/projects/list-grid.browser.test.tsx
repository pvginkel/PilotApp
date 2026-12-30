/**
 * The project list on Chat's list's grid (F1.8, F175.7), the two drawn as their screens draw them: its
 * head's and its views' find field and New project where Chat's find field and New chat stand; the
 * group's chevron, the foot rows' icons and a draft's text on the columns of a chat row's status mark and
 * title; and the pane in the same margins. A tile's own icon, name and status line on it are
 * project-tile.browser.test.tsx's, and the head's sizes list-head.browser.test.tsx's.
 */

import { useRef, type ReactNode } from 'react';
import { expect, test } from 'vitest';
import type { Locator } from 'vitest/browser';
import { ChatListFrame, ChatRow } from '@/components/chats/chat-list';
import { FoundProjects } from '@/components/projects/project-column';
import type { ListedChat } from '@/hooks/use-chat-list';
import { usePageListWidth } from '@/hooks/use-list-width';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { Column, projectTab, Tile, WholeProjectList } from '@/testing/project-list';
import '@/components/chats/chats.css';

// The mockup's `projectPlus`: the glyph's corners but the lower right one, its steps, and a plus there.
const PROJECT_PLUS = ['M3 7V5a2 2 0 0 1 2-2h2', 'M17 3h2a2 2 0 0 1 2 2v2', 'M7 21H5a2 2 0 0 1-2-2v-2', 'M7 7h5', 'M10 11h5', 'M13 15h2', 'M19 22v-6', 'M22 19h-6'];

const nothing = () => undefined;

/** Ada's chat with Pilot, answered and read. */
const CHAT: ListedChat = {
  id: '3f0c8e5a-6f0e-4c55-9a51-0d6c2f8b7a10',
  kind: 'pilot',
  title: 'Is the stove packed?',
  environment: null,
  cwd: null,
  model: 'opus',
  reasoning_effort: 'xhigh',
  running: true,
  answering: false,
  unread: false,
  last_message_at: '2026-10-20T09:00:00Z',
  people: [{ handle: 'ada', name: 'Ada Example', initials: 'AE', avatar_slot: 1 }],
};

/** Chat's list off a phone, around `children`, its rows, at the lists' one width. */
function ChatSide({ children }: { children?: ReactNode }) {
  const [newChat, environments, pane] = [useRef(null), useRef(null), useRef(null)];
  usePageListWidth();
  return (
    <section className="chats">
      <div className="cs">
        <div className="cl-page">
          <ChatListFrame
            phone={false}
            newChat={newChat}
            environments={environments}
            picking={false}
            popup={false}
            onNewChat={nothing}
            onEnvironments={nothing}
            find=""
            onFind={nothing}
            pane={pane}
          >
            <div className="cl-rows">{children}</div>
          </ChatListFrame>
        </div>
      </div>
    </section>
  );
}

/** `list` in the project list's column, over Chat's list around `rows`. */
const beside = (list: ReactNode, rows?: ReactNode) => (
  <>
    <Column width={300}>{list}</Column>
    <ChatSide>{rows}</ChatSide>
  </>
);

/** A find field's frame and its icon as drawn, and how far in from its pane's left it stands. */
function fieldOf(input: Locator, pane: Locator) {
  const frame = input.element().closest('.find')!;
  const style = getComputedStyle(frame);
  const [box, icon, within] = [frame, frame.querySelector('svg.icon')!, pane.element()].map((each) => each.getBoundingClientRect());
  return {
    height: box.height,
    border: style.borderTopWidth,
    radius: style.borderRadius,
    icon: [icon.left - box.left, icon.width],
    inset: box.left - within.left,
    size: getComputedStyle(input.element()).fontSize,
  };
}

/** A head's button after its field: how far after it, its size, and its icon's size and place in it. */
function buttonOf(button: Locator, input: Locator) {
  const [box, press, glyph] = [input.element().closest('.find')!, button.element(), button.element().querySelector('svg')!].map((each) =>
    each.getBoundingClientRect(),
  );
  return {
    button: [press.left - box.right, press.width, press.height, press.top - box.top],
    glyph: [glyph.width, glyph.left - press.left, glyph.top - press.top],
  };
}

test('The project list’s head is Chat’s list’s: its field laid out as Chat’s, then New project, of New chat’s form, its icon the project glyph with a plus', async () => {
  const screen = await mount(beside(<WholeProjectList projects={[projectTab()]} />));
  const [find, newProject] = [screen.getByTestId('projects.find'), screen.getByTestId('projects.new')];
  const [chatsFind, newChat] = [screen.getByTestId('chats.list.find'), screen.getByTestId('chats.list.new')];
  await expect.element(newProject).toHaveAccessibleName('New project');
  await expect.element(newProject).toHaveAttribute('title', 'New project');
  expect(newProject.css('svg path').elements().map((path) => path.getAttribute('d'))).toEqual(PROJECT_PLUS);
  // New project stands at the head's right, 8 px in.
  expect(boxOf(screen.getByTestId('projects.head')).right - boxOf(newProject).right).toBeCloseTo(8, 0);

  const [side, list] = [screen.css('nav.tabs'), screen.getByTestId('chats.list')];
  expect(fieldOf(find, side)).toEqual(fieldOf(chatsFind, list));
  expect(boxOf(find).y - boxOf(side).y).toBe(boxOf(chatsFind).y - boxOf(list).y);
  expect(buttonOf(newProject, find)).toEqual(buttonOf(newChat, chatsFind));
});

test('A view’s find field is Chat’s list’s, laid out as its head lays it out', async () => {
  const screen = await mount(beside(<FoundProjects view="archived" projects={[projectTab()]} tile={(project) => <Tile project={project} archived />} />));
  const ours = fieldOf(screen.getByTestId('projects.archived.find'), screen.css('nav.tabs'));
  expect(ours).toEqual(fieldOf(screen.getByTestId('chats.list.find'), screen.getByTestId('chats.list')));
});

test('The group’s chevron, the foot rows’ icons and a draft’s text stand on the columns of a chat row’s status mark and title, a finished tab’s text 21 px in; a foot row has a tile’s name’s font, and none a rule over it', async () => {
  const draft = projectTab({ id: 'garden', address: 'draft-7', name: 'Garden', state: 'draft', status: null });
  const other = projectTab({ id: 'orchard', address: 'orchard', name: 'Orchard', member: false });
  const done = projectTab({ id: 'regatta', address: 'regatta', name: 'Regatta', state: 'finished', status: null, finished_at: '2026-10-20T09:00:00Z' });
  const row = <ChatRow chat={CHAT} href="#chat/1" open={false} onOpen={nothing} phone={false} fleet={undefined} today="2026-10-20" />;
  const screen = await mount(beside(<WholeProjectList projects={[projectTab(), draft, other, done]} />, row));
  const side = screen.css('nav.tabs');
  const toggle = screen.getByTestId('projects.group.others.toggle');
  await toggle.click();
  await expect.element(toggle).toHaveAttribute('aria-expanded', 'true');

  /** How far in from the side column's left the middle and the start of an element stand. */
  const inSide = (locator: Locator) => {
    const box = boxOf(locator);
    return { centre: box.x + box.width / 2 - boxOf(side).x, start: box.x - boxOf(side).x };
  };
  /** How far in from the side column's left the text of the group's toggle or a foot row starts. */
  const textIn = (button: Locator) => {
    const range = document.createRange();
    range.selectNodeContents(Array.from(button.element().childNodes).find((node) => node.nodeType === Node.TEXT_NODE)!);
    return range.getBoundingClientRect().left - boxOf(side).x;
  };
  const foot = [screen.getByTestId('projects.row.finished'), screen.getByTestId('projects.row.archived')];
  for (const each of [toggle, ...foot]) {
    expect(inSide(each.css('svg.icon')).centre).toBeCloseTo(21.5, 1);
    expect(textIn(each)).toBeCloseTo(34, 0);
    expect(getComputedStyle(each.element()).borderTopWidth).toBe('0px');
  }
  for (const each of foot) expect(boxOf(each.css('svg.icon')).width).toBeCloseTo(15, 1);

  // In a tile's name's size, weight and colour.
  const font = (locator: Locator) => {
    const style = getComputedStyle(locator.element());
    return [style.fontSize, style.fontWeight, style.color];
  };
  const tile = screen.getByTestId('projects.tab').nth(1);
  const [tileName, tileLine] = [tile.getByTestId('projects.tab.name'), tile.getByTestId('projects.tab.step')];
  await expect.element(tileName).toHaveTextContent('Garden');
  for (const each of foot) expect(font(each)).toEqual(font(tileName));
  for (const part of [tileName, tileLine]) expect(inSide(part).start).toBeCloseTo(34, 0);
  const margin = getComputedStyle(side.css('.tabs-view').element()).paddingBottom;

  // A chat row's mark and title on the same columns, its pane in the same margins.
  const list = screen.getByTestId('chats.list');
  const [mark, title] = [list.getByTestId('chats.list.row.mark'), list.getByTestId('chats.list.row.title')].map(boxOf);
  expect(mark.x + mark.width / 2 - boxOf(list).x).toBeCloseTo(21.5, 1);
  expect(title.x - boxOf(list).x).toBeCloseTo(34, 0);
  expect(getComputedStyle(list.css('.cl-scroll').element()).paddingBottom).toBe(margin);

  await screen.rerender(beside(<FoundProjects view="finished" projects={[done]} tile={(project) => <Tile project={project} />} />, row));
  const ended = side.getByTestId('projects.tab');
  await expect.element(ended).toHaveTextContent('RegattaFinished 20 Oct');
  for (const part of ['projects.tab.name', 'projects.tab.step']) expect(inSide(ended.getByTestId(part)).start).toBeCloseTo(21, 0);
});
