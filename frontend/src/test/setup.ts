import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach } from "vitest";
import { cleanup } from "@testing-library/react";

afterEach(() => cleanup());

// jsdom has no matchMedia: report "desktop" so MUI renders the permanent drawer.
window.matchMedia = ((query: string) => ({
  matches: true, media: query, onchange: null, addListener() {}, removeListener() {},
  addEventListener() {}, removeEventListener() {}, dispatchEvent: () => false,
})) as typeof window.matchMedia;

// jsdom is neither a secure page nor has Web Locks: give each test both (one exclusive queue, as one browser does).
beforeEach(() => {
  let tail: Promise<unknown> = Promise.resolve();
  const request = (_: string, run: () => unknown) => {
    const next = tail.then(run);
    tail = next.catch(() => undefined);
    return next;
  };
  Object.defineProperty(window, "isSecureContext", { configurable: true, writable: true, value: true });
  Object.defineProperty(navigator, "locks", { configurable: true, writable: true, value: { request } });
});
