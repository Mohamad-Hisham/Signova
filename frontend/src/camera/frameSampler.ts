import type { InputLimits } from "../api/contracts";
import type { LiveSocket } from "../api/liveSocket";

type PendingAck = {
  streamId: string;
  frameSeq: number;
  /**
   * Complete the pending acknowledgment check.
   *
   * @param matched - True for the matching stream and sequence, false on timeout or stop.
   */
  resolve: (matched: boolean) => void;
  timer: number;
};

type EncodedFrame = {
  blob: Blob;
  captureMs: number;
  width: number;
  height: number;
};

export class FrameSampler {
  private generation = 0;
  private active = false;
  private frameSeq = 0;
  private pendingAck: PendingAck | null = null;
  private canvas = document.createElement("canvas");

  /**
   * Initialize a frame sampler with a callback for current-stream failures.
   *
   * @param onFailure - Callback receiving the reason when capture or socket sampling fails.
   */
  /**
   * Handle a failure from the active frame sampler generation.
   *
   * @param reason - Public sampling failure reason code.
   */
  constructor(private readonly onFailure: (reason: string) => void) {}

  /**
   * Replace existing sampling with a rate-limited loop for the new stream.
   *
   * @param video - Video element displaying the local camera.
   * @param socket - Open authenticated live socket.
   * @param streamId - Current server-issued capture stream ID.
   * @param limits - Server-advertised image, payload, and sample rate limits.
   * @throws Error when the required frame rate exceeds the configured maximum.
   */
  start(
    video: HTMLVideoElement,
    socket: LiveSocket,
    streamId: string,
    limits: InputLimits,
  ): void {
    this.stop();
    // Leave room for timer and network jitter beneath the server's rolling limit.
    const sampleFps = limits.required_sample_fps ?? limits.max_fps * 0.95;
    if (sampleFps > limits.max_fps) throw new Error("INVALID_REQUIRED_SAMPLE_RATE");
    this.active = true;
    this.frameSeq = 0;
    const generation = this.generation;
    void this.sampleLoop(video, socket, streamId, limits, sampleFps, generation);
  }

  /**
   * Release the waiting sampler when the acknowledgment matches its pending frame.
   *
   * @param streamId - Stream ID from the acknowledgment.
   * @param frameSeq - Frame sequence number from the acknowledgment.
   */
  acknowledge(streamId: string, frameSeq: number): void {
    const pending = this.pendingAck;
    if (
      !pending ||
      pending.streamId !== streamId ||
      pending.frameSeq !== frameSeq
    ) {
      return;
    }
    window.clearTimeout(pending.timer);
    this.pendingAck = null;
    pending.resolve(true);
  }

  /** Invalidate the current sampling generation and release any pending acknowledgment wait. */
  stop(): void {
    this.generation += 1;
    this.active = false;
    if (this.pendingAck) {
      window.clearTimeout(this.pendingAck.timer);
      this.pendingAck.resolve(false);
      this.pendingAck = null;
    }
  }

  /**
   * Encode and send one sample at a time, awaiting acknowledgments before pacing the next sample.
   *
   * @param video - Ready camera video element.
   * @param socket - Live socket used to send frames.
   * @param streamId - Server capture stream ID included in the messages.
   * @param limits - Current model input limits.
   * @param sampleFps - Target samples per second.
   * @param generation - Generation identifying the active loop.
   * @returns Promise that resolves when the loop stops or reports a failure.
   */
  private async sampleLoop(
    video: HTMLVideoElement,
    socket: LiveSocket,
    streamId: string,
    limits: InputLimits,
    sampleFps: number,
    generation: number,
  ): Promise<void> {
    const intervalMs = 1000 / sampleFps;
    while (this.isCurrent(generation)) {
      const startedAt = performance.now();
      try {
        if (video.videoWidth < 1 || video.videoHeight < 1) {
          throw new Error("VIDEO_NOT_READY");
        }
        if (socket.readyState !== WebSocket.OPEN) {
          throw new Error("SOCKET_NOT_OPEN");
        }
        if (socket.bufferedAmount > 262_144) {
          throw new Error("SOCKET_BACKPRESSURE");
        }

        const encoded = await this.encode(video, limits);
        if (!this.isCurrent(generation)) return;
        if (encoded.blob.size > limits.max_jpeg_bytes) {
          throw new Error("FRAME_TOO_LARGE");
        }

        const imageB64 = await this.toBase64(encoded.blob);
        if (!this.isCurrent(generation)) return;

        const frameSeq = this.frameSeq + 1;
        const frame = {
          protocol_version: 1,
          type: "frame",
          stream_id: streamId,
          frame_seq: frameSeq,
          capture_ms: encoded.captureMs,
          width: encoded.width,
          height: encoded.height,
          mirrored: false,
          image_b64: imageB64,
        };
        if (
          new TextEncoder().encode(JSON.stringify(frame)).byteLength >
          limits.max_message_bytes
        ) {
          throw new Error("FRAME_MESSAGE_TOO_LARGE");
        }
        if (!this.isCurrent(generation)) return;

        this.frameSeq = frameSeq;
        socket.send(frame);
        const acknowledged = await this.waitForAck(streamId, frameSeq);
        if (!this.isCurrent(generation)) return;
        if (!acknowledged) throw new Error("FRAME_ACK_TIMEOUT");

        const remaining = intervalMs - (performance.now() - startedAt);
        if (remaining > 0) await this.delay(remaining, generation);
      } catch (cause) {
        if (this.isCurrent(generation)) {
          this.stop();
          this.onFailure(
            cause instanceof Error ? cause.message : "FRAME_SAMPLING_FAILED",
          );
        }
        return;
      }
    }
  }

  /**
   * Draw the unmirrored camera frame to a bounded canvas and retry JPEG compression when needed.
   *
   * @param video - Video element supplying the current frame and dimensions.
   * @param limits - Maximum frame dimensions and encoded byte count.
   * @returns Promise for the JPEG blob, capture timestamp in milliseconds, and actual dimensions.
   * @throws Error if the canvas, encoder, or byte budget cannot produce a valid frame.
   */
  private async encode(
    video: HTMLVideoElement,
    limits: InputLimits,
  ): Promise<EncodedFrame> {
    const scale = Math.min(
      1,
      limits.max_width / video.videoWidth,
      limits.max_height / video.videoHeight,
    );
    let width = Math.max(1, Math.round(video.videoWidth * scale));
    let height = Math.max(1, Math.round(video.videoHeight * scale));
    const context = this.canvas.getContext("2d", { alpha: false });
    if (!context) throw new Error("CANVAS_UNAVAILABLE");

    for (let attempt = 0; attempt < 8; attempt += 1) {
      this.canvas.width = width;
      this.canvas.height = height;
      const captureMs = performance.now();
      context.drawImage(video, 0, 0, width, height);
      const quality = attempt < 3 ? [0.82, 0.7, 0.58][attempt] : 0.52;
      /**
       * Convert the canvas encoder callback into a promise for a JPEG blob.
       *
       * @param resolve - Callback receiving the encoded blob on success.
       * @param reject - Callback receiving the encoding failure.
       */
      const blob = await new Promise<Blob>((resolve, reject) => {
        this.canvas.toBlob(
          /**
           * Resolve or reject the sample encoding operation when the browser responds.
           *
           * @param result - JPEG result from canvas.toBlob, or null on failure.
           */
          result => {
            if (result) resolve(result);
            else reject(new Error("JPEG_ENCODING_FAILED"));
          },
          "image/jpeg",
          quality,
        );
      });
      if (blob.size <= limits.max_jpeg_bytes) {
        return { blob, captureMs, width, height };
      }
      width = Math.max(1, Math.floor(width * 0.86));
      height = Math.max(1, Math.floor(height * 0.86));
    }
    throw new Error("FRAME_TOO_LARGE");
  }

  /**
   * Convert a binary sample to plain base64 in bounded string chunks.
   *
   * @param blob - Encoded JPEG blob for this sample.
   * @returns Promise for the base64 payload without a data URL prefix.
   */
  private async toBase64(blob: Blob): Promise<string> {
    const bytes = new Uint8Array(await blob.arrayBuffer());
    let binary = "";
    const chunkSize = 0x8000;
    for (let offset = 0; offset < bytes.length; offset += chunkSize) {
      binary += String.fromCharCode(...bytes.subarray(offset, offset + chunkSize));
    }
    return btoa(binary);
  }

  /**
   * Wait for the server to acknowledge the specified frame, with one bounded pending slot.
   *
   * @param streamId - Stream ID expected in the acknowledgment.
   * @param frameSeq - Frame sequence number to match.
   * @returns Promise resolving to true for a match or false for timeout or stop.
   */
  private waitForAck(streamId: string, frameSeq: number): Promise<boolean> {
    /**
     * Store the frame identity and timer so acknowledge or stop can resolve the wait.
     *
     * @param resolve - Promise callback receiving true or false when the wait completes.
     */
    return new Promise(resolve => {
      /** Expire the acknowledgment only if the pending slot still refers to the same frame. */
      const timer = window.setTimeout(() => {
        if (
          this.pendingAck?.streamId === streamId &&
          this.pendingAck.frameSeq === frameSeq
        ) {
          this.pendingAck = null;
          resolve(false);
        }
      }, 3000);
      this.pendingAck = { streamId, frameSeq, resolve, timer };
    });
  }

  /**
   * Wait for the next sampling interval while avoiding a delay for a superseded loop.
   *
   * @param duration - Milliseconds to wait.
   * @param generation - Sampler generation that requested the delay.
   * @returns Promise that resolves after the interval or immediately if already superseded.
   */
  private delay(duration: number, generation: number): Promise<void> {
    /**
     * Start a delay timer and clear it immediately if the generation is already inactive.
     *
     * @param resolve - Promise resolution callback invoked on timer expiry or immediate
     *   cancellation.
     */
    return new Promise(resolve => {
      const timer = window.setTimeout(resolve, duration);
      if (!this.isCurrent(generation)) {
        window.clearTimeout(timer);
        resolve();
      }
    });
  }

  /**
   * Check whether an async operation still belongs to active sampling.
   *
   * @param generation - Generation captured when the sampling loop began.
   * @returns True when the sampler is active with that same generation.
   */
  private isCurrent(generation: number): boolean {
    return this.active && this.generation === generation;
  }
}
