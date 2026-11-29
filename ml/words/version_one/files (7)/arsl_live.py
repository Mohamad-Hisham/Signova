"""
arsl_live.py - real-time Arabic sign recognition on a laptop webcam.

    pip install mediapipe==0.10.33 opencv-python numpy torch
    python arsl_live.py --model arsl_20words.pt

Needs in the same folder: arsl_common.py, arsl_model.py, arsl_20words.pt
How it works: raise your hands above the red line -> it records -> lower your hands ->
it classifies the whole sign (same preprocessing as training).
Keys:  q = quit    c = the last answer was wrong, type the correct word (saved to my_samples/)
"""
import argparse
import os
import pickle
import time
from collections import deque

import cv2
import numpy as np
import torch

from arsl_common import (PAD, REST_Y, Detector, frame_to_joints, raised_signal,
                         prepare_features)
from arsl_model import load_model

MIN_SEG = 8           # shortest sign we accept (frames)
START_FRAMES = 3      # active frames needed to start recording
END_GAP = 10          # inactive frames (~0.33 s) that end a sign
MAX_FRAMES = 150      # ~5 s safety limit
HAND_COLORS = [(255, 160, 0), (0, 200, 255)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="arsl_20words.pt")
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--rest-y", type=float, default=None, help="override the 'hands raised' line")
    ap.add_argument("--min-conf", type=float, default=0.60)
    ap.add_argument("--pad", type=int, default=None, help="frames kept around the sign (default: from the checkpoint)")
    args = ap.parse_args()

    model, ck = load_model(args.model)
    classes = ck["classes"]
    rest_y = args.rest_y if args.rest_y is not None else float(ck.get("rest_y", REST_Y))
    pad = args.pad if args.pad is not None else int(ck.get("pad", PAD))
    print(f"{len(classes)} classes | rest_y={rest_y} | pad={pad} | test acc in checkpoint: {ck.get('test_acc')}")

    det = Detector()      # downloads the 2 small MediaPipe model files on the first run (needs internet)
    cap = cv2.VideoCapture(args.camera)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    preroll = deque(maxlen=pad + START_FRAMES)
    seg, state, act, tail, miss = [], "IDLE", 0, 0, 0
    result, result_t, top3, last_seg = "", 0.0, [], None
    t_prev = time.time()

    def finish():
        """Trim the trailing idle frames (like training) and classify."""
        nonlocal result, result_t, top3, last_seg
        frames = seg[:max(len(seg) - tail + pad, 0)]
        if len(frames) < MIN_SEG:
            result, result_t, top3 = "(too short)", time.time(), []
            return
        J = np.stack([f[0] for f in frames])
        P = np.stack([f[1] for f in frames])
        last_seg = (J, P)
        x = torch.from_numpy(prepare_features(J, P))[None]
        with torch.no_grad():
            pr = torch.softmax(model(x), dim=1)[0].numpy()
        order = np.argsort(pr)[::-1][:3]
        top3 = [(classes[i], float(pr[i])) for i in order]
        result = top3[0][0].upper() if top3[0][1] >= args.min_conf else "not sure"
        result_t = time.time()

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        h, w = frame.shape[:2]
        s = 480 / max(h, w)                                  # same max-side as the extraction step
        if s < 1:
            frame = cv2.resize(frame, (int(w * s), int(h * s)))
            h, w = frame.shape[:2]
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)         # NOT mirrored: same as training

        out = None
        r = det.process(rgb, ts_ms=time.time() * 1000)
        if r is not None:
            out = frame_to_joints(r[0], r[1], w, h)

        raised = False
        if out is not None:
            j, p = out
            raised = bool(raised_signal(j[None], p[None], rest_y)[0])
            mid_y = (j[11, 1] + j[12, 1]) / 2
            sw = max(float(np.linalg.norm(j[11] - j[12])), 1.0)
            ly = int(mid_y + rest_y * sw)
            cv2.line(frame, (0, ly), (w, ly), (0, 0, 255), 1)     # raise hands above this line
            for i in (11, 12, 13, 14, 15, 16):
                cv2.circle(frame, tuple(int(v) for v in j[i]), 4, (0, 255, 0), -1)
            for slot, sl in enumerate((slice(17, 38), slice(38, 59))):
                if p[slot]:
                    for pt in j[sl]:
                        cv2.circle(frame, tuple(int(v) for v in pt), 3, HAND_COLORS[slot], -1)

        # ---------------- state machine ----------------
        if state == "IDLE":
            if out is not None:
                preroll.append((j, p))
                act = act + 1 if raised else 0
                if act >= START_FRAMES:
                    seg, state, tail, miss = list(preroll), "RECORDING", 0, 0
            else:
                act = 0
        else:
            if out is None:
                miss += 1
            else:
                miss = 0
                seg.append((j, p))
                tail = 0 if raised else tail + 1
            if tail >= END_GAP or miss >= END_GAP or len(seg) >= MAX_FRAMES:
                finish()
                state, act = "IDLE", 0
                preroll.clear()
                seg = []

        # ---------------- display ----------------
        view = cv2.flip(frame, 1)                            # mirror ONLY for the human
        cv2.rectangle(view, (0, 0), (view.shape[1], 70), (25, 25, 25), -1)
        colour = (0, 80, 255) if state == "RECORDING" else (160, 160, 160)
        cv2.putText(view, state, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, colour, 2)
        if result and time.time() - result_t < 4:
            cv2.putText(view, result, (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 255, 120), 3)
            for k, (name, pv) in enumerate(top3):
                cv2.putText(view, f"{name} {pv*100:.0f}%", (10, 100 + 26 * k),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        fps = 1.0 / max(time.time() - t_prev, 1e-6)
        t_prev = time.time()
        cv2.putText(view, f"{fps:.0f} fps", (view.shape[1] - 90, 24),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)
        cv2.imshow("ArSL live  (q = quit, c = correct last answer)", view)

        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            break
        if key == ord("c") and last_seg is not None:
            name = input("Correct word (one of the 20 class names): ").strip().lower()
            if name in classes:
                os.makedirs("my_samples", exist_ok=True)
                path = os.path.join("my_samples", f"{name}_{int(time.time())}.pkl")
                with open(path, "wb") as f:
                    pickle.dump(dict(joints=last_seg[0], present=last_seg[1], label_name=name), f)
                print("saved", path)
            else:
                print("unknown word, not saved")

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
