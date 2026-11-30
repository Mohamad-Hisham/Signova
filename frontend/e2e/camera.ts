import { execFileSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import type { Page } from "@playwright/test";

export function alphabetFrame(label: string): string {
  const photo = new URL(
    `../../backend/app/resources/sign_library_media/alphabet/${label}.webp`,
    import.meta.url,
  );
  return `data:image/webp;base64,${readFileSync(photo).toString("base64")}`;
}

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
      show: (sources: Array<string | null>, advance: boolean) => Promise<void>;
      liveTracks: MediaStreamTrack[];
    };
  }
}

export async function installTestCamera(page: Page) {
  await page.addInitScript(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 512;
    canvas.height = 480;
    const context = canvas.getContext("2d", { alpha: false })!;
    const tracks: MediaStreamTrack[] = [];
    let queue: Array<HTMLImageElement | null> = [];
    let current: HTMLImageElement | null = null;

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
      async show(sources, advance) {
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
    WebSocket.prototype.send = function (data: Parameters<WebSocket["send"]>[0]) {
      send.call(this, data);
      if (queue.length && typeof data === "string" && JSON.parse(data).type === "frame") {
        current = queue.shift() ?? null;
        paint();
      }
    };

    function refresh() {
      paint();
      requestAnimationFrame(refresh);
    }
    requestAnimationFrame(refresh);
  });
}

export async function showCameraFrames(
  page: Page,
  frames: Array<string | null>,
  advance = false,
) {
  await page.evaluate(({ frames, advance }) =>
    window.signovaTestCamera.show(frames, advance), { frames, advance });
}
