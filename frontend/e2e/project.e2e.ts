import { readFile } from "node:fs/promises";
import { expect, test, type Page, type WebSocket } from "@playwright/test";
import {
  alphabetFrame,
  installTestCamera,
  showCameraFrames,
  wordFrames,
} from "./camera";

const wordClip = process.env.SIGNOVA_E2E_WORD_CLIP;

/**
 * Wait for the next matching API call in a browser test.
 *
 * @param page - Playwright page observing responses.
 * @param method - Expected HTTP request method.
 * @param pathname - Regular expression matching the response URL pathname.
 * @returns Promise for the matching Playwright network response.
 */
function waitForApi(page: Page, method: string, pathname: RegExp) {
  /**
   * Filter network responses to the expected method and API pathname.
   *
   * @param response - Candidate Playwright response.
   * @returns True when the request method and pathname both match.
   */
  return page.waitForResponse(response =>
    response.request().method() === method &&
    pathname.test(new URL(response.url()).pathname),
  );
}

/**
 * Open the requested translator, verify model and vocabulary readiness, and close the
 * supported-signs list.
 *
 * @param page - Playwright page to navigate.
 * @param mode - Translator mode under test.
 * @returns Promise for the ready model's version string.
 */
async function openTranslator(page: Page, mode: "alphabet" | "word") {
  await page.goto("/");
  const modeButton = page.getByRole("button", { name: new RegExp(`open ${mode} workspace`, "i") });
  await expect(modeButton.getByText("Model ready")).toBeVisible();
  const models = waitForApi(page, "GET", /^\/api\/v1\/models$/);
  await modeButton.click();
  const response = await models;
  expect(response.ok()).toBeTruthy();
  const { models: available } = await response.json();
  /**
   * Select the catalogue entry for the requested translator mode.
   *
   * @param entry - Model entry from the server's catalogue.
   * @returns True if its mode matches the requested one.
   */
  const model = available.find((entry: { mode: string }) => entry.mode === mode);
  expect(model?.ready, `The backend must load the ${mode} checkpoint`).toBe(true);
  await expect(page.getByText("Model ready", { exact: true })).toBeVisible();
  const vocabulary = waitForApi(page, "GET", /^\/api\/v1\/vocabulary$/);
  const supported = page.getByText("Supported signs", { exact: true });
  await supported.click();
  const labelsResponse = await vocabulary;
  expect(labelsResponse.ok()).toBeTruthy();
  expect(new URL(labelsResponse.url()).searchParams.get("mode")).toBe(mode);
  expect((await labelsResponse.json()).model_version).toBe(model.model_version);
  await expect(page.getByRole("list", { name: "Supported signs" }).getByRole("listitem"))
    .toHaveCount(mode === "alphabet" ? 31 : 30);
  await supported.click();
  return model.model_version as string;
}

/**
 * Start the camera and recognition through the UI and verify creation, capture, and live socket
 * state.
 *
 * @param page - Playwright page displaying the translator.
 * @param version - Expected recognition model version.
 * @returns Promise for the capturing session snapshot and its live WebSocket.
 */
async function startCapture(page: Page, version: string) {
  await page.getByRole("button", { name: "Start camera" }).click();
  await expect(page.getByRole("button", { name: "Start recognition" })).toBeEnabled();

  const created = waitForApi(page, "POST", /\/sessions$/);
  const started = waitForApi(page, "POST", /\/capture$/);
  /**
   * Select the translator's live session socket among browser connections.
   *
   * @param socket - Socket reported by Playwright.
   * @returns True when its URL contains the live session route.
   */
  const socket = page.waitForEvent("websocket", { predicate: socket => socket.url().includes("/ws/sessions/") });
  await page.getByRole("button", { name: "Start recognition" }).click();
  expect((await created).status()).toBe(201);
  const startResponse = await started;
  expect(startResponse.ok()).toBeTruthy();
  const { session } = await startResponse.json();
  expect(session.model_version).toBe(version);
  expect(session.status).toBe("capturing");
  expect(session.stream_id).toEqual(expect.any(String));
  const live = await socket;
  expect(live.url()).toContain(session.session_id);
  await expect(page.getByRole("button", { name: "Pause recognition" })).toBeVisible();
  return { session, live };
}

/**
 * Wait for a specified number of processed frame acknowledgments from the live connection.
 *
 * @param live - Playwright WebSocket being monitored.
 * @param count - Number of processed frames required before returning.
 * @returns Promise that resolves after the requested acknowledgments arrive.
 */
async function waitForProcessedFrames(live: WebSocket, count: number) {
  let processed = 0;
  await live.waitForEvent("framereceived", {
    /**
     * Count processed acknowledgments and let the event wait complete on the requested one.
     *
     * @param frame - Frame event containing the raw WebSocket payload.
     * @returns True for the processed acknowledgment that reaches the required count.
     */
    predicate: ({ payload }) => {
      if (typeof payload !== "string") return false;
      const event = JSON.parse(payload);
      if (event.type !== "frame.ack" || event.data.outcome !== "processed") return false;
      processed += 1;
      return processed === count;
    },
    timeout: 10_000,
  });
}

/**
 * Confirm the visible candidate, then verify the new item and transcript in the response and UI.
 *
 * @param page - Playwright page showing the translator.
 * @param buttonName - Accessible name of the confirmation button.
 * @param label - Expected label ID for the committed item.
 * @param text - Expected full Arabic transcript after confirmation.
 * @returns Promise resolving to the confirmed session snapshot.
 */
async function confirm(page: Page, buttonName: string, label: string, text: string) {
  const button = page.getByRole("button", { name: buttonName });
  await expect(button).toBeEnabled();
  const confirmed = waitForApi(page, "POST", /\/confirm$/);
  await button.click();
  const response = await confirmed;
  expect(response.ok()).toBeTruthy();
  const { session } = await response.json();
  expect(session.transcript.items.at(-1).label_id).toBe(label);
  expect(session.transcript.text).toBe(text);
  await expect(page.locator(".transcript-text")).toHaveText(text);
  return session;
}

/**
 * Verify catalogue counts, letter image loading, and word playback and enlargement behavior in
 * the browser.
 *
 * @param fixtures - Playwright fixture providing the browser page.
 */
test("Sign Library serves its catalogue and enlarges autoplaying word cards", async ({ page }) => {
  const externalMedia = process.env.SIGNOVA_E2E_EXTERNAL_MEDIA === "1";
  if (!externalMedia) {
    // Exercise video failure without making ordinary local runs depend on an external origin.
    /**
     * Abort external video requests when the run is using the offline error path.
     *
     * @param route - Intercepted video request route.
     * @returns Promise for the aborted route.
     */
    await page.route(/^https:\/\/.+\.mp4(?:\?.*)?$/, route => route.abort());
  }
  const catalogued = waitForApi(page, "GET", /^\/api\/v1\/sign-library$/);
  await page.goto("/sign-library");
  const response = await catalogued;
  expect(response.ok()).toBeTruthy();
  const { entries } = await response.json();
  /**
   * Identify alphabet entries for the catalogue-count assertion.
   *
   * @param entry - Catalogue entry containing a kind.
   * @returns True when the kind is letter.
   */
  expect(entries.filter((entry: { kind: string }) => entry.kind === "letter")).toHaveLength(31);
  /**
   * Identify word entries for the catalogue-count assertion.
   *
   * @param entry - Catalogue entry containing a kind.
   * @returns True when the kind is word.
   */
  expect(entries.filter((entry: { kind: string }) => entry.kind === "word")).toHaveLength(100);
  await expect(page.getByRole("heading", { name: "Sign Library" })).toBeVisible();
  await expect(page.getByText("131 signs", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Letters", exact: true }).click();
  await expect(page.getByText("Showing 31 entries")).toBeVisible();
  await page.getByRole("searchbox").fill("alef");
  const alef = page.getByRole("button", { name: /view details for.+, alef$/i });
  await alef.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("heading", { name: "ا", exact: true })).toBeVisible();
  const photo = dialog.getByRole("img");
  await expect(photo).toHaveAttribute("src", /\/api\/v1\/sign-library\/media\//);
  /**
   * Poll whether the reference letter photo loaded at its natural size.
   *
   * @returns Promise for the photo's intrinsic width.
   */
  /**
   * Read the intrinsic width of the reference photo in the page.
   *
   * @param image - Letter image element.
   * @returns Natural width in pixels, zero before decoding.
   */
  await expect.poll(() => photo.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
  await dialog.getByRole("button", { name: "Close sign details" }).click();
  await expect(alef).toBeFocused();

  await page.getByRole("button", { name: "Words", exact: true }).click();
  await page.getByRole("searchbox").fill("");
  const wordCards = page.getByRole("button", { name: /enlarge video for/i });
  await expect(wordCards).toHaveCount(100);
  await expect(wordCards.first()).toHaveAccessibleName(/, open$/i);
  await expect(wordCards.nth(29)).toHaveAccessibleName(/, hear$/i);
  await expect(wordCards.nth(30)).toHaveAccessibleName(/, skeleton$/i);
  await expect(wordCards.last().locator("video")).not.toHaveAttribute("src", /.+/);
  if (externalMedia) {
    await wordCards.first().scrollIntoViewIfNeeded();
    /**
     * Poll whether playback has started on the first word card.
     *
     * @returns Promise for the first player's current time.
     */
    await expect.poll(() => wordCards.first().locator("video").evaluate(
      /**
       * Read the media playback position from the first word card's player.
       *
       * @param player - Video element in the page.
       * @returns Playback offset in seconds.
       */
      (player: HTMLVideoElement) => player.currentTime,
    )).toBeGreaterThan(0);
    /**
     * Poll the second word card for playback after it becomes active.
     *
     * @returns Promise for the second player's current time.
     */
    await expect.poll(() => wordCards.nth(1).locator("video").evaluate(
      /**
       * Read the media playback offset for the second word-card player.
       *
       * @param player - Video element in the page.
       * @returns Playback offset in seconds.
       */
      (player: HTMLVideoElement) => player.currentTime,
    )).toBeGreaterThan(0);
  }

  await page.getByRole("searchbox").fill("مستشفى");
  const hospital = page.getByRole("button", { name: /enlarge video for مستشفى, hospital/i });
  await hospital.scrollIntoViewIfNeeded();
  const preview = hospital.locator("video");
  if (externalMedia) {
    /**
     * Poll the selected word preview for actual playback.
     *
     * @returns Promise for the preview's current playback time.
     */
    /**
     * Read the selected preview player's playback position.
     *
     * @param player - Video element in the page.
     * @returns Playback time in seconds.
     */
    await expect.poll(() => preview.evaluate((player: HTMLVideoElement) => player.currentTime)).toBeGreaterThan(0);
    await expect(preview).toHaveJSProperty("muted", true);
    await expect(preview).toHaveJSProperty("loop", true);
  } else {
    await expect(hospital.getByText("Video unavailable")).toBeVisible();
  }
  const player = externalMedia ? await preview.elementHandle() : null;
  const previewWidth = externalMedia ? (await preview.boundingBox())!.width : 0;

  await hospital.click({ position: { x: 30, y: 30 } });
  await expect(dialog.getByRole("link", { name: "Open source video" })).toHaveAttribute("href", /.+/);
  if (player) {
    const enlarged = dialog.locator("video");
    /**
     * Check whether enlarging the card kept the original player DOM node.
     *
     * @param element - Video element in the enlarged view.
     * @param original - Original video element held before enlargement.
     * @returns True when both references identify the same node.
     */
    expect(await enlarged.evaluate((element, original) => element === original, player)).toBe(true);
    /**
     * Poll the enlarged player to check that it grows beyond the preview width.
     *
     * @returns Promise for the current bounding-box width, or zero if no box is available.
     */
    await expect.poll(async () => (await enlarged.boundingBox())?.width ?? 0).toBeGreaterThan(previewWidth);
    await expect(enlarged).toHaveJSProperty("paused", false);
  } else {
    await expect(dialog.getByText("Video unavailable")).toBeVisible();
  }
  await dialog.getByRole("button", { name: "Close sign details" }).click();
  await expect(hospital).toBeFocused();
  if (player) {
    /**
     * Check whether closing the enlarged view restored the same player to the preview.
     *
     * @param element - Video element back in the preview.
     * @param original - Original video element held before enlargement.
     * @returns True when both references identify the same node.
     */
    expect(await preview.evaluate((element, original) => element === original, player)).toBe(true);
    await expect(preview).toHaveJSProperty("paused", false);
    /** Scroll the browser back to the top to resume the test from the initial position. */
    await page.evaluate(() => window.scrollTo(0, 0));
    await expect(preview).toHaveJSProperty("paused", true);
    await hospital.scrollIntoViewIfNeeded();
    await expect(preview).toHaveJSProperty("paused", false);
  }
});

/**
 * Verify that the Sign Library can retry a failed catalogue request and render the loaded signs.
 *
 * @param fixtures - Playwright fixture providing the browser page.
 */
test("Sign Library retries after a catalogue connection error", async ({ page }) => {
  const endpoint = "**/api/v1/sign-library";
  /**
   * Simulate a catalogue connection failure by aborting its HTTP request.
   *
   * @param route - Intercepted catalogue route.
   * @returns Promise that aborts the intercepted request.
   */
  await page.route(endpoint, route => route.abort());
  await page.goto("/sign-library");
  await expect(page.getByRole("alert")).toContainText("couldn’t reach the catalogue");
  await page.unroute(endpoint);
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("131 signs", { exact: true })).toBeVisible();
});

/**
 * Verify the homepage's supported sign demo, sourced chat replies, follow-up context, and
 * keyboard focus behavior.
 *
 * @param fixtures - Playwright fixture providing the browser page.
 */
test("homepage uses a supported sign and Ask Signova answers with sources", async ({ page }) => {
  const vocabulary = await page.request.get("/api/v1/vocabulary?mode=word");
  expect(vocabulary.ok()).toBeTruthy();
  expect((await vocabulary.json()).labels).toContainEqual({
    label_id: "karsl-92", kind: "word", text: "مستشفى",
  });
  await page.goto("/");
  const demo = page.locator(".home-demo-panel");
  await expect(demo.locator(".home-demo-word strong")).toHaveText(/يفتح|يقفل|مستشفى/);
  await expect(demo.locator(".ai-person")).toBeVisible();

  const launcher = page.getByRole("button", { name: "Ask Signova" });
  await launcher.click();
  const chat = page.getByRole("dialog", { name: "Ask Signova" });
  const question = chat.getByRole("textbox", { name: "Your question" });
  await expect(question).toBeFocused();
  const asked = waitForApi(page, "POST", /\/chatbot\/ask$/);
  await chat.getByRole("button", { name: "How many words can I sign?" }).click();
  expect((await asked).ok()).toBeTruthy();
  const log = chat.getByRole("log");
  await expect(log).toContainText("30 isolated signs");
  await expect(log.getByRole("link", { name: "Word Translator" })).toHaveAttribute("href", "/translator/words");

  await question.fill("What about that?");
  const followUp = waitForApi(page, "POST", /\/chatbot\/ask$/);
  await question.press("Enter");
  const followUpResponse = await followUp;
  expect(followUpResponse.request().postDataJSON().history).toEqual(["How many words can I sign?"]);
  await expect(log.getByRole("link", { name: "Word Translator" })).toHaveCount(2);

  await question.fill("كيف أنزل النص؟");
  await question.press("Enter");
  await expect(log).toContainText("تنزيل ملف TXT");
  await page.keyboard.press("Escape");
  await expect(chat).toBeHidden();
  await expect(launcher).toBeFocused();
});

/**
 * Verify native alphabet recognition, release and repeat behavior, transcript operations, and
 * camera cleanup.
 *
 * @param fixtures - Playwright fixture providing the browser page.
 */
test("real alphabet model confirms consecutive letters and supports transcript controls", async ({ page }) => {
  await installTestCamera(page);
  const version = await openTranslator(page, "alphabet");
  await showCameraFrames(page, [alphabetFrame("Alef")]);
  const { session, live } = await startCapture(page, version);
  await confirm(page, "Confirm letter", "Alef", "ا");
  await expect(page.locator(".transcript-english")).toHaveText("Alef");
  await expect(page.locator(".transcript-item-bilingual").last()).toContainText("Alef");

  // Holding the confirmed letter must not produce a second confirmable preview.
  await waitForProcessedFrames(live, 6);
  await expect(page.getByRole("button", { name: "Confirm letter" })).toBeDisabled();

  const beh = alphabetFrame("Beh");
  await showCameraFrames(page, [beh]);
  const second = await confirm(page, "Confirm letter", "Beh", "اب");
  expect(second.stream_id).toBe(session.stream_id);
  expect(second.status).toBe("capturing");

  await showCameraFrames(page, [null]);
  await waitForProcessedFrames(live, 6);
  await showCameraFrames(page, [beh]);
  const repeated = await confirm(page, "Confirm letter", "Beh", "ابب");
  await expect(page.locator(".transcript-english")).toHaveText("Alef Beh Beh");
  expect(repeated.stream_id).toBe(session.stream_id);
  /**
   * Read the test camera's current track states to verify the stream remains live.
   *
   * @returns Array of track state strings from the page.
   */
  /**
   * Read the ready state from one camera track.
   *
   * @param track - MediaStreamTrack in the camera fixture.
   * @returns The track's readyState value.
   */
  expect(await page.evaluate(() => window.signovaTestCamera.liveTracks.map(track => track.readyState)))
    .toEqual(["live"]);

  const paused = waitForApi(page, "POST", /\/capture$/);
  await page.getByRole("button", { name: "Pause recognition" }).click();
  expect((await paused).ok()).toBeTruthy();
  /**
   * Poll for the browser to stop all test camera tracks after pausing recognition.
   *
   * @returns Promise resolving to whether all recorded tracks have ended.
   */
  /**
   * Check in the page whether each recorded fixture track has ended.
   *
   * @returns True once the recorded tracks are ended.
   */
  await expect.poll(() => page.evaluate(() =>
    /**
     * Check the readiness of one previously created fixture track.
     *
     * @param track - MediaStreamTrack to inspect.
     * @returns True when its ready state is ended.
     */
    window.signovaTestCamera.liveTracks.every(track => track.readyState === "ended"),
  )).toBe(true);

  const spaced = waitForApi(page, "POST", /\/space$/);
  await page.getByRole("button", { name: "Add space" }).click();
  expect((await spaced).ok()).toBeTruthy();

  await page.getByRole("button", { name: "Edit", exact: true }).click();
  await page.getByRole("textbox", { name: "Transcript text" }).fill("السلام");
  const updated = waitForApi(page, "PATCH", /\/transcript$/);
  await page.getByRole("button", { name: "Save correction" }).click();
  expect((await updated).ok()).toBeTruthy();
  await expect(page.locator(".transcript-text")).toHaveText("السلام");

  await page.getByRole("button", { name: "Copy", exact: true }).click();
  await expect(page.getByText("Confirmed transcript copied.")).toBeVisible();
  /**
   * Read copied transcript text from the browser's clipboard.
   *
   * @returns Promise for the clipboard's text.
   */
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe("السلام");

  const exported = waitForApi(page, "GET", /\/export$/);
  const downloaded = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download TXT" }).click();
  expect((await exported).ok()).toBeTruthy();
  const download = await downloaded;
  expect(download.suggestedFilename()).toBe("signova-transcript.txt");
  expect((await readFile((await download.path())!, "utf8")).replace(/^\uFEFF/, "")).toBe("السلام");

  const cleared = waitForApi(page, "POST", /\/clear$/);
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Clear transcript" }).click();
  expect((await cleared).ok()).toBeTruthy();
  await expect(page.getByText("Confirmed letters will appear here.")).toBeVisible();

  const ended = waitForApi(page, "POST", /\/end$/);
  await page.getByRole("button", { name: "End session" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "End session" }).click();
  expect((await ended).ok()).toBeTruthy();
  await expect(page.getByRole("button", { name: "Edit", exact: true })).toBeDisabled();

  const deleted = waitForApi(page, "DELETE", new RegExp(`/sessions/${session.session_id}$`));
  await page.getByRole("button", { name: "Delete session" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete session" }).click();
  expect((await deleted).status()).toBe(204);
  await expect(page.getByText("Session deleted.", { exact: true })).toBeVisible();
});

/**
 * Verify repeated word confirmation from the approved camera clip, a live switch to alphabet
 * mode, and transcript continuity.
 *
 * @param fixtures - Playwright fixture providing the browser page.
 */
test("real word model confirms consecutive gestures and switches active streams", async ({ page }) => {
  test.skip(!wordClip, "Set SIGNOVA_E2E_WORD_CLIP to the approved hospital fixture");
  const clip = wordFrames(wordClip!);
  await installTestCamera(page);
  const version = await openTranslator(page, "word");
  const { session: started, live } = await startCapture(page, version);
  const gesture = [...clip, ...Array<null>(6).fill(null)];
  await waitForProcessedFrames(live, 4);
  await showCameraFrames(page, gesture, true);
  await confirm(page, "Confirm word", "karsl-92", "مستشفى");
  await expect(page.locator(".transcript-english")).toHaveText("hospital");
  await expect(page.locator(".transcript-item-bilingual").last()).toContainText("hospital");
  await waitForProcessedFrames(live, 6);
  await showCameraFrames(page, gesture, true);
  const second = await confirm(page, "Confirm word", "karsl-92", "مستشفى مستشفى");
  expect(second.stream_id).toBe(started.stream_id);
  expect(second.status).toBe("capturing");
  /**
   * Read the test camera track states after word recognition confirms a sign.
   *
   * @returns Array of fixture track state strings from the page.
   */
  /**
   * Read the current readiness state of one fixture track.
   *
   * @param track - MediaStreamTrack created by the browser fixture.
   * @returns The track's readyState value.
   */
  expect(await page.evaluate(() => window.signovaTestCamera.liveTracks.map(track => track.readyState)))
    .toEqual(["live"]);

  const switched = waitForApi(page, "POST", /\/mode$/);
  await page.getByRole("button", { name: "Switch to alphabet mode" }).click();
  const response = await switched;
  expect(response.ok()).toBeTruthy();
  const { session } = await response.json();
  expect(session.session_id).toBe(started.session_id);
  expect(session.mode).toBe("alphabet");
  expect(session.stream_id).not.toBe(started.stream_id);
  expect(session.transcript.text).toBe("مستشفى مستشفى");
  await expect(page.getByRole("heading", { name: "Arabic Alphabet Translator" })).toBeVisible();
  await expect(page.locator(".transcript-text")).toHaveText("مستشفى مستشفى");
  await showCameraFrames(page, [alphabetFrame("Alef")]);
  await confirm(page, "Confirm letter", "Alef", "مستشفى مستشفى ا");

  const deleted = waitForApi(page, "DELETE", /\/sessions\/[^/]+$/);
  await page.getByRole("button", { name: "Delete session" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete session" }).click();
  expect((await deleted).status()).toBe(204);
});
