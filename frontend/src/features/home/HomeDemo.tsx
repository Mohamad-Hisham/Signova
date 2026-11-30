import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, Captions, Pause, Play, RotateCcw, ScanLine } from "lucide-react";
import { motion, useInView, useReducedMotion } from "motion/react";
import { api, signLibraryMediaUrl } from "../../api/client";
import type { SignEntry } from "../../api/contracts";
import "./HomeDemo.css";

const exampleSign = { id: "karsl-92", arabic: "مستشفى", english: "Hospital" };
type Playback = "ready" | "playing" | "paused" | "ended";

export default function HomeDemo() {
  const panel = useRef<HTMLElement>(null);
  const player = useRef<HTMLVideoElement>(null);
  const visible = useInView(panel, { amount: 0.25, once: true });
  const reducedMotion = useReducedMotion();
  const [example, setExample] = useState<SignEntry>();
  const [playback, setPlayback] = useState<Playback>("ready");
  const [hasFrame, setHasFrame] = useState(false);
  const [mediaFailed, setMediaFailed] = useState(false);

  useEffect(() => {
    if (!visible) return;
    const controller = new AbortController();
    void api.getSignLibrary(controller.signal).then(
      ({ entries }) => {
        if (!controller.signal.aborted) {
          setExample(entries.find(entry => entry.id === exampleSign.id));
        }
      },
      () => undefined,
    );
    return () => controller.abort();
  }, [visible]);

  const mediaUrl = example?.media.type === "video" ? signLibraryMediaUrl(example.media.url) : undefined;

  useEffect(() => {
    if (mediaUrl && !reducedMotion) void player.current?.play().catch(() => undefined);
  }, [mediaUrl, reducedMotion]);

  const togglePlayback = () => {
    const video = player.current;
    if (!video) return;
    if (!video.paused) {
      video.pause();
      return;
    }
    if (video.ended) video.currentTime = 0;
    void video.play().catch(() => undefined);
  };

  const outputVisible = playback === "ready" || playback === "ended" || mediaFailed;
  const controlLabel = playback === "playing" ? "Pause example" : playback === "ended" ? "Replay example" : "Play example";
  const ControlIcon = playback === "playing" ? Pause : playback === "ended" ? RotateCcw : Play;
  const arabic = example?.arabic ?? exampleSign.arabic;

  return (
    <motion.figure
      ref={panel}
      className="hero-demo"
      initial={reducedMotion ? false : { opacity: 0, y: 18 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: reducedMotion ? 0 : 0.7, ease: [0.22, 1, 0.36, 1] }}
    >
      <div className="home-demo-panel">
        <div className="home-demo-header">
          <div className="home-demo-title"><ScanLine size={18} aria-hidden="true" /> Recorded example</div>
          {mediaUrl && !mediaFailed && (
            <button className="home-demo-replay" type="button" onClick={togglePlayback} aria-label={controlLabel} title={controlLabel}>
              <ControlIcon size={17} aria-hidden="true" />
            </button>
          )}
        </div>

        <div className="home-demo-stage">
          <div className="home-demo-frame">
            <div className="home-demo-frame-guide" aria-hidden="true" />
            <ScanLine className="home-demo-frame-icon" size={56} strokeWidth={1} aria-hidden="true" />
            {mediaUrl && !mediaFailed && (
              <video
                ref={player}
                className={hasFrame ? "home-demo-video has-frame" : "home-demo-video"}
                src={mediaUrl}
                muted
                playsInline
                preload={reducedMotion ? "none" : "metadata"}
                aria-label={`KArSL sample sign for ${exampleSign.english}`}
                onLoadedData={() => setHasFrame(true)}
                onPlaying={() => setPlayback("playing")}
                onPause={event => {
                  if (!event.currentTarget.ended) setPlayback("paused");
                }}
                onEnded={() => setPlayback("ended")}
                onError={() => setMediaFailed(true)}
              />
            )}
            {playback === "playing" && !mediaFailed && <span className="home-demo-scan" aria-hidden="true" />}
          </div>

          <div className="home-demo-result">
            <span className="home-demo-label">Word preview</span>
            <motion.div
              className="home-demo-word"
              aria-hidden={!outputVisible}
              animate={{ opacity: outputVisible ? 1 : 0, y: outputVisible || reducedMotion ? 0 : 8 }}
              transition={{ duration: reducedMotion ? 0 : 0.28, ease: "easeOut" }}
            >
              <strong lang="ar" dir="rtl">{arabic}</strong>
              <span>{exampleSign.english}</span>
            </motion.div>
            {!outputVisible && <p className="home-demo-progress">{playback === "paused" ? "Example paused" : "Signing…"}</p>}
          </div>
        </div>

        <div className="home-demo-transcript">
          <span><Captions size={18} aria-hidden="true" /> Sample transcript</span>
          <motion.b
            lang="ar"
            dir="rtl"
            aria-hidden={!outputVisible}
            animate={{ opacity: outputVisible ? 1 : 0, y: outputVisible || reducedMotion ? 0 : 7 }}
            transition={{ duration: reducedMotion ? 0 : 0.3, delay: outputVisible && !reducedMotion ? 0.24 : 0 }}
          >
            {arabic}
          </motion.b>
        </div>
      </div>
      <figcaption className="home-demo-credit">
        {example ? (
          <a href={example.source.url} target="_blank" rel="noopener noreferrer">
            KArSL sign sample <ArrowUpRight size={13} aria-hidden="true" />
          </a>
        ) : "KArSL sign sample"}
      </figcaption>
    </motion.figure>
  );
}
