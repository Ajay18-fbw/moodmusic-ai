import { describe, expect, it } from "vitest";

import { makeTrack } from "../../test/tracks";
import { currentItem, initialState, playerReducer, type PlayerAction, type PlayerState } from "./queue";

const [a, b, c] = [makeTrack("a"), makeTrack("b"), makeTrack("c")];

function run(actions: PlayerAction[], state: PlayerState = initialState) {
  return actions.reduce(playerReducer, state);
}
const names = (state: PlayerState) => state.queue.map((item) => item.track.title);
const playing = (state: PlayerState) => currentItem(state)?.track.title;

describe("player queue", () => {
  const started = run([{ type: "play", tracks: [a, b, c], index: 1 }]);

  it("starts at the chosen track of a list", () => {
    expect(names(started)).toEqual(["a", "b", "c"]);
    expect(playing(started)).toBe("b");
    expect(started.phase).toBe("loading");
  });

  it("starts playing when something is added to an empty queue", () => {
    expect(playing(run([{ type: "insert", track: a, where: "last" }]))).toBe("a");
  });

  it("adds next or last without interrupting, and allows duplicates", () => {
    const state = run(
      [
        { type: "phase", phase: "playing" },
        { type: "insert", track: a, where: "next" },
        { type: "insert", track: a, where: "last" },
      ],
      started,
    );
    expect(names(state)).toEqual(["a", "b", "a", "c", "a"]);
    expect(playing(state)).toBe("b");
    expect(state.phase).toBe("playing");
    expect(new Set(state.queue.map((item) => item.key)).size).toBe(5);
  });

  it("keeps the same track playing when items move or are removed", () => {
    const [first, second] = started.queue;
    const moved = run([{ type: "move", key: second!.key, by: -1 }], started);
    expect([names(moved), playing(moved)]).toEqual([["b", "a", "c"], "b"]);
    const removed = run([{ type: "remove", key: first!.key }], started);
    expect([names(removed), playing(removed)]).toEqual([["b", "c"], "b"]);
    expect(run([{ type: "remove", key: second!.key }], started)).toBe(started);
    expect(run([{ type: "move", key: first!.key, by: -1 }], started)).toBe(started);
  });

  it("clears only what comes next, and ignores jumps past the end", () => {
    expect(names(run([{ type: "clearUpcoming" }], started))).toEqual(["a", "b"]);
    expect(run([{ type: "jump", index: 3 }], started)).toBe(started);
  });
});
