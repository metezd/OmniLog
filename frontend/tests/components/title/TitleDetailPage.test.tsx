import { cleanup, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import TitleDetailPage from "@/app/title/[id]/page";
import { BackendError } from "@/lib/server/backend";
import { getTitleDetails } from "@/lib/server/catalog";
import { getAllChapterProgress } from "@/lib/server/chapters";
import { getLibraryEntry } from "@/lib/server/library";
import { getReview, usesOpenAiSpoilerCheck } from "@/lib/server/reviews";
import type { LibraryEntry, MediaDetail } from "@/types/api";

vi.mock("@/lib/server/catalog", () => ({ getTitleDetails: vi.fn() }));
vi.mock("@/lib/server/library", () => ({ getLibraryEntry: vi.fn() }));
vi.mock("@/lib/server/chapters", () => ({ getAllChapterProgress: vi.fn() }));
vi.mock("@/lib/server/reviews", () => ({ getReview: vi.fn(), usesOpenAiSpoilerCheck: vi.fn() }));
vi.mock("@/lib/actions/library", async () => (await import("../../mocks/server-actions")).libraryActions);
vi.mock("@/lib/actions/chapters", async () => (await import("../../mocks/server-actions")).chapterActions);
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

const catalogMock = vi.mocked(getTitleDetails);
const libraryMock = vi.mocked(getLibraryEntry);
const progressMock = vi.mocked(getAllChapterProgress);
const reviewMock = vi.mocked(getReview);
const openAiMock = vi.mocked(usesOpenAiSpoilerCheck);

function makeDetail(overrides: Partial<MediaDetail> = {}): MediaDetail {
  return {
    id: 42,
    title: "Life is Strange",
    media_type: "GAME",
    poster_url: "https://images.test/lis.jpg",
    release_date: "2015-01-30",
    external_api_id: 100,
    genres: ["Adventure", "Narrative"],
    description: "A photography student discovers she can rewind time.",
    seasons: [],
    chapters: [
      {
        id: 101,
        number: 1,
        kind: "CHAPTER",
        title: "Chrysalis",
        release_date: "2015-01-30",
        runtime_minutes: 120,
        decision_points: [],
      },
    ],
    ...overrides,
  };
}

function makeEntry(media_item_id = 42): LibraryEntry {
  return {
    id: 10,
    user_id: 1,
    media_item_id,
    status: "IN_PROGRESS",
    rating: 9,
    playtime_minutes: 0,
    updated_at: null,
    media_item: {
      id: media_item_id,
      title: "Life is Strange",
      media_type: "GAME",
      poster_url: null,
      release_date: "2015-01-30",
      external_api_id: 100,
      genres: ["Adventure"],
    },
  };
}

async function renderTitle(id = "42") {
  render(await TitleDetailPage({ params: Promise.resolve({ id }) }));
}

describe("TitleDetailPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    // A title without logged chapters: the one progress request answers an empty list (#419)
    progressMock.mockResolvedValue([]);
    openAiMock.mockResolvedValue(false);
  });

  it.each([
    ["the backend uses OpenAI", () => openAiMock.mockResolvedValue(true), true],
    ["the review stays in the system", () => openAiMock.mockResolvedValue(false), false],
    ["the backend does not answer", () => openAiMock.mockRejectedValue(new Error("down")), false],
  ])("shows the OpenAI notice only when %s gives it (#416)", async (_case, setUp, shown) => {
    catalogMock.mockResolvedValue(makeDetail());
    libraryMock.mockResolvedValue(makeEntry(42));
    reviewMock.mockResolvedValue(null);
    setUp();

    await renderTitle("42");

    const notice = screen.queryByText("Reviews are checked for spoilers by OpenAI.");
    expect(notice !== null).toBe(shown);
  });

  it("asks only for the library entry of its own title (#418)", async () => {
    catalogMock.mockResolvedValue(makeDetail());
    libraryMock.mockResolvedValue(makeEntry(42));
    reviewMock.mockResolvedValue(null);
    progressMock.mockResolvedValue([]);

    await renderTitle("42");

    expect(libraryMock).toHaveBeenCalledWith(42);
    expect(screen.queryByRole("button", { name: /add to library/i })).not.toBeInTheDocument();
  });

  it("renders header details, chapters and Add to Library button when title is not in library", async () => {
    catalogMock.mockResolvedValue(makeDetail());
    libraryMock.mockResolvedValue(null);

    await renderTitle("42");

    expect(screen.getByRole("heading", { name: "Life is Strange" })).toBeInTheDocument();
    expect(screen.getByAltText("Poster of Life is Strange")).toHaveAttribute("src", "https://images.test/lis.jpg");
    expect(screen.getByText("Game")).toBeInTheDocument();
    expect(screen.getByText("2015")).toBeInTheDocument();
    expect(screen.getByText("Adventure")).toBeInTheDocument();
    expect(screen.getByText("Narrative")).toBeInTheDocument();
    expect(screen.getByText("A photography student discovers she can rewind time.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "+ Add to Library" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Chapters & Narrative Choices" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Chrysalis" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /Your Journal Review/i })).not.toBeInTheDocument();
  });

  it("renders LibraryControls, seasons and episodes when a series is in the user's library", async () => {
    catalogMock.mockResolvedValue(
      makeDetail({
        id: 7,
        title: "Severance",
        media_type: "SERIES",
        chapters: [],
        seasons: [
          {
            id: 1,
            season_number: 1,
            title: "Season One",
            air_date: "2022-02-18",
            episodes: [
              {
                id: 201,
                number: 1,
                kind: "EPISODE",
                title: "Good News About Hell",
                release_date: "2022-02-18",
                runtime_minutes: 57,
                decision_points: [],
              },
            ],
          },
        ],
      }),
    );
    libraryMock.mockResolvedValue(makeEntry(7));
    reviewMock.mockResolvedValue(null);
    progressMock.mockResolvedValue([{
      library_entry_id: 10,
      chapter_id: 201,
      rating: 5,
      playtime_minutes: 57,
      updated_at: null,
      choice: null,
      decided_at: null,
      decisions: [],
    }]);

    await renderTitle("7");

    // One request for the progress of all episodes (#419), not one per episode
    expect(progressMock).toHaveBeenCalledTimes(1);
    expect(progressMock).toHaveBeenCalledWith(makeEntry(7).id);

    expect(screen.getByRole("heading", { name: "Your Library Status" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Your Journal Review/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Seasons & Episodes" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Season 1: Season One" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Good News About Hell" })).toBeInTheDocument();
    expect(screen.getByText("★ 5/5")).toBeInTheDocument();
    expect(screen.getByText("57 min logged")).toBeInTheDocument();
  });

  it("handles a title without genres, description, poster, release date or chapters using shared states", async () => {
    catalogMock.mockResolvedValue(
      makeDetail({
        poster_url: null,
        release_date: null,
        genres: [],
        description: null,
        seasons: [],
        chapters: [],
      }),
    );
    libraryMock.mockResolvedValue(null);

    await renderTitle("42");

    expect(screen.getByText("No poster")).toBeInTheDocument();
    expect(screen.getByText("Release date unknown")).toBeInTheDocument();
    expect(screen.getByText("No genres listed")).toBeInTheDocument();
    expect(screen.getByText("No description available.")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("No chapters or episodes");
  });

  it("shows the playtime card of a game with the title and chapter minutes together (#413)", async () => {
    catalogMock.mockResolvedValue(makeDetail());
    libraryMock.mockResolvedValue({ ...makeEntry(42), playtime_minutes: 90 });
    reviewMock.mockResolvedValue(null);
    progressMock.mockResolvedValue([{
      library_entry_id: 10,
      chapter_id: 101,
      rating: null,
      playtime_minutes: 35,
      updated_at: null,
      choice: null,
      decided_at: null,
      decisions: [],
    }]);

    await renderTitle("42");

    expect(screen.getByRole("heading", { name: "Playtime Logging" })).toBeInTheDocument();
    expect(screen.getByTestId("title-playtime-total")).toHaveTextContent("2h 5m logged");
    expect(screen.getByText("Includes 0h 35m logged on chapters.")).toBeInTheDocument();
  });

  it("calls it watch time for a movie and shows no card for a series (#413)", async () => {
    catalogMock.mockResolvedValue(makeDetail({ media_type: "MOVIE", chapters: [] }));
    libraryMock.mockResolvedValue(makeEntry(42));
    reviewMock.mockResolvedValue(null);

    await renderTitle("42");
    expect(screen.getByRole("heading", { name: "Watch Time Logging" })).toBeInTheDocument();
    cleanup();

    catalogMock.mockResolvedValue(makeDetail({ media_type: "SERIES", chapters: [] }));
    await renderTitle("42");
    expect(screen.queryByTestId("title-playtime-total")).not.toBeInTheDocument();
  });

  it("shows not_found ErrorState when the id parameter is invalid", async () => {
    await renderTitle("invalid-id");
    expect(screen.getByRole("alert")).toHaveTextContent("This catalog title does not exist.");
  });

  it("shows not_found ErrorState when backend returns 404", async () => {
    catalogMock.mockRejectedValueOnce(new BackendError(404, "Title not found"));
    libraryMock.mockResolvedValueOnce(null);
    await renderTitle("999");
    expect(screen.getByRole("alert")).toHaveTextContent("We could not find what you were looking for.");
  });

  it("renders a saved review with spoiler warning when the title is in the library", async () => {
    catalogMock.mockResolvedValue(makeDetail({ seasons: [], chapters: [] }));
    libraryMock.mockResolvedValue(makeEntry(42));
    reviewMock.mockResolvedValue({
      id: 5,
      library_entry_id: 10,
      text: "The final twist changed everything.",
      contains_spoiler: true,
      spoiler_score: 0.88,
      spoiler_model_version: "omnilog-nlp-spoiler-v1",
      created_at: "2026-11-20T12:00:00Z",
      updated_at: null,
    });

    await renderTitle("42");

    expect(screen.getByText("The final twist changed everything.")).toBeInTheDocument();
    expect(screen.getByText(/Spoiler Warning/i)).toBeInTheDocument();
  });

  it("shows not_found ErrorState when fetching the review fails with 404 for a missing library entry", async () => {
    catalogMock.mockResolvedValue(makeDetail({ seasons: [], chapters: [] }));
    libraryMock.mockResolvedValue(makeEntry(42));
    reviewMock.mockRejectedValueOnce(new BackendError(404, "Library entry not found"));

    await renderTitle("42");

    expect(screen.getByRole("alert")).toHaveTextContent("We could not find what you were looking for.");
  });
});
