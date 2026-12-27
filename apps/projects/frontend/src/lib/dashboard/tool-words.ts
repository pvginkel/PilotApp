/**
 * A tool call in words, as the reader says it (F165.3, F165.4; the mockup's `reader.js`, `toolName`,
 * `toolSummary` and `short`): the tool, an MCP server's by its server and its own name; what it was given
 * on one line, the field that says it best, else the first; and all it was given, a field after another.
 * The tools named here are Claude Code's own. Pure, with no DOM.
 */

/** What a tool call was given, by the names of its fields. */
export type Given = Readonly<Record<string, unknown>>;

/** The fields that say what a call of each tool is of, the best first. */
const TELLING: ReadonlyMap<string, readonly string[]> = new Map([
  ['Bash', ['command']],
  ['Read', ['file_path']],
  ['Edit', ['file_path']],
  ['MultiEdit', ['file_path']],
  ['Write', ['file_path']],
  ['NotebookEdit', ['notebook_path']],
  ['Grep', ['pattern']],
  ['Glob', ['pattern']],
  ['Agent', ['description', 'prompt']],
  ['Task', ['description', 'prompt']],
  ['WebFetch', ['url']],
  ['WebSearch', ['query']],
  ['Skill', ['skill']],
  ['ToolSearch', ['query']],
]);

/** The longest path said whole, and the parts of a longer one that are kept, its last. */
const LONG_PATH = 48;
const PARTS_KEPT = 3;

/** The directory a command changes to first, which says nothing of what it does. */
const CHANGES_TO = /^\s*cd\s+("[^"]*"|'[^']*'|\S+)\s*(&&|;)\s*/;

/** A tool by its name, "Bash", or by its server's and its own, "pilot · read_view". */
export const toolName = (tool: string): string => tool.replace(/^mcp__/, '').replaceAll('__', ' · ');

const said = (value: unknown): string => (typeof value === 'string' ? value : JSON.stringify(value));

const firstLine = (text: string): string => text.split('\n', 1)[0];

const isPath = (field: string): boolean => field.endsWith('_path');

/** A path's last part, its file's name. */
const fileOf = (path: string): string => path.replace(/\/+$/, '').split('/').at(-1)!;

function pathWords(path: string): string {
  const parts = path.split('/');
  return path.length > LONG_PATH && parts.length > PARTS_KEPT + 1 ? `…/${parts.slice(-PARTS_KEPT).join('/')}` : path;
}

/** The field that says what the call was of; none where it was given nothing. */
function tellingOf(tool: string, given: Given): { field: string; words: string } | null {
  const field = TELLING.get(tool)?.find((each) => typeof given[each] === 'string' && given[each] !== '') ?? Object.keys(given)[0];
  return field === undefined ? null : { field, words: firstLine(said(given[field])) };
}

/** What a call of `tool` was given, on one line: the command, the path, the pattern and where, the description; '' where it was given nothing. */
export function givenWords(tool: string, given: Given): string {
  const telling = tellingOf(tool, given);
  if (telling === null) return '';
  const { field, words } = telling;
  if (isPath(field)) return pathWords(words);
  if (tool === 'Bash') return words.replace(CHANGES_TO, '') || words;
  if (tool === 'Grep' && typeof given.path === 'string') return `${words}  in ${fileOf(given.path)}`;
  return words;
}

/** The tool and what it was given, shorter, for a line of the rail: a file by its name alone. */
export function callWords(tool: string, given: Given): string {
  const telling = tellingOf(tool, given);
  const words = telling !== null && isPath(telling.field) ? fileOf(telling.words) : givenWords(tool, given);
  return `${toolName(tool)} ${words}`.trimEnd();
}

/** All a call was given, each field after its name on a line of its own. */
export const givenText = (given: Given): string =>
  Object.entries(given)
    .map(([field, value]) => `${field}: ${said(value)}`)
    .join('\n');
