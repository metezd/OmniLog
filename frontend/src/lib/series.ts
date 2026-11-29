import type { Season } from "@/types/api";

/** Season 0 holds the specials (aftershows, shorts). Their length differs from the episodes of the series. */
export const SPECIALS_SEASON_NUMBER = 0;

function median(values: number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 1
    ? sorted[middle]
    : Math.round((sorted[middle - 1] + sorted[middle]) / 2);
}

/**
 * The usual length of an episode of a series, in minutes: the median of the episodes of the regular
 * seasons. Specials are left out. Returns null when no regular episode has a known length.
 */
export function typicalEpisodeMinutes(seasons: Season[]): number | null {
  const lengths = seasons
    .filter((season) => season.season_number !== SPECIALS_SEASON_NUMBER)
    .flatMap((season) => season.episodes)
    .map((episode) => episode.runtime_minutes ?? 0)
    .filter((minutes) => minutes > 0);

  return lengths.length > 0 ? median(lengths) : null;
}

/** The heading of a season: "Season 2: Title", or "Specials" for season 0. */
export function seasonHeading(season: Season): string {
  if (season.season_number === SPECIALS_SEASON_NUMBER) {
    return "Specials";
  }
  return `Season ${season.season_number}${season.title ? `: ${season.title}` : ""}`;
}