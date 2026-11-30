import type { Reaction } from '../actors/characterModel';

/**
 * Little street scenes to watch: a lovers' tiff, Bessa chasing a debt, a serenade, a gull
 * stealing a pie. Each is a few lines with body language between two neighbours who happen
 * to be standing near you; the people around react too. They make the street feel like it
 * has lives of its own, and they are funny.
 *
 * In `say`, {a} and {b} are the two people's short names, {me} is yours.
 */
export interface SceneStep {
  /** Who acts: the first or second person in the scene. */
  who: 0 | 1;
  say?: string;
  react?: Reaction;
  /** The other one reacts too, a beat later. */
  other?: Reaction;
  /** This person walks off a few steps (storming away, running from a debt). */
  leave?: 'storm' | 'run';
  /** The crowd around reacts. */
  crowd?: 'laugh' | 'shock' | 'cheer';
  /** Seconds before the next step. */
  wait?: number;
}

export interface SceneDef {
  id: string;
  /** Who can play it: a pair who are sweethearts, a named first person, or anyone. */
  cast: 'couple' | 'any' | { first: string };
  /** Only at these hours (inclusive start, exclusive end). */
  hours?: [number, number];
  steps: SceneStep[];
}

export const SCENES: SceneDef[] = [
  {
    id: 'tiff', cast: 'couple', steps: [
      { who: 0, say: 'You said you\'d be home by six!', react: 'angry', other: 'shrug' },
      { who: 1, say: 'I was! Nearly!', react: 'shrug' },
      { who: 0, say: 'NEARLY?', react: 'angry', crowd: 'laugh' },
      { who: 1, say: 'Oh, I can\'t talk to you when you\'re like this!', react: 'angry', leave: 'storm' },
      { who: 0, say: 'Don\'t you walk away from me!', react: 'angry', wait: 2.6 },
    ],
  },
  {
    id: 'making-up', cast: 'couple', steps: [
      { who: 0, say: 'I picked you a flower. Well. A weed.', react: 'shrug', other: 'love' },
      { who: 1, say: 'Oh, you soft thing.', react: 'love' },
      { who: 0, say: 'Don\'t tell anyone.', react: 'love', crowd: 'cheer' },
    ],
  },
  {
    id: 'debt', cast: { first: 'bessa' }, steps: [
      { who: 0, say: 'Oi! {b}! Fourpence, you owe me!', react: 'angry', other: 'shock' },
      { who: 1, say: 'Put it on the slate, Bessa!', react: 'shrug' },
      { who: 0, say: 'The slate\'s FULL!', react: 'angry', crowd: 'laugh' },
      { who: 1, say: 'Look over there! A sovereign!', react: 'shock', leave: 'run' },
      { who: 0, say: 'I\'ll have it out of your hide!', react: 'angry', wait: 2.6 },
    ],
  },
  {
    id: 'serenade', cast: 'any', hours: [17, 24], steps: [
      { who: 0, say: '♪ Oh my darling, oh my darling... ♪', react: 'love', other: 'shock' },
      { who: 0, say: '♪ ...oh my darling {b}-entine! ♪', react: 'cheer', crowd: 'laugh' },
      { who: 1, say: 'Have you been at the gin again?', react: 'laugh' },
      { who: 0, say: 'Only a little. For courage.', react: 'shrug' },
    ],
  },
  {
    id: 'gull', cast: 'any', hours: [6, 20], steps: [
      { who: 0, say: 'Mmm. A hot pie. Finally.', react: 'love' },
      { who: 0, say: 'AAH! The gull! The gull\'s got my pie!', react: 'shock', crowd: 'laugh', other: 'laugh' },
      { who: 1, say: 'Hah! They\'re organised, those gulls.', react: 'laugh' },
      { who: 0, say: 'That was my dinner.', react: 'sad' },
    ],
  },
  {
    id: 'slip', cast: 'any', steps: [
      { who: 0, say: 'Whoa, whoa, WHOA!', react: 'shock', crowd: 'laugh', other: 'shock' },
      { who: 1, say: 'You all right?', react: 'shrug' },
      { who: 0, say: 'Meant to do that. Checking the cobbles.', react: 'nod', crowd: 'laugh' },
    ],
  },
  {
    id: 'boast', cast: 'any', steps: [
      { who: 0, say: 'I carried three crates at once today.', react: 'talk' },
      { who: 1, say: 'Three? I carried four.', react: 'talk' },
      { who: 0, say: 'Four?! Well, mine were full of anvils.', react: 'cheer', crowd: 'laugh' },
      { who: 1, say: 'Mine were full of BIGGER anvils.', react: 'cheer' },
    ],
  },
  {
    id: 'rumour', cast: 'any', steps: [
      { who: 0, say: 'Psst. Have you heard about {me}?', react: 'talk', other: 'shock' },
      { who: 1, say: 'No! What?', react: 'shock' },
      { who: 0, say: 'Me neither. That\'s what\'s suspicious.', react: 'shrug', crowd: 'laugh' },
    ],
  },
  {
    id: 'hat', cast: 'any', steps: [
      { who: 0, say: 'My hat! The wind\'s got my hat!', react: 'shock', crowd: 'laugh' },
      { who: 1, say: 'It\'s on your head.', react: 'shrug' },
      { who: 0, say: '...So it is. Carry on.', react: 'nod', crowd: 'laugh' },
    ],
  },
];
