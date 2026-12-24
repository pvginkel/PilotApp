/** A timeline item as the API gives it, invented, each test's own fields over it. */

import type { TimelineItem } from '@/hooks/use-timeline';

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
