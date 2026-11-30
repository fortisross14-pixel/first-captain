/**
 * Name tags over people in the street: a first name (or what they are, for strangers), a
 * mark for how you stand with them, and their mood today. Shown for the few people nearest
 * you and for whoever the pointer is over, so the street reads at a glance without tapping.
 */
export type TagMark = 'story' | 'friend' | 'love' | 'rival' | 'family' | null;
export type TagMood = 'sunny' | 'grumpy' | 'ill' | 'tipsy' | 'sad' | null;

export interface TagInfo {
  key: string;
  name: string;
  mark: TagMark;
  mood: TagMood;
  /** What they are doing, shown only on hover. */
  doing?: string;
  hover?: boolean;
}

const MARK: Record<Exclude<TagMark, null>, { svg: string; title: string }> = {
  story: { svg: '<path d="M12 4v10M12 18.5v.5" stroke-width="3"/>', title: 'Has something for you' },
  friend: { svg: '<path d="M7 12.5l3.2 3.2L17 9"/>', title: 'Friend' },
  love: { svg: '<path d="M12 19s-6-3.8-6-8.4A3.4 3.4 0 0 1 12 8.4a3.4 3.4 0 0 1 6 2.2c0 4.6-6 8.4-6 8.4z" fill="currentColor"/>', title: 'Sweetheart' },
  rival: { svg: '<path d="M13 4 7 13h4.5l-1 7 6.5-9h-4.5z" fill="currentColor"/>', title: 'Rival' },
  family: { svg: '<path d="M5 12l7-6 7 6M7 11v8h10v-8"/>', title: 'Family' },
};
const MOOD: Record<Exclude<TagMood, null>, { svg: string; title: string }> = {
  sunny: { svg: '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4"/>', title: 'In a good mood' },
  grumpy: { svg: '<path d="M7 16h9a3 3 0 0 0 .4-6A5 5 0 0 0 7 9.5 3.3 3.3 0 0 0 7 16z"/><path d="M10 19l-1 2M14 19l-1 2"/>', title: 'In a foul mood' },
  ill: { svg: '<path d="M9 4h6M10 4v5l-4 9a2 2 0 0 0 2 3h8a2 2 0 0 0 2-3l-4-9V4"/>', title: 'Unwell' },
  tipsy: { svg: '<path d="M7 4h10l-1.5 7a3.5 3.5 0 0 1-7 0zM12 14v6M8.5 20h7"/>', title: 'Had a few' },
  sad: { svg: '<path d="M12 4c2.5 4 5 6.5 5 9.5a5 5 0 0 1-10 0C7 10.5 9.5 8 12 4z"/>', title: 'Low' },
};

const icon = (svg: string, cls: string, title: string) =>
  `<i class="${cls}" title="${title}"><svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${svg}</svg></i>`;

export class Tags {
  private readonly layer: HTMLElement;
  private readonly els = new Map<string, { el: HTMLElement; sig: string }>();

  constructor(parent: HTMLElement) {
    this.layer = document.createElement('div');
    this.layer.className = 'ntags';
    parent.prepend(this.layer);
  }

  /** Shows these tags (and removes the rest); `at` gives each one's screen point above the head. */
  show(list: TagInfo[], at: (key: string) => { x: number; y: number } | null): void {
    const keep = new Set<string>();
    for (const t of list) {
      const p = at(t.key);
      if (!p) continue;
      keep.add(t.key);
      let e = this.els.get(t.key);
      if (!e) {
        const el = document.createElement('div');
        el.className = 'ntag';
        this.layer.appendChild(el);
        e = { el, sig: '' };
        this.els.set(t.key, e);
      }
      const sig = `${t.name}|${t.mark}|${t.mood}|${t.hover ? t.doing : ''}`;
      if (sig !== e.sig) {
        e.sig = sig;
        const name = document.createElement('span');
        name.textContent = t.name;
        e.el.innerHTML = `${t.mark ? icon(MARK[t.mark].svg, `m ${t.mark}`, MARK[t.mark].title) : ''}${name.outerHTML}${t.mood ? icon(MOOD[t.mood].svg, `mood ${t.mood}`, MOOD[t.mood].title) : ''}${t.hover && t.doing ? `<small>${t.doing.replace(/</g, '')}</small>` : ''}`;
        e.el.classList.toggle('story', t.mark === 'story');
      }
      e.el.classList.toggle('hover', !!t.hover);
      e.el.style.transform = `translate(${Math.round(p.x)}px, ${Math.round(p.y)}px) translate(-50%, -100%)`;
    }
    for (const [k, e] of this.els) {
      if (keep.has(k)) continue;
      e.el.remove();
      this.els.delete(k);
    }
  }

  clear(): void {
    this.show([], () => null);
  }
}
