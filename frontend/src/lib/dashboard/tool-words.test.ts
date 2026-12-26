/** A tool call in words, as the reader says it on a call's line, on the rail and whole (F165.3, F165.4). */

import { expect, test } from 'vitest';
import { callWords, givenText, givenWords, toolName } from '@/lib/dashboard/tool-words';

test('A tool call in words is its tool and the field that says it best, on one line: a command without the directory it changes to, a long path by its end, a pattern with where; on the rail a file by its name', () => {
  expect(['Bash', 'mcp__gitblit__read_file'].map(toolName)).toEqual(['Bash', 'gitblit · read_file']);
  expect(givenWords('Bash', { description: 'Run them', command: 'cd /work/RecipeBox && make test\nmake lint' })).toBe('make test');
  expect(givenWords('Bash', { command: 'cd "/work/a b"; ls' })).toBe('ls');
  expect(givenWords('Bash', { command: 'cd /work/RecipeBox' })).toBe('cd /work/RecipeBox');
  const path = '/work/RecipeBox/recipes/winter/soups/stew-with-dumplings.md';
  expect(givenWords('Read', { file_path: path })).toBe('…/winter/soups/stew-with-dumplings.md');
  expect(givenWords('Read', { file_path: '/work/RecipeBox/stew.md' })).toBe('/work/RecipeBox/stew.md');
  expect(givenWords('Grep', { pattern: 'servings', path: 'recipes/soups/' })).toBe('servings  in soups');
  expect(givenWords('Agent', { description: '', prompt: 'Count the jars' })).toBe('Count the jars');
  expect(givenWords('mcp__pilot__mark', { ids: [3, 4], as: 'done' })).toBe('[3,4]');
  expect(givenWords('ExitPlanMode', {})).toBe('');
  expect(callWords('Edit', { file_path: path })).toBe('Edit stew-with-dumplings.md');
  expect(callWords('ExitPlanMode', {})).toBe('ExitPlanMode');
  expect(givenText({ file_path: 'a.md', edits: [{ to: 'b' }] })).toBe('file_path: a.md\nedits: [{"to":"b"}]');
});
