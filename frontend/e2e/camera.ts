import { execFileSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import type { Page } from "@playwright/test";

/**
 * Load a packaged alphabet sign photo for the browser camera fixture.
 *
 * @param label - Catalogue label ID that names the WebP file.
 * @returns Base64 WebP data URL.
 */
export function alphabetFrame(label: string): string {
  const photo = new URL(
    `../../backend/app/resources/sign_library_media/alphabet/${label}.webp`,
    import.meta.url,
  );
  return `data:image/webp;base64,${readFileSync(photo).toString("base64")}`;
}

/**
 * Decode a local sign clip with the project's Python helper and parse its frame output.
 *
 * @param path - Path to the approved KArSL video fixture.
 * @returns Array of image data URLs in playback order.
 */
export function wordFrames(path: string): string[] {
  const localPython = fileURLToPath(new URL("../../.venv/bin/python", import.meta.url));
  const python = process.env.SIGNOVA_E2E_PYTHON ??
    (existsSync(localPython) ? localPython : "python");
  const script = fileURLToPath(new URL("./decode_camera_clip.py", import.meta.url));
  return JSON.parse(execFileSync(python, [script, path], {
    encoding: "utf8",
    maxBuffer: 16 * 1024 * 1024,
  }));
}

declare global {
  interface Window {
    signovaTestCamera: {
      /**
       * Load fixture frames into the simulated browser camera.
       *
       * @param sources - Image data URLs and null entries for blank frames.
       * @param advance - Whether to queue frames for advancement after each transmitted sample.
       * @returns Promise that resolves after the images have been prepared and the canvas
       *   repainted.
       */
      show: (sources: Array<string | null>, advance: boolean) => Promise<void>;
      liveTracks: MediaStreamTrack[];
    };
  }
}

/**
 * Install a canvas-backed camera and frame queue in the Playwright page before the app loads.
 *
 * @param page - Playwright page to receive the browser initialization script.
 * @returns Promise that resolves after registering the initialization script.
 */
export async function installTestCamera(page: Page) {
  /**
   * Initialize a browser-side canvas stream and advance fixture frames when the app sends camera
   * samples.
   */
  await page.addInitScript(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 512;
    canvas.height = 480;
    const context = canvas.getContext("2d", { alpha: false })!;
    const tracks: MediaStreamTrack[] = [];
    let queue: Array<HTMLImageElement | null> = [];
    let current: HTMLImageElement | null = null;

    /**
     * Paint a black frame and fit the current image to the canvas without changing its aspect
     * ratio.
     */
    function paint() {
      context.fillStyle = "#000";
      context.fillRect(0, 0, canvas.width, canvas.height);
      if (!current) return;
      const scale = Math.min(canvas.width / current.width, canvas.height / current.height);
      const width = current.width * scale;
      const height = current.height * scale;
      context.drawImage(current, (canvas.width - width) / 2, (canvas.height - height) / 2, width, height);
    }

    window.signovaTestCamera = {
      liveTracks: tracks,
      /**
       * Decode supplied frames and show one immediately or queue them for sample-driven playback.
       *
       * @param sources - Image data URLs with null for a blank frame.
       * @param advance - Whether frame delivery should advance with WebSocket camera samples.
       * @returns Promise that resolves after replacing the frame queue and painting.
       */
      async show(sources, advance) {
        /**
         * Decode one camera fixture source before putting it in the frame queue.
         *
         * @param source - Image data URL or null for a black frame.
         * @returns Promise resolving to a decoded image element or null.
         */
        const images = await Promise.all(sources.map(async source => {
          if (!source) return null;
          const image = new Image();
          image.src = source;
          await image.decode();
          return image;
        }));
        // Keep the first image queued until a capture boundary so it receives a full sampling interval.
        current = advance ? null : (images.shift() ?? null);
        queue = advance ? images : [];
        paint();
      },
    };

    Object.defineProperty(navigator.mediaDevices, "getUserMedia", {
      configurable: true,
      /**
       * Provide the test replacement for getUserMedia using the camera canvas.
       *
       * @returns Promise that resolves to a captured MediaStream and records its tracks for
       *   assertions.
       */
      async value() {
        paint();
        const stream = canvas.captureStream(30);
        tracks.push(...stream.getTracks());
        return stream;
      },
    });

    // Advance the camera fixture once the application has sampled the current
    // image. The original WebSocket sends the unchanged message to FastAPI.
    const send = WebSocket.prototype.send;
    /**
     * Forward outgoing socket data and advance the queued fixture after a camera frame is sent.
     *
     * @param data - Original WebSocket data to send unchanged.
     */
    WebSocket.prototype.send = function (data: Parameters<WebSocket["send"]>[0]) {
      send.call(this, data);
      if (queue.length && typeof data === "string" && JSON.parse(data).type === "frame") {
        current = queue.shift() ?? null;
        paint();
      }
    };

    /** Repaint the camera source and schedule its next animation frame. */
    function refresh() {
      paint();
      requestAnimationFrame(refresh);
    }
    requestAnimationFrame(refresh);
  });
}

/**
 * Set the current frame or queued playback for the installed camera fixture.
 *
 * @param page - Playwright page that has the camera fixture installed.
 * @param frames - Data URLs and nulls representing the desired frames.
 * @param advance - Whether to advance frames as samples are sent.
 * @returns Promise that resolves after the browser updates the fixture.
 */
export async function showCameraFrames(
  page: Page,
  frames: Array<string | null>,
  advance = false,
) {
  /**
   * Forward decoded frame sources and playback setup to the browser camera helper.
   *
   * @param settings - Serialized frames and advance flag passed to the page.
   * @returns The browser helper's update promise.
   */
  await page.evaluate(({ frames, advance }) =>
    window.signovaTestCamera.show(frames, advance), { frames, advance });
}
