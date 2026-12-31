import type { Wants } from 'pilot-core-frame';

/**
 * What the tiny app wants of the shell's page at an address, from its first drawing on: on a phone its home has the bar,
 * and its log stands alone, as a project of today's app does. A ship is in the title.
 */
export function wantsAt(name: string, pathname: string): Wants {
  const [, ship] = /\/ships\/(\w+)$/.exec(pathname) ?? [];
  return { title: ship && `Ship ${ship}`, navigation: pathname !== `/${name}/log`, homeBar: pathname === `/${name}` };
}
