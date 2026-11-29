import { act, cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("next/dynamic", () => ({
  default: () =>
    function FakeBackground() {
      return <canvas data-testid="ascii-background" />;
    },
}));

import LazyAsciiBackground, { whenPageReady } from "@/components/layout/background/LazyAsciiBackground";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  Reflect.deleteProperty(document, "readyState");
});

function setReadyState(state: DocumentReadyState) {
  Object.defineProperty(document, "readyState", { configurable: true, get: () => state });
}

describe("LazyAsciiBackground (#452)", () => {
  it("renders nothing first and the background once the browser is idle", () => {
    const idle: IdleRequestCallback[] = [];
    vi.stubGlobal("requestIdleCallback", (callback: IdleRequestCallback) => idle.push(callback));
    setReadyState("complete");

    const { queryByTestId } = render(<LazyAsciiBackground />);
    expect(queryByTestId("ascii-background")).toBeNull();

    act(() => idle.forEach((callback) => callback({ didTimeout: false, timeRemaining: () => 10 })));
    expect(queryByTestId("ascii-background")).not.toBeNull();
  });

  it("waits for the load event of the page", () => {
    vi.useFakeTimers();
    vi.stubGlobal("requestIdleCallback", undefined);
    setReadyState("loading");
    const callback = vi.fn();

    whenPageReady(callback);
    vi.advanceTimersByTime(1000);
    expect(callback).not.toHaveBeenCalled();

    window.dispatchEvent(new Event("load"));
    vi.advanceTimersByTime(200);
    expect(callback).toHaveBeenCalledOnce();
  });

  it("does not call back after it was cancelled", () => {
    vi.useFakeTimers();
    vi.stubGlobal("requestIdleCallback", undefined);
    setReadyState("complete");
    const callback = vi.fn();

    const cancel = whenPageReady(callback);
    cancel();
    vi.advanceTimersByTime(1000);

    expect(callback).not.toHaveBeenCalled();
  });
});
