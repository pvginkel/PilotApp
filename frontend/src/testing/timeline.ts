/** A timeline item as the API gives it, invented, each test's own fields over it. */

import type { Attachment, Block, BodyPart, TimelineConversation, TimelineItem, TimelineUser } from '@/hooks/use-timeline';
import type { components } from '@/lib/api/generated/types';

const LINK = 'https://pilot.example.com/projects/camping/items/1-which-tent';

/** An open item of prose, placed on 20 October 2026 at 11:00 in Amsterdam. */
export function item(over: Partial<TimelineItem> = {}): TimelineItem {
  return {
    id: '00000000-0000-4000-8000-000000000001',
    kind: 'decision',
    form: 'prose',
    title: 'Which tent?',
    body: [],
    link: LINK,
    created_at: '2026-10-20T09:00:00Z',
    seq: 1,
    author: null,
    for_user: null,
    urgent: false,
    folded: false,
    concept: false,
    writing: false,
    awaiting_read: false,
    close_starts_work: false,
    attachments: [],
    clarifications: [],
    after_turn: null,
    cancel: null,
    debriefs: null,
    done: null,
    edited_at: null,
    file_name: null,
    job: null,
    pilots_note: null,
    pilots_work: null,
    read_minutes: null,
    send_alert: null,
    step: null,
    summary: null,
    wait: null,
    word_count: null,
    words: null,
    work: null,
    ...over,
  };
}

/** A part of an item's text, its prose, `section` the heading of the block it stands in. */
export const prose = (markdown: string, section: string | null = null): BodyPart => ({ type: 'prose', markdown, section });

type Timeline = components['schemas']['TimelineSchema.1fdd8ae'];

/** The read of a project's timeline that holds `items`, each with an id of its own, and nothing else. */
export const timeline = (items: TimelineItem[], over: Partial<Timeline> = {}): Timeline => ({
  items,
  conversations: [],
  archive_question: null,
  finished_at: null,
  ready_after: null,
  unhung_attachments: [],
  ...over,
});

/** A Markdown file attached to an item, named by its title. */
export function attachment(title: string): Attachment {
  const name = title.toLowerCase().replaceAll(' ', '-');
  return {
    id: `attachment-${name}`,
    title,
    filename: `${name}.md`,
    content_type: 'text/markdown',
    batch: 1,
    copied_at: '2026-10-20T09:00:00Z',
    link: `https://pilot.example.com/projects/camping/attachments/${name}`,
    size: 24,
    source: null,
  };
}

/** What closed an item at 11:20 in Amsterdam, with no Undo, which would write for itself. */
export function done(over: Partial<NonNullable<TimelineItem['done']>> = {}): NonNullable<TimelineItem['done']> {
  return { at: '2026-10-20T09:20:00Z', by: null, cause: 'answered', undo: false, ...over };
}

/** Pilot, as an answer's or a stop's hand. */
export const PILOT: TimelineUser = { kind: 'agent', handle: 'pilot', name: 'Pilot', initials: 'P', avatar_slot: null };

/** An open decision block of an item's body, with no section of its own. */
export function block(over: Partial<Block> = {}): Block {
  return {
    id: 'D1',
    kind: 'decision',
    confirmation: false,
    options: [],
    section: null,
    answer: null,
    at: null,
    because: null,
    by: null,
    check: null,
    claim: null,
    default: null,
    deferral: null,
    done: null,
    held: null,
    in_chat: null,
    link: null,
    note: null,
    pilots_note: null,
    proposal: null,
    via: null,
    writer_asked: false,
    ...over,
  };
}

/** Why Pilot asks a confirmation, by its reason's code: one that waits on the switch alone, unless it asks under auto pilot too. */
export const because = (code: string, asks_under_autopilot = false): NonNullable<Block['because']> => ({
  code,
  name: `The record’s name of ${code}`,
  description: `The record’s words on ${code}.`,
  asks_under_autopilot,
});

/** An open confirmation's block, asked because auto pilot is off. */
export const confirmation = (over: Partial<Block> = {}): Block =>
  block({ id: 'C1', confirmation: true, proposal: 'Push the release to production', because: because('auto-pilot-off'), ...over });

type PilotsNote = NonNullable<Block['pilots_note']>;

/** Pilot's note on a block or on an item as a whole, of nothing but what the test gives it. */
export function pilotsNote(over: Partial<PilotsNote> = {}): PilotsNote {
  return {
    id: 1,
    at: '2026-10-20T09:00:00Z',
    text: null,
    suggested_answer: null,
    suggested_note: null,
    offer: null,
    offer_taken: false,
    differs: false,
    late: false,
    ...over,
  };
}

/** A decision's or an action's option, a bare label unless the test gives it its line. */
export function option(label: string, over: Partial<Block['options'][number]> = {}): Block['options'][number] {
  return { label, text: null, recommended: false, ...over };
}

type Wait = NonNullable<TimelineItem['wait']>;

/** What an open timed wait waits on, due at noon in Amsterdam, which takes a request. */
export function wait(over: Partial<Wait> = {}): Wait {
  return {
    cards: null,
    states: null,
    due_at: '2026-10-20T10:00:00Z',
    firings: [],
    note: null,
    request: { label: 'Skip wait', open: true, refusal: null },
    ...over,
  };
}

type Work = NonNullable<TimelineItem['work']>;

/** A work item's session while it runs, in the environment "example-1", with no line of its own yet. */
export function work(over: Partial<Work> = {}): Work {
  return {
    state: 'running',
    environment: { id: 'env-1', name: 'example-1' },
    started_at: '2026-10-20T09:00:00Z',
    autopilot: false,
    current_line: null,
    debriefed: false,
    error: null,
    estimate: null,
    held_reason: null,
    held_running: null,
    limit_wait: null,
    note: null,
    nudge_owed: false,
    pilots_own: false,
    progress: [],
    retried: null,
    setup: false,
    stopped_at: null,
    stopped_by: null,
    stopped_cause: null,
    waiting_on_documents: false,
    ...over,
  };
}

type Estimate = NonNullable<Work['estimate']>;

/** The figures of the step running, ten minutes its normal, its slow and its longest over ten timings. */
export function stepFigures(over: Partial<Estimate['step_figures'][number]> = {}): Estimate['step_figures'][number] {
  return { kind: 'code-writer', label: 'Step running', so_far_minutes: 2, normal_minutes: 10, slow_minutes: 10, longest_minutes: 10, timings: 10, ...over };
}

/** What a run still takes, 20 min of 1 h 10 min, one step running as long as usual. */
export function estimate(over: Partial<Estimate> = {}): Estimate {
  return {
    kind: 'code-writer',
    longer_than_usual: null,
    marked: false,
    minutes: 20,
    ran_seconds: 52 * 60,
    run_figures: { so_far_minutes: 52, normal_minutes: 70, slow_minutes: 110 },
    step_figures: [stepFigures()],
    ...over,
  };
}

/** A conversation on the timeline, open, after its last item. */
export function conversation(over: Partial<TimelineConversation> = {}): TimelineConversation {
  return {
    id: '00000000-0000-4000-8000-0000000000c1',
    title: 'Is the build green?',
    environment: { id: 'env-1', name: 'example-1' },
    session: null,
    opened_at: '2026-10-20T09:00:00Z',
    closed_at: null,
    close_cause: null,
    before: null,
    answering: false,
    answering_since: null,
    ...over,
  };
}
