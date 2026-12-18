/**
 * The helpers the project head's tests share.
 */

import type { Locator } from '@playwright/test';
import type { People } from '../../support/people';
import type { ProjectHeadPage } from '../../support/page-objects/project-head-page';
import type { TimelinePage } from '../../support/page-objects/timeline-page';
import { lift } from '../../support/chips';
import { expect } from '../../support/fixtures';
import { makeUnique } from '../../support/helpers';
import type { Projects } from '../../support/projects';

type Status = 'pending' | 'in_progress' | 'done';
type Note = { id: string; summary: string; content: string };

export const note = (id: string): Note => ({ id, summary: `Summary ${id}`, content: `Content ${id}` });
export const UNATTENDED = 'Unattended: Pilot creates, finishes and archives this project itself';
export const step = (id: string, status: Status, notes: Note[] = []) => ({ id, title: `Step ${id}`, status, notes });

/** The Draft chip's words against a "for" chip's, a chip of the shared style, on an item of another project. */
export async function draftChipAgainstShared(
  people: People,
  projects: Projects,
  projectHead: ProjectHeadPage,
  timeline: TimelinePage,
): Promise<void> {
  const me = await people.signIn();
  const id = await projects.makeWithSession({ name: makeUnique('Chips'), members: [me.handle!, 'ada'] });
  const notice = await projects.place(id, { kind: 'notice', title: 'For Ada', text: '---\nfor: ada\n---\n\nA note for Ada.\n' });
  const draft = await projects.make({ name: makeUnique('Draft'), state: 'draft', members: [me.handle!] });
  await timeline.open(id);
  const shared = await lift(timeline.item(notice).forUser);

  await projectHead.open(draft);
  const own = await lift(projectHead.draft);
  expect(own.lift - shared.lift).toBeCloseTo(1, 1);
  expect(own.height).toBeCloseTo(shared.height, 1);
}

export async function boxOf(locator: Locator): Promise<{ x: number; y: number; width: number; height: number }> {
  return (await locator.boundingBox())!;
}
