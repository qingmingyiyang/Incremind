import "@testing-library/jest-dom/vitest";
import { configure } from "@testing-library/dom";
import { ResizeObserver as BrowserResizeObserver } from "@juggle/resize-observer";
import mediaQuery from "css-mediaquery";
import { scrollElementIntoView } from "./scrollIntoView";

configure({ asyncUtilTimeout: 15000 });

if (!window.ResizeObserver) {
  Object.defineProperty(window, "ResizeObserver", {
    configurable: true,
    writable: true,
    value: BrowserResizeObserver,
  });
}

if (!window.Element.prototype.scrollIntoView) {
  Object.defineProperty(window.Element.prototype, "scrollIntoView", {
    configurable: true,
    writable: true,
    value: function scrollIntoView(options) {
      scrollElementIntoView(this, options);
    },
  });
}

if (!window.matchMedia) {
  class BrowserMediaQueryList extends window.EventTarget {
    constructor(query) {
      super();
      this.media = String(query);
      this.onchange = null;
      this.previousMatches = this.matches;
      window.addEventListener("resize", () => {
        const matches = this.matches;
        if (matches === this.previousMatches) return;
        this.previousMatches = matches;
        const event = new window.Event("change");
        Object.defineProperties(event, {
          matches: { value: matches },
          media: { value: this.media },
        });
        this.dispatchEvent(event);
      });
    }

    get matches() {
      return mediaQuery.match(this.media, {
        type: "screen",
        width: `${window.innerWidth}px`,
        height: `${window.innerHeight}px`,
        "device-width": `${window.screen.width}px`,
        "device-height": `${window.screen.height}px`,
        "aspect-ratio": `${window.innerWidth}/${window.innerHeight}`,
        orientation: window.innerWidth > window.innerHeight ? "landscape" : "portrait",
        resolution: `${window.devicePixelRatio}dppx`,
        color: window.screen.colorDepth / 3,
        "prefers-color-scheme": "light",
        "prefers-reduced-motion": "no-preference",
      });
    }

    addListener(listener) {
      this.addEventListener("change", listener);
    }

    removeListener(listener) {
      this.removeEventListener("change", listener);
    }

    dispatchEvent(event) {
      const accepted = super.dispatchEvent(event);
      if (event.type === "change") this.onchange?.call(this, event);
      return accepted;
    }
  }

  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: (query) => new BrowserMediaQueryList(query),
  });
}

if (!window.localStorage || typeof window.localStorage.clear !== "function") {
  const values = new Map();
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    value: {
      clear: () => values.clear(),
      getItem: (key) => values.has(String(key)) ? values.get(String(key)) : null,
      key: (index) => Array.from(values.keys())[index] ?? null,
      removeItem: (key) => values.delete(String(key)),
      setItem: (key, value) => values.set(String(key), String(value)),
      get length() { return values.size; },
    },
  });
}
