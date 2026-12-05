"""Run the experimental alphabet hand-crop classifier on a local webcam."""

import sys
import time
from collections import Counter, deque
from pathlib import Path

CHECKPOINT_PATH = (
    Path(__file__).resolve().parents[1] / "checkpoints" / "aasl31_best.pth"
)
MIN_STABLE_VOTES = 11
HISTORY_SIZE = 15


def main() -> None:
    """Run the local alphabet webcam experiment using the default camera, checkpoint, and hand
    detector. Show a mirrored preview and print stable labels based on hand crops and recent votes
    until capture ends or the user presses q.
    """
    import cv2
    import mediapipe as mp
    import numpy as np
    from PIL import Image

    from ml.alphabet.src.camera import (
        HAND_MODEL_PATH,
        MIN_MARGIN,
        MIN_SCORE,
        build_hand_landmarker,
        largest_hand_box,
    )
    from ml.alphabet.src.predict import ARABIC_LABELS, AlphabetPredictor

    predictor = AlphabetPredictor(CHECKPOINT_PATH)
    history = deque(maxlen=HISTORY_SIZE)
    last_printed_label = None
    last_timestamp_ms = 0

    with build_hand_landmarker(HAND_MODEL_PATH, video=True) as landmarker:
        camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        if not camera.isOpened():
            camera.release()
            camera = cv2.VideoCapture(0)

        try:
            if not camera.isOpened():
                raise RuntimeError(
                    "مش قادر أفتح الكاميرا. اقفل Zoom أو Teams وجرب تاني."
                )

            camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

            print("الكاميرا تعمل. اعرض يدك واضغط q للإغلاق.")
            print(
                "لو اليد غير مكتشفة أو التوقع غير ثابت، سيعرض البرنامج حالة عدم يقين."
            )
            print("الجهاز:", predictor.device)

            while True:
                ok, frame = camera.read()
                if not ok:
                    print("تعذرت قراءة إطار من الكاميرا.")
                    break

                rgb = np.ascontiguousarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                last_timestamp_ms = max(
                    int(time.monotonic() * 1000), last_timestamp_ms + 1
                )
                hand_result = landmarker.detect_for_video(mp_image, last_timestamp_ms)

                height, width = frame.shape[:2]
                box = largest_hand_box(hand_result.hand_landmarks, width, height)
                display = cv2.flip(frame, 1)
                text = "No hand detected"
                color = (0, 165, 255)

                if box is None:
                    history.clear()
                    last_printed_label = None
                else:
                    text = "Hand found - uncertain"
                    left, top, right, bottom = box
                    cv2.rectangle(
                        display,
                        (width - right, top),
                        (width - left, bottom),
                        (0, 255, 0),
                        2,
                    )

                    crop = Image.fromarray(rgb[top:bottom, left:right])
                    scores, indices = predictor.probabilities(crop).topk(2)
                    score = float(scores[0])
                    margin = float(scores[0] - scores[1])
                    candidate = int(indices[0])
                    passes_filter = score >= MIN_SCORE and margin >= MIN_MARGIN
                    history.append((candidate, score) if passes_filter else None)

                    valid = [item for item in history if item is not None]
                    votes = Counter(index for index, _ in valid)
                    if len(history) == HISTORY_SIZE and votes:
                        stable_idx, vote_count = votes.most_common(1)[0]
                        if vote_count >= MIN_STABLE_VOTES:
                            label = predictor.classes[stable_idx]
                            stable_scores = [
                                value for index, value in valid if index == stable_idx
                            ]
                            average_score = sum(stable_scores) / vote_count
                            text = f"{label} | score: {average_score:.2f}"
                            color = (0, 255, 0)
                            if label != last_printed_label:
                                arabic = ARABIC_LABELS.get(label, "?")
                                print(
                                    f"التوقع: {label} -> {arabic} | model score: {average_score:.3f}"
                                )
                            last_printed_label = label
                        else:
                            last_printed_label = None
                    else:
                        last_printed_label = None

                cv2.putText(
                    display,
                    text,
                    (15, 35),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.75,
                    color,
                    2,
                    cv2.LINE_AA,
                )
                cv2.putText(
                    display,
                    "Press q to quit",
                    (15, 70),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (255, 255, 255),
                    2,
                    cv2.LINE_AA,
                )
                cv2.imshow("Signova - Hand crop experiment", display)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

        finally:
            camera.release()
            cv2.destroyAllWindows()


if __name__ == "__main__":
    # Keep direct script invocation available alongside the package entry point.
    if not __package__:
        sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    main()
