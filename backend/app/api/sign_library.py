"""Serve the educational sign catalogue and its packaged alphabet photos."""

from functools import cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter
from fastapi.responses import Response
from pydantic import (
    BaseModel,
    ConfigDict,
    HttpUrl,
    PositiveInt,
    StringConstraints,
    model_validator,
)

SIGN_LIBRARY_PREFIX = "/api/v1/sign-library"
SIGN_LIBRARY_MEDIA_PREFIX = f"{SIGN_LIBRARY_PREFIX}/media"
RESOURCES = Path(__file__).resolve().parents[1] / "resources"
CATALOGUE_FILE = RESOURCES / "sign_library.json"
MEDIA_DIR = RESOURCES / "sign_library_media"

router = APIRouter(tags=["catalogues"])
NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class CatalogueRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SignMedia(CatalogueRecord):
    type: Literal["image", "video"]
    url: NonEmpty
    posterUrl: HttpUrl | None = None
    external: bool = False


class SignSource(CatalogueRecord):
    name: NonEmpty
    url: HttpUrl
    credit: NonEmpty
    license: str | None = None
    licenseUrl: HttpUrl | None = None
    sample: str | None = None
    sampleUrl: HttpUrl | None = None


class SignEntry(CatalogueRecord):
    id: NonEmpty
    kind: Literal["letter", "word"]
    arabic: NonEmpty
    english: NonEmpty
    category: NonEmpty
    aliases: list[str]
    media: SignMedia
    source: SignSource


class SignLibrary(CatalogueRecord):
    version: PositiveInt
    entries: list[SignEntry]

    @model_validator(mode="after")
    def validate_entries(self) -> "SignLibrary":
        """Require unique IDs, packaged photos for alphabet entries, and external HTTPS videos with
        source samples for words.

        :returns: The validated catalogue instance.
        :raises ValueError: An entry, asset, or ID violates the catalogue's rules.
        """
        ids = {entry.id for entry in self.entries}
        if not ids or len(ids) != len(self.entries):
            raise ValueError("Sign Library entries require unique IDs")
        for entry in self.entries:
            media = entry.media
            if entry.kind == "letter":
                if (
                    not entry.id.isascii()
                    or not entry.id.replace("_", "").isalnum()
                    or media.external
                    or media.type != "image"
                    or media.url
                    != f"{SIGN_LIBRARY_MEDIA_PREFIX}/alphabet/{entry.id}.webp"
                    or not (MEDIA_DIR / "alphabet" / f"{entry.id}.webp").is_file()
                ):
                    raise ValueError("Alphabet signs require a packaged photo")
            elif (
                media.type != "video"
                or not media.external
                or not media.url.startswith("https://")
                or entry.source.sampleUrl is None
            ):
                raise ValueError("KArSL signs require a source video")
            else:
                HttpUrl(media.url)
        return self


@cache
def _catalogue_body() -> bytes:
    """Read and validate the bundled catalogue once, then encode it without null fields.

    :returns: Cached UTF-8 JSON bytes for the educational catalogue.
    """
    catalogue = SignLibrary.model_validate_json(CATALOGUE_FILE.read_bytes())
    return catalogue.model_dump_json(exclude_none=True).encode("utf-8")


@router.get(SIGN_LIBRARY_PREFIX, response_model=SignLibrary)
def get_sign_library() -> Response:
    """Return the educational catalogue independently of model readiness.

    :returns: JSON response with the validated catalogue and a five-minute public cache lifetime.
    """
    return Response(
        _catalogue_body(),
        media_type="application/json",
        headers={"Cache-Control": "public, max-age=300"},
    )
