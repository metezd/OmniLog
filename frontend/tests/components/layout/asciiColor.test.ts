import { describe, expect, it } from "vitest";

import {
  colorToCss,
  createCssCache,
  packColor,
  withAlpha,
} from "@/components/layout/background/asciiColor";

describe("asciiColor (#452)", () => {
  it("packs a colour and gives it back as CSS", () => {
    expect(colorToCss(packColor(56, 165, 255))).toBe("rgb(56,165,255)");
    expect(colorToCss(packColor(210, 240, 255, 0.6))).toBe("rgba(210,240,255,0.60)");
  });

  it("keeps the alpha with two decimals and clamps the values", () => {
    expect(colorToCss(packColor(1, 2, 3, 0.304))).toBe("rgba(1,2,3,0.30)");
    expect(colorToCss(packColor(300, -5, 12.6, 1.4))).toBe("rgb(255,0,13)");
    expect(colorToCss(packColor(10, 20, 30, -1))).toBe("rgba(10,20,30,0.00)");
  });

  it("changes only the alpha with withAlpha, as the glow needs", () => {
    const color = packColor(255, 95, 110);
    expect(colorToCss(withAlpha(color, 0.3))).toBe("rgba(255,95,110,0.30)");
    expect(withAlpha(color, 1)).toBe(color);
  });

  it("is a positive number, so it fits a Uint32Array", () => {
    const color = packColor(255, 255, 255);
    expect(color).toBeGreaterThan(0);
    expect(new Uint32Array([color])[0]).toBe(color);
  });

  it("gives the same string from the cache and starts again at the limit", () => {
    const css = createCssCache(2);
    const a = packColor(1, 1, 1);
    expect(css(a)).toBe("rgb(1,1,1)");
    expect(css(a)).toBe(css(a));
    css(packColor(2, 2, 2));
    expect(css(packColor(3, 3, 3))).toBe("rgb(3,3,3)");
    expect(css(a)).toBe("rgb(1,1,1)");
  });
});
