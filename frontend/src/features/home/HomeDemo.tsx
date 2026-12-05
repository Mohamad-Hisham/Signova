import { useEffect, useRef, useState } from "react";
import { Captions, Pause, Play, ScanLine, Sparkles } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import "./HomeDemo.css";

const recognitionExamples = [
  { id: "karsl-169", arabic: "يفتح", english: "Open", confidence: 98 },
  { id: "karsl-170", arabic: "يقفل", english: "Close", confidence: 97 },
  { id: "karsl-92", arabic: "مستشفى", english: "Hospital", confidence: 96 },
];

const landmarks = [
  [206, 272], [194, 248], [183, 226], [176, 204], [172, 184],
  [220, 258], [215, 232], [211, 208], [209, 188],
  [232, 260], [232, 234], [232, 211], [233, 192],
  [244, 264], [250, 239], [253, 216], [255, 198],
  [256, 268], [267, 248], [277, 230], [286, 215],
];

/**
 * Draw one stylized hand of the homepage's illustrative recognition scene.
 *
 * @param props - Side determining the mirrored SVG geometry.
 * @returns SVG group containing the arm, palm, fingers, and joint markers.
 */
function NeuralHand({ side }: { side: "left" | "right" }) {
  return (
    /**
     * Create the curved SVG stroke at one finger position for the selected side.
     *
     * @param finger - Zero-based finger number from zero through four.
     * @returns SVG path with coordinates computed for that finger.
     */
    <g className={`ai-hand ai-hand-${side}`}>
      <path className="ai-arm" d={side === "left"
        ? "M218 330 C194 302 164 286 126 274"
        : "M302 330 C326 302 356 286 394 274"} />
      <ellipse className="ai-wrist" cx={side === "left" ? 126 : 394} cy="274" rx="18" ry="22" />
      <path className="ai-palm" d={side === "left"
        ? "M126 252 C103 239 94 217 106 202 C117 188 133 190 143 202 C153 214 158 238 151 258 C146 275 136 286 126 283 C116 280 112 267 126 252Z"
        : "M394 252 C417 239 426 217 414 202 C403 188 387 190 377 202 C367 214 362 238 369 258 C374 275 384 286 394 283 C404 280 408 267 394 252Z"} />
      {[0, 1, 2, 3, 4].map(finger => (
        <path
          key={finger}
          className="ai-finger"
          d={side === "left"
            ? `M${112 + finger * 9} ${215 - Math.abs(finger - 2) * 5}
               C${102 + finger * 10} ${194 - finger * 2},
                ${104 + finger * 10} ${174 - finger * 3},
                ${112 + finger * 9} ${163 - finger * 2}`
            : `M${408 - finger * 9} ${215 - Math.abs(finger - 2) * 5}
               C${418 - finger * 10} ${194 - finger * 2},
                ${416 - finger * 10} ${174 - finger * 3},
                ${408 - finger * 9} ${163 - finger * 2}`}
        />
      ))}
      {[
        [126, 252], [106, 202], [143, 202], [151, 258], [112, 210],
        [394, 252], [414, 202], [377, 202], [369, 258], [408, 210],
      /**
       * Keep only the joint coordinates belonging to the requested side.
       *
       * @param _ - Joint coordinate pair whose value is unused by this filter.
       * @param index - Index in the combined left and right coordinate list.
       * @returns True when this joint belongs to the selected hand.
       */
      /**
       * Render one selected hand joint as an SVG marker.
       *
       * @param pair - Pair containing the marker's x and y coordinates.
       * @returns SVG circle positioned at the joint.
       */
      ].filter((_, index) => side === "left" ? index < 5 : index >= 5).map(([cx, cy]) => (
        <circle key={`${cx}-${cy}`} className="ai-joint" cx={cx} cy={cy} r="4" />
      ))}
    </g>
  );
}

/**
 * Render the homepage's illustrative recognition loop with cycling example signs and motion
 * controls.
 *
 * @returns React section containing the animation, example prediction, and sample transcript.
 */
export default function HomeDemo() {
  const panel = useRef<HTMLElement>(null);
  const reducedMotion = useReducedMotion();
  const [exampleIndex, setExampleIndex] = useState(0);
  const [paused, setPaused] = useState(false);

  /**
   * Cycle the demo through sample signs when animations are enabled and playback is active.
   *
   * @returns Effect cleanup for the timer, or undefined when paused or reduced motion is active.
   */
  useEffect(() => {
    if (paused || reducedMotion) return;
    /** Advance the displayed example after one playback interval. */
    const timer = window.setInterval(() => {
      /**
       * Select the next example and wrap back to the first after the last example.
       *
       * @param index - Current example index from React state.
       * @returns Next index within the examples array.
       */
      setExampleIndex(index => (index + 1) % recognitionExamples.length);
    }, 6000);
    /** Clear the example cycling interval when playback stops or the demo unmounts. */
    return () => window.clearInterval(timer);
  }, [paused, reducedMotion]);

  const example = recognitionExamples[exampleIndex];
  const controlLabel = paused ? "Play AI preview" : "Pause AI preview";
  const ControlIcon = paused ? Play : Pause;

  return (
    /**
     * Draw an illustrative face landmark at its configured coordinate.
     *
     * @param pair - Pair of x and y coordinates for one landmark.
     * @returns SVG circle for the current landmark.
     */
    /**
     * Draw a model overlay point and give the first group larger markers.
     *
     * @param pair - Pair of x and y coordinates for a hand landmark.
     * @param index - Position of the landmark in the array.
     * @returns SVG circle sized for the landmark group.
     */
    /**
     * Generate a decorative SVG particle with a deterministic position and animation offset.
     *
     * @param _ - Unused array slot allowing this mapper to access the index.
     * @param index - Index used to derive position, radius, and delay.
     * @returns SVG circle for the animated particle.
     */
    /**
     * Generate a waveform bar with a staggered animation delay.
     *
     * @param _ - Unused array slot allowing this mapper to access the index.
     * @param index - Index of the waveform bar.
     * @returns Decorative element with its animation delay.
     */
    <motion.figure
      ref={panel}
      className="hero-demo"
      initial={reducedMotion ? false : { opacity: 0, y: 18 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: reducedMotion ? 0 : 0.7, ease: [0.22, 1, 0.36, 1] }}
    >
      <div className="home-demo-panel">
        <div className="home-demo-header">
          <div className="home-demo-title">
            <span className="home-demo-live" aria-hidden="true"><span /></span>
            <span>AI recognition</span>
          </div>
          <button
            className="home-demo-replay"
            type="button"
            /** Toggle whether the example playback is paused. */
            /**
             * Invert the current pause state using React's functional update.
             *
             * @param value - Whether the example is currently paused.
             * @returns Next pause state.
             */
            onClick={() => setPaused(value => !value)}
            aria-label={controlLabel}
            title={controlLabel}
          >
            <ControlIcon size={17} aria-hidden="true" />
          </button>
        </div>

        <div className="home-demo-stage">
          <div
            className={paused ? "home-demo-frame is-paused" : "home-demo-frame"}
            data-example={example.id}
          >
            <div className="ai-nebula ai-nebula-one" aria-hidden="true" />
            <div className="ai-nebula ai-nebula-two" aria-hidden="true" />
            <div className="ai-grid" aria-hidden="true" />
            <div className="ai-orbit ai-orbit-one" aria-hidden="true" />
            <div className="ai-orbit ai-orbit-two" aria-hidden="true" />

            <svg
              className="ai-person"
              viewBox="0 0 520 520"
              role="img"
              aria-label="Procedural AI sign-language pose"
            >
              <defs>
                <linearGradient id="aiSkin" x1="0" y1="0" x2="1" y2="1">
                  <stop offset="0" stopColor="#dffbf5" />
                  <stop offset="0.42" stopColor="#70d6c7" />
                  <stop offset="1" stopColor="#1d7184" />
                </linearGradient>
                <linearGradient id="aiTorso" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0" stopColor="#89dfd2" stopOpacity=".58" />
                  <stop offset="1" stopColor="#1a5368" stopOpacity=".12" />
                </linearGradient>
                <radialGradient id="aiFace">
                  <stop offset="0" stopColor="#c6f5ec" />
                  <stop offset="1" stopColor="#3a9d9d" />
                </radialGradient>
                <filter id="aiGlow" x="-40%" y="-40%" width="180%" height="180%">
                  <feGaussianBlur stdDeviation="7" result="blur" />
                  <feMerge><feMergeNode in="blur" /><feMergeNode in="SourceGraphic" /></feMerge>
                </filter>
              </defs>

              <g className="ai-body">
                <ellipse className="ai-head-glow" cx="260" cy="176" rx="54" ry="64" />
                <path className="ai-neck" d="M238 228 C241 211 279 211 282 228 L278 259 L242 259Z" />
                <ellipse className="ai-head" cx="260" cy="174" rx="48" ry="58" />
                <path className="ai-shoulders" d="M242 252 C210 247 173 264 154 292 C137 318 126 360 108 416 L412 416 C394 360 383 318 366 292 C347 264 310 247 278 252 C266 260 254 260 242 252Z" />
                <path className="ai-torso" d="M242 252 C266 268 254 268 278 252 C300 260 326 279 340 302 C349 354 330 408 260 424 C190 408 171 354 180 302 C194 279 220 260 242 252Z" />
                <path className="ai-chest-line" d="M260 269 C260 318 260 363 260 407" />
                <path className="ai-clavicle" d="M260 273 C236 292 208 294 183 292 M260 273 C284 292 312 294 337 292" />
                <NeuralHand side="left" />
                <NeuralHand side="right" />
              </g>

              <g className="ai-face-data" filter="url(#aiGlow)">
                {[[260, 174], [238, 158], [282, 158], [260, 190], [249, 207], [271, 207]].map(([cx, cy]) => (
                  <circle key={`${cx}-${cy}`} cx={cx} cy={cy} r="3" />
                ))}
              </g>

              <g className="ai-hand-landmarks">
                {landmarks.map(([cx, cy], index) => (
                  <circle key={`${cx}-${cy}`} cx={cx} cy={cy} r={index < 5 ? 3.5 : 2.8} />
                ))}
              </g>

              {Array.from({ length: 28 }, (_, index) => (
                <circle
                  key={index}
                  className="ai-particle"
                  cx={72 + ((index * 137) % 376)}
                  cy={86 + ((index * 83) % 340)}
                  r={index % 5 === 0 ? 2 : 1}
                  style={{ animationDelay: `${-(index * 0.31)}s` }}
                />
              ))}
            </svg>

            <div className="ai-scan-line" aria-hidden="true" />
            <div className="ai-corners" aria-hidden="true"><i /><i /><i /><i /></div>
            <div className="ai-detection">
              <Sparkles size={12} aria-hidden="true" />
              42 neural points
            </div>
            <div className="ai-depth-tag ai-depth-tag-left">Z 0.84</div>
            <div className="ai-depth-tag ai-depth-tag-right">LIVE</div>
          </div>

          <div className="home-demo-result">
            <span className="home-demo-label">Smart preview</span>
            <motion.div
              key={example.id}
              className="home-demo-word"
              initial={reducedMotion ? false : { opacity: 0, y: 12, filter: "blur(8px)" }}
              animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
              transition={{ duration: reducedMotion ? 0 : 0.55 }}
            >
              <strong lang="ar" dir="rtl">{example.arabic}</strong>
              <span>{example.english}</span>
            </motion.div>
            <div className="home-demo-confidence" aria-label={`${example.confidence}% recognition confidence`}>
              <div><span>Confidence</span><b>{example.confidence}%</b></div>
              <span className="home-demo-confidence-track">
                <motion.i
                  key={example.confidence}
                  initial={reducedMotion ? false : { width: "38%" }}
                  animate={{ width: `${example.confidence}%` }}
                  transition={{ duration: reducedMotion ? 0 : 1.1, ease: "easeOut" }}
                />
              </span>
            </div>
            <div className="ai-wave" aria-hidden="true">
              {Array.from({ length: 24 }, (_, index) => <i key={index} style={{ animationDelay: `${-index * 0.08}s` }} />)}
            </div>
            <div className="home-demo-state"><ScanLine size={13} aria-hidden="true" /> Stable prediction</div>
          </div>
        </div>

        <div className="home-demo-transcript">
          <span><Captions size={18} aria-hidden="true" /> Live transcript</span>
          <motion.b
            key={`transcript-${example.id}`}
            lang="ar"
            dir="rtl"
            initial={reducedMotion ? false : { opacity: 0, y: 7 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: reducedMotion ? 0 : 0.3, delay: reducedMotion ? 0 : 0.18 }}
          >
            {example.arabic}
          </motion.b>
        </div>
      </div>
      <figcaption className="home-demo-credit">Procedural AI pose preview · Signova</figcaption>
    </motion.figure>
  );
}
