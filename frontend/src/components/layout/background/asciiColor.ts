/**
 * Colours of the ASCII background, kept as numbers (#452).
 *
 * A colour is one 32-bit number: red, green and blue in the upper three bytes and the alpha,
 * in hundredths (0 to 100), in the lowest byte. The frame buffer is a Uint32Array of these, so
 * writing a cell makes no string, and the glow takes the colour of a neighbour with a bit mask
 * instead of parsing a string with a regular expression.
 */

const clampByte = (v: number) => (v < 0 ? 0 : v > 255 ? 255 : Math.round(v));

/** Packs a colour. `alpha` is 0 to 1 and is kept with two decimals, as `toFixed(2)` did. */
export function packColor(r: number, g: number, b: number, alpha = 1): number {
  const a = Math.round((alpha < 0 ? 0 : alpha > 1 ? 1 : alpha) * 100);
  return ((clampByte(r) << 24) | (clampByte(g) << 16) | (clampByte(b) << 8) | a) >>> 0;
}

/** The same colour with another alpha (0 to 1). */
export function withAlpha(color: number, alpha: number): number {
  const a = Math.round((alpha < 0 ? 0 : alpha > 1 ? 1 : alpha) * 100);
  return ((color & 0xffffff00) | a) >>> 0;
}

/** The CSS colour of a packed colour, for `fillStyle`. */
export function colorToCss(color: number): string {
  const r = color >>> 24;
  const g = (color >>> 16) & 0xff;
  const b = (color >>> 8) & 0xff;
  const a = color & 0xff;
  if (a >= 100) return `rgb(${r},${g},${b})`;
  return `rgba(${r},${g},${b},${(a / 100).toFixed(2)})`;
}

/** Number of CSS strings the cache keeps before it starts again, so it cannot grow without end. */
export const CSS_CACHE_LIMIT = 4096;

/** `colorToCss` with a cache: the same colour gives the same string without building it again. */
export function createCssCache(limit = CSS_CACHE_LIMIT) {
  const cache = new Map<number, string>();
  return (color: number): string => {
    let css = cache.get(color);
    if (css === undefined) {
      if (cache.size >= limit) cache.clear();
      css = colorToCss(color);
      cache.set(color, css);
    }
    return css;
  };
}
