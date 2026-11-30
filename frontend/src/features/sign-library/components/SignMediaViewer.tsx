import { useRef, useState } from "react";
import { CirclePlay, ImageOff } from "lucide-react";
import { signLibraryMediaUrl } from "../../../api/client";
import type { SignEntry } from "../../../api/contracts";

type Props = {
  entry: SignEntry;
  size?: "card" | "detail";
};

export default function SignMediaViewer({ entry, size = "card" }: Props) {
  const [failedUrl, setFailedUrl] = useState<string>();
  const [allowExternal, setAllowExternal] = useState(false);
  const player = useRef<HTMLVideoElement>(null);
  const className = `sign-media sign-media-${size}`;
  const alt = `Sign for ${entry.arabic}${entry.english ? ` (${entry.english})` : ""}`;
  const media = entry.media;

  if (size === "detail" && media?.type === "video" && media.url !== failedUrl) {
    if (media.external && !allowExternal) {
      return (
        <div className={`${className} sign-media-missing`}>
          <button
            className="sign-media-play"
            type="button"
            onClick={() => setAllowExternal(true)}
          >
            <CirclePlay size={21} aria-hidden="true" /> Play sample video
          </button>
          <span>Hosted by the sample provider</span>
        </div>
      );
    }
    return (
      <div className={className}>
        <video
          ref={player}
          src={signLibraryMediaUrl(media.url)}
          poster={media.posterUrl}
          controls
          playsInline
          autoPlay={media.external}
          preload="metadata"
          aria-label={alt}
          onLoadedMetadata={() => {
            if (media.external) player.current?.focus();
          }}
          onError={() => setFailedUrl(media.url)}
        />
      </div>
    );
  }

  const imageUrl = media?.type === "image" ? media.url : media?.posterUrl;
  if (imageUrl && imageUrl !== failedUrl && (size === "card" || media?.type === "image")) {
    return (
      <div className={className}>
        <img
          src={signLibraryMediaUrl(imageUrl)}
          alt={size === "detail" ? alt : ""}
          loading={size === "card" ? "lazy" : "eager"}
          onError={() => setFailedUrl(imageUrl)}
        />
        {media?.type === "video" && <span className="sign-media-label">Video</span>}
      </div>
    );
  }

  if (size === "card" && media?.type === "video") {
    return (
      <div className={`${className} sign-media-missing`}>
        <CirclePlay size={29} aria-hidden="true" />
        <span>Video</span>
      </div>
    );
  }

  return (
    <div className={`${className} sign-media-missing`}>
      <ImageOff size={size === "detail" ? 36 : 24} aria-hidden="true" />
      <span>{media?.type === "video" ? "Video unavailable" : "No sign media available"}</span>
    </div>
  );
}
