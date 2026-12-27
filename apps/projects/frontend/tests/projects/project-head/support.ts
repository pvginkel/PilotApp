/**
 * The helpers the project head's tests share.
 */

import type { Locator } from '@playwright/test';

type Status = 'pending' | 'in_progress' | 'done';
type Note = { id: string; summary: string; content: string };

export const note = (id: string): Note => ({ id, summary: `Summary ${id}`, content: `Content ${id}` });
export const step = (id: string, status: Status, notes: Note[] = []) => ({ id, title: `Step ${id}`, status, notes });

export async function boxOf(locator: Locator): Promise<{ x: number; y: number; width: number; height: number }> {
  return (await locator.boundingBox())!;
}
