import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import SearchPage from "@/app/search/page";
import { BackendError } from "@/lib/server/backend";
import { browseCatalog, searchCatalog } from "@/lib/server/catalog";
import { getLibraryIds } from "@/lib/server/library";
import type { MediaItem } from "@/types/api";

vi.mock("@/lib/server/catalog", () => ({ browseCatalog: vi.fn(), searchCatalog: vi.fn() }));
vi.mock("@/lib/server/library", () => ({ getLibraryIds: vi.fn() }));
vi.mock("@/lib/actions/library", () => ({ addToLibraryAction: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

const catalogMock = vi.mocked(searchCatalog);
const browseMock = vi.mocked(browseCatalog);
const libraryMock = vi.mocked(getLibraryIds);

function item(id: number, title: string, media_type: MediaItem["media_type"] = "SERIES"): MediaItem {
  return {
    id,
    title,
    media_type,
    poster_url: null,
    release_date: "2024-01-01",
    external_api_id: id * 10,
    genres: ["Drama"],
  };
}

async function renderSearch(params: { q?: string; type?: string } = {}) {
  render(await SearchPage({ searchParams: Promise.resolve(params) }));
}

describe("SearchPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("searches catalog with query and type and marks items already in library", async () => {
    catalogMock.mockResolvedValue([item(1, "Arcane", "SERIES"), item(2, "Severance", "SERIES")]);
    libraryMock.mockResolvedValue(new Set([1]));

    await renderSearch({ q: "arc", type: "SERIES" });

    expect(catalogMock).toHaveBeenCalledWith("arc", "SERIES");
    // Only the ids of the results are asked for, not the whole library (#453)
    expect(libraryMock).toHaveBeenCalledWith([1, 2]);
    expect(screen.getByText(/2 results for “arc”/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Arcane" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Severance" })).toBeInTheDocument();
    expect(screen.getByText(/In Library/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "+ Add to Library" })).toBeInTheDocument();
  });

  it("switches media type tabs and preserves the search query in tab links", async () => {
    catalogMock.mockResolvedValue([item(10, "Elden Ring", "GAME")]);
    libraryMock.mockResolvedValue(new Set());

    await renderSearch({ q: "elden", type: "GAME" });

    expect(catalogMock).toHaveBeenCalledWith("elden", "GAME");
    expect(screen.getByRole("link", { name: "Video Games" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "TV Series" })).toHaveAttribute("href", "/search?type=SERIES&q=elden");
    expect(screen.getByRole("link", { name: "Movies" })).toHaveAttribute("href", "/search?type=MOVIE&q=elden");
  });

  it("shows the No results empty state when a query matches nothing", async () => {
    catalogMock.mockResolvedValue([]);
    libraryMock.mockResolvedValue(new Set());

    await renderSearch({ q: "nonexistentxyz", type: "GAME" });

    expect(screen.getByRole("status")).toHaveTextContent('Nothing found for "nonexistentxyz" in Video Games.');
  });

  it("shows the 503 service unavailable state when the outside catalog service is down", async () => {
    catalogMock.mockRejectedValue(new BackendError(503, "External catalog service is temporarily unavailable"));
    libraryMock.mockResolvedValue(new Set());

    await renderSearch({ q: "witcher", type: "GAME" });

    expect(screen.getByRole("alert")).toHaveTextContent("Service unavailable");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("rethrows NEXT_REDIRECT errors without swallowing them", async () => {
    const redirectErr = Object.assign(new Error("NEXT_REDIRECT"), { digest: "NEXT_REDIRECT;/session-expired" });
    catalogMock.mockRejectedValue(redirectErr);
    libraryMock.mockResolvedValue(new Set());

    await expect(SearchPage({ searchParams: Promise.resolve({ q: "test" }) })).rejects.toThrow("NEXT_REDIRECT");
  });

  it("still shows the results when the library ids cannot be read (#453)", async () => {
    catalogMock.mockResolvedValue([item(1, "Arcane", "SERIES")]);
    libraryMock.mockRejectedValue(new BackendError(500, "boom"));

    await renderSearch({ q: "arc", type: "SERIES" });

    expect(screen.getByRole("link", { name: "Arcane" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "+ Add to Library" })).toBeInTheDocument();
  });

  it("asks for the ids of the default results when there is no query", async () => {
    browseMock.mockResolvedValue([item(5, "The Bear", "SERIES")]);
    libraryMock.mockResolvedValue(new Set([5]));

    await renderSearch();

    expect(libraryMock).toHaveBeenCalledWith([5]);
    expect(screen.getByText(/Showing 1 saved tv series/)).toBeInTheDocument();
    expect(screen.getByText(/In Library/)).toBeInTheDocument();
  });

  it("browses the saved catalog without a search when there is no query (#458)", async () => {
    browseMock.mockResolvedValue([item(7, "Hades", "GAME")]);
    libraryMock.mockResolvedValue(new Set());

    await renderSearch({ type: "GAME" });

    // An empty search page must not start an outside search (it used to search for "the")
    expect(catalogMock).not.toHaveBeenCalled();
    expect(browseMock).toHaveBeenCalledWith("GAME");
    expect(screen.getByRole("link", { name: "Hades" })).toBeInTheDocument();
  });

  it("treats a query of only spaces as no query and browses instead (#458)", async () => {
    browseMock.mockResolvedValue([]);

    await renderSearch({ q: "   ", type: "MOVIE" });

    expect(catalogMock).not.toHaveBeenCalled();
    expect(browseMock).toHaveBeenCalledWith("MOVIE");
  });

  it("shows the start state when browsing fails (#458)", async () => {
    browseMock.mockRejectedValue(new BackendError(500, "boom"));

    await renderSearch({ type: "SERIES" });

    expect(screen.getByRole("status")).toHaveTextContent("Type a title above to find series, games or movies.");
    expect(libraryMock).toHaveBeenCalledWith([]);
  });
});
