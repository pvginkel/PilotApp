/**
 * The worker's KubeCoder controller, for a spec: the fake its backend serves itself under
 * /api/testing/controller (design 2 §12; backend-env-extensions.ts points the backend at it). The
 * environments are those Pilot's starts create in it, read from the work item
 * (`Projects.environment()`), and the store, where chats run, which `chats.ts` adds; a spec drives
 * them and their headless sessions through the fake's verbs, POST
 * /api/testing/controller/fake/<verb>, which take no sign-in. A headless session in an environment
 * takes the lowest free name of `claude-1`, `claude-2`, …, as KubeCoder's do: one that ends, or whose
 * environment restarts, frees its name for the next. The lines a turn plays are the backend suite's
 * invented ones (`rawTurn()`). A process in an environment writes,
 * deletes and reads its files as the controller's file endpoints serve them.
 *
 * The controller unreachable is a state the backend holds, which the gold bar reads (GET
 * /api/conditions): `outage()` returns once the backend reads it as asked. The subscription's usage
 * is the reading the fake serves on the fleet stream, with the usage endpoint's answer, an invented
 * one (`usage-answer.ts`), which the backend records: `usage()` returns once the backend's halts are
 * the ones its shares make at the backend's default limits, the week's none where the spec says that
 * an overrule lifts it, and its week's usage, which the usage ring reads (GET /api/usage), has the
 * week's share, fresh. The fake's verbs that act on every environment, and the reading the backend recorded last, hold across the
 * worker's specs, so the fixture restores the controller after a spec that changed it
 * (`restore()`): every spec starts with the controller answering, the node under its cap and its limit configured, a create
 * settling `running`, GitHub answering, no search or folder read held, the usage under the limits and nothing pre-approved. The fake's own reset leaves the backend's
 * reading as it is: its `no-reading-yet` changes no reading recorded.
 */

import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, type APIRequestContext, type APIResponse, type Page, type PlaywrightWorkerArgs } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { FAKE_CONTROLLER_TOKEN } from './backend-env-extensions';
import { makeUnique } from './helpers';
import { fromNow, usageAnswer, type Shares, type UsageAnswer } from './usage-answer';

type Usage = components['schemas']['UsageSchema.221d78e'];
type Condition = components['schemas']['ConditionsSchema.6c014b4.ConditionSchema'];
type ConditionCode = Condition['code'];

// The backend's default limits (backend/app/app_config.py): the week's first limit, the five-hour limit.
const WEEK_LIMIT = 0.9;
const FIVE_HOUR_LIMIT = 0.75;

const UNDER_THE_LIMITS: Shares = { five_hour: 0.1, seven_day: 0.1 };

const WEEK_MS = 7 * 24 * 60 * 60_000;

/** The fake's refusal at admission on a node with no limit configured (`noLimit()`), KubeCoder's words: its title and its detail. */
export const NO_LIMIT = {
  title: 'node example-node has no environment limit configured',
  detail:
    "The controller config's nodes map carries no maxEnvironments entry for example-node, so the admission gate cannot bound it and refuses rather than admitting unbounded environments. Add controllerConfig.nodes.example-node.maxEnvironments to the chart values and redeploy.",
};

/** The usage halts, the conditions a reading turns on. */
const HALTS: readonly ConditionCode[] = ['week_halt', 'five_hour_halt'];

/** The halts the shares make at the backend's default limits, the week's first. */
function haltsOf(shares: Shares): ConditionCode[] {
  return [
    ...((shares.seven_day ?? 0) >= WEEK_LIMIT ? (['week_halt'] as const) : []),
    ...((shares.five_hour ?? 0) >= FIVE_HOUR_LIMIT ? (['five_hour_halt'] as const) : []),
  ];
}

type EnvironmentStatus = 'provisioning' | 'starting' | 'running' | 'stopping' | 'stopped' | 'deleting' | 'error';
/** An entry of an environment's issues, as the fake takes it: `time` when it was recorded, an ISO instant. */
interface Issue {
  severity: 'error' | 'warning';
  title: string;
  detail?: string | null;
  time?: string | null;
}
/** A step of the setup an environment's pod runs, as the fake takes it. */
interface SetupStep {
  command: string;
  status: 'running' | 'succeeded' | 'failed' | 'skipped';
  output_tail?: string;
}
/** A port an environment exposes, as the fake takes it: an `http` one with its `url`, a `tcp` one without. */
interface Port {
  port: number;
  url?: string | null;
}
/** How a turn ends: `claude`'s own result, a failed one, an interrupt, or the spawn failing or the session ending, which the worker alone reports. */
type FinishOutcome = 'success' | 'error' | 'interrupted' | 'spawn-failure' | 'ended';
/** How a call goes unanswered while the controller is down: its connection closed with no answer, or an ingress's `502` page. */
type Unanswered = 'none' | 'ingress';
/** The backend suite's invented turns, in `backend/tests/fixtures/raw/`. */
type RawTurn = 'turn_text' | 'turn_tool' | 'turn_subagent' | 'turn_wall' | 'turn_background';

// The backend reads the controller answering again at its fleet stream's reconnect, whose
// backoff doubles from 1 s to 30 s while the outage holds.
const OUTAGE_TIMEOUT_MS = 45_000;

// The supervisor counts each restart of the fleet consumer's loop as it begins its reconnect.
const FLEET_RESTARTS = /^pilot_job_restarts_total\{job="fleet"\} (\S+)$/m;

const BACKEND_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../..', process.env.BACKEND_ROOT || '../backend');

/** An invented turn's lines, as `claude` prints them. */
export function rawTurn(name: RawTurn): string[] {
  const text = readFileSync(resolve(BACKEND_ROOT, 'tests/fixtures/raw', `${name}.jsonl`), 'utf-8');
  return text.split('\n').filter((line) => line !== '');
}

/**
 * An invented turn's lines by the model's turns in it, each ending on `claude`'s own `result` line:
 * a turn the worker holds open has several, as `turn_background`'s, the model's turn that left a
 * command in the background, its answer to the worker's nudge, and the turn the command's
 * notification starts.
 */
export function modelTurns(name: RawTurn): string[][] {
  const turns: string[][] = [[]];
  for (const line of rawTurn(name)) {
    turns.at(-1)!.push(line);
    if ((JSON.parse(line) as { type: string }).type === 'result') turns.push([]);
  }
  return turns.filter((turn) => turn.length > 0);
}

/** The conditions the backend reads, and the week's usage, through a request context of the harness's own, signed in. */
export class Conditions {
  private constructor(private readonly request: APIRequestContext) {}

  static async open(playwright: PlaywrightWorkerArgs['playwright'], backendUrl: string): Promise<Conditions> {
    const request = await playwright.request.newContext({ baseURL: backendUrl });
    const response = await request.post('/api/testing/auth/session', {
      data: { subject: makeUnique('harness'), name: 'Harness', roles: ['editor'] },
    });
    expect(response.ok(), await response.text()).toBe(true);
    return new Conditions(request);
  }

  async read(): Promise<Condition[]> {
    const response = await this.request.get('/api/conditions');
    expect(response.status(), await response.text()).toBe(200);
    return ((await response.json()) as { conditions: Condition[] }).conditions;
  }

  /** Returns once the backend reads the controller unreachable (`on`) or answering. */
  async outage(on: boolean): Promise<void> {
    await expect
      .poll(async () => (await this.read()).some((condition) => condition.code === 'outage'), { timeout: OUTAGE_TIMEOUT_MS })
      .toBe(on);
  }

  /** Returns once the usage halts the backend reads are `halts`, in their order. */
  async halts(halts: ConditionCode[]): Promise<void> {
    await expect
      .poll(async () => (await this.read()).map((condition) => condition.code).filter((code) => HALTS.includes(code)))
      .toEqual(halts);
  }

  /** The week's usage, as the usage ring reads it. */
  async usage(): Promise<Usage> {
    const response = await this.request.get('/api/usage');
    expect(response.status(), await response.text()).toBe(200);
    return (await response.json()) as Usage;
  }

  /** How many times the backend's fleet consumer has restarted its stream. */
  async fleetRestarts(): Promise<number> {
    const response = await this.request.get('/metrics');
    expect(response.status(), await response.text()).toBe(200);
    const match = FLEET_RESTARTS.exec(await response.text());
    return match === null ? 0 : Number(match[1]);
  }

  /** Returns once the fleet stream has restarted more than `restarts` times and the backend reads the controller answering. */
  async reconnected(restarts: number): Promise<void> {
    await expect.poll(() => this.fleetRestarts(), { timeout: OUTAGE_TIMEOUT_MS }).toBeGreaterThan(restarts);
    await this.outage(false);
  }

  async dispose(): Promise<void> {
    await this.request.dispose();
  }
}

export class Controller {
  private unanswered = false;
  private nodeCapped = false;
  private nodeUnlimited = false;
  private createsHeld = false;
  private githubDown = false;
  private heldSearches = new Set<string>();
  private heldFolders = new Set<string>();
  private usageMoved = false;
  /** The week's reset the fake served before a spec moved it, once one has. */
  private weekReset: string | null = null;

  constructor(
    private readonly page: Page,
    private readonly backendUrl: string,
    private readonly conditions: Conditions,
  ) {}

  /** `claude` prints `lines` in the session's turn: an open stream sends them. Answers each line's offset. */
  async play(envId: string, session: string, lines: string[]): Promise<number[]> {
    const response = await this.verb('play', { env_id: envId, name: session, lines }, 200);
    return (await response.json()) as number[];
  }

  /** The session's turn in flight ends as `outcome` has it, with `result` as its result's text. */
  async finish(envId: string, session: string, outcome: FinishOutcome = 'success', result = ''): Promise<void> {
    await this.verb('finish', { env_id: envId, name: session, outcome, result });
  }

  /** Claude Code set or generated the session's title, as KubeCoder then reports it; null clears it. */
  async title(envId: string, session: string, title: string | null): Promise<void> {
    await this.verb('title-session', { env_id: envId, name: session, title });
  }

  /**
   * Every open stream ends at once, as a dropped connection does, the fleet stream's included. The
   * backend reads the controller unreachable until its fleet stream reconnects, and this returns
   * once it has, unless the controller is unreachable (`outage(true)`).
   */
  async dropStreams(): Promise<void> {
    const restarts = await this.conditions.fleetRestarts();
    await this.verb('drop-streams', {});
    if (!this.unanswered) await this.conditions.reconnected(restarts);
  }

  /** The environment's sessions, as the controller lists them to Pilot: each one's name, and whether it works on a turn. */
  async sessionViews(envId: string): Promise<{ name: string; working: boolean }[]> {
    const response = await this.page.request.get(`${this.backendUrl}/api/testing/controller/environments/${envId}/sessions`, {
      headers: { Authorization: `Bearer ${FAKE_CONTROLLER_TOKEN}` },
    });
    expect(response.status(), await response.text()).toBe(200);
    return ((await response.json()) as { sessions: { name: string; working: boolean }[] }).sessions;
  }

  /** The environment's status, as the controller has it now. */
  async status(envId: string): Promise<EnvironmentStatus> {
    const response = await this.page.request.get(`${this.backendUrl}/api/testing/controller/environments/${envId}`, {
      headers: { Authorization: `Bearer ${FAKE_CONTROLLER_TOKEN}` },
    });
    expect(response.status(), await response.text()).toBe(200);
    return ((await response.json()) as { status: EnvironmentStatus }).status;
  }

  /** The names of the environment's sessions. */
  async sessions(envId: string): Promise<string[]> {
    return (await this.sessionViews(envId)).map((session) => session.name);
  }

  /** The messages the session was sent, in order. */
  async prompts(envId: string, session: string): Promise<string[]> {
    const response = await this.verb('session-prompts', { env_id: envId, name: session }, 200);
    return (await response.json()) as string[];
  }

  /**
   * An environment of the fleet, not one Pilot created, running unless `status` says otherwise,
   * named `name` or by no name, and managed by the client `managedBy` or by none: a `state` frame
   * announces it.
   */
  async addEnvironment(
    envId: string,
    repo: string,
    { exempt = false, name = null, status = 'running', managedBy = null }: { exempt?: boolean; name?: string | null; status?: EnvironmentStatus; managedBy?: string | null } = {},
  ): Promise<void> {
    await this.verb('add-environment', { env_id: envId, repo, status, exempt, name, managed_by: managedBy });
  }

  /** The environment renamed `name` through the controller's own route, as a client of it renames it: a `state` frame carries it. */
  async rename(envId: string, name: string): Promise<void> {
    const response = await this.page.request.post(`${this.backendUrl}/api/testing/controller/environments/${envId}/rename`, {
      data: { name },
      headers: { Authorization: `Bearer ${FAKE_CONTROLLER_TOKEN}` },
    });
    expect(response.status(), await response.text()).toBe(200);
  }

  /** A process in the environment writes `content` as the file at `path`, whatever its status. */
  async putFile(envId: string, path: string, content: string): Promise<void> {
    await this.verb('put-file', { env_id: envId, path, content });
  }

  /** A process in the environment deletes the file at `path`. */
  async removeFile(envId: string, path: string): Promise<void> {
    await this.verb('remove-file', { env_id: envId, path });
  }

  /** The text of the file at `path` in the environment; null when there is none. */
  async fileText(envId: string, path: string): Promise<string | null> {
    const response = await this.page.request.post(`${this.backendUrl}/api/testing/controller/fake/file-text`, {
      data: { env_id: envId, path },
    });
    expect([200, 204], await response.text()).toContain(response.status());
    return response.status() === 204 ? null : ((await response.json()) as string);
  }

  /** The pod's containers restart: its sessions are gone, and the environment reads `starting` until `setStatus(envId, 'running')`. */
  async restart(envId: string): Promise<void> {
    await this.verb('restart', { env_id: envId });
  }

  /** The environment reaches `status`: `stopped` or `deleting` is a stop made elsewhere. */
  async setStatus(envId: string, status: EnvironmentStatus): Promise<void> {
    await this.verb('set-status', { env_id: envId, status });
  }

  /**
   * What a start or a reset brings the environment to at once, with `issue` recorded there, as a
   * bring-up that fails records its error; null holds it `starting` until `setStatus()`.
   */
  async settleStarts(envId: string, status: EnvironmentStatus | null, issue?: Issue): Promise<void> {
    await this.verb('settle-starts', issue === undefined ? { env_id: envId, status } : { env_id: envId, status, issue });
  }

  /** The mode its pod was composed in: `recovery`, from KubeCoder's floor, or `normal`; a `state` frame announces it. */
  async setMode(envId: string, mode: 'normal' | 'recovery'): Promise<void> {
    await this.verb('set-mode', { env_id: envId, mode });
  }

  /**
   * The controller's phrase for the environment's bring-up, "Starting pod", its reason while it is
   * `provisioning` or `starting` with no error issue; null, none. A `state` frame announces it.
   */
  async setReason(envId: string, reason: string | null): Promise<void> {
    await this.verb('set-reason', { env_id: envId, reason });
  }

  /** An issue recorded on the environment, after its others; a stop or a kill drops the errors. A `state` frame announces it. */
  async addIssue(envId: string, issue: Issue): Promise<void> {
    await this.verb('add-issue', { env_id: envId, issue });
  }

  /** The steps of its pod's setup as its worker last reported them, served while it runs; a `state` frame announces them. */
  async setupSteps(envId: string, steps: SetupStep[]): Promise<void> {
    await this.verb('setup-steps', { env_id: envId, steps });
  }

  /** The ports its repository exposes and its services with theirs; a `state` frame announces them. */
  async setPorts(envId: string, ports: (Port & { name: string })[], services: { name: string; exposed_ports: Port[] }[] = []): Promise<void> {
    await this.verb('set-ports', { env_id: envId, ports, services });
  }

  /**
   * The environment's VS Code runs at `address`, behind a gate that admits `token`, until the
   * environment leaves `running`; a `state` frame announces it.
   */
  async setEditor(envId: string, { address, token }: { address: string; token: string }): Promise<void> {
    await this.verb('set-editor', { env_id: envId, state: 'running', address, token });
  }

  /**
   * The folders the environment's launch-folder read answers, in KubeCoder's display form, relative
   * to /work under it, and the configured one, its own repository's folder where none is given.
   */
  async setFolders(envId: string, cwds: string[], configuredCwd?: string): Promise<void> {
    await this.verb('set-folders', { env_id: envId, cwds, configured_cwd: configuredCwd ?? null });
  }

  /**
   * What a create brings its environment to at once, and that environment's starts and resets
   * after it (`settleStarts()`); null holds it `provisioning` until `setStatus()`.
   */
  async settleCreates(status: EnvironmentStatus | null): Promise<void> {
    await this.verb('settle-creates', { status });
    this.createsHeld = status !== 'running';
  }

  /** The repositories, `owner/Name`, of the namespaces the controller takes, which its search matches over in this order. */
  async repositories(repos: string[]): Promise<void> {
    await this.verb('repositories', { repos });
  }

  /** The repositories an environment was last created for, the latest first; each create puts its own first. */
  async recentRepositories(repos: string[]): Promise<void> {
    await this.verb('recent-repositories', { repos });
  }

  /** GitHub does not answer the controller, or (`on` false) answers again: its search is `502 github-unreachable`. */
  async githubUnreachable(on = true): Promise<void> {
    await this.verb('github-unreachable', { on });
    this.githubDown = on;
  }

  /** The search for `query`, as the page sends it, answers only once `on` false releases it. */
  async holdSearch(query: string, on = true): Promise<void> {
    await this.verb('hold-search', { query, on });
    if (on) this.heldSearches.add(query);
    else this.heldSearches.delete(query);
  }

  /** The environment's folder read answers only once `on` false releases it. */
  async holdFolders(envId: string, on = true): Promise<void> {
    await this.verb('hold-folders', { env_id: envId, on });
    if (on) this.heldFolders.add(envId);
    else this.heldFolders.delete(envId);
  }

  /** The owner is not a namespace the controller takes, or (`on` false) is again: a create of its repository is `403 namespace-not-whitelisted`. */
  async notWhitelisted(owner: string, on = true): Promise<void> {
    await this.verb('not-whitelisted', { owner, on });
  }

  /** The environment is gone from the fleet, its sessions with it. */
  async removeEnvironment(envId: string): Promise<void> {
    await this.verb('remove-environment', { env_id: envId });
  }

  /**
   * The node at a cap of none, or (`on` false) under it: a create, a start and a reset are `409
   * admission-blocked`, made again after the room Pilot makes at the cap and refused again, whatever
   * environments the worker's earlier specs left running.
   */
  async capped(on = true): Promise<void> {
    await this.verb('capped', on ? { on, max_environments: 0 } : { on });
    this.nodeCapped = on;
  }

  /**
   * The node with no environment limit configured, or (`on` false) with one again: a create, a
   * start, a reset and a restart are `409 admission-blocked`, in `NO_LIMIT`'s words, made again
   * after the room Pilot makes at the cap and refused again.
   */
  async noLimit(on = true): Promise<void> {
    await this.verb('no-limit', { on });
    this.nodeUnlimited = on;
  }

  /** The environment's worker unreachable, or (`on` false) reached again: its calls are `502 worker-unreachable`. */
  async unreachable(envId: string, on = true): Promise<void> {
    await this.verb('unreachable', { env_id: envId, on });
  }

  /** The controller cannot read the environment's record, or (`on` false) can again: its folder read is `404 not-found`. */
  async unreadable(envId: string, on = true): Promise<void> {
    await this.verb('unreadable', { env_id: envId, on });
  }

  /**
   * The controller unreachable as a whole, every call unanswered and every stream ended, or (`on`
   * false) answering again; returns once the backend reads it so.
   */
  async outage(on: boolean, answer?: Unanswered): Promise<void> {
    if (on) this.unanswered = true;
    await this.verb('outage', answer === undefined ? { on } : { on, answer });
    await this.conditions.outage(on);
    this.unanswered = on;
  }

  /**
   * The controller's poll answers with `shares`, taken now, and the usage endpoint's `answer`, by
   * default an invented one with the week at its share, or none for null: its usage frame reaches
   * the backend, which records it. The week resets at `weekResetsAt`, or where it did. Returns once
   * the backend's halts are the ones the shares make, the week's none where an overrule lifts it
   * (`weekLifted`), and its week's usage has the week's share.
   */
  async usage(
    shares: Shares,
    { answer = usageAnswer(shares), weekResetsAt, weekLifted = false }: { answer?: UsageAnswer | null; weekResetsAt?: Date; weekLifted?: boolean } = {},
  ): Promise<void> {
    this.usageMoved = true;
    if (weekResetsAt !== undefined) this.weekReset ??= (await this.servedWeekReset()) ?? fromNow(WEEK_MS).toISOString();
    await this.poll(shares, answer, weekResetsAt?.toISOString(), haltsOf(shares).filter((code) => !(weekLifted && code === 'week_halt')));
  }

  /**
   * The latest poll got no answer: the reading stale, its figures, its answer and its `takenAt` the
   * last answer's, which the backend records as a reading of its own. Returns once the week's usage
   * the backend reads is as old as its figures.
   */
  async usageStale(): Promise<void> {
    this.usageMoved = true;
    await this.verb('usage-stale', {});
    await expect.poll(async () => (await this.conditions.usage()).as_of).not.toBeNull();
  }

  /** The controller as every spec starts with it, after a spec that changed it. */
  async restore(): Promise<void> {
    if (this.unanswered) await this.outage(false);
    if (this.nodeCapped) await this.capped(false);
    if (this.nodeUnlimited) await this.noLimit(false);
    if (this.createsHeld) await this.settleCreates('running');
    if (this.githubDown) await this.githubUnreachable(false);
    for (const query of this.heldSearches) await this.holdSearch(query, false);
    for (const envId of this.heldFolders) await this.holdFolders(envId, false);
    if (this.usageMoved) {
      await this.underTheLimits();
      // A pre-approval lapses only at a share lower than the one before: one given at no more than
      // that lapses here.
      if (await this.preApproved()) {
        await this.underTheLimits(0.2);
        await this.underTheLimits();
      }
      await expect.poll(() => this.preApproved()).toBe(false);
    }
    this.usageMoved = false;
    this.weekReset = null;
  }

  /** The usage every spec starts with, or the week at `seven_day`, the week's reset where it was. */
  private async underTheLimits(seven_day = UNDER_THE_LIMITS.seven_day): Promise<void> {
    const shares = { ...UNDER_THE_LIMITS, seven_day };
    await this.poll(shares, usageAnswer(shares), this.weekReset ?? undefined);
  }

  /** Whether an overrule given ahead of the week's next halt waits for it (F135.11). */
  private async preApproved(): Promise<boolean> {
    return ((await this.conditions.usage()).ahead?.given ?? null) !== null;
  }

  private async poll(shares: Shares, answer: UsageAnswer | null, weekResetsAt?: string, halts = haltsOf(shares)): Promise<void> {
    await this.verb('usage', { ...shares, answer, seven_day_resets_at: weekResetsAt ?? null });
    await this.conditions.halts(halts);
    await expect
      .poll(async () => {
        const { share, as_of } = await this.conditions.usage();
        return { share, as_of };
      })
      .toEqual({ share: shares.seven_day ?? null, as_of: null });
  }

  /** When the week of the reading the fake serves resets; null where it shows none. */
  private async servedWeekReset(): Promise<string | null> {
    const response = await this.page.request.get(`${this.backendUrl}/api/testing/controller/usage`, {
      headers: { Authorization: `Bearer ${FAKE_CONTROLLER_TOKEN}` },
    });
    expect(response.status(), await response.text()).toBe(200);
    const { windows } = (await response.json()) as { windows: { window: string; resetsAt: string }[] };
    return windows.find(({ window }) => window === 'seven_day')?.resetsAt ?? null;
  }

  /** A verb of the fake's, which answers `204`, or `200` with what it returns. */
  private async verb(verb: string, args: Record<string, unknown>, status = 204): Promise<APIResponse> {
    const response = await this.page.request.post(`${this.backendUrl}/api/testing/controller/fake/${verb}`, { data: args });
    expect(response.status(), await response.text()).toBe(status);
    return response;
  }
}
