import { cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import GlobalAsciiBackground, { MAX_FPS, paletteAt } from "@/components/layout/background/GlobalAsciiBackground";

vi.mock("next/navigation", () => ({ usePathname: () => "/" }));

type Listener = (event: { matches: boolean }) => void;

/** A canvas context whose methods do nothing, and that records every text it draws. */
function fakeContext(texts: string[]) {
  const target: Record<string, unknown> = {
    fillText: (text: string) => texts.push(text),
    measureText: () => ({ width: 8 }),
    createLinearGradient: () => ({ addColorStop: () => {} }),
    createRadialGradient: () => ({ addColorStop: () => {} }),
  };
  return new Proxy(target, {
    get: (object, key: string) => (key in object ? object[key] : () => {}),
    set: () => true,
  });
}

/** prefers-reduced-motion with a value the test can change later. */
function motionSetting(reduce: boolean) {
  const listeners: Listener[] = [];
  const query = {
    matches: reduce,
    addEventListener: (_type: string, listener: Listener) => listeners.push(listener),
    removeEventListener: vi.fn(),
  };
  vi.stubGlobal("matchMedia", vi.fn(() => query));
  return {
    change(next: boolean) {
      query.matches = next;
      listeners.forEach((listener) => listener({ matches: next }));
    },
  };
}

let frames: FrameRequestCallback[];
let texts: string[];
let clock: number;

/** Runs the frames that are waiting, as the browser would, at most `count` of them, `stepMs` apart. */
function runFrames(count: number, stepMs = 16) {
  for (let i = 0; i < count && frames.length > 0; i++) {
    const frame = frames.shift()!;
    // A frame time after the start, as in a browser (the component counts from performance.now())
    clock += stepMs;
    frame(clock);
  }
}

/** Number of frames that drew something: every drawn frame writes at least one character. */
function drawnFrames(count: number, stepMs: number) {
  let drawn = 0;
  for (let i = 0; i < count; i++) {
    const before = texts.length;
    runFrames(1, stepMs);
    if (texts.length > before) drawn++;
  }
  return drawn;
}

/** The page visibility, which the test can change. */
function setHidden(hidden: boolean) {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => (hidden ? "hidden" : "visible") });
  document.dispatchEvent(new Event("visibilitychange"));
}

/** An IntersectionObserver whose callback the test calls. */
function fakeIntersectionObserver() {
  const callbacks: IntersectionObserverCallback[] = [];
  class FakeObserver {
    constructor(callback: IntersectionObserverCallback) {
      callbacks.push(callback);
    }
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  vi.stubGlobal("IntersectionObserver", FakeObserver);
  return (isIntersecting: boolean) =>
    callbacks.forEach((callback) =>
      callback([{ isIntersecting } as IntersectionObserverEntry], {} as IntersectionObserver),
    );
}

beforeEach(() => {
  frames = [];
  texts = [];
  clock = performance.now();
  vi.stubGlobal("requestAnimationFrame", vi.fn((callback: FrameRequestCallback) => frames.push(callback)));
  vi.stubGlobal("cancelAnimationFrame", vi.fn(() => frames.splice(0)));
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(
    () => fakeContext(texts) as unknown as CanvasRenderingContext2D,
  );
});

afterEach(() => {
  cleanup();
  Reflect.deleteProperty(document, "visibilityState");
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("GlobalAsciiBackground and reduced motion (#429)", () => {
  it("keeps animating when the user allows motion", () => {
    motionSetting(false);
    render(<GlobalAsciiBackground />);

    runFrames(3);

    expect(frames).toHaveLength(1); // every frame asks for the next one
  });

  it("draws one still frame and stops with prefers-reduced-motion: reduce", () => {
    motionSetting(true);
    render(<GlobalAsciiBackground />);

    runFrames(1);

    expect(frames).toHaveLength(0);
    expect(texts.length).toBeGreaterThan(0); // the still frame was drawn
  });

  it("draws a new still frame after a resize, and does not start the loop", () => {
    motionSetting(true);
    render(<GlobalAsciiBackground />);
    runFrames(1);
    const drawn = texts.length;

    window.dispatchEvent(new Event("resize"));
    runFrames(1);

    expect(texts.length).toBeGreaterThan(drawn);
    expect(frames).toHaveLength(0);
  });

  it("follows a change of the setting", () => {
    const setting = motionSetting(false);
    render(<GlobalAsciiBackground />);
    runFrames(1);

    setting.change(true);
    runFrames(1);
    expect(frames).toHaveLength(0);

    setting.change(false);
    runFrames(1);
    expect(frames).toHaveLength(1);
  });

  it("draws no debug line outside development", () => {
    motionSetting(false);
    render(<GlobalAsciiBackground />);

    runFrames(2);

    expect(texts.some((text) => text.includes("omnilog.ascii"))).toBe(false);
  });
});

describe("GlobalAsciiBackground frame rate and visibility (#452)", () => {
  it(`draws at most ${MAX_FPS} frames a second on a 60 Hz screen`, () => {
    motionSetting(false);
    render(<GlobalAsciiBackground />);

    // one second of a 60 Hz screen
    const drawn = drawnFrames(60, 1000 / 60);

    expect(drawn).toBeLessThanOrEqual(MAX_FPS);
    expect(drawn).toBeGreaterThanOrEqual(MAX_FPS - 1);
    expect(frames).toHaveLength(1); // the skipped frames still wait for the next one
  });

  it("draws a first frame whose time is before the start of the component", () => {
    motionSetting(false);
    render(<GlobalAsciiBackground />);

    // a browser gives the time when the frame began, which can be before the effect ran
    expect(() => frames.shift()!(performance.now() - 50)).not.toThrow();
    expect(texts.length).toBeGreaterThan(0);
  });

  it("draws a first frame whose time is long before the start (#461)", () => {
    motionSetting(false);
    render(<GlobalAsciiBackground />);

    expect(() => frames.shift()!(performance.now() - 60_000)).not.toThrow();
    expect(texts.length).toBeGreaterThan(0);
    expect(frames).toHaveLength(1); // the animation goes on
  });

  it("gives a palette for every cycle, also a negative one (#461)", () => {
    for (const cycle of [-1, -2, -7, -1000, 0, 1, 5, 1e9]) {
      expect(paletteAt(cycle)?.secondary).toHaveLength(3);
    }
    expect(paletteAt(-1)).toBe(paletteAt(5));
    expect(paletteAt(0)).toBe(paletteAt(6));
  });

  it("draws every frame of a screen that is slower than the limit", () => {
    motionSetting(false);
    render(<GlobalAsciiBackground />);

    expect(drawnFrames(10, 50)).toBe(10);
  });

  it("stops while the tab is hidden and goes on when it is shown", () => {
    motionSetting(false);
    render(<GlobalAsciiBackground />);
    runFrames(1);

    setHidden(true);
    expect(frames).toHaveLength(0);

    setHidden(false);
    expect(frames).toHaveLength(1);
    runFrames(3, 40);
    expect(frames).toHaveLength(1);
  });

  it("stops while the canvas is not on the screen", () => {
    const setOnScreen = fakeIntersectionObserver();
    motionSetting(false);
    render(<GlobalAsciiBackground />);
    runFrames(1);

    setOnScreen(false);
    expect(frames).toHaveLength(0);

    setOnScreen(true);
    expect(frames).toHaveLength(1);
  });

  it("does not start the loop with reduced motion when the tab is shown again", () => {
    motionSetting(true);
    render(<GlobalAsciiBackground />);
    runFrames(1);

    setHidden(true);
    setHidden(false);
    runFrames(1); // one still frame again

    expect(frames).toHaveLength(0);
  });
});
