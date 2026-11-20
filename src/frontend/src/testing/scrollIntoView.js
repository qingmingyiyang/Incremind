import { compute } from "compute-scroll-into-view";

export function scrollElementIntoView(element, options) {
  const alignment = typeof options === "boolean"
    ? { block: options ? "start" : "end" }
    : options;
  const actions = compute(element, { block: "start", inline: "nearest", ...alignment });
  for (const { el, top, left } of actions) {
    el.scrollTop = top;
    el.scrollLeft = left;
  }
}
