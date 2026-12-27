/** A one-ask item's choice before its Send (use-choice.ts; F32.3), kept in the browser while the item is open. */

import { expect, test } from 'vitest';
import { useChoice, useNoChoice } from '@/hooks/use-choice';
import { mount } from '@/testing/mount';

const FIELD = 'tent-item/D1';

/** The item's options, `done` where it is answered, which draws none of them. */
function Item({ done }: { done: boolean }) {
  const { answer, choose } = useChoice(FIELD);
  useNoChoice(done ? FIELD : null);
  if (done) return <p>Answered</p>;
  return ['Dome', 'Tunnel'].map((option) => (
    <button key={option} type="button" data-chosen={answer === option} onClick={() => choose(option)}>
      {option}
    </button>
  ));
}

test('a choice is dropped once its item is answered elsewhere, so that an Undo brings the item back with nothing chosen', async () => {
  const kept = () => JSON.parse(localStorage.getItem('pilot.unsent') ?? '{}') as Record<string, unknown>;
  const screen = await mount(<Item done={false} />);
  await screen.getByRole('button', { name: 'Tunnel' }).click();
  await expect.element(screen.css('[data-chosen="true"]')).toHaveTextContent('Tunnel');
  expect(kept()).toEqual({ [`${FIELD}/choice`]: { answer: 'Tunnel', typing: false } });

  await screen.rerender(<Item done />);
  await expect.element(screen.getByText('Answered')).toBeVisible();
  expect(kept()).toEqual({});

  await screen.rerender(<Item done={false} />);
  await expect.element(screen.getByRole('button')).toHaveLength(2);
  await expect.element(screen.css('[data-chosen="true"]')).not.toBeInTheDocument();
});
