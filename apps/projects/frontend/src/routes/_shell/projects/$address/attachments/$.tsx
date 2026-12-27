/**
 * An attachment's address under its project's: its link's, `attachments/<batch>/<filename>`, its
 * path in the project's folder (F185.1), or by its id, as a draft's material, hung on nothing until
 * Create project, is opened (F36.6). The project's route opens it in the overlay, wherever it
 * hangs, once it is read what the address names; this route draws nothing of its own.
 */

import { createFileRoute } from '@tanstack/react-router';
import { readFirst, readThing } from '@/lib/screen-reads';

export const Route = createFileRoute('/_shell/projects/$address/attachments/$')({
  loader: readFirst(({ address, _splat: path }: { address: string; _splat: string }, pathname) => readThing(address, pathname, path)),
});
