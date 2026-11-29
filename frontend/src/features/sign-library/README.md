# frontend/src/features/sign-library

Owner: **Adham**.

Data-driven sign dictionary browsing with an explicitly illustrative local sample until an approved educational vocabulary/media contract is available.

| Boundary | Responsibility |
|---|---|
| Receives | Typed local demo entries today; future approved educational catalogue/media through a reviewed contract. |
| Produces | Searchable Arabic/English demo entries, represented category filters, details, and honest missing-media/instruction states. |
| Consumers and dependencies | Existing Signova navbar and SPA route; no backend dependency for the current demo. |
| Never store here | Training archives, unapproved vocabulary presented as official, unrelated label maps, or fabricated gesture instructions. |

## Directory contents

| Entry | Purpose |
|---|---|
| [SignLibrary.tsx](SignLibrary.tsx) | Compose the Sign Library page, search/filter state, results, and detail dialog. |
| [types/signLibrary.types.ts](types/signLibrary.types.ts) | Define the replaceable word/media data shape. |
| [data/sampleSigns.ts](data/sampleSigns.ts) | Keep the single Water sample visibly unapproved and illustrative. |
| [data/signLibraryData.ts](data/signLibraryData.ts) | Separate local data access, categories, and Arabic/English search logic. |
| `components/` | Search, category filters, media placeholder/viewer, cards, grid, details, and empty state. |
| [sign-library.css](sign-library.css) | Apply existing Signova tokens and responsive page styling. |

The existing `/api/v1/vocabulary?mode=word` endpoint contains only Arabic recognition labels. It does not provide reviewed English mappings, educational categories, gesture notes, or media, so it is not treated as a Sign Library API. The sample must not be interpreted as model support or an approved sign reference.
| `README.md` | This directory guide: owner, inputs/outputs, consumers, exclusions and child-file responsibilities. |
