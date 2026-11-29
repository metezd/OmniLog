import "server-only";

import type { MediaDetail, MediaItem, MediaType } from "@/types/api";
import { authedFetch } from "./authed";

// Catalog search and title details (US-08, US-09).

/** Every result is saved in the catalog and has an id, so it can be added to the library. */
export function searchCatalog(query: string, type: MediaType): Promise<MediaItem[]> {
  const params = new URLSearchParams({ q: query, type });
  return authedFetch<MediaItem[]>(`/catalog/search?${params}`);
}

/**
 * Saved titles of one type, for the search page before anything is typed (#458). The backend
 * reads only its database, so this never calls IGDB or TMDB.
 */
export function browseCatalog(type: MediaType): Promise<MediaItem[]> {
  const params = new URLSearchParams({ type });
  return authedFetch<MediaItem[]>(`/catalog/browse?${params}`);
}

export function getTitleDetails(mediaId: number): Promise<MediaDetail> {
  return authedFetch<MediaDetail>(`/catalog/${mediaId}`);
}
