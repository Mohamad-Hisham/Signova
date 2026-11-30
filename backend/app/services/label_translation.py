import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def _english_labels() -> dict[str, str]:
    library_path = (
        Path(__file__).resolve().parents[1] / "resources" / "sign_library.json"
    )
    library = json.loads(library_path.read_text(encoding="utf-8"))
    return {
        entry["id"]: entry["english"]
        for entry in library["entries"]
        if entry.get("english")
    }


def english_for_label(label_id: str | None) -> str | None:
    if not label_id:
        return None
    return _english_labels().get(label_id)
