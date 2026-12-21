import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// jsdom has no canvas; axe-core probes it and jsdom logs a noisy "not implemented" error.
HTMLCanvasElement.prototype.getContext = () => null;

afterEach(() => {
  cleanup();
});
