/**
 * What the page a test draws copies. The files of a run stand side by side in one browser, whose
 * clipboard is one for all of them: read back, it holds whatever file copied last. So a copy is read
 * from the write itself, which goes to the browser, and answers once the browser has it.
 */

import { onTestFinished, vi } from 'vitest';

/** The copies from here to the test's end: the last one's text, and its HTML. */
export function copies() {
  const words = vi.spyOn(navigator.clipboard, 'writeText');
  const items = vi.spyOn(navigator.clipboard, 'write');
  onTestFinished(() => {
    words.mockRestore();
    items.mockRestore();
  });
  const held = async (type: string) => {
    const [[item]] = items.mock.lastCall!;
    await items.mock.results.at(-1)!.value;
    return (await item!.getType(type)).text();
  };
  return {
    text: async () => {
      if (items.mock.lastCall !== undefined) return held('text/plain');
      await words.mock.results.at(-1)!.value;
      return words.mock.lastCall![0];
    },
    html: () => held('text/html'),
  };
}
