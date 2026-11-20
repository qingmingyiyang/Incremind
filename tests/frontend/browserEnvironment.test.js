import { afterEach, expect, it } from "vitest";

const widthDescriptor = Object.getOwnPropertyDescriptor(window, "innerWidth");
const heightDescriptor = Object.getOwnPropertyDescriptor(window, "innerHeight");

function resize(width, height) {
  Object.defineProperty(window, "innerWidth", { configurable: true, value: width });
  Object.defineProperty(window, "innerHeight", { configurable: true, value: height });
  window.dispatchEvent(new Event("resize"));
}

afterEach(() => {
  Object.defineProperty(window, "innerWidth", widthDescriptor);
  Object.defineProperty(window, "innerHeight", heightDescriptor);
  window.dispatchEvent(new Event("resize"));
});

it("evaluates viewport widths, orientation and compound media queries", () => {
  resize(390, 844);
  expect(window.matchMedia("(max-width: 759px)").matches).toBe(true);
  expect(window.matchMedia("screen and (orientation: portrait)").matches).toBe(true);
  expect(window.matchMedia("(min-width: 40em)").matches).toBe(false);

  resize(1440, 900);
  expect(window.matchMedia("(max-width: 759px)").matches).toBe(false);
  expect(window.matchMedia("screen and (min-width: 40em)").matches).toBe(true);
  expect(window.matchMedia("print, (orientation: landscape)").matches).toBe(true);
  resize(800, 800);
  expect(window.matchMedia("(orientation: portrait)").matches).toBe(true);
});

it("emits change only when a resize changes the query result", () => {
  resize(1440, 900);
  const media = window.matchMedia("(max-width: 759px)");
  const changes = [];
  const observe = (event) => changes.push([event.matches, event.media]);
  media.addEventListener("change", observe);

  resize(390, 844);
  resize(400, 844);
  resize(1440, 900);

  expect(changes).toEqual([[true, media.media], [false, media.media]]);
  media.removeEventListener("change", observe);
});

it("supports legacy media listeners and restores their removal", () => {
  resize(1440, 900);
  const media = window.matchMedia("(max-width: 1023px)");
  const changes = [];
  const observe = (event) => changes.push(event.matches);
  media.addListener(observe);
  resize(390, 844);
  media.removeListener(observe);
  resize(1440, 900);
  expect(changes).toEqual([true]);
});

it("uses the browser environment's light and standard-motion preferences", () => {
  expect(window.matchMedia("(prefers-color-scheme: light)").matches).toBe(true);
  expect(window.matchMedia("(prefers-color-scheme: dark)").matches).toBe(false);
  expect(window.matchMedia("(prefers-reduced-motion: no-preference)").matches).toBe(true);
  expect(window.matchMedia("(prefers-reduced-motion: reduce)").matches).toBe(false);
});
