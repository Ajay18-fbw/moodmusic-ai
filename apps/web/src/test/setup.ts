import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// jsdom has no canvas; axe-core probes it and jsdom logs a noisy "not implemented" error.
HTMLCanvasElement.prototype.getContext = () => null;

// jsdom has no media engine. Tests fire the media events a browser would.
HTMLMediaElement.prototype.play = () => Promise.resolve();
HTMLMediaElement.prototype.pause = () => undefined;
HTMLMediaElement.prototype.load = () => undefined;

// jsdom has no pointer capture.
Element.prototype.setPointerCapture = () => undefined;

afterEach(() => {
  cleanup();
});
