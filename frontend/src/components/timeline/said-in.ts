/** What a person said to a one-ask item, as its done line retells it under its title (item.tsx). */

import { isOneAsk } from '@/components/timeline/kinds';
import { blocksOf, DEFERRED, type TimelineItem, type TimelineUser } from '@/hooks/use-timeline';

interface Said {
  by: TimelineUser;
  words: string;
  note: string | null;
}

/**
 * A person's answer to a one-ask item, which its line shows under its title, and its note; never what Pilot did. A confirmation's Yes or
 * No is no words: only its reason is.
 */
export function saidIn(item: TimelineItem): Said | null {
  if (!isOneAsk(item)) return null;
  const [block] = blocksOf(item);
  if (block === undefined || block.by === null || block.by.kind === 'agent') return null;
  const words =
    item.kind === 'confirmation' || block.answer === null
      ? ''
      : block.answer === DEFERRED
        ? // The API gives a deferred block its deferral; a title of none is the project's end.
          `Deferred to ${block.deferral!.title ?? "the project's end"}`
        : block.answer;
  if (words === '' && block.note === null) return null;
  return { by: block.by, words, note: block.note };
}
