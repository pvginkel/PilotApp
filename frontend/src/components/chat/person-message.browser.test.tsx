/** A person's words in the chat (person-message.tsx; mockup M3): the opening prompt's bubble, its hue and no frame, a step deeper in tint, its tail at the foot; and Pilot's mark, which stands under his reply as theirs stands under it. */

import { expect, test } from 'vitest';
import { commands } from 'vitest/browser';
import { PersonMessage } from '@/components/chat/person-message';
import { chatPeople } from '@/components/chat/people';
import { Avatar } from '@/components/shared/avatar';
import { Opening } from '@/components/timeline/opening';
import { STARTED } from '@/testing/chat';
import { coloursOf, cssColour, hue, lightness } from '@/testing/colours';
import { mount } from '@/testing/mount';
import { ADA, OnTimeline } from '@/testing/on-timeline';
import { item } from '@/testing/timeline';

const PEOPLE = chatPeople({ handle: 'ada', name: 'Ada Example', initials: 'AE', avatar_slot: 1 }, []);

for (const theme of ['light', 'dark'] as const) {
  test(`a person’s words are drawn as the opening prompt is, unframed, on the primary’s tint a step ${theme === 'light' ? 'darker' : 'lighter'}, the tail at the foot; Pilot’s mark in the primary blue, ${theme}`, async () => {
    await commands.emulateMedia({ colorScheme: theme });
    const screen = await mount(
      <OnTimeline>
        <Opening item={item({ kind: 'opening', title: null, author: ADA, words: 'Let us plan the summer trip.' })} fresh={false} flash={false} onFlashed={() => {}} />
        <PersonMessage record={{ message: 'Which tent do we take?', author: 'ada', at: STARTED }} fresh={false} people={PEOPLE} />
        <Avatar who="pilot" size="xs" />
      </OnTimeline>,
    );
    await expect.poll(() => document.documentElement.dataset.theme).toBe(theme);

    const message = screen.getByTestId('chat.person.text').element();
    const prompt = screen.getByTestId('timeline.opening').css('.bubble').element();
    const { borderTopWidth, borderRadius } = getComputedStyle(message);
    expect(borderTopWidth).toBe('0px');
    // Round but at the foot's right, its tail, from the top left on.
    expect(borderRadius).toBe('14px 14px 4px');
    expect(getComputedStyle(prompt).backgroundColor).toBe(cssColour('hsl(var(--primary-muted))'));
    const [mine, opening] = [message, prompt].map((each) => coloursOf(each).background);
    expect(Math.abs(hue(mine) - hue(opening))).toBeLessThan(4);
    if (theme === 'light') expect(lightness(mine)).toBeLessThan(lightness(opening));
    else expect(lightness(mine)).toBeGreaterThan(lightness(opening));

    // Pilot's mark: its lines the primary blue, the light theme's in its strong shade (D179), its circle grey.
    const mark = screen.css('.avatar.pilot').element();
    const blue = cssColour(theme === 'light' ? 'hsl(var(--primary-strong))' : 'hsl(var(--primary))');
    expect(getComputedStyle(mark).color).toBe(blue);
    expect(getComputedStyle(mark.querySelector('path')!).stroke).toBe(blue);
    expect(getComputedStyle(mark).backgroundColor).toBe(cssColour('hsl(var(--avatar-pilot))'));
  });
}
