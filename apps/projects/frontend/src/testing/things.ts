/** What a link of Pilot's own names, invented: a thing of the record's, each test's own fields over it, and a link as read. */

import type { Permalink, Thing } from '@/hooks/use-permalink';

type Project = NonNullable<Permalink['project']>;

/** A project as a link's read names it, by its folder. */
const projectAt = (id: string, address: string, name: string): Project => ({ id, address, name, link: `https://pilot.example.com/projects/${address}` });

/** The project shown (on-timeline.tsx), and another. */
export const CAMPING = projectAt('00000000-0000-4000-8000-0000000000a1', 'camping', 'Camping');
export const WOOD = projectAt('00000000-0000-4000-8000-0000000000a2', 'wood', 'Wood');

/** The link at `path` of a project, the one shown unless given. */
export const linkTo = (path: string, project = CAMPING): string => `${project.link}/${path}`;

export const thing = (kind: Thing['kind'], path: string, name: string, over: Partial<Thing> = {}): Thing => ({
  kind,
  name,
  title: name,
  link: linkTo(path),
  excerpt: null,
  gone: false,
  item: null,
  block: null,
  task: null,
  note: null,
  attachment: null,
  role: null,
  ...over,
});

/** The item of an item, and of a block of its document. */
export const itemOf = (seq: number, kind: NonNullable<Thing['item']>['kind']): Thing['item'] => ({ id: `item-${seq}`, seq, kind, icon_kind: kind });

/** A notice whose title is longer than a link to it shows, and that title cut at 80. */
export const TENT = thing('item', 'items/3-which-tent', 'Which tent we take to the lake this summer, the light dome or the roomy tunnel with its porch and vents', { item: itemOf(3, 'notice') });
export const TENT_CUT = 'Which tent we take to the lake this summer, the light dome or the roomy tunnel w…';

/** The link `href` as read: to `named` of a project, the one shown unless given; to nothing where it is null. */
export const readOf = (named: Thing | null, href = named?.link ?? '', project: Project | null = CAMPING): Permalink => ({ link: href, own: true, project, thing: named });
