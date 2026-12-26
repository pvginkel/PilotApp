/**
 * Invented tests in the two shapes Playwright gives a test, for the rules of listed-tests.ts and
 * selected-tests.ts that are called with their arguments: what a reporter is handed, and the text a
 * grep is matched against. That Playwright's own have these shapes is the nested runs' to show
 * (nested-runs.ts).
 */

import type { FullConfig, Suite, TestCase } from '@playwright/test/reporter';

export interface InventedTest {
  /** As the lists have it. */
  name: string;
  /** What Playwright matches a grep against. */
  grepped: string;
  /** What a reporter is handed. */
  reported: TestCase;
}

/** A describe or a title, and the tags it has itself. */
type Part = string | [title: string, ...tags: string[]];

/** A test of the spec at `path`, by its describes and its title. */
export function inventedTest(path: string, parts: Part[], outcome: ReturnType<TestCase['outcome']> = 'expected'): InventedTest {
  const file = path.replace(/^tests\//, '');
  const split = parts.map((part) => (typeof part === 'string' ? [part] : part));
  const titles = split.map(([title]) => title);
  return {
    name: [path, ...titles].join(' › '),
    grepped: ['invented', file, ...split.flat()].join(' '),
    reported: {
      titlePath: () => ['', 'invented', file, ...titles],
      tags: split.flatMap(([, ...tags]) => tags),
      outcome: () => outcome,
    } as TestCase,
  };
}

/** What a reporter is begun with by a run of these tests. */
export function begun(tests: InventedTest[]): [FullConfig, Suite] {
  return [{} as FullConfig, { allTests: () => tests.map(({ reported }) => reported) } as Suite];
}
