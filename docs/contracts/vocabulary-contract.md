# Vocabulary and bilingual output contract

Owner: Basil for the reviewed semantic catalogue; Osama/Bavly for their model-specific class maps; Ali for public vocabulary; Adham for rendering; Hisham for variety/scope and final approval.

A stable `label_id` denotes meaning. A human-reviewed Arabic display string is not a model output index. Each model release supplies its own ordered class map tied to its version/checksum. Changing folder sort order must never change a deployed class's meaning. Do not assume 28 alphabet classes or a particular number of words.

Basil's label metadata uses `label_id`, `text_ar`, task, sign variety and approval status. Each model's mapping links `class_index` to stable ID/Arabic text; filenames differ by model release. Ali's **current v1 public schema** remains `{mode,model_version,labels:[{label_id,text,kind}]}` at GET `/api/v1/vocabulary?mode=word` or `mode=alphabet`. Candidate/item Arabic strings also use `text`. Public modes are `word`/`alphabet`, kinds are `word`/`letter`; exclude neutral/unknown internals. Return 503 when no approved mapping exists and 422 when mode is missing/invalid. Sort the public list stably without reordering the model's logit-index map.

## English output

The confirmed transcript and candidate response include an optional `english` field keyed by the existing stable `label_id`. The implementation resolves mappings from the reviewed `sign_library.json` catalogue rather than from model output text or a separate guess-based translator.

Confirmed model items use the catalogue `english` value. Manual edits and space items use `english:null`. Unmapped labels use `english:null` honestly instead of guessing, grammatically translating or invoking external translation. Alphabet entries use their reviewed Sign Library names/transliterations; word entries use reviewed English glosses. The UI may display the English line under the Arabic transcript and the English value in each bilingual confirmed-item card.

English means an approved equivalent of a supported word/gloss. It requires no ASL training or second language recognizer. Arabic letters may have approved names/transliterations, but spelling does not automatically translate assembled Arabic words into English. Manual user text is not guaranteed to have an approved equivalent. Missing mappings must be shown honestly, without guessing, grammar generation or external automatic translation.

## Change and display rules

Review supported sign variety, vocabulary, multiword meanings, orthographic aliases and known confusions with qualified sign-language reviewers and Hisham. Disputed items stay out of the approved supported list. New/removed/merged meanings require coordinated data, model map, public catalogue, fixtures and UI compatibility review; never reuse an old ID for a new meaning.

Use NFC UTF-8 and logical Unicode order. Preserve meaningful letters, hamza, diacritics and punctuation; aliases do not merge semantics. Arabic display uses RTL and English display LTR while stored values remain in logical order. A multiword sign label is one transcript item. Edited/new manual text loses model provenance and is not a training label.

Sign Library uses the educational dataset catalogue and source credits from `GET /api/v1/sign-library`. Its examples include the full KArSL-100 subset. The recognition vocabulary endpoints publish the classes supported by the active models. Media attribution and approval apply independently of model support. [Catalogue contract](rest-api.md#public-catalogues)

Acceptance: unique IDs, exact ordered class-map correspondence, supported/public-only subset, model/mapping version alignment, no unsupported substitutions, mixed-direction rendering, approved English mapping coverage and honest missing/manual/alphabet behavior.
