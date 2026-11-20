import { describe, expect, it } from 'vitest';

import * as appearance from '@src/features/companion/petMoodStore';

describe('companion appearance surface', () => {
  it('exports only the appearance API used by production', () => {
    expect(Object.keys(appearance).sort()).toEqual([
      'PET_MOOD', 'PET_MOOD_VALUES', 'getPetMood', 'subscribeCompanionState',
    ].sort());
  });

  it('keeps the bounded local preview appearance', () => {
    expect(appearance.getPetMood()).toEqual({
      mood: 'calm',
      label: '安静偏亮',
      poseSrc: `${import.meta.env.BASE_URL}mascots/bear_memory_card_04_right_relaxed_lean.webp`,
    });
    expect(Object.isFrozen(appearance.PET_MOOD)).toBe(true);
    expect(Object.isFrozen(appearance.PET_MOOD_VALUES)).toBe(true);
    expect(appearance.PET_MOOD_VALUES).toEqual(['calm', 'focused', 'curious', 'analyzing', 'idle']);
  });
});
