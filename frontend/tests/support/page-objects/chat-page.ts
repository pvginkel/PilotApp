import { expect, type Locator, type Page } from '@playwright/test';
import type { FormTestEvent, UiStateTestEvent } from '@/lib/test/test-events';
import { askOf } from '../ask';
import { waitTestEvent } from '../helpers';

/**
 * The side panel's Chat tab (F38, F40, F130.1): its tab in the panel's head; its transcript, the
 * chats shown with each person's message — its quotes, words, the name of another person, the time
 * and the avatar — and Pilot's reply to it, its steps, the phantom, the cue, a failure and its end;
 * the date dividers, the line where a chat closed, "Load previous" at the top, the empty
 * state, and the line in its place where the tab's read failed; a message standing from its Send,
 * before its record shows (R21); and over the transcript's foot the
 * composer (F44) and its glass: its box, the field over a foot (F44.2); the field, its words and
 * its chips, each the link of a thing of Pilot's, with its name and its cross (F44.1); the hint
 * over the empty field; at the foot's right the model and effort and Send or Stop in its place; on
 * a new chat of Chat's, at the foot's left, the `…` menu of the model and the effort; and why an
 * archived project's takes no message. The tab
 * carries the unread dot (F43). A draft's definition chat is the same, standing in the timeline's place (`feed`, F46.1),
 * its empty state "Tell Pilot what to manage" (F113) and no tab, and at its end, once the project
 * can be created, Create project's box, its button and its line (F48; D119). A chat of Chat's is
 * drawn in the same forms, in the conversation's column (`chats`, F178.4).
 */
export class ChatPage {
  readonly tab: Locator;
  readonly tabDot: Locator;
  readonly root: Locator;
  readonly body: Locator;
  readonly messages: Locator;
  readonly messageTexts: Locator;
  /** The person's messages standing from their Send, no record of them shown yet, and their words. */
  readonly standIns: Locator;
  readonly standInTexts: Locator;
  readonly names: Locator;
  readonly messageEnds: Locator;
  readonly quotes: Locator;
  readonly replies: Locator;
  readonly texts: Locator;
  readonly phantom: Locator;
  readonly cue: Locator;
  /** The cue's dancing dots. */
  readonly dots: Locator;
  readonly failures: Locator;
  readonly replyEnds: Locator;
  /** An ended reply's copy of what Pilot said in it, beside its time. */
  readonly replyCopies: Locator;
  readonly days: Locator;
  readonly closed: Locator;
  readonly before: Locator;
  readonly empty: Locator;
  readonly failed: Locator;
  /** Everything in the transcript, in its order: dividers, messages, replies, the button and the lines. */
  readonly lines: Locator;
  readonly composer: Locator;
  /** The frosted glass the transcript scrolls under: its three blurs and its tint. */
  readonly glass: Locator;
  /** The field over the foot inside one border. */
  readonly box: Locator;
  readonly field: Locator;
  /** "At your service" and Pilot's salute, drawn over the empty field. */
  readonly hint: Locator;
  /** The box's foot, under the field. */
  readonly foot: Locator;
  /** The model and effort the chat runs on, at the foot's right. */
  readonly runsOn: Locator;
  /** The chips in the field: each its `data-link`, its name and its cross. */
  readonly chips: Locator;
  readonly chipLabels: Locator;
  readonly chipRemoves: Locator;
  readonly send: Locator;
  readonly stop: Locator;
  /** A new chat's `…` at the foot's left, and the menu it opens: its model's and its effort's radio items, each its value in `data-value`. */
  readonly menuButton: Locator;
  readonly menu: Locator;
  readonly models: Locator;
  readonly efforts: Locator;
  readonly archived: Locator;
  readonly createReady: Locator;
  readonly createButton: Locator;
  readonly createLine: Locator;
  /** Create project's question, the app's one question under its button: its act Create project and Cancel. */
  readonly createAsk: ReturnType<typeof askOf>;

  /** The id its form events start with, and the scope its pinning's events take. */
  private readonly forms: string;
  private readonly scope: string;

  constructor(
    private readonly page: Page,
    home: 'panel' | 'feed' | 'chats' = 'panel',
  ) {
    this.forms = home === 'chats' ? 'chats' : 'chat';
    this.scope = home === 'chats' ? 'chats.chat' : 'chat';
    const panel = page.getByTestId('panel');
    this.tab = panel.getByTestId('panel.tab.chat');
    this.tabDot = this.tab.getByTestId('panel.tab.chat.unread');
    this.root = home === 'panel' ? panel.getByTestId('panel.chat') : page.getByTestId(home === 'feed' ? 'project.chat' : 'chats.chat');
    this.body = this.root.getByTestId('chat.body');
    this.messages = this.root.getByTestId('chat.person');
    this.messageTexts = this.root.getByTestId('chat.person.text');
    this.standIns = this.root.locator('[data-testid="chat.person"][data-stand-in]');
    this.standInTexts = this.standIns.getByTestId('chat.person.text');
    this.names = this.root.getByTestId('chat.person.name');
    this.messageEnds = this.root.getByTestId('chat.person.end');
    this.quotes = this.root.getByTestId('chat.quote');
    this.replies = this.root.getByTestId('chat.answer');
    this.texts = this.root.getByTestId('chat.text');
    this.phantom = this.root.getByTestId('chat.phantom');
    this.cue = this.root.getByTestId('chat.cue');
    this.dots = this.cue.getByTestId('chat.cue.dots');
    this.failures = this.root.getByTestId('chat.failure');
    this.replyEnds = this.root.getByTestId('chat.answer.end');
    this.replyCopies = this.replyEnds.getByTestId('chat.answer.copy');
    this.days = this.root.getByTestId('chat.day');
    this.closed = this.root.getByTestId('chat.closed');
    this.before = this.root.getByTestId('chat.before');
    this.empty = this.root.getByTestId('chat.empty');
    this.failed = this.root.getByTestId('chat.failed');
    this.lines = this.root.getByTestId('chat').locator(':scope > *');
    this.composer = this.root.getByTestId('chat.composer');
    this.glass = this.composer.getByTestId('chat.composer.glass');
    this.box = this.composer.getByTestId('chat.composer.box');
    this.field = this.composer.getByTestId('chat.composer.field');
    this.hint = this.composer.getByTestId('chat.composer.hint');
    this.foot = this.composer.getByTestId('chat.composer.foot');
    this.runsOn = this.foot.getByTestId('chat.composer.runs-on');
    this.chips = this.field.getByTestId('chat.composer.chip');
    this.chipLabels = this.chips.getByTestId('chat.composer.chip.label');
    this.chipRemoves = this.chips.getByTestId('chat.composer.chip.remove');
    this.send = this.composer.getByTestId('chat.composer.send');
    this.stop = this.composer.getByTestId('chat.composer.stop');
    this.menuButton = this.foot.getByTestId('chat.composer.menu.button');
    this.menu = this.composer.getByTestId('chat.composer.menu');
    this.models = this.menu.getByTestId('chat.composer.menu.model.item');
    this.efforts = this.menu.getByTestId('chat.composer.menu.effort.item');
    this.archived = this.composer.getByTestId('chat.composer.archived');
    this.createReady = this.root.getByTestId('project.create-ready');
    this.createButton = this.createReady.getByTestId('project.create');
    this.createLine = this.createReady.getByTestId('project.create-ready.line');
    this.createAsk = askOf(page, 'project.create-ask');
  }

  /**
   * The field's text as Send writes it (chat-field.tsx's `textOf`): its words, a line break a
   * newline, a chip its link, a space before it but after white space or `(`, and one after it
   * unless what follows ends the link; one line break at its end dropped.
   */
  words(): Promise<string> {
    return this.field.evaluate((field) => {
      const pieces: (string | { link: string })[] = [];
      const endsLine = () => {
        const last = pieces.at(-1);
        return last === undefined || (typeof last === 'string' && last.endsWith('\n'));
      };
      const walk = (parent: Node) => {
        for (const child of Array.from(parent.childNodes)) {
          if (child instanceof Text) pieces.push(child.data.replace(/\u00a0/g, ' '));
          else if (child instanceof HTMLElement && child.dataset.link !== undefined) pieces.push({ link: child.dataset.link });
          else if (child.nodeName === 'BR') pieces.push('\n');
          else {
            if (/^(DIV|P)$/.test(child.nodeName) && !endsLine()) pieces.push('\n');
            walk(child);
          }
        }
      };
      walk(field);
      let text = '';
      pieces.forEach((piece, index) => {
        if (typeof piece === 'string') {
          text += piece;
          return;
        }
        if (text !== '' && !/[\s(]$/.test(text)) text += ' ';
        text += piece.link;
        const after = pieces
          .slice(index + 1)
          .map((each) => (typeof each === 'string' ? each : ' '))
          .join('');
        if (!/^[.,;:!?)]*(?:\s|$)/.test(after)) text += ' ';
      });
      return text.endsWith('\n') ? text.slice(0, -1) : text;
    });
  }

  /** That the field's text comes to be `words`. */
  async expectWords(words: string): Promise<void> {
    await expect.poll(() => this.words()).toBe(words);
  }

  /** Presses Create project and its question's act, done once the head is read again: the open project's. */
  async create(): Promise<void> {
    const done = waitTestEvent<FormTestEvent>(this.page, 'form', (event) => event.formId === 'project.create' && event.phase === 'success');
    await this.createButton.click();
    await this.createAsk.yes.click();
    await done;
  }

  /** The server's next answer taking the composer's `send` or `stop`, a new chat's first Send (`start`), the pick on a chat whose environment is gone (`bind`), or the chat marked seen at its end (`read`), as the browser has it. */
  acted(act: 'start' | 'send' | 'stop' | 'bind' | 'read'): Promise<FormTestEvent> {
    return waitTestEvent<FormTestEvent>(this.page, 'form', (event) => event.formId === `${this.forms}.${act}` && event.phase === 'success');
  }

  /** The server's next refusal of the composer's `send` or `stop`, of a new chat's first Send (`start`), or of the chat's mark seen (`read`), as the browser has it. */
  refused(act: 'start' | 'send' | 'stop' | 'read'): Promise<FormTestEvent> {
    return waitTestEvent<FormTestEvent>(this.page, 'form', (event) => event.formId === `${this.forms}.${act}` && event.phase === 'error');
  }

  /** The next read of the tab's list of chats, done. */
  read(): Promise<UiStateTestEvent> {
    return waitTestEvent<UiStateTestEvent>(
      this.page,
      'ui_state',
      (event) => event.scope === 'panel.chat' && event.phase === 'ready' && event.metadata?.status !== 'aborted',
    );
  }

  /** The next time the chat's stream has read its records with its view on the browser's connection, so that what is written after it comes live. */
  live(chatId: string): Promise<UiStateTestEvent> {
    return waitTestEvent<UiStateTestEvent>(
      this.page,
      'ui_state',
      (event) => event.scope === 'chat.section' && event.phase === 'ready' && event.metadata?.chat === chatId && event.metadata.live === true,
    );
  }

  /** The next change of the transcript's pinning to its end. */
  sticky(stuck: boolean): Promise<UiStateTestEvent> {
    return waitTestEvent<UiStateTestEvent>(this.page, 'ui_state', (event) => event.scope === `${this.scope}.sticky` && event.metadata?.stuck === stuck);
  }

  /**
   * How many messages of a person's the page shows, and how many of them stand from their Send with
   * no record yet, from the call on: the two at the call and after each change of either, looked at
   * at each change of the page's DOM, so that a message shown twice or gone between two looks is in
   * it; read by the answer.
   */
  async watchMessages(): Promise<() => Promise<[number, number][]>> {
    await this.page.evaluate(() => {
      const shown: [number, number][] = [];
      const look = () => {
        const messages = document.querySelectorAll('[data-testid="chat.person"]').length;
        const standIns = document.querySelectorAll('[data-testid="chat.person"][data-stand-in]').length;
        const last = shown.at(-1);
        if (last === undefined || last[0] !== messages || last[1] !== standIns) shown.push([messages, standIns]);
      };
      look();
      new MutationObserver(look).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['data-stand-in'] });
      (window as unknown as { messagesShown: [number, number][] }).messagesShown = shown;
    });
    return () => this.page.evaluate(() => (window as unknown as { messagesShown: [number, number][] }).messagesShown);
  }

  /** Where an element stands from the top of the transcript's view. */
  async top(locator: Locator): Promise<number> {
    const [box, view] = await Promise.all([locator.boundingBox(), this.body.boundingBox()]);
    return box!.y - view!.y;
  }
}
