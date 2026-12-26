import type { TimelineItem } from '@/hooks/use-timeline';

/** A project's timeline as read. */
interface Read {
  data: { items: readonly TimelineItem[] } | undefined;
  error: unknown;
}

/**
 * The session a log's address names, by its work item's id (F97): its item and its work, once the
 * timeline is read. `failed` where the read failed, or holds no such work item.
 */
export function sessionIn({ data, error }: Read, sessionId: string) {
  const item = data?.items.find((each) => each.id === sessionId);
  const work = item?.work ?? undefined;
  return { item, work, failed: error !== null || (data !== undefined && work === undefined) };
}
