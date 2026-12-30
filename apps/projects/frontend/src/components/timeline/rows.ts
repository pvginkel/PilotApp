/**
 * The timeline's rows (F9): a date divider per day in the browser's time zone, and a step divider
 * where the step changes, its label the title of the plan task the items under it serve. An item
 * serving none starts no divider and ends no step: the next item of the same step starts none. No
 * divider falls between consecutive work items: a run of them stands under its last member's
 * date and step dividers, placed before the run (F9.1). A conversation stands among the lines
 * where it opened (F150.24): under the date divider of the day it opened, starting no step divider
 * and ending no step, and a run of work items it stands in is two runs.
 */

import { isLine, type TimelineConversation, type TimelineItem } from '@/hooks/use-timeline';

/** What a row draws: a line, or a conversation. */
type Entry = { type: 'item'; item: TimelineItem } | { type: 'conversation'; conversation: TimelineConversation };

export type Row =
  | { type: 'day'; key: string; label: string }
  | { type: 'step'; key: string; title: string }
  | { type: 'item'; key: string; item: TimelineItem }
  | { type: 'conversation'; key: string; conversation: TimelineConversation };

/** The lines and conversations the rows draw, in their order, and the conversations under the archive question. */
export interface Placed {
  rows: Entry[];
  /** Opened after the finish that placed the archive question, in the order they opened. */
  under: TimelineConversation[];
}

/**
 * Where the timeline draws its lines and its conversations: every line but the archive question
 * `question`, which is drawn apart, in its order, and each conversation before the item the read
 * places it before (`before`), else after the last, those before the same item in the order they
 * opened. Before an item that is no line, one of Pilot's jobs, it stands where that item falls
 * among the lines, and lines that come after that item come in under it. One placed before the
 * archive question, or an item before it, stands among the rows; one placed after it, or after the
 * last item, opened after the finish and stands under it.
 */
export function placedOf(items: TimelineItem[], conversations: TimelineConversation[], question: string | null): Placed {
  const before = new Map<string | null, TimelineConversation[]>();
  for (const conversation of conversations) before.set(conversation.before, [...(before.get(conversation.before) ?? []), conversation]);
  const placed: Placed = { rows: [], under: [] };
  let finished = false;
  const stand = (at: string | null) => {
    for (const conversation of before.get(at) ?? []) {
      if (finished) placed.under.push(conversation);
      else placed.rows.push({ type: 'conversation', conversation });
    }
  };
  for (const item of items) {
    stand(item.id);
    if (item.id === question) finished = true;
    else if (isLine(item)) placed.rows.push({ type: 'item', item });
  }
  stand(null);
  return placed;
}

const DAY = new Intl.DateTimeFormat('en-GB', { weekday: 'long', day: 'numeric', month: 'long' });

export function rowsOf(entries: Entry[]): Row[] {
  const rows: Row[] = [];
  let day: string | null = null;
  let step: string | null = null;
  for (const run of runsOf(entries)) {
    const last = run[run.length - 1];
    // Keyed by the run's first member, which a run that grows keeps.
    const first = idOf(run[0]);
    const date = new Date(last.type === 'item' ? last.item.created_at : last.conversation.opened_at);
    if (date.toDateString() !== day) {
      day = date.toDateString();
      rows.push({ type: 'day', key: `day:${first}`, label: DAY.format(date) });
    }
    if (last.type === 'item' && last.item.step !== null && last.item.step.id !== step) {
      step = last.item.step.id;
      rows.push({ type: 'step', key: `step:${first}`, title: last.item.step.title });
    }
    for (const entry of run) {
      rows.push(
        entry.type === 'item'
          ? { type: 'item', key: entry.item.id, item: entry.item }
          : { type: 'conversation', key: `conversation:${entry.conversation.id}`, conversation: entry.conversation },
      );
    }
  }
  return rows;
}

const idOf = (entry: Entry) => (entry.type === 'item' ? entry.item.id : entry.conversation.id);

const isWork = (entry: Entry | undefined) => entry?.type === 'item' && entry.item.kind === 'work';

/** The entries in their order, each alone but consecutive work items, which are one run. */
function runsOf(entries: Entry[]): Entry[][] {
  const runs: Entry[][] = [];
  for (const entry of entries) {
    const run = runs.at(-1);
    if (isWork(entry) && isWork(run?.[0])) run!.push(entry);
    else runs.push([entry]);
  }
  return runs;
}

/** The items the banner names, the first and how many more: the open urgent ones that are not Pilot's; none on a finished project (F10.2). */
export const urgentIn = (items: TimelineItem[], finishedAt: string | null): TimelineItem[] =>
  finishedAt === null ? items.filter((item) => item.urgent && item.done === null && item.pilots_work === null) : [];
