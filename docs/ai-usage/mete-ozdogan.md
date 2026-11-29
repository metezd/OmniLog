# AI Usage Notes: Mete (@metezd)

Part of the review checklist in #252 (section E). Issue: #312.

## Role

I wrote the project charter ([#1](https://github.com/metezd/OmniLog/pull/1)), the security linting workflows ([#201](https://github.com/metezd/OmniLog/pull/201)) and the project tooling and contribution workflow ([#130](https://github.com/metezd/OmniLog/pull/130)). I also built backend services (catalog search and title details in [#228](https://github.com/metezd/OmniLog/pull/228), manual sync in [#242](https://github.com/metezd/OmniLog/pull/242)) and frontend screens (reviews in [#327](https://github.com/metezd/OmniLog/pull/327), recommendations in [#330](https://github.com/metezd/OmniLog/pull/330)). I own `/.github/` in [CODEOWNERS](../../.github/CODEOWNERS). The review log lists 45 merged pull requests by me ([code-review-log.md](../code-review-log.md)).

## Tools

The names of the models are copied from my pull request descriptions.

- **Claude (Claude Sonnet 5.5)**, chat on claude.ai with a code sandbox, for [#357](https://github.com/metezd/OmniLog/pull/357) and [#358](https://github.com/metezd/OmniLog/pull/358). I used it as a chat assistant **without access to the repository**: I uploaded a zip of the repository and a description of what I wanted, the assistant read it, changed files, ran the tests in its own sandbox (PostgreSQL 16 with pgvector, Redis) and gave the changed files back. I copied the files, committed them and opened the pull requests myself.
- **Antigravity with Gemini 3.8 Flash and Gemini 4 Hydrogen**, for [#330](https://github.com/metezd/OmniLog/pull/330) and [#333](https://github.com/metezd/OmniLog/pull/333).
- **Gemini 4 Hydrogen and Gemma 4**, for [#327](https://github.com/metezd/OmniLog/pull/327).
- **GitHub Copilot code review and Copilot Autofix** for the fixes in [#41](https://github.com/metezd/OmniLog/pull/41), [#66](https://github.com/metezd/OmniLog/pull/66) and [#143](https://github.com/metezd/OmniLog/pull/143) (trailer `Co-authored-by: Copilot Autofix` in [fa01da5](https://github.com/metezd/OmniLog/commit/fa01da5) and [e97895e](https://github.com/metezd/OmniLog/commit/e97895e)).

## Work done with AI

| Work | What the AI did | How it was checked |
|---|---|---|
| [#357](https://github.com/metezd/OmniLog/pull/357) - Multi-layer caching (database cache with the `last_synced` TTL, negative cache, managed Redis settings) | Claude wrote the change in `config.py`, `cache.py` and `catalog_service.py`, the new test file `test_multilayer_cache.py` (32 tests), the settings in `.env.example`, the docs and the first draft of the pull request description. The description ticks "AI wrote most of it". | Claude ran the whole test suite against a local PostgreSQL and Redis and `ruff check backend`. In the description I wrote that I checked the Redis connections by hand. No reviewer approved the pull request. |
| [#358](https://github.com/metezd/OmniLog/pull/358) - IGDB request efficiency (outgoing limiter, batched game query for the manual sync) | Claude wrote `RequestLimiter`, the batched `where id = (...)` query, `_prefetch_game_details`, the extension of the fake IGDB, `test_igdb_efficiency.py` (19 tests), the docs and the first draft of the description. The description ticks "AI wrote most of it". | Claude ran the whole suite: 1145 passed, 4 skipped, and `ruff`. All 19 checks passed when I merged it. No reviewer approved it. The AI section of the description does not say what I checked by hand. |
| [#333](https://github.com/metezd/OmniLog/pull/333) - Remove the friends feature and update the login page | Antigravity with Gemini wrote most of the change (the description ticks "AI wrote most of it"). | By hand I checked that nothing refers to `@/components/social`, `@/lib/services/social` or `/friends` any more, and I ran `npm test` (314 passed), `npx tsc --noEmit`, `npm run lint` and `npm run build`. A review was requested from the code owner and was not given before I merged. |
| [#330](https://github.com/metezd/OmniLog/pull/330) - Recommendations page, server actions and types with tests | Antigravity with Gemini wrote most of the change, including the tests (the description ticks "AI wrote most of it"). | By hand I checked the schema of `GET /recommendations` in the backend (`target` is required), the tab switching, the cards, and the review box with its edit flow and spoiler warning. I ran `npm test` (315 passed), `tsc`, `lint` and `build`. A review was requested from the code owner and was not given before I merged. |
| [#327](https://github.com/metezd/OmniLog/pull/327) - Frontend S06: review box and spoiler | Gemini 4 Hydrogen and Gemma 4 helped (the description ticks "AI helped"). The pull request has the label `ai-assisted`. | By hand I checked the file paths, the variable names and the `POST /library` request. A review was requested from the code owner and was not given before I merged. |

## AI mistakes that were caught

| Mistake | How it was caught | Fix | Severity |
|---|---|---|---|
| The AI used incorrect file paths and variable names, and implemented the `POST /library` request wrongly | I checked the file paths, names and the request by hand | Corrected in [#327](https://github.com/metezd/OmniLog/pull/327) before merge | Medium |
| A Vitest test for the target switching rendered several matching `Movies` links in one test | Found when I ran the Vitest tests | Split into parameterized cases in [#330](https://github.com/metezd/OmniLog/pull/330) | Minor |
| The Next.js type check kept a stale reference to the deleted `friends` page | Found during the first type check | Cleared `.next` and built again in [#333](https://github.com/metezd/OmniLog/pull/333) | Minor |
| Three new tests of the caching and IGDB changes asserted wrong things: genres were read as objects but the API sends strings, a game with a fixed outside id was created twice in the shared test database, and a failed-search test did not expect the fallback to saved titles | Claude ran the tests before giving the files back, and they failed | Corrected before the commit. The final tests are in [#357](https://github.com/metezd/OmniLog/pull/357) and [#358](https://github.com/metezd/OmniLog/pull/358) | Minor |

All of these were caught before the pull request was merged, so none reached `main` as a bug. I do not add them to the register of serious mistakes ([#310](https://github.com/metezd/OmniLog/issues/310), [`mistakes.md`](mistakes.md)).

## What I did not use AI for

- **Merging and approving.** I merged every pull request above myself. No AI approved or merged anything.
- **Deciding what to build in #357 and #358.** The list of features (caching layers, negative cache, managed Redis, request batching, field projection, outgoing limiter) is mine. The AI proposed how to do it and wrote the code.
- **Secrets.** In the Claude chat I did not paste a key, a token, a password or a `.env` file. The archives that I uploaded contained only `.env.example` files.
- **Real services.** The tests that the AI wrote use fake IGDB, TMDB and OpenAI responses. The AI never called the real services.

## Limits

- Claude had no access to the repository, to GitHub or to any account. It could not open pull requests or create issues.