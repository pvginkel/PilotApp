/**
 * A conversation's words as Markdown (F165.4; the mockup's `reader.js`, `MD`), the agent's prose, and a
 * message's, whose single line breaks stay. The text is data, not the record's: HTML shows as its text, an
 * image as its name, a link of the web's opens in a new tab and any other is its words, so that nothing in it
 * is run or fetched. The app's own words are drawn by `shared/markdown.tsx`.
 */

import { memo } from 'react';
import ReactMarkdown, { type Components } from 'react-markdown';
import { htmlAsTextPlugins, typedPlugins } from '@/components/shared/markdown-syntax';
import { cn } from '@/lib/utils';

const WEB = /^https?:\/\//i;

/** An image's name: its words, else its file's. */
const imageName = (alt: string | undefined, src: unknown): string => (alt !== undefined && alt !== '' ? alt : typeof src === 'string' ? src.replace(/[?#].*$/, '').split('/').at(-1)! : '');

const components: Components = {
  a: ({ href, children }) =>
    href !== undefined && WEB.test(href) ? (
      <a href={href} target="_blank" rel="noreferrer">
        {children}
      </a>
    ) : (
      <>{children}</>
    ),
  img: ({ alt, src }) => <>[image: {imageName(alt, src)}]</>,
};

export const TranscriptProse = memo(function TranscriptProse({ text, typed = false, className }: { text: string; /** The text is a message: a single line break stays a break. */ typed?: boolean; className?: string }) {
  return (
    <div className={cn('prose rd-prose', className)}>
      <ReactMarkdown remarkPlugins={typed ? typedPlugins : htmlAsTextPlugins} components={components}>
        {text}
      </ReactMarkdown>
    </div>
  );
});
