import { describe, expect, it } from "vitest";

import { seasonHeading, typicalEpisodeMinutes } from "@/lib/series";
import type { Chapter, Season } from "@/types/api";

function makeEpisode(id: number, runtime: number | null): Chapter {
  return {
    id,
    number: id,
    kind: "EPISODE",
    title: `Episode ${id}`,
    release_date: null,
    runtime_minutes: runtime,
    decision_points: [],
  };
}

function makeSeason(number: number, runtimes: Array<number | null>, title: string | null = null): Season {
  return {
    id: number + 1000,
    season_number: number,
    title,
    air_date: null,
    episodes: runtimes.map((runtime, index) => makeEpisode(number * 100 + index + 1, runtime)),
  };
}

describe("typicalEpisodeMinutes", () => {
  it("is the median of the regular episodes", () => {
    const seasons = [makeSeason(1, [50, 52, 48]), makeSeason(2, [55, 51])];

    expect(typicalEpisodeMinutes(seasons)).toBe(51);
  });

  it("leaves the specials out, so short extras do not pull the length down", () => {
    const seasons = [makeSeason(0, [2, 2, 14, 18]), makeSeason(1, [50, 50, 50])];

    expect(typicalEpisodeMinutes(seasons)).toBe(50);
  });

  it("rounds the median of an even number of episodes", () => {
    expect(typicalEpisodeMinutes([makeSeason(1, [44, 45])])).toBe(45);
  });

  it("ignores episodes without a known length", () => {
    expect(typicalEpisodeMinutes([makeSeason(1, [null, 0, 40])])).toBe(40);
  });

  it("is null when only specials or nothing has a length", () => {
    expect(typicalEpisodeMinutes([makeSeason(0, [18])])).toBeNull();
    expect(typicalEpisodeMinutes([makeSeason(1, [null, null])])).toBeNull();
    expect(typicalEpisodeMinutes([])).toBeNull();
  });
});

describe("seasonHeading", () => {
  it("names season 0 Specials", () => {
    expect(seasonHeading(makeSeason(0, [], "Specials"))).toBe("Specials");
  });

  it("shows the number and the title of a regular season", () => {
    expect(seasonHeading(makeSeason(2, [], "The Return"))).toBe("Season 2: The Return");
  });

  it("shows only the number when the season has no title", () => {
    expect(seasonHeading(makeSeason(3, []))).toBe("Season 3");
  });
});