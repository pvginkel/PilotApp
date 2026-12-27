/**
 * The records as the view shows them (ruling 11: the formatting is the client's): a person's
 * message, then Pilot's reply to it as steps — text, thinking, tool calls with their results, a
 * sub-agent's own steps folded under its call — and the separator where a chat closed.
 *
 * What shows is an allowlist (DesignAssistant's chat-panel rule, decision 9): hooks, `init`,
 * `status`, rate limits, `claude`'s own `result` lines, the background-task list and anything
 * unknown are left out, and so is a block whose text is empty.
 *
 * A record outside any Turn — the server's lines while the session comes up, a failed start —
 * falls in the Turn in flight, else in the next: the one numbered after the last. The server's word
 * on a file the session registered — its read at the run's end failed, its write-back refused —
 * is written after the run's last Turn ended, and stands at that Turn's end. A Turn ends at
 * its `result`, at a failed send or start, at the environment stopped under it, at a Stop before it
 * was sent, or, ended with no record of it, where a later Turn's records begin; a call, a sub-agent or a
 * background task still running then was stopped with it. `claude`'s own `result` line ends the
 * model's turn and not the Turn: with a task it left in the background still running, the Turn
 * waits on that task, the one started last of those that run, until its notification or the
 * model's next call; the worker's nudge and the model's answer to it leave the wait as it is. An
 * effect goes on the call that made it, whether its record is written before
 * or after the call's line; one whose call no record shows, as where its client sent no tool-use id,
 * stands in its own record's place.
 */

import type { ChatRecord, CloseCause, Effect, SendRecord, ServerRecord } from './records';
import { isAssistant, isMainThread, isSystem, isUser, resultText, type AssistantLine, type ClaudeLine, type SystemLine } from './claude-lines';

interface ToolResultView {
  text: string;
  isError: boolean;
  seq: number;
}

export interface AgentView {
  type: string;
  description: string;
  status: 'running' | 'completed' | 'failed' | 'stopped';
  /** The latest `task_progress` line: "Running List headless dir…". */
  progress?: string;
  /** What it reported (`task_notification`'s summary). */
  summary?: string;
  steps: Step[];
}

export interface ToolCallView {
  id: string;
  name: string;
  input: Record<string, unknown>;
  result?: ToolResultView;
  /** Its turn ended with no result for it. */
  stopped?: boolean;
  /** Set on a command left in the background, whose result says only that it runs there: its task's status. */
  background?: AgentView['status'];
  /** Set on an Agent call: its sub-agent. */
  agent?: AgentView;
  /** What a `pilot-store` call, or a worker's `register_document` or `attach_file`, changed (the server's effect records). */
  effects: Effect[];
}

export type Step =
  | { kind: 'text'; seq: number; text: string }
  | { kind: 'thinking'; seq: number; text: string; durationMs?: number }
  | { kind: 'tool'; seq: number; call: ToolCallView }
  | { kind: 'error'; seq: number; text: string }
  /** The server's word on a file the session registered. */
  | { kind: 'notice'; seq: number; text: string }
  /** An effect whose call no record shows. */
  | { kind: 'effect'; seq: number; effect: Effect };

/** Whether the call runs: it has no result yet, or it is a command still running in the background. */
export const isRunning = (call: ToolCallView): boolean => (!call.result && !call.stopped) || call.background === 'running';

/** The background task a Turn waits on, the model's own turn ended. */
export interface BackgroundWait {
  /** `claude`'s `task_type`: `local_bash` a command. */
  type: string;
  description: string;
  /** When the model's turn ended with it running. */
  since: string;
}

/** A task of the main thread's that runs. */
interface Task {
  call?: ToolCallView;
  type: string;
  description: string;
  backgrounded: boolean;
}

type TurnState = 'running' | 'done' | 'interrupted' | 'failed';

export interface TurnView {
  turn: number;
  person?: SendRecord;
  /** Pilot's reply, in order. */
  steps: Step[];
  /** The server's latest line while the session comes up, or comes up again, until Pilot's next
   *  step (F81, F71): the cue shows it. */
  comingUp: ServerRecord | null;
  /** The background task it waits on, the model's own turn ended; null while the model works. */
  background: BackgroundWait | null;
  state: TurnState;
  /** Why it failed, when it did: a failed send or start (F125), an API error, the turn's error. */
  failure?: string;
  firstSeq: number;
  lastSeq: number;
  startedAt: string;
  /** When its last record was written. */
  lastAt: string;
  endedAt?: string;
}

type ChatItem =
  | { kind: 'turn'; key: string; turn: TurnView }
  | { kind: 'closed'; key: string; at: string; seq: number; cause: CloseCause };

const textOf = (line: AssistantLine) =>
  line.message.content
    .filter((b) => b.type === 'text')
    .map((b) => (b.type === 'text' ? b.text : ''))
    .join('');

/**
 * `running`: whether the Session has a Turn in flight. When it has none, a Turn its records
 * leave open ended unrecorded, at its last record.
 */
export function buildChatView(chatId: string, records: readonly ChatRecord[], { running = true } = {}): ChatItem[] {
  const view = new ChatView(chatId, calledIds(records));
  for (const r of records) view.add(r);
  const latest = view.items.at(-1);
  if (!running && latest?.kind === 'turn' && latest.turn.state === 'running') view.end(latest.turn, 'done', latest.turn.lastAt);
  return view.items;
}

/** The view as the records build it, one record at a time. */
class ChatView {
  readonly items: ChatItem[] = [];
  private readonly chatId: string;
  private readonly calls = new Map<string, ToolCallView>();
  private readonly called: Set<string>;
  /** The effects whose call's line comes after them. */
  private readonly early = new Map<string, Effect[]>();
  private readonly turnCalls = new Map<number, ToolCallView[]>();
  private readonly turns = new Map<number, TurnView>();
  /** The main thread's tasks that run, by their id, in the order they started. */
  private readonly tasks = new Map<string, Task>();
  private turn: TurnView | null = null;

  constructor(chatId: string, called: Set<string>) {
    this.chatId = chatId;
    this.called = called;
  }

  end(t: TurnView, state: TurnState, at: string): void {
    t.state = state;
    t.endedAt = at;
    t.background = null;
    this.tasks.clear();
    for (const call of this.turnCalls.get(t.turn) ?? []) {
      if (!call.result) call.stopped = true;
      if (call.agent?.status === 'running') call.agent.status = 'stopped';
      if (call.background === 'running') call.background = 'stopped';
    }
  }

  /** The wait on the background task started last of those that run, counted from `since`; null when none runs. */
  private waitFrom(since: string): BackgroundWait | null {
    const task = [...this.tasks.values()].filter((each) => each.backgrounded).at(-1);
    return task ? { type: task.type, description: task.description, since } : null;
  }

  private toBackground(task: Task): void {
    task.backgrounded = true;
    if (task.call && !task.call.agent) task.call.background = 'running';
  }

  private open(r: ChatRecord): TurnView {
    const number = r.turn ?? (this.turn === null ? 1 : this.turn.state === 'running' ? this.turn.turn : this.turn.turn + 1);
    const seen = this.turns.get(number);
    if (seen) return seen;
    if (this.turn?.state === 'running') this.end(this.turn, 'done', this.turn.lastAt);
    this.turn = {
      turn: number,
      steps: [],
      comingUp: null,
      background: null,
      state: 'running',
      firstSeq: r.seq,
      lastSeq: r.seq,
      startedAt: r.at,
      lastAt: r.at,
    };
    this.turns.set(number, this.turn);
    this.items.push({ kind: 'turn', key: `${this.chatId}:${number}`, turn: this.turn });
    return this.turn;
  }

  /** Where a line's steps go: the main thread's reply, or its sub-agent's steps. */
  private stepsFor(t: TurnView, parent: string | null | undefined): Step[] {
    if (!parent) return t.steps;
    const call = this.calls.get(parent);
    if (!call) return t.steps;
    call.agent ??= { type: 'Sub', description: '', status: 'running', steps: [] };
    return call.agent.steps;
  }

  /** The next record: a person's message, the chat's close, the server's word, the Turn's result or a line of `claude`'s. */
  add(r: ChatRecord): void {
    if (r.kind === 'send') {
      const t = this.open(r);
      t.person = r;
      return;
    }
    if (r.kind === 'server' && r.payload.type === 'closed') {
      this.items.push({ kind: 'closed', key: `${this.chatId}:closed`, at: r.at, seq: r.seq, cause: r.payload.cause });
      this.turn = null;
      return;
    }
    if (r.kind === 'server' && (r.payload.type === 'read-failed' || r.payload.type === 'write-back-refused')) {
      (this.turn ?? this.open(r)).steps.push({ kind: 'notice', seq: r.seq, text: fileNotice(r.payload) });
      return;
    }
    const t = this.open(r);
    t.lastSeq = r.seq;
    t.lastAt = r.at;

    if (r.kind === 'result') {
      const { isError, interrupted, result } = r.payload;
      if (isError && !t.failure) t.failure = result || 'The turn failed.';
      this.end(t, interrupted ? 'interrupted' : isError ? 'failed' : 'done', r.at);
      return;
    }
    if (r.kind === 'server') {
      this.onServer(t, r);
      return;
    }
    const line = r.payload;
    if (typeof line !== 'string') this.onLine(t, line, r.seq, r.at);
  }

  private onServer(t: TurnView, r: ServerRecord): void {
    const ev = r.payload;
    switch (ev.type) {
      case 'starting':
      case 'restarting':
        t.comingUp = r;
        break;
      case 'start-failed':
      case 'send-failed':
        t.failure = ev.reason;
        this.end(t, 'failed', r.at);
        break;
      case 'environment-stopped':
      case 'stopped-unsent':
        this.end(t, 'interrupted', r.at);
        break;
      case 'effect': {
        const id = ev.toolUseId;
        if (id === null || !this.called.has(id)) t.steps.push({ kind: 'effect', seq: r.seq, effect: ev.effect });
        else if (this.calls.has(id)) this.calls.get(id)!.effects.push(ev.effect);
        else this.early.set(id, [...(this.early.get(id) ?? []), ev.effect]);
        break;
      }
      case 'session-gone':
        break;
    }
  }

  private onLine(t: TurnView, line: ClaudeLine, seq: number, at: string): void {
    if (isAssistant(line)) {
      this.onAssistant(t, line, seq);
    } else if (isUser(line) && Array.isArray(line.message.content)) {
      t.comingUp = null;
      for (const block of line.message.content) {
        if (block.type !== 'tool_result') continue;
        const call = this.calls.get(block.tool_use_id);
        if (call) call.result = { text: resultText(block), isError: !!block.is_error, seq };
      }
    } else if (isSystem(line)) {
      this.onSystem(t, line);
    } else if (line.type === 'result') {
      t.background = this.waitFrom(t.background?.since ?? at);
    }
  }

  private onAssistant(t: TurnView, line: AssistantLine, seq: number): void {
    t.comingUp = null;
    const steps = this.stepsFor(t, line.parent_tool_use_id);
    if (line.is_api_error_message || line.error) {
      // The main thread's error is the turn's failure, shown once; a sub-agent's is its step.
      const text = textOf(line);
      if (isMainThread(line)) t.failure = text;
      else steps.push({ kind: 'error', seq, text });
      return;
    }
    for (const block of line.message.content) {
      if (block.type === 'text') {
        if (block.text.trim()) steps.push({ kind: 'text', seq, text: block.text });
      } else if (block.type === 'thinking') {
        steps.push({ kind: 'thinking', seq, text: block.thinking, durationMs: line.thinking_duration_ms });
      } else if (block.type === 'tool_use') {
        const call: ToolCallView = { id: block.id, name: block.name, input: block.input, effects: this.early.get(block.id) ?? [] };
        if (block.name === 'Agent' || block.name === 'Task') {
          call.agent = {
            type: typeof block.input.subagent_type === 'string' ? block.input.subagent_type : 'Sub',
            description: typeof block.input.description === 'string' ? block.input.description : '',
            status: 'running',
            steps: [],
          };
        }
        this.calls.set(block.id, call);
        this.turnCalls.set(t.turn, [...(this.turnCalls.get(t.turn) ?? []), call]);
        steps.push({ kind: 'tool', seq, call });
        if (isMainThread(line)) t.background = null;
      }
    }
  }

  private onSystem(t: TurnView, line: SystemLine): void {
    const call = line.tool_use_id ? this.calls.get(line.tool_use_id) : undefined;
    const task = line.task_id ? this.tasks.get(line.task_id) : undefined;
    switch (line.subtype) {
      case 'task_started':
        if (call?.agent) call.agent.status = 'running';
        if (line.task_id && !line.owned_by_subagent) {
          const started: Task = { call, type: line.task_type ?? '', description: line.description ?? '', backgrounded: false };
          this.tasks.delete(line.task_id);
          this.tasks.set(line.task_id, started);
          if (line.is_backgrounded === true) this.toBackground(started);
        }
        return;
      case 'task_updated':
        if (task && line.patch?.is_backgrounded === true) this.toBackground(task);
        return;
      case 'task_progress':
        if (call?.agent && line.description) call.agent.progress = line.description;
        return;
      case 'task_notification': {
        const status = line.status === 'completed' ? 'completed' : line.status === 'failed' ? 'failed' : 'stopped';
        if (call?.agent) {
          call.agent.status = status;
          call.agent.summary = typeof line.summary === 'string' ? line.summary : undefined;
          call.agent.progress = undefined;
        }
        if (task) {
          this.tasks.delete(line.task_id!);
          if (task.call?.background) task.call.background = status;
          if (t.background) t.background = this.waitFrom(t.background.since);
        }
        return;
      }
    }
  }
}

/** The ids of the tool calls the records' `assistant` lines make. */
function calledIds(records: readonly ChatRecord[]): Set<string> {
  const ids = new Set<string>();
  for (const r of records) {
    if (r.kind !== 'claude' || typeof r.payload === 'string' || !isAssistant(r.payload)) continue;
    for (const block of r.payload.message.content) if (block.type === 'tool_use') ids.add(block.id);
  }
  return ids;
}

type FileEvent = Extract<ServerRecord['payload'], { type: 'read-failed' | 'write-back-refused' }>;

/** What the server says of a registered document's file it could not read or write back: its path and the reason. */
function fileNotice(event: FileEvent): string {
  return event.type === 'read-failed'
    ? `Could not read ${event.path} because ${event.reason}`
    : `Could not write ${event.path} back because ${event.reason}`;
}

/** The steps a reply shows: all but its thinking, which the cue shows while it runs (ruling 2). */
export const shownSteps = (steps: Step[]): Step[] => steps.filter((s) => s.kind !== 'thinking');
