/**
 * An old message's quote tag (F39.3), as a line over a person's message it opens or as a chip inside
 * a text: its icon — an item's, a block's, the handbook's, the journal's, the project document's or
 * an attachment's — and its label. Clicking the line or the chip goes to what it quotes; where no
 * project is shown, as on the dashboard, neither goes anywhere.
 */

import { useContext, type ReactNode } from 'react';
import { BookText, FileText, MessageSquareQuote, NotebookText, Paperclip, SquareCheckBig } from 'lucide-react';
import { useOpenQuote } from '@/hooks/use-open-quote';
import { ShownProjectContext } from '@/hooks/use-project-address';
import type { QuoteRef } from '@/lib/chat/quotes';
import { cn } from '@/lib/utils';

function QuoteIcon({ quote }: { quote: QuoteRef }) {
  const Icon =
    quote.kind === 'item'
      ? MessageSquareQuote
      : quote.kind === 'block'
        ? SquareCheckBig
        : quote.id === 'handbook.md'
          ? NotebookText
          : quote.id === 'journal.md'
            ? BookText
            : quote.id === 'project.md'
              ? FileText
              : Paperclip;
  return <Icon className="icon-cap" aria-hidden />;
}

interface QuoteProps {
  quote: QuoteRef;
  /** Its look, and its look as a button. */
  className: string;
  pressed: string;
  children: ReactNode;
}

const marks = (quote: QuoteRef) => ({ 'data-testid': 'chat.quote', 'data-quote': `${quote.kind} ${quote.id}` });

/** A quote as a button that goes to what it quotes, in the project shown; the quote alone where none is. */
function Quote(props: QuoteProps) {
  const { quote, className, children } = props;
  if (useContext(ShownProjectContext) !== null) return <OpeningQuote {...props} />;
  return (
    <span {...marks(quote)} className={className}>
      <QuoteIcon quote={quote} />
      {children}
    </span>
  );
}

/** The quote as a button on the project's timeline, which says where what it quotes stands. */
function OpeningQuote(props: QuoteProps) {
  return <QuoteButton {...props} onOpen={useOpenQuote()} />;
}

interface QuoteButtonProps extends QuoteProps {
  /** Goes to what the quote names. */
  onOpen: (quote: QuoteRef) => void;
}

export function QuoteButton({ quote, className, pressed, children, onOpen }: QuoteButtonProps) {
  return (
    <button type="button" onClick={() => onOpen(quote)} {...marks(quote)} title="Show it" className={cn(className, pressed)}>
      <QuoteIcon quote={quote} />
      {children}
    </button>
  );
}

/** Over a person's message: a quote it opens with, muted, one line. */
export function QuoteLine({ quote }: { quote: QuoteRef }) {
  return (
    <Quote quote={quote} className="mb-1 flex max-w-full items-baseline gap-1.5 text-left text-sm/[1.6] text-muted-foreground" pressed="hover:[&>span]:underline">
      <span className="truncate">{quote.label}</span>
    </Quote>
  );
}

/** Inside text: an inline chip in the primary's tint. */
export function QuoteChip({ quote, label }: { quote: QuoteRef; label: ReactNode }) {
  return (
    <Quote
      quote={quote}
      className="mx-0.5 inline-flex max-w-full items-baseline gap-1 rounded-md bg-primary-muted px-1.5 align-baseline text-[0.92em] leading-[1.45] text-primary-muted-foreground"
      pressed="hover:bg-primary-muted-strong"
    >
      <span className="truncate">{label}</span>
    </Quote>
  );
}
