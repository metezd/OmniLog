"use client";

import dynamic from "next/dynamic";
import { useEffect, useState } from "react";

// The background is a large client component. It is a chunk of its own, loaded only in the
// browser (ssr: false needs a client component like this one), so it is not in the first
// JavaScript of a page (#452).
const GlobalAsciiBackground = dynamic(() => import("./GlobalAsciiBackground"), {
  ssr: false,
  loading: () => null,
});

/** Calls `callback` once the page has loaded and the browser is idle. Returns a cancel function. */
export function whenPageReady(callback: () => void): () => void {
  let cancelled = false;
  let idleId: number | undefined;
  let timeoutId: ReturnType<typeof setTimeout> | undefined;

  const run = () => {
    if (cancelled) return;
    if (typeof window.requestIdleCallback === "function") {
      idleId = window.requestIdleCallback(() => !cancelled && callback(), { timeout: 2000 });
    } else {
      timeoutId = setTimeout(() => !cancelled && callback(), 200);
    }
  };

  if (document.readyState === "complete") run();
  else window.addEventListener("load", run, { once: true });

  return () => {
    cancelled = true;
    window.removeEventListener("load", run);
    if (idleId !== undefined && typeof window.cancelIdleCallback === "function") window.cancelIdleCallback(idleId);
    if (timeoutId !== undefined) clearTimeout(timeoutId);
  };
}

export default function LazyAsciiBackground() {
  const [ready, setReady] = useState(false);

  useEffect(() => whenPageReady(() => setReady(true)), []);

  return ready ? <GlobalAsciiBackground /> : null;
}
