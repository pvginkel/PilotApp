import type { Locator, Page } from '@playwright/test';
import type { UiStateTestEvent } from '@/lib/test/test-events';
import { askOf } from '../ask';
import { waitTestEvent } from '../helpers';
import { topUnder } from '../landing';
import { projectAddress } from '../projects';

/**
 * A project's timeline (F8): its rows, the opening, its items open and as done lines, their title
 * a link to what is behind them and Open, Undo and Discuss under the mouse (F13.8), a done work
 * item's Debrief (F26.6), an open item's
 * block (F31) or a confirmation's card (F22), *In the chat* in a block's head
 * and a done line (F42.3), an inline document's blocks,
 * segments and *Send answers* with its dialog (F24.1, F33, F32.5), a larger document's or a
 * review's card (F24.2, F25), a registered document's read awaited or failed and that Pilot asked
 * its writer (F85.1, F86.8), a section
 * Pilot settled as its line (F31.5), an item's attachments
 * and a done line's indicator of them (F17.5, F13.6), Pilot's dots (F35), the
 * urgent banner with its "+<n>" and the "N open above" chip
 * (F10.2, F11), a finished timeline's end (F5.3) with the archive question under it (F5.6), a new
 * project's ready box at its foot (F48.3), and where it stands scrolled; opened at its
 * project's address or at an item's or a block's under it (F97). A work item open shows its env
 * chip, its running time, Session log's and Stop's icons in its head, its one line — the working
 * cue and the latest step — and the row under it, with the progress button and its popover and
 * Resume and Close or Retry, Stop and Close asking in the app's one question (F26, F26.8, F67,
 * F67.1, F145.2, F145.3). A wait open shows its request's
 * button, what it waits on — a card wait's cards and states and since when, a timed wait's due
 * time — and its firings; done, the note Pilot closed it with, and on a phone the menu its line
 * opens (F27, F13.9). A debrief's notice open shows the work items it carries, each with its
 * stage's time, Pilot's lines, and under Details each work item's head, its debrief, Full debrief
 * and Session log (F26.13). Pilot's job on an item stands in its line or its
 * head (F59.1). A conversation with Pilot stands among them, its box while open and its line once
 * closed (F150.24).
 */
export class TimelinePage {
  readonly root: Locator;
  /** The dividers, the opening, the items and the conversations, in their order. */
  readonly rows: Locator;
  readonly items: Locator;
  readonly opening: Locator;
  readonly openingWho: Locator;
  readonly openingWords: Locator;
  /** The opening's attachments' chips. */
  readonly openingAttachments: Locator;
  /** The urgent banners drawn: one at most. */
  readonly banners: Locator;
  /** The banner's "+<n>", the other urgent items it stands for. */
  readonly bannerMore: Locator;
  readonly openAbove: Locator;
  readonly finishedEnd: Locator;
  readonly finishedTime: Locator;
  /** The ready box at the foot of a new project's timeline while Create's pause holds its work, with its Resume (F48.3). */
  readonly ready: { root: Locator; resume: Locator; line: Locator };
  /** *Send answers*' dialog over unanswered recommended blocks. */
  readonly sendDialog: { root: Locator; lines: Locator; note: Locator; cancel: Locator; confirm: Locator };

  constructor(private readonly page: Page) {
    this.root = page.getByTestId('timeline');
    this.rows = this.root.locator('.feed-inner > *');
    this.items = this.root.getByTestId('timeline.item');
    this.opening = this.root.getByTestId('timeline.opening');
    this.openingWho = this.opening.getByTestId('timeline.opening.who');
    this.openingWords = this.opening.getByTestId('timeline.opening.words');
    this.openingAttachments = this.opening.getByTestId('timeline.attachment');
    this.banners = this.root.getByTestId('timeline.banner');
    this.bannerMore = this.banners.getByTestId('timeline.banner.more');
    this.openAbove = this.root.getByTestId('timeline.open-above');
    this.finishedEnd = this.root.getByTestId('timeline.divider.finished');
    this.finishedTime = this.root.getByTestId('timeline.divider.finished.time');
    const ready = this.root.getByTestId('timeline.ready');
    this.ready = { root: ready, resume: ready.getByTestId('timeline.ready.resume'), line: ready.getByTestId('timeline.ready.line') };
    const dialog = page.getByTestId('timeline.send-dialog');
    this.sendDialog = {
      root: dialog,
      lines: dialog.getByTestId('timeline.send-dialog.line'),
      note: dialog.getByTestId('timeline.send-dialog.note'),
      cancel: dialog.getByTestId('timeline.send-dialog.cancel'),
      confirm: dialog.getByTestId('timeline.send-dialog.confirm'),
    };
  }

  /**
   * Opens a project at its own address, once its timeline is read and drawn: not at the ready
   * StrictMode's first unmount reports, marked aborted.
   */
  async open(id: string): Promise<void> {
    await this.goto(projectAddress(id));
  }

  /** Opens the project at an item's address, or a block's under it, once its timeline is read and drawn. */
  async openAt(id: string, itemId: string, blockId?: string): Promise<void> {
    await this.goto(addressOf(id, itemId, blockId));
  }

  /** Opens an address of the page's, a link's among them, once its project's timeline is read and drawn. */
  async openAtPath(path: string): Promise<void> {
    await this.goto(path);
  }

  private async goto(path: string): Promise<void> {
    const read = waitTestEvent<UiStateTestEvent>(
      this.page,
      'ui_state',
      (event) => event.scope === 'project.timeline' && event.phase === 'ready' && event.metadata?.status !== 'aborted',
    );
    await this.page.goto(path);
    await read;
  }

  /** The item `id`, open or as its done line, and what it shows. */
  item(id: string) {
    const root = this.root.locator(`[data-testid="timeline.item"][data-item-id="${id}"]`);
    return {
      root,
      head: root.getByTestId('timeline.item.head'),
      /**
       * The head's link icon and Discuss, the pair, quoting the item (F187.1, F39.1); off a phone
       * they show on the item's hover or keyboard focus, taking no room until then (F187.2).
       */
      link: root.getByTestId('timeline.item.link'),
      discuss: root.getByTestId('timeline.item.discuss'),
      /** The head's copy of an action's prose; `data-copy-state` says once it is copied. */
      copy: root.getByTestId('timeline.item.copy'),
      /** The copy of each code block in the item's prose. */
      codeCopies: root.getByTestId('prose.code.copy'),
      /** The kind in an open item's head: on the timeline the button that folds it (F12.3). */
      kind: root.getByTestId('timeline.item.kind'),
      /** What an open item holds under its box, inert while it is folded; the box, `root`, says so in `data-folded`. */
      fold: root.getByTestId('timeline.item.fold'),
      time: root.getByTestId('timeline.item.time'),
      urgent: root.getByTestId('timeline.item.urgent'),
      why: root.getByTestId('timeline.item.why'),
      /** A confirmation card's auto pilot mark (F4.4). */
      autopilotMark: root.getByTestId('timeline.item.autopilot-mark'),
      forUser: root.getByTestId('timeline.item.for'),
      title: root.getByTestId('timeline.item.title'),
      text: root.getByTestId('timeline.item.text'),
      read: root.getByTestId('timeline.item.read'),
      line: root.getByTestId('timeline.line'),
      lineKind: root.getByTestId('timeline.line.kind'),
      /** A done line's title, or that of an item Pilot is working on, the link to what is behind it where something is. */
      lineTitle: root.getByTestId('timeline.line.title'),
      lineTime: root.getByTestId('timeline.line.time'),
      said: root.getByTestId('timeline.line.said'),
      note: root.getByTestId('timeline.line.note'),
      /** A line's Undo, Open, link icon and Discuss; they show off a phone only while the mouse is on its `line` or the focus in it (F13.8). */
      undo: root.getByTestId('timeline.line.undo'),
      open: root.getByTestId('timeline.line.open'),
      lineLink: root.getByTestId('timeline.line.link'),
      lineDiscuss: root.getByTestId('timeline.line.discuss'),
      /** A done work item's Close among the line's actions while its run waits on its documents; its question is `work.closeAsk`. */
      lineClose: root.getByTestId('timeline.line.close'),
      /** A done work item's Debrief, shown always where its stage session gave a debrief (F26.6). */
      debrief: root.getByTestId('timeline.line.debrief'),
      /**
       * The menu a tap opens on a phone on a line with nothing behind it, a done wait's or that of an
       * item Pilot is working on before its read: its row of Pilot's job on it, *Copy link* and
       * its Discuss (F13.9, F187.2).
       */
      lineMenu: root.getByTestId('timeline.line.menu'),
      lineMenuJob: root.getByTestId('timeline.line.menu.job'),
      lineMenuLink: root.getByTestId('timeline.line.menu.link'),
      lineMenuDiscuss: root.getByTestId('timeline.line.menu.discuss'),
      /** What Pilot does on an item that is Pilot's, its line's button, and its pulsing dot (F13.7). */
      pilots: {
        root: root.getByTestId('timeline.line.pilots'),
        pulse: root.getByTestId('timeline.line.pilots.pulse'),
      },
      /**
       * Pilot's job on the item (F59.1), in its line or its head: the button in whichever form it
       * stands, `data-form` `running`, `failed`, `stopped` or `ended` and `data-state` the job's
       * session's; its dot while it is under way, and its Retry once it failed or stopped, with its
       * question, the app's one question under it: its act Retry and Cancel. A done
       * line's ended mark shows off a phone only while the mouse is on its `line` or the focus in it.
       */
      job: {
        root: root.getByTestId('timeline.job'),
        pulse: root.getByTestId('timeline.job.pulse'),
        retry: root.getByTestId('timeline.job.retry'),
        retryAsk: askOf(this.page, 'timeline.job.retry-ask'),
      },
      /** *In the chat* after a one-ask item's answer given in the chat. */
      lineInChat: root.getByTestId('timeline.line.in-chat'),
      /** The attachments' chips, and each by its attachment's id. */
      attachments: root.getByTestId('timeline.attachment'),
      attachment: (attachmentId: string) => root.locator(`[data-testid="timeline.attachment"][data-attachment-id="${attachmentId}"]`),
      /** A done line's indicator: the one attachment, or the menu of several and its items. */
      lineAttachment: root.getByTestId('timeline.line.attachment'),
      lineAttachments: root.getByTestId('timeline.line.attachments'),
      lineAttachmentsMenu: root.getByTestId('timeline.line.attachments.menu'),
      lineAttachmentItems: root.getByTestId('timeline.line.attachments.item'),
      block: blockParts(this.page, root.getByTestId('timeline.block')),
      confirm: this.confirm(root),
      /** The archive question's two buttons, which choose, and its Send (F5.6). */
      archiveQuestion: {
        archive: root.getByTestId('timeline.archive-question.archive'),
        keep: root.getByTestId('timeline.archive-question.keep'),
        send: root.getByTestId('timeline.archive-question.send'),
      },
      edited: root.getByTestId('timeline.item.edited'),
      editedTime: root.getByTestId('timeline.item.edited.time'),
      unsent: root.getByTestId('timeline.item.unsent'),
      /**
       * "Pilot asked the writer" in a one-ask item's or a confirmation's head, whose head is its
       * block's: a button to the questions and the reply (F52.2).
       */
      writerAsked: root.getByTestId('timeline.item.writer-asked'),
      writing: root.getByTestId('timeline.writing'),
      document: root.getByTestId('timeline.item.document'),
      /** Pilot's note on the document as a whole, at an inline document's top (F168.5): its triangle and its text. */
      pilotsNote: documentNoteParts(root),
      /** Pilot's alert for what the document's Send starts, at an inline document's top (F168.6). */
      alert: alertParts(root),
      blocks: root.getByTestId('timeline.block'),
      /** A document's block by its id. */
      blockAt: (blockId: string) => blockParts(this.page, root.locator(`[data-testid="timeline.block"][data-block-id="${blockId}"]`)),
      segments: root.getByTestId('timeline.segment'),
      segment: (blockId: string) => root.locator(`[data-testid="timeline.segment"][data-segment="${blockId}"]`),
      /** The lists of settled sections' lines, each line by its block's id, and an opened one's head. */
      settled: root.getByTestId('timeline.settled'),
      settledLines: root.getByTestId('timeline.settled.line'),
      settledLine: (blockId: string) => settledParts(root, blockId),
      settledHead: (blockId: string) => settledHeadParts(root, blockId),
      send: root.getByTestId('timeline.item.send'),
      work: {
        /** The env chip, its name; on a phone its icon's button and the popover it opens with the name. */
        environment: root.getByTestId('timeline.work.environment'),
        environmentIcon: root.getByTestId('timeline.work.environment.icon'),
        environmentPopover: root.getByTestId('timeline.work.environment.popover'),
        /** The head's pulse while its run is under way, and the running time beside it once the run began. */
        live: root.getByTestId('timeline.work.live'),
        running: root.getByTestId('timeline.work.running'),
        /** The badge of the time it still takes, alone after its running time, and the figures it opens (F156.8, F156.13). */
        eta: root.getByTestId('timeline.work.eta'),
        etaPop: etaPopParts(root, 'timeline.work.eta'),
        /** Its one line: the working cue, its dancing dots, never drawn here, and a sub-agent's description after it. */
        line: root.getByTestId('timeline.work.line'),
        cue: root.getByTestId('timeline.work.line').getByTestId('chat.cue'),
        dots: root.getByTestId('timeline.work.line').getByTestId('chat.cue.dots'),
        detail: root.getByTestId('timeline.work.detail'),
        /** Session log's and Stop's icons, in the head. */
        sessionLog: root.getByTestId('timeline.work.session-log'),
        stop: root.getByTestId('timeline.work.stop'),
        /** The row under the line, and Resume in it. */
        row: root.getByTestId('timeline.work.row'),
        /** The progress button, its donut and its name, and the popover listing the steps. */
        progress: root.getByTestId('timeline.work.progress'),
        progressRing: root.getByTestId('timeline.work.progress.ring'),
        progressName: root.getByTestId('timeline.work.progress.name'),
        steps: {
          root: root.getByTestId('timeline.work.steps'),
          /** Its body, which scrolls. */
          body: root.getByTestId('timeline.work.steps.body'),
          heading: root.getByTestId('timeline.work.steps.heading'),
          items: root.getByTestId('timeline.work.steps.step'),
          /** The whys under the steps' labels, in the steps' order. */
          whys: root.getByTestId('timeline.work.steps.step.why'),
        },
        resume: root.getByTestId('timeline.work.resume'),
        /** A job's Retry, once it stopped or failed, and its question under it: its act Retry and Cancel. */
        retry: root.getByTestId('timeline.work.retry'),
        retryAsk: askOf(this.page, 'timeline.work.retry-ask'),
        /** Stop's question, the app's one question under Stop's icon: its act Stop and Cancel. */
        stopAsk: askOf(this.page, 'timeline.work.stop-ask'),
        /** Close, beside Resume on a stopped or failed item, and its question under it, or under a done line's Close: its act Close for good and Cancel. */
        close: root.getByTestId('timeline.work.close'),
        closeAsk: askOf(this.page, 'timeline.work.close-ask'),
        /** The reason Pilot closed it for good with, under its done line's title. */
        closeNote: root.getByTestId('timeline.line.close-note'),
      },
      wait: {
        /** The head's one button, *Check now* or *Skip wait* (F27.3). */
        request: root.getByTestId('timeline.wait.request'),
        /** A card wait's cards and states, each card on its own, and the states. */
        on: root.getByTestId('timeline.wait.on'),
        cards: root.getByTestId('timeline.wait.card'),
        states: root.getByTestId('timeline.wait.states'),
        since: root.getByTestId('timeline.wait.since'),
        /** A timed wait's due time from now, and what Pilot did once it fired. */
        due: root.getByTestId('timeline.wait.due'),
        /** Its firings' lines, a timed wait's due time's not among them. */
        firings: root.getByTestId('timeline.wait.firing'),
        /** The note Pilot closed it with, under its done line's title. */
        note: root.getByTestId('timeline.line.wait-note'),
      },
      /**
       * A debrief's notice open (F26.13): the lines of the work items it carries, in their order,
       * and each by its id, its title and the time its stage took; Pilot's lines; Details; and,
       * under it once open, the work items' parts, in their order, and each by its id.
       */
      stages: root.getByTestId('timeline.debrief.stage'),
      stage: (workId: string) => stageParts(root, workId),
      notable: root.getByTestId('timeline.debrief.notable'),
      debriefDetails: root.getByTestId('timeline.debrief.details'),
      debriefs: root.getByTestId('timeline.debrief'),
      carried: (workId: string) => carriedParts(root, workId),
      card: {
        root: root.getByTestId('timeline.item.card'),
        summary: root.getByTestId('timeline.item.summary'),
        counts: root.getByTestId('timeline.item.count'),
        /** The auto pilot chip beside the counts (F4.4). */
        autopilotChip: root.getByTestId('timeline.item.autopilot-chip'),
        readTime: root.getByTestId('timeline.item.read-time'),
        /** A registered document's *Did not load* after its read failed. */
        didNotLoad: root.getByTestId('timeline.item.did-not-load'),
        open: root.getByTestId('timeline.item.open'),
        reviewed: root.getByTestId('timeline.item.reviewed'),
      },
    };
  }

  /**
   * The conversation `id` (F150.24): open, its box, its head with the icon and "Conversation", the
   * environment's chip, a work item's, with its icon and popover, and the session, the pulse and the
   * running time while Pilot answers, Stop, and its title, the link to its transcript; closed, its line, its icon, its title, Open under the
   * mouse and the time it closed.
   */
  conversation(id: string) {
    const root = this.root.locator(`[data-testid="timeline.conversation"][data-conversation-id="${id}"]`);
    return {
      root,
      head: root.getByTestId('timeline.conversation.head'),
      kind: root.getByTestId('timeline.conversation.kind'),
      environment: root.getByTestId('timeline.conversation.environment'),
      environmentIcon: root.getByTestId('timeline.conversation.environment.icon'),
      environmentPopover: root.getByTestId('timeline.conversation.environment.popover'),
      session: root.getByTestId('timeline.conversation.session'),
      live: root.getByTestId('timeline.conversation.live'),
      running: root.getByTestId('timeline.conversation.running'),
      stop: root.getByTestId('timeline.conversation.stop'),
      title: root.getByTestId('timeline.conversation.title'),
      line: root.getByTestId('timeline.conversation.line'),
      lineKind: root.getByTestId('timeline.conversation.line.kind'),
      lineTitle: root.getByTestId('timeline.conversation.line.title'),
      open: root.getByTestId('timeline.conversation.line.open'),
      lineTime: root.getByTestId('timeline.conversation.line.time'),
    };
  }

  /** An open confirmation's card: its proposal, Yes and No in its block, the block's Send (F32.3), No's console, Details. */
  private confirm(item: Locator) {
    return {
      proposal: item.getByTestId('timeline.confirm.proposal'),
      yes: item.getByTestId('timeline.confirm.yes'),
      no: item.getByTestId('timeline.confirm.no'),
      answerSend: item.getByTestId('timeline.block.send'),
      console: item.getByTestId('timeline.confirm.console'),
      field: item.getByTestId('timeline.confirm.console.field'),
      send: item.getByTestId('timeline.confirm.console.send'),
      cancel: item.getByTestId('timeline.confirm.console.cancel'),
      details: item.getByTestId('timeline.confirm.details'),
      prose: item.getByTestId('timeline.confirm.prose'),
    };
  }

  /** The banner pinned for the urgent item `id`. */
  banner(id: string): Locator {
    return this.root.locator(`[data-testid="timeline.banner"][data-item-id="${id}"]`);
  }

  /** The items the banners drawn point at: the one banner's, or none. */
  async bannerItems(): Promise<string[]> {
    return this.banners.evaluateAll((banners) => banners.map((banner) => banner.getAttribute('data-item-id') ?? ''));
  }

  /** Each row as its test id and its text, in order. */
  async rowsRead(): Promise<[string, string][]> {
    return this.rows.evaluateAll((rows) =>
      rows.map((row) => [row.getAttribute('data-testid') ?? '', (row as HTMLElement).innerText.trim()] as [string, string]),
    );
  }

  /** How far the timeline stands from its end, in pixels. */
  async fromEnd(): Promise<number> {
    return this.root.evaluate((feed) => feed.scrollHeight - feed.scrollTop - feed.clientHeight);
  }

  async scrollTop(): Promise<number> {
    return this.root.evaluate((feed) => feed.scrollTop);
  }

  /** How far under the timeline's top a part of it stands, in whole pixels. */
  async topOf(part: Locator): Promise<number> {
    return topUnder(this.root, part);
  }

  /** Scrolls the timeline to its top, as the reader does. */
  async scrollToTop(): Promise<void> {
    await this.root.evaluate((feed) => feed.scrollTo({ top: 0 }));
  }

  /** The window comes back into focus, which reads the timeline again. */
  async refocus(): Promise<void> {
    await this.page.evaluate(() => document.dispatchEvent(new Event('visibilitychange', { bubbles: true })));
  }
}

/**
 * The dots of an item's head that end a row: each with nothing of the part after it on its row,
 * to its right.
 */
export function dotsEndingARow(head: Locator): Promise<number> {
  return head.locator('.sep').evaluateAll(
    (dots) =>
      dots.filter((dot) => {
        const after = document.createRange();
        after.selectNodeContents(dot.nextElementSibling!);
        const [at, part] = [dot.getBoundingClientRect(), after.getClientRects()[0]];
        return !(part.left >= at.right && part.top < at.bottom && part.bottom > at.top);
      }).length,
  );
}

/** An attachment's address under its item's (F28.5). */
export function attachmentAddress(projectId: string, itemId: string, attachmentId: string): string {
  return `${projectAddress(projectId)}/items/${itemId}/attachments/${attachmentId}`;
}

/** An item's address under its project's, or a block's under the item's (F97). */
export function addressOf(projectId: string, itemId: string, blockId?: string): string {
  return `${projectAddress(projectId)}/items/${itemId}${blockId === undefined ? '' : `/blocks/${blockId}`}`;
}

/** A work item's line at the top of the debrief's notice that carries it, by its id (F26.13): its title and the time its stage took (F26.17). */
function stageParts(within: Locator, workId: string) {
  const root = within.locator(`[data-testid="timeline.debrief.stage"][data-item-id="${workId}"]`);
  return {
    root,
    title: root.getByTestId('timeline.debrief.stage.title'),
    time: root.getByTestId('timeline.debrief.stage.time'),
  };
}

/**
 * A work item's part under a debrief's notice's Details, by its id (F26.13): its head's title and
 * the time its turn ended, its debrief, and Full debrief and Session log under it.
 */
function carriedParts(within: Locator, workId: string) {
  const root = within.locator(`[data-testid="timeline.debrief"][data-item-id="${workId}"]`);
  return {
    root,
    title: root.getByTestId('timeline.debrief.title'),
    ended: root.getByTestId('timeline.debrief.ended'),
    text: root.getByTestId('timeline.debrief.text'),
    full: root.getByTestId('timeline.debrief.full'),
    sessionLog: root.getByTestId('timeline.debrief.session-log'),
  };
}

/**
 * The figures an ETA badge opens (F156.13) within `within`, by the badge's test id: the pop, a red
 * badge's sentence, the work item's title over a project's head's at rest, the table, its row per
 * running step and the run's, and the line under the table per running step.
 */
export function etaPopParts(within: Locator | Page, testId: string) {
  return {
    root: within.getByTestId(`${testId}.pop`),
    says: within.getByTestId(`${testId}.says`),
    title: within.getByTestId(`${testId}.title`),
    table: within.getByTestId(`${testId}.figures`),
    steps: within.getByTestId(`${testId}.figures.step`),
    run: within.getByTestId(`${testId}.figures.run`),
    red: within.getByTestId(`${testId}.figures.red`),
  };
}

/** Pilot's note on a document as a whole (F168.5) within `within`: its triangle and its text. */
export function documentNoteParts(within: Locator) {
  const root = within.getByTestId('timeline.item.pilots-note');
  return { root, mark: root.getByTestId('timeline.item.pilots-note.mark'), text: root.getByTestId('timeline.item.pilots-note.text') };
}

/**
 * Pilot's alert on a document (F168.6) within `within`: its text, its button to the ask to answer
 * first, and on a phone its chevron; `data-open` on its root says whether a phone shows it whole.
 */
export function alertParts(within: Locator) {
  const root = within.getByTestId('timeline.item.send-alert');
  return {
    root,
    text: root.locator('.da-text'),
    go: root.getByTestId('timeline.item.send-alert.go'),
    toggle: root.getByTestId('timeline.item.send-alert.toggle'),
  };
}

/**
 * A settled section's line (F31.5), by its block's id: Pilot's mark, the heading's words, the
 * answer, the note; beside it the link icon and Discuss, quoting the block (F187.1).
 */
export function settledParts(within: Locator, blockId: string) {
  const line = `[data-testid="timeline.settled.line"][data-section="${blockId}"]`;
  const root = within.locator(line);
  const row = within.locator('li.settled-row', { has: within.page().locator(line) });
  return {
    root,
    row,
    link: row.getByTestId('timeline.settled.link'),
    discuss: row.getByTestId('timeline.settled.discuss'),
    avatar: root.locator('.avatar'),
    heading: root.getByTestId('timeline.settled.heading'),
    answer: root.getByTestId('timeline.settled.answer'),
    note: root.getByTestId('timeline.settled.note'),
  };
}

/** An opened settled section's head, by its block's id: Pilot's mark and the heading's words, which fold it back. */
export function settledHeadParts(within: Locator, blockId: string) {
  const root = within.locator(`[data-testid="timeline.settled.head"][data-section="${blockId}"]`);
  return { root, avatar: root.locator('.avatar'), heading: root.getByTestId('timeline.settled.heading') };
}

/**
 * An open item's block, its head, its answer; a decision's options, a question's field and Send,
 * an action's paste-back, Done and its options as buttons, and Pilot's claim on it, or the mark of
 * Pilot's work that left it undone; Other and its console; a confirmation block's proposal, Yes
 * and No, and No's console; a block Pilot's work holds as its section's line (F31.7); Pilot's note
 * inside it (F168.1). `answerSend`
 * is the block's own Send, a question's and a one-ask item's (F32.3); `send` and `noSend` are a
 * console's, which a one-ask item's console has none of.
 */
export function blockParts(page: Page, root: Locator) {
  return {
    root,
    head: root.getByTestId('timeline.block.head'),
    /** The head's link icon and Discuss, quoting the block (F187.1); off a phone on the block's hover or focus (F187.2). */
    link: root.getByTestId('timeline.block.link'),
    discuss: root.getByTestId('timeline.block.discuss'),
    kind: root.getByTestId('timeline.block.kind'),
    /** A confirmation block's auto pilot mark (F4.4). */
    autopilotMark: root.getByTestId('timeline.block.autopilot-mark'),
    /**
     * "Pilot asked the writer", in the head of a block Pilot asked a registered document's writer
     * about: a button to the questions and the reply (F52.2).
     */
    writerAsked: root.getByTestId('timeline.block.writer-asked'),
    /** An action Pilot claimed: "Pilot does it", its note, and the work item that does it (F21.6). */
    claim: root.getByTestId('timeline.block.claim'),
    claimWork: root.getByTestId('timeline.block.claim.work'),
    /** "Pilot's work left it undone", in the head of a claimed action Pilot's work handed back (F21.6). */
    undone: root.getByTestId('timeline.block.undone'),
    /**
     * A held block's line: the heading, what Pilot does going to the work item, its pulse, the
     * chevron, and the section opened under it.
     */
    held: {
      line: root.getByTestId('timeline.block.held'),
      heading: root.getByTestId('timeline.block.held.heading'),
      pilots: root.getByTestId('timeline.block.held.pilots'),
      pulse: root.getByTestId('timeline.block.held.pilots.pulse'),
      toggle: root.getByTestId('timeline.block.held.toggle'),
      body: root.getByTestId('timeline.block.held.body'),
    },
    /**
     * Pilot's note inside the block (F168.1): its triangle, its text, the answer it suggests and the
     * note beside it, and the button that takes them (F168.2); the block answered, its line, which
     * its chevron opens (F168.3).
     */
    pilotsNote: {
      root: root.getByTestId('timeline.block.pilots-note'),
      mark: root.getByTestId('timeline.block.pilots-note.mark'),
      text: root.getByTestId('timeline.block.pilots-note.text'),
      answer: root.getByTestId('timeline.block.pilots-note.answer'),
      note: root.getByTestId('timeline.block.pilots-note.note'),
      line: root.getByTestId('timeline.block.pilots-note.line'),
      toggle: root.getByTestId('timeline.block.pilots-note.toggle'),
      take: root.getByTestId('timeline.block.pilots-note.take'),
      /** The work it offers on an action, and the button that starts it (F168.7). */
      offer: root.getByTestId('timeline.block.pilots-note.offer'),
      start: root.getByTestId('timeline.block.pilots-note.start'),
    },
    toggle: root.getByTestId('timeline.block.toggle'),
    answered: root.getByTestId('timeline.block.answered'),
    /** *In the chat*, on an answer given in the chat. */
    inChat: root.getByTestId('timeline.block.in-chat'),
    who: root.getByTestId('timeline.block.who'),
    time: root.getByTestId('timeline.block.time'),
    deferred: root.getByTestId('timeline.block.deferred'),
    note: root.getByTestId('timeline.block.note'),
    said: root.getByTestId('timeline.block.said'),
    answerField: root.getByTestId('timeline.block.field'),
    answerSend: root.getByTestId('timeline.block.send'),
    /** A one-ask decision's or question's note, which its Send carries, once Pilot's note taken puts one there. */
    noteField: root.getByTestId('timeline.block.note-field'),
    paste: root.getByTestId('timeline.block.paste'),
    done: root.getByTestId('timeline.block.done'),
    acts: root.getByTestId('timeline.block.act'),
    act: (label: string) => root.getByTestId('timeline.block.act').filter({ hasText: label }),
    options: root.getByTestId('timeline.block.option'),
    option: (label: string) => root.getByTestId('timeline.block.option').filter({ has: page.locator('.label', { hasText: label }) }),
    other: root.getByTestId('timeline.block.other'),
    console: root.getByTestId('timeline.block.console'),
    field: root.getByTestId('timeline.block.console.field'),
    send: root.getByTestId('timeline.block.console.send'),
    cancel: root.getByTestId('timeline.block.console.cancel'),
    proposal: root.getByTestId('timeline.confirm.proposal'),
    yes: root.getByTestId('timeline.confirm.yes'),
    no: root.getByTestId('timeline.confirm.no'),
    noField: root.getByTestId('timeline.confirm.console.field'),
    noSend: root.getByTestId('timeline.confirm.console.send'),
  };
}
