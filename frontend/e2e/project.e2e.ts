import { readFile } from "node:fs/promises";
import { expect, test, type Page, type WebSocket } from "@playwright/test";
import {
  alphabetFrame,
  installTestCamera,
  showCameraFrames,
  wordFrames,
} from "./camera";

const wordClip = process.env.SIGNOVA_E2E_WORD_CLIP;

function waitForApi(page: Page, method: string, pathname: RegExp) {
  return page.waitForResponse(response =>
    response.request().method() === method &&
    pathname.test(new URL(response.url()).pathname),
  );
}

async function openTranslator(page: Page, mode: "alphabet" | "word") {
  await page.goto("/");
  const modeButton = page.getByRole("button", { name: new RegExp(`open ${mode} workspace`, "i") });
  await expect(modeButton.getByText("Model ready")).toBeVisible();
  const models = waitForApi(page, "GET", /^\/api\/v1\/models$/);
  await modeButton.click();
  const response = await models;
  expect(response.ok()).toBeTruthy();
  const { models: available } = await response.json();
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

async function startCapture(page: Page, version: string) {
  await page.getByRole("button", { name: "Start camera" }).click();
  await expect(page.getByRole("button", { name: "Start recognition" })).toBeEnabled();

  const created = waitForApi(page, "POST", /\/sessions$/);
  const started = waitForApi(page, "POST", /\/capture$/);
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

async function waitForProcessedFrames(live: WebSocket, count: number) {
  let processed = 0;
  await live.waitForEvent("framereceived", {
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

test("Sign Library serves its catalogue and enlarges autoplaying word cards", async ({ page }) => {
  const externalMedia = process.env.SIGNOVA_E2E_EXTERNAL_MEDIA === "1";
  if (!externalMedia) {
    // Exercise video failure without making ordinary local runs depend on an external origin.
    await page.route(/^https:\/\/.+\.mp4(?:\?.*)?$/, route => route.abort());
  }
  const catalogued = waitForApi(page, "GET", /^\/api\/v1\/sign-library$/);
  await page.goto("/sign-library");
  const response = await catalogued;
  expect(response.ok()).toBeTruthy();
  const { entries } = await response.json();
  expect(entries.filter((entry: { kind: string }) => entry.kind === "letter")).toHaveLength(31);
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
    await expect.poll(() => wordCards.first().locator("video").evaluate(
      (player: HTMLVideoElement) => player.currentTime,
    )).toBeGreaterThan(0);
    await expect.poll(() => wordCards.nth(1).locator("video").evaluate(
      (player: HTMLVideoElement) => player.currentTime,
    )).toBeGreaterThan(0);
  }

  await page.getByRole("searchbox").fill("مستشفى");
  const hospital = page.getByRole("button", { name: /enlarge video for مستشفى, hospital/i });
  await hospital.scrollIntoViewIfNeeded();
  const preview = hospital.locator("video");
  if (externalMedia) {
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
    expect(await enlarged.evaluate((element, original) => element === original, player)).toBe(true);
    await expect.poll(async () => (await enlarged.boundingBox())?.width ?? 0).toBeGreaterThan(previewWidth);
    await expect(enlarged).toHaveJSProperty("paused", false);
  } else {
    await expect(dialog.getByText("Video unavailable")).toBeVisible();
  }
  await dialog.getByRole("button", { name: "Close sign details" }).click();
  await expect(hospital).toBeFocused();
  if (player) {
    expect(await preview.evaluate((element, original) => element === original, player)).toBe(true);
    await expect(preview).toHaveJSProperty("paused", false);
    await page.evaluate(() => window.scrollTo(0, 0));
    await expect(preview).toHaveJSProperty("paused", true);
    await hospital.scrollIntoViewIfNeeded();
    await expect(preview).toHaveJSProperty("paused", false);
  }
});

test("Sign Library retries after a catalogue connection error", async ({ page }) => {
  const endpoint = "**/api/v1/sign-library";
  await page.route(endpoint, route => route.abort());
  await page.goto("/sign-library");
  await expect(page.getByRole("alert")).toContainText("couldn’t reach the catalogue");
  await page.unroute(endpoint);
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("131 signs", { exact: true })).toBeVisible();
});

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
  expect(await page.evaluate(() => window.signovaTestCamera.liveTracks.map(track => track.readyState)))
    .toEqual(["live"]);

  const paused = waitForApi(page, "POST", /\/capture$/);
  await page.getByRole("button", { name: "Pause recognition" }).click();
  expect((await paused).ok()).toBeTruthy();
  await expect.poll(() => page.evaluate(() =>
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
