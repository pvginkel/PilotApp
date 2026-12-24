/** The icon of a timeline item's kind (F12.1); each as a line draws it is the timeline's specs'. */

import { Hand, MessageCircleQuestion } from 'lucide-react';
import { expect, test } from 'vitest';
import { kindIconOf, kindOf } from '@/components/timeline/kinds';
import type { Block } from '@/hooks/use-timeline';
import { block, item } from '@/testing/timeline';

type Ask = Block['kind'];

const documentOf = (...asks: Ask[]) =>
  item({ kind: 'document', body: asks.map((kind, index) => ({ type: 'block', block: block({ id: `${kind}-${index}`, kind }) })) });

// Each document's first ask is another than its icon's, and a decision and a question share the bubble.
test.each<{ words: string; asks: Ask[]; most: Ask; icon: ReturnType<typeof kindIconOf> }>([
  { words: 'an action and a decision', asks: ['action', 'decision'], most: 'decision', icon: MessageCircleQuestion },
  { words: 'an action and a question', asks: ['action', 'question'], most: 'question', icon: MessageCircleQuestion },
  { words: 'a decision and two actions', asks: ['decision', 'action', 'action'], most: 'action', icon: Hand },
])('a document of $words has the icon of its most common ask, a tie going to a decision or a question before an action, and a link to it the same', ({ asks, most, icon }) => {
  expect(kindOf(documentOf(...asks)).icon).toBe(icon);
  expect(kindIconOf(most)).toBe(icon);
});
