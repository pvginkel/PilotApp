/**
 * A project's chats for a spec (F38, F40). The suite's backends start every chat's session in the
 * store, which `recordStore()` puts on each backend before its first test, as on a switched stage:
 * running and exempt in its fake controller, and the store its record names. `ready()` has its tree
 * hold the store repo, every chat session's cwd, and the project's folder, which the fake requires
 * of a boxed create (TD §4.2). A store's update
 * (store-update.ts) resets the store, clearing its tree: `ready()` puts back what it holds. A message is sent as a
 * person sends it (POST /api/projects/ui/projects/<id>/chat/messages): by the signed-in person, or by another
 * person on a connection of their own (`other()`); or through the composer, after `opening()`, a
 * new project's first message after `openingNew()`. A
 * chat's start creates its headless session in the store, `claude-<n>` in the order the backend
 * creates them there; `start()` and `opening()` name it, and the spec plays its turns through
 * `controller` once it is working. While a turn is in flight, `answer()` records a person's answer
 * to a block as the chat's brain records it (POST /api/projects/testing/projects/<id>/chat/answers), the
 * place *In the chat* goes to, and `finish()` finishes the project as the chat's brain does (POST
 * /api/projects/testing/projects/<id>/chat/finish). The pre-ruling pass a worker's run's end places runs in the
 * store
 * too: `passing()` ends it, and `pass()` holds it running until the spec ends it.
 */

import { randomUUID } from 'node:crypto';
import { expect, type APIRequestContext, type Page, type PlaywrightWorkerArgs } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import type { Controller } from './controller';
import { slugOf } from './projects';

type Sent = components['schemas']['ChatTurnSchema.f9d9b43'];
type StandaloneChat = components['schemas']['StandaloneChatSchema.10cbd67'];
type FirstSend = components['schemas']['StandaloneChatSendRequestSchema.10cbd67'];
type ChatList = components['schemas']['ChatListSchema.f9d9b43'];
type Timeline = components['schemas']['TimelineSchema.1fdd8ae'];

/** Invented: the store's environment, where every chat's session runs, in the backend's fake. */
const STORE_ENVIRONMENT = 'playwright-store';
/** Invented: the repository the store's environment is made from, in the backend's fake. */
const STORE_REPOSITORY = 'example/PilotProjects';

/** The states of a job's session in which the server goes on with it. */
const IN_FLIGHT = ['held', 'starting', 'running'];

/** The store repo's root, every chat session's cwd (backend/app/services/session_scope.py). */
const STORE_REPO = '/work/PilotProjects';
/** The store repo's file that `stock()` puts in its root. */
const STORE_ROOT = `${STORE_REPO}/CLAUDE.md`;
/** The store's tree, a folder per project under it. */
const PROJECTS = '/work/Projects';

/** The pre-ruling pass after a worker's turn (`Chats.pass()`). */
interface Pass {
  /** Returns once the pass's session in the store works on its brief: its session's name. */
  running(): Promise<string>;
  /** Ends the pass's turn well; returns once the backend reads its job done. */
  end(): Promise<void>;
}

/** A chat a message opened, and its session's name in the store. */
interface Started {
  chat: string;
  session: string;
}

/** Another person, signed in with a handle on a connection of their own. */
export class OtherPerson {
  private constructor(
    private readonly request: APIRequestContext,
    readonly handle: string,
  ) {}

  static async signIn(playwright: PlaywrightWorkerArgs['playwright'], backendUrl: string, name: string, handle: string): Promise<OtherPerson> {
    const request = await playwright.request.newContext({ baseURL: backendUrl });
    const session = await request.post('/api/projects/testing/auth/session', { data: { subject: `other-${randomUUID()}`, name, roles: ['editor'] } });
    expect(session.ok(), await session.text()).toBe(true);
    const chosen = await request.post('/api/projects/ui/people/self/handle', { data: { handle } });
    expect(chosen.status(), await chosen.text()).toBe(201);
    return new OtherPerson(request, handle);
  }

  /** A message of theirs to the project's chat. */
  async send(projectId: string, words: string): Promise<Sent> {
    const response = await this.request.post(`/api/projects/ui/projects/${projectId}/chat/messages`, { data: { words } });
    expect(response.status(), await response.text()).toBe(201);
    return (await response.json()) as Sent;
  }

  /** A first Send of theirs on Chat's screen, which makes a chat (F179.3). */
  async startChat(data: FirstSend): Promise<StandaloneChat> {
    const response = await this.request.post('/api/projects/ui/chat', { data });
    expect(response.status(), await response.text()).toBe(201);
    return (await response.json()) as StandaloneChat;
  }

  /** A message of theirs to a chat of Chat's. */
  async sendChat(chatId: string, words: string): Promise<void> {
    const response = await this.request.post(`/api/projects/ui/chat/${chatId}/messages`, { data: { words } });
    expect(response.status(), await response.text()).toBe(201);
  }

  /** Their pick on a chat of Chat's whose environment is gone, which binds it to the environment (F180.5). */
  async bindChat(chatId: string, envId: string): Promise<void> {
    const response = await this.request.put(`/api/projects/ui/chat/${chatId}/environment`, { data: { environment_id: envId } });
    expect(response.status(), await response.text()).toBe(200);
  }

  async dispose(): Promise<void> {
    await this.request.dispose();
  }
}

/**
 * The store on the backend at `backendUrl`, once, before its first test: running and exempt in its
 * fake controller, then the store its record names (POST /api/projects/testing/environments),
 * through a request context of the harness's own, signed in.
 */
export async function recordStore(playwright: PlaywrightWorkerArgs['playwright'], backendUrl: string): Promise<void> {
  const request = await playwright.request.newContext({ baseURL: backendUrl });
  try {
    const added = await request.post('/api/projects/testing/controller/fake/add-environment', {
      data: { env_id: STORE_ENVIRONMENT, repo: STORE_REPOSITORY, status: 'running', exempt: true },
    });
    expect(added.status(), await added.text()).toBe(204);
    const session = await request.post('/api/projects/testing/auth/session', {
      data: { subject: `harness-${randomUUID()}`, name: 'Harness', roles: ['editor'] },
    });
    expect(session.ok(), await session.text()).toBe(true);
    const recorded = await request.post('/api/projects/testing/environments', { data: { id: STORE_ENVIRONMENT, name: 'PilotProjects', store: true } });
    expect(recorded.status(), await recorded.text()).toBe(201);
  } finally {
    await request.dispose();
  }
}

export class Chats {
  /** The store's environment in the fake, where every chat's session runs. */
  readonly store = STORE_ENVIRONMENT;
  private readonly others: OtherPerson[] = [];

  constructor(
    private readonly page: Page,
    private readonly backendUrl: string,
    private readonly controller: Controller,
    private readonly playwright: PlaywrightWorkerArgs['playwright'],
  ) {}

  /** The store in the fake, its tree holding the store repo and the project's folder, an open project's by its slug unless named. */
  async ready(projectId: string, folder = slugOf(projectId)): Promise<void> {
    await this.stock();
    await this.controller.putFile(this.store, `${PROJECTS}/${folder}/project.md`, '# Invented\n');
  }

  /** The store's tree holding the store repo. */
  async stock(): Promise<void> {
    await this.controller.putFile(this.store, STORE_ROOT, '# The store\n');
  }

  /** A message of the signed-in person's to the project's chat. */
  async send(projectId: string, words: string): Promise<Sent> {
    const response = await this.page.request.post(`${this.backendUrl}/api/projects/ui/projects/${projectId}/chat/messages`, { data: { words } });
    expect(response.status(), await response.text()).toBe(201);
    return (await response.json()) as Sent;
  }

  /**
   * The message that opens a chat, the signed-in person's or `by`'s: answers the chat and its
   * session's name in the store, once the session works on its first turn.
   */
  async start(projectId: string, words: string, by?: OtherPerson): Promise<Started> {
    const opened = await this.opening(projectId);
    const sent = await (by === undefined ? this.send(projectId, words) : by.send(projectId, words));
    return { chat: sent.chat, session: await opened() };
  }

  /**
   * The store, ready for the project's chat — a draft's in its `folder` (`Projects.makeDraft`) — and a
   * wait for the session the next message opens there, sent through the API or the composer: answers
   * its name once it works on its first turn.
   */
  async opening(projectId: string, folder?: string): Promise<() => Promise<string>> {
    await this.ready(projectId, folder);
    const before = new Set(await this.controller.sessions(this.store));
    return () => this.opened(before);
  }

  /**
   * The store, ready for a new project's definition chat, which the first message sent from the
   * plus's chat starts in the draft it makes, and a wait for its session, given the draft's folder:
   * puts the folder in the store's tree, as `pilot-sync` writes it once the draft is made, and answers
   * the session's name once it works on its first turn.
   */
  async openingNew(): Promise<(folder: string) => Promise<string>> {
    await this.stock();
    const before = new Set(await this.controller.sessions(this.store));
    return async (folder) => {
      await this.controller.putFile(this.store, `${PROJECTS}/${folder}/project.md`, '# Invented\n');
      return this.opened(before);
    };
  }

  /** The store's session not among `before`, once it works on its first turn. */
  private async opened(before: Set<string>): Promise<string> {
    let session = '';
    await expect
      .poll(async () => {
        session = (await this.controller.sessions(this.store)).find((name) => !before.has(name)) ?? '';
        return session;
      })
      .not.toBe('');
    await this.working(session);
    return session;
  }

  /**
   * The store, ready for the pre-ruling pass the server places after a worker's turn, once the
   * run's documents are read (design 3 D2), and a wait for that pass: returns once its session in
   * the store works on its brief, its turn then ended well and the backend reading its job done.
   * Whether a registered document is Pilot's turns on its pass (DB 296), and the pass starts only
   * in a store some spec of the worker stocked, so a spec that ends a run which registered a
   * document ends its pass itself.
   */
  async passing(projectId: string): Promise<() => Promise<void>> {
    const pass = await this.pass(projectId);
    return () => pass.end();
  }

  /** The store, ready for the pre-ruling pass after a worker's turn, as `passing()` readies it, and the pass. */
  async pass(projectId: string): Promise<Pass> {
    const opened = await this.opening(projectId);
    let session: Promise<string> | undefined;
    const running = () => (session ??= opened());
    return {
      running,
      end: async () => {
        await this.controller.finish(this.store, await running(), 'success', 'Pre-ruled.');
        await expect
          .poll(async () => {
            const response = await this.page.request.get(`${this.backendUrl}/api/projects/ui/projects/${projectId}/timeline`);
            expect(response.status(), await response.text()).toBe(200);
            const { items } = (await response.json()) as Timeline;
            return items.filter((item) => item.work?.pilots_own && IN_FLIGHT.includes(item.work.state)).length;
          })
          .toBe(0);
      },
    };
  }

  /** Returns once the store's session works on a turn: the message sent to it. */
  async working(session: string): Promise<void> {
    await expect.poll(async () => (await this.controller.sessionViews(this.store)).find((each) => each.name === session)?.working).toBe(true);
  }

  /**
   * `person`'s answer to the block `<item>/<local id>`, recorded through the project's open chat as
   * its brain's `answer` records it while its turn is in flight (F42.1): the effect of the call
   * `toolUseId` names.
   */
  async answer(
    projectId: string,
    block: string,
    value: string,
    person: string,
    { note, toolUseId }: { note?: string; toolUseId?: string } = {},
  ): Promise<void> {
    const response = await this.page.request.post(`${this.backendUrl}/api/projects/testing/projects/${projectId}/chat/answers`, {
      data: { block, value, for: person, note, tool_use_id: toolUseId },
    });
    expect(response.status(), await response.text()).toBe(201);
  }

  /**
   * The ask `item` called off on `person`'s word through the project's open chat, as its brain's
   * `cancel_ask` calls it off while its turn is in flight (POST
   * /api/projects/testing/projects/<id>/chat/cancellations): the effect of the call `toolUseId`
   * names.
   */
  async cancel(projectId: string, item: string, person: string, { toolUseId }: { toolUseId?: string } = {}): Promise<void> {
    const response = await this.page.request.post(`${this.backendUrl}/api/projects/testing/projects/${projectId}/chat/cancellations`, {
      data: { item, for: person, tool_use_id: toolUseId },
    });
    expect(response.status(), await response.text()).toBe(201);
  }

  /**
   * The work item `item` stopped by Pilot through the project's open chat, as its brain's
   * `stop_work` stops it while its turn is in flight, and with `reason` closed for good in the same
   * act (POST /api/projects/testing/projects/<id>/chat/stops): the effect of the call `toolUseId`
   * names.
   */
  async stopWork(projectId: string, item: string, { reason, toolUseId }: { reason?: string; toolUseId?: string } = {}): Promise<void> {
    const response = await this.page.request.post(`${this.backendUrl}/api/projects/testing/projects/${projectId}/chat/stops`, {
      data: { item, reason, tool_use_id: toolUseId },
    });
    expect(response.status(), await response.text()).toBe(201);
  }

  /**
   * The project finished through its open chat as its brain's `finish` finishes it while its turn is
   * in flight (F86.5), with `archive` Finish and archive, the archive the turn's author's.
   */
  async finish(projectId: string, { archive = false } = {}): Promise<void> {
    const response = await this.page.request.post(`${this.backendUrl}/api/projects/testing/projects/${projectId}/chat/finish`, { data: { archive } });
    expect(response.status(), await response.text()).toBe(201);
  }

  /** Returns once Pilot no longer answers in the project's latest chat: its next message is taken. */
  async idle(projectId: string): Promise<void> {
    await expect.poll(async () => (await this.list(projectId)).chats.at(-1)?.answering).toBe(false);
  }

  /** The signed-in person stops Pilot's answer in the project's open chat (F44). */
  async stop(projectId: string): Promise<void> {
    const response = await this.page.request.post(`${this.backendUrl}/api/projects/ui/projects/${projectId}/chat/stop`);
    expect(response.status(), await response.text()).toBe(200);
  }

  /** The signed-in person has seen the project's chat to its end (F43). */
  async seen(projectId: string): Promise<void> {
    const response = await this.page.request.put(`${this.backendUrl}/api/projects/ui/projects/${projectId}/chat/read`);
    expect(response.status(), await response.text()).toBe(200);
  }

  /** The project's chats, as the signed-in person reads them. */
  async list(projectId: string): Promise<ChatList> {
    const response = await this.page.request.get(`${this.backendUrl}/api/projects/ui/projects/${projectId}/chats`);
    expect(response.status(), await response.text()).toBe(200);
    return (await response.json()) as ChatList;
  }

  /** Another person, a member or not, signed in on a connection of their own. */
  async other(name: string, handle: string): Promise<OtherPerson> {
    const person = await OtherPerson.signIn(this.playwright, this.backendUrl, name, handle);
    this.others.push(person);
    return person;
  }

  async dispose(): Promise<void> {
    await Promise.all(this.others.map((person) => person.dispose()));
  }
}
