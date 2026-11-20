import { describe, expect, it, vi } from "vitest";

import {
  subscribeCompanionState,
} from "@src/features/companion/petMoodStore";

describe("subscribeCompanionState", () => {
  it("keeps only the bounded main-owned appearance projection", () => {
    let bridgeListener;
    const listener = vi.fn();
    const unsubscribe = vi.fn();
    const api = { subscribeCompanionState: vi.fn((next) => { bridgeListener = next; return unsubscribe; }) };
    expect(subscribeCompanionState(listener, api)).toBe(unsubscribe);

    bridgeListener({ state: "speaking", mood: "curious", animation_key: "talk", revision: 7 });
    bridgeListener({ state: "ready", mood: "calm", animation_key: "../../run", revision: 8 });
    bridgeListener({ state: "ready", mood: "calm", revision: 9, text: "secret" });

    expect(listener).toHaveBeenCalledTimes(1);
    expect(listener).toHaveBeenCalledWith({ state: "speaking", mood: "curious", animation_key: "talk", revision: 7 });
  });
});
