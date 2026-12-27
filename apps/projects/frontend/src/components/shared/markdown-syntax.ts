/**
 * The syntax the app reads Markdown by, whichever renderer draws it: GFM, and the two readings of a text
 * that is no document of the record's. A person's own words are read as they typed them; a conversation's
 * text, which is data, with its HTML as its text, and its lines as Markdown has them.
 */

import type { Options } from 'react-markdown';
import remarkGfm from 'remark-gfm';

/** GFM, but only a double `~` strikes text out: a single one, as in `[!-~]+`, stays as written (P-139). */
export const remarkPlugins: Options['remarkPlugins'] = [[remarkGfm, { singleTilde: false }]];

/** A node of the Markdown's syntax tree, as these readings read one. */
interface SyntaxNode {
  type: string;
  value?: string;
  children?: SyntaxNode[];
}

/** The nodes whose children are blocks, where HTML stands as a block of its own. */
const FLOW = new Set(['root', 'blockquote', 'listItem', 'footnoteDefinition']);

/** A text's lines, a break between each two. */
function lines(value: string): SyntaxNode[] {
  return value.split(/\r?\n|\r/).flatMap((line, index): SyntaxNode[] => {
    const text: SyntaxNode[] = line === '' ? [] : [{ type: 'text', value: line }];
    return index === 0 ? text : [{ type: 'break' }, ...text];
  });
}

/** The HTML in `parent` as its text, and, where `breaks`, each line break of its words one. */
function textIn(parent: SyntaxNode, breaks: boolean) {
  parent.children = parent.children!.flatMap((child) => {
    if (child.type === 'html') {
      const text = lines(child.value!);
      return FLOW.has(parent.type) ? [{ type: 'paragraph', children: text }] : text;
    }
    if (breaks && child.type === 'text') return lines(child.value!);
    if (child.children !== undefined) textIn(child, breaks);
    return [child];
  });
}

/**
 * A person's words as they typed them (F186.2): a single line break stays a break, where Markdown
 * would join the two lines, and HTML is its text, a block of it a paragraph.
 */
function remarkTyped() {
  return (tree: SyntaxNode) => textIn(tree, true);
}

/** HTML as its text, a block of it a paragraph. */
function remarkHtmlAsText() {
  return (tree: SyntaxNode) => textIn(tree, false);
}

export const typedPlugins: Options['remarkPlugins'] = [...remarkPlugins, remarkTyped];

export const htmlAsTextPlugins: Options['remarkPlugins'] = [...remarkPlugins, remarkHtmlAsText];
