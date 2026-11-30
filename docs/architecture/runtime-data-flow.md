# Runtime data flow and transcript lifecycle

Owner: Hisham with Ali and Adham. Sources: Ali §§6–24, Adham §§5–25, Osama §§1–4/24, Bavly §§1–2/16/24/26. Public API modes are exactly `alphabet` and `word`; package path `ml/words/` does not change the wire value.

## Camera to prediction

```mermaid
flowchart LR
  gesture["Explicit Start gesture"] --> camera["Camera permission and usable video"]
  camera --> sampler["Unmirrored bounded JPEG with sequence and monotonic capture time"]
  sampler --> socket["Authenticated v1 WebSocket; one frame in flight"]
  socket --> validate["Ali validates bytes, JPEG, dimensions, rate and current stream"]
  validate --> worker["Bounded decoding, approved preprocessing and ordered model window"]
  worker --> adapter["Selected alphabet or word adapter"]
  adapter --> current["Recheck live session, capture status and stream generation"]
  current --> preview["Candidate preview with eligibility and expiry"]
  preview --> confirm["Manual Confirm or evaluated automatic release"]
  confirm --> commit["Atomic consume-once transcript commit in RAM"]
  commit --> snapshot["Canonical snapshot to REST response and WebSocket"]
```

Start requires a successfully authenticated socket and current `expected_revision` plus `expected_state_version`. Every start issues a new server `stream_id`; the browser resets `frame_seq` to 1. Mirror only the visual preview, never transmitted samples under v1. Encode with aspect ratio preserved; the adapter applies its trained crop/resize/normalization. A browser JPEG encode completing after a local stop must be discarded.

Initial engineering limits, not measured performance: 640×480 maximum, 163,840 decoded JPEG bytes, 262,144 UTF-8 message bytes, negotiated maximum initially 10 samples/second. Browser admits one sample until the matching `(stream_id, frame_seq)` acknowledgement; the server permits one bounded pending sample and only the approved model window (initial upper bound 60). Gaps over 500 ms initially reset temporal evidence. Do not duplicate frames, create offline replay, or downsample below a model's evaluated rate without a new agreement.

Use one socket reader, a bounded inference worker and one serialized outbound writer. Inference and expensive decoding run outside the session lock and asynchronous socket loop. Reacquire the session lock to validate generation and commit. A timeout does not kill native work: keep its capacity slot until it finishes and discard stale output. A stuck runtime can require a restart and loss of RAM sessions. No alternate service is introduced to avoid this decision.

## Frontend/backend communication

```mermaid
sequenceDiagram
  participant user as User
  participant ui as Adham browser
  participant api as Ali REST
  participant live as Ali WebSocket
  participant model as Selected adapter
  user->>ui: Select ready mode and optional recovery consent
  ui->>api: POST /api/v1/sessions
  api-->>ui: Capability once and revision 0 paused snapshot
  ui->>live: Connect then auth with protocol_version 1
  live-->>ui: session.ready full paused snapshot
  user->>ui: Start camera explicitly
  ui->>api: POST capture start with both expected versions
  api-->>ui: Capturing snapshot and new stream_id
  ui->>live: Bounded frame with active stream and sequence
  live->>model: Validated approved input outside session lock
  model-->>live: Recognition evidence
  live-->>ui: frame.ack and candidate.updated
  user->>ui: Confirm eligible candidate
  ui->>api: POST confirm with original command identity
  api-->>ui: Full snapshot and committed item_id
  live-->>ui: transcript.updated for the same commit
```

REST and socket responses may arrive in either order. The frontend independently merges `transcript.revision` for text and `state_version` for capture state; `event_seq` orders socket events. It also checks session identity, local connection generation and deletion barriers. A cached success resolves a pending command without rolling the display back. Ali and Adham must agree how to order deadline-only updates at equal versions before implementing that behavior.

## Transcript lifecycle

```mermaid
flowchart LR
  session["Session created: empty transcript revision 0"] --> candidate["Candidate changes: preview only"]
  candidate --> eligible["Current fresh eligible segment"]
  eligible --> confirmation["Manual confirmation or approved release boundary"]
  confirmation --> confirmed["Consume segment once; append item; revision plus one"]
  confirmed --> paused["Pause: invalidate stream and discard evidence; text unchanged"]
  paused --> draft["Separate editor draft with base revision"]
  draft --> replace["Validated full replacement: revision plus one"]
  confirmed --> clear["Clear: stop stream, erase text and old caches; revision plus one"]
  replace --> clear
  clear --> empty["Empty paused snapshot; explicit Start required"]
  confirmed --> review["End: read-only review; revision unchanged"]
  review --> remove["Delete or expiry removes RAM session"]
  confirmed --> copy["User Copy or Download; revision unchanged"]
```

A candidate is recognition evidence, not stored transcript content. Manual confirmation requires capturing status, the current stream, an eligible unexpired candidate and an unconsumed segment. Consume the segment under the same per-session lock as the append. Simultaneous confirms cannot both succeed, including different command keys. In alphabet mode, a different letter can build stability immediately after a confirmation. To repeat the held letter in the same stream, the hand detector must report no hand for at least 300 ms. Word mode requires a new completed segment to confirm again.

Alphabet recognition uses the stability gate to confirm repeated evidence for a single letter. A successful confirmation locks the gate until the user pauses and starts a fresh stream. The KArSL word adapter collects consecutive frames in a per-stream segment and returns a candidate when a completed sign passes its confidence threshold. Pending frames preserve that candidate until its two-second expiry or until a subsequent decision replaces or clears it. Each accepted segment gets a new candidate ID, so a signer can confirm the same word again after repeating the gesture.

Pause, Clear, disconnect, End, deletion and expiry discard pending evidence and invalidate the stream. A continuity break clears the current preview and resets the segmenter for the next sample. Both modes use explicit confirmation to append a candidate to the transcript.

Word text joins nonempty items with one ordinary space; a phrase label remains one item. Alphabet text concatenates letter/manual strings and explicit space items. Preserve logical Arabic Unicode order with NFC and LF line endings; do not reverse strings or strip meaningful Arabic distinctions. User edits lose model provenance when changed; they do not become training examples.

Clear additionally purges old content-bearing command responses and queued snapshots. Adham hides content with a deletion barrier until the server clear is acknowledged; offline removal cannot be described as server success. End keeps only the read-only display and minimal memory credential during review. Reconnect returns a paused snapshot, requires explicit Start and never replays camera frames. Restart has no durable session recovery; opted-in cached text becomes a labeled local copy.
