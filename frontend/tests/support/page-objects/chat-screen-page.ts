import type { Locator, Page } from '@playwright/test';
import type { UiStateTestEvent } from '@/lib/test/test-events';
import { waitTestEvent } from '../helpers';
import { ChatPage } from './chat-page';

/**
 * The environment picker (F176), its page form or its modal by its test id: its frame, its head's
 * title, arrow back and cross, the find field, the rows of the list, the Pilot row, the row that
 * swaps to the managed ones with their count, the managed ones' heading in a search and the line of
 * no match; the folder screen, its list, its skeleton rows, its folders and its failure's line.
 */
export class EnvPickerPage {
  readonly root: Locator;
  readonly title: Locator;
  readonly back: Locator;
  readonly close: Locator;
  readonly find: Locator;
  readonly list: Locator;
  /** The environments' rows, in the list's order. */
  readonly rows: Locator;
  readonly pilot: Locator;
  readonly managed: Locator;
  readonly managedCount: Locator;
  readonly managedHead: Locator;
  readonly none: Locator;
  /** The folder screen, KubeCoder's line over its list. */
  readonly folders: Locator;
  readonly folderList: Locator;
  readonly skeleton: Locator;
  /** The folders' rows, in the list's order. */
  readonly folderRows: Locator;
  readonly failed: Locator;

  constructor(page: Page, testId: string) {
    this.root = page.getByTestId(testId);
    this.title = page.getByTestId(`${testId}.title`);
    this.back = page.getByTestId(`${testId}.back`);
    this.close = page.getByTestId(`${testId}.close`);
    this.find = page.getByTestId(`${testId}.find`);
    this.list = page.getByTestId(`${testId}.list`);
    this.rows = page.getByTestId(`${testId}.env`);
    this.pilot = page.getByTestId(`${testId}.pilot`);
    this.managed = page.getByTestId(`${testId}.managed`);
    this.managedCount = page.getByTestId(`${testId}.managed.count`);
    this.managedHead = page.getByTestId(`${testId}.managed-head`);
    this.none = page.getByTestId(`${testId}.none`);
    this.folders = page.getByTestId(`${testId}.folders`);
    this.folderList = page.getByTestId(`${testId}.folders.list`);
    this.skeleton = page.getByTestId(`${testId}.folders.skeleton`);
    this.folderRows = page.getByTestId(`${testId}.folder`);
    this.failed = page.getByTestId(`${testId}.folders.failed`);
  }

  /** The folder's row, by its full path. */
  folder(path: string): Locator {
    return this.folderRows.and(this.root.locator(`[data-folder="${path}"]`));
  }

  /** The environment's row. */
  env(envId: string): Locator {
    return this.rows.and(this.root.locator(`[data-env-id="${envId}"]`));
  }

  /** The ids of the rows listed, in their order. */
  async ids(): Promise<string[]> {
    return this.rows.evaluateAll((rows) => rows.map((row) => row.getAttribute('data-env-id')!));
  }

  /** The row highlighted by the keys where it shows: the list's, or the folder screen's over it. */
  highlighted(): Locator {
    return this.root.locator('.ep-row.hl:visible');
  }
}

/**
 * The Environments popup (F177) by its test id: its frame, its head's title, description, swap
 * button (the eye, or Back on the hidden list), help link, cross and, on a phone, its arrow back;
 * its body, the rows of its list, a row's buttons and its ⋯, the row's menu that is open, and the
 * empty default list's line and link.
 */
export class EnvPopupPage {
  readonly root: Locator;
  readonly title: Locator;
  readonly description: Locator;
  readonly swap: Locator;
  readonly help: Locator;
  readonly close: Locator;
  readonly exit: Locator;
  readonly body: Locator;
  /** The rows, in the list's order. */
  readonly rows: Locator;
  readonly empty: Locator;
  readonly emptyLink: Locator;
  /** The row's menu that is open, in the page's body. */
  readonly menu: Locator;
  /** The head's +, "Create Environment". */
  readonly plus: Locator;
  /** Create's view, in the list's place, its arrow back, its find field, its repositories in their order and its line where it has none or its read failed. */
  readonly create: Locator;
  readonly createBack: Locator;
  readonly createFind: Locator;
  readonly repos: Locator;
  readonly reposNone: Locator;
  readonly reposFailed: Locator;

  constructor(
    page: Page,
    private readonly testId: string,
  ) {
    this.root = page.getByTestId(testId);
    this.title = page.getByTestId(`${testId}.title`);
    this.description = page.getByTestId(`${testId}.description`);
    this.swap = page.getByTestId(`${testId}.swap`);
    this.help = page.getByTestId(`${testId}.help`);
    this.close = page.getByTestId(`${testId}.close`);
    this.exit = page.getByTestId(`${testId}.exit`);
    this.body = page.getByTestId(`${testId}.body`);
    this.rows = page.getByTestId(`${testId}.env`);
    this.empty = page.getByTestId(`${testId}.empty`);
    this.emptyLink = page.getByTestId(`${testId}.empty.link`);
    this.menu = page.getByTestId(`${testId}.env.menu`);
    this.plus = page.getByTestId(`${testId}.plus`);
    this.create = page.getByTestId(`${testId}.create`);
    this.createBack = page.getByTestId(`${testId}.create.back`);
    this.createFind = page.getByTestId(`${testId}.create.find`);
    this.repos = page.getByTestId(`${testId}.create.repo`);
    this.reposNone = page.getByTestId(`${testId}.create.none`);
    this.reposFailed = page.getByTestId(`${testId}.create.failed`);
  }

  /** Create's repository `repo`, `owner/Name`. */
  repo(repo: string): Locator {
    return this.repos.and(this.create.locator(`[data-repo="${repo}"]`));
  }

  /** Create's repositories listed, in their order. */
  async repoNames(): Promise<string[]> {
    return this.repos.evaluateAll((repos) => repos.map((repo) => repo.getAttribute('data-repo')!));
  }

  /** Create's repository the keys highlight. */
  highlightedRepo(): Locator {
    return this.create.locator('.ek-repo.hl');
  }

  /** The name's field in the row, while it is renamed, and KubeCoder's prompt under it. */
  renameField(envId: string): Locator {
    return this.env(envId).getByTestId(`${this.testId}.env.rename`);
  }

  renamePrompt(envId: string): Locator {
    return this.env(envId).getByTestId(`${this.testId}.env.rename.prompt`);
  }

  /** The environment's row. */
  env(envId: string): Locator {
    return this.rows.and(this.root.locator(`[data-env-id="${envId}"]`));
  }

  /** The ids of the rows listed, in their order. */
  async ids(): Promise<string[]> {
    return this.rows.evaluateAll((rows) => rows.map((row) => row.getAttribute('data-env-id')!));
  }

  /** The row's button of `verb`: `start`, `stop`, `retry` or `kill`; `more`, its ⋯. */
  button(envId: string, verb: string): Locator {
    return this.env(envId).getByTestId(`${this.testId}.env.${verb}`);
  }

  /** The row's ⋯, "More Actions…". */
  more(envId: string): Locator {
    return this.button(envId, 'more');
  }

  /** The open menu's verb `verb`: `restart`, `reset`, `delete` or `rename`. */
  menuItem(verb: string): Locator {
    return this.menu.getByTestId(`${this.testId}.env.menu.${verb}`);
  }

  /** The verbs the open menu shows, in their order. */
  async menuVerbs(): Promise<string[]> {
    return this.menu.getByRole('menuitem').evaluateAll((items) => items.filter((item) => item.getClientRects().length > 0).map((item) => item.getAttribute('data-verb')!));
  }

  /** The box of the row's buttons, collapsed while they are hidden. */
  acts(envId: string): Locator {
    return this.env(envId).locator('.ek-acts');
  }

  /** The verbs of the row's buttons, in their order, its ⋯ left out. */
  async verbs(envId: string): Promise<string[]> {
    return this.acts(envId)
      .locator('button:not(.ek-more)')
      .evaluateAll((buttons) => buttons.map((button) => button.getAttribute('data-verb')!));
  }
}

/**
 * Chat's list of chats (F178.1): its pane, its head's find field, New chat and KubeCoder's icon, on
 * a phone in the page's head over the pane, its rows in their order and a row's parts, "<n> more",
 * the line of no match and the failure's line; off a phone the divider at its right edge, which
 * sets the lists' width (F175.7).
 */
class ChatListPage {
  readonly root: Locator;
  /** On a phone, the page's head over the pane: "Chat", New chat and KubeCoder's icon. */
  readonly head: Locator;
  /** The divider at its right edge: the width in `aria-valuenow`, its bounds in `aria-valuemin` and `aria-valuemax`. */
  readonly divider: Locator;
  readonly find: Locator;
  readonly newChat: Locator;
  /** KubeCoder's icon, which opens the Environments popup. */
  readonly envs: Locator;
  /** The rows, in the list's order. */
  readonly rows: Locator;
  readonly more: Locator;
  readonly none: Locator;
  readonly failed: Locator;

  constructor(private readonly page: Page) {
    this.root = page.getByTestId('chats.list');
    this.head = page.getByTestId('chats.list.head');
    this.divider = page.getByTestId('chats.list.divider');
    this.find = page.getByTestId('chats.list.find');
    this.newChat = page.getByTestId('chats.list.new');
    this.envs = page.getByTestId('chats.list.envs');
    this.rows = page.getByTestId('chats.list.row');
    this.more = page.getByTestId('chats.list.more');
    this.none = page.getByTestId('chats.list.none');
    this.failed = page.getByTestId('chats.list.failed');
  }

  /** The chat's row. */
  row(chatId: string): Locator {
    return this.rows.and(this.root.locator(`[data-chat-id="${chatId}"]`));
  }

  /** The ids of the rows listed, in their order. */
  async ids(): Promise<string[]> {
    return this.rows.evaluateAll((rows) => rows.map((row) => row.getAttribute('data-chat-id')!));
  }

  /** The row selected, the open chat's. */
  selected(): Locator {
    return this.root.locator('[data-testid="chats.list.row"][aria-current="page"]');
  }

  /** The row's part `part`: `mark`, `title`, `unread`, `people`, `people.more`, `where` or `time`. */
  part(chatId: string, part: string): Locator {
    return this.row(chatId).getByTestId(`chats.list.row.${part}`);
  }

  /** Presses the divider at its middle and moves it `by` pixels across, rightwards the list the wider; `drop` false holds it there. */
  async drag(by: number, drop = true): Promise<void> {
    const box = (await this.divider.boundingBox())!;
    const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
    await this.page.mouse.move(x, y);
    await this.page.mouse.down();
    await this.page.mouse.move(x + by, y, { steps: 4 });
    if (drop) await this.page.mouse.up();
  }

  /** The list's width as drawn. */
  async width(): Promise<number> {
    return (await this.root.boundingBox())!.width;
  }
}

/** The widest window that is a phone's on a desktop's screen (`use-phone.ts`). */
const PHONE_WIDTH = 743;

/**
 * The Chat screen (F175), opened as a person opens it: Chat's list, whose head holds New chat and
 * KubeCoder's icon, off a phone beside the conversation and on one a page of the home; the
 * conversation's head, "New chat" over the line a pick puts under it and that line's parts, or an
 * open chat's title over its line, and on a phone its arrow back and an open chat's status mark
 * before its title; the picker's page form in its column, the modal New chat opens, and the
 * Environments popup KubeCoder's icon opens; an open chat's transcript in its column, in the project
 * chat's forms, or a new chat's, and its composer (`chat`); the bar over the composer of a chat
 * whose environment is gone, its button and its line, and the picker its button opens.
 */
export class ChatScreenPage {
  readonly root: Locator;
  readonly head: Locator;
  readonly title: Locator;
  readonly line: Locator;
  /** The line's parts once a pick put them there: the environment, the folder, or Pilot. */
  readonly lineEnv: Locator;
  readonly lineFolder: Locator;
  readonly linePilot: Locator;
  readonly back: Locator;
  /** On a phone, the open chat's status mark before its title. */
  readonly mark: Locator;
  readonly list: ChatListPage;
  readonly conversation: Locator;
  /** The picker's page form. */
  readonly picker: EnvPickerPage;
  /** The picker's modal, New chat's. */
  readonly modal: EnvPickerPage;
  readonly popup: EnvPopupPage;
  /** The column: the open chat's transcript, or a new chat's, and its composer. */
  readonly chat: ChatPage;
  /** The bar of a chat whose environment is gone, its "Pick an environment" and its line, and the picker it opens. */
  readonly gone: Locator;
  readonly gonePick: Locator;
  readonly goneLine: Locator;
  readonly gonePicker: EnvPickerPage;

  constructor(private readonly page: Page) {
    this.root = page.getByTestId('chats');
    this.head = page.getByTestId('chats.head');
    this.title = page.getByTestId('chats.title');
    this.line = page.getByTestId('chats.line');
    this.lineEnv = page.getByTestId('chats.line.env');
    this.lineFolder = page.getByTestId('chats.line.folder');
    this.linePilot = page.getByTestId('chats.line.pilot');
    this.back = page.getByTestId('chats.back');
    this.mark = page.getByTestId('chats.mark');
    this.list = new ChatListPage(page);
    this.conversation = page.getByTestId('chats.conversation');
    this.picker = new EnvPickerPage(page, 'chats.picker');
    this.modal = new EnvPickerPage(page, 'chats.new.picker');
    this.popup = new EnvPopupPage(page, 'chats.envs.popup');
    this.chat = new ChatPage(page, 'chats');
    this.gone = page.getByTestId('chats.gone');
    this.gonePick = page.getByTestId('chats.gone.pick');
    this.goneLine = page.getByTestId('chats.gone.line');
    this.gonePicker = new EnvPickerPage(page, 'chats.gone.picker');
  }

  /** The next time the open chat's transcript has read its records with its view on the browser's connection, so that what is written after it comes live. */
  live(chatId: string): Promise<UiStateTestEvent> {
    return waitTestEvent<UiStateTestEvent>(
      this.page,
      'ui_state',
      (event) => event.scope === 'chats.chat' && event.phase === 'ready' && event.metadata?.chat === chatId && event.metadata.live === true,
    );
  }

  /** The window regains the focus, as the browser tells the page. */
  async refocus(): Promise<void> {
    await this.page.evaluate(() => document.dispatchEvent(new Event('visibilitychange', { bubbles: true })));
  }

  /**
   * Opens Chat as a person does, by its tab from the app's bare address, which enters where `#chat/`
   * does: off a phone the top bar's, a new chat's page in a browser that has opened none; on a phone
   * the home's, Chat's list.
   */
  async open(): Promise<void> {
    await this.page.goto('/');
    if (this.page.viewportSize()!.width <= PHONE_WIDTH) await this.page.getByTestId('home.tabs').getByTestId('home.tabs.chat').click();
    else await this.page.getByTestId('shell.screens.chat').click();
    await this.root.waitFor();
  }
}
