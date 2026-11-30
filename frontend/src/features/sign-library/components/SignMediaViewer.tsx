import { useEffect, useRef, useState } from "react";
import { ImageOff } from "lucide-react";
import { signLibraryMediaUrl } from "../../../api/client";
import type { SignEntry } from "../../../api/contracts";

type Props = {
  entry: SignEntry;
  size?: "card" | "detail";
  playing?: boolean;
};

export default function SignMediaViewer({ entry, size = "card", playing = false }: Props) {
  const [failedVideoUrl, setFailedVideoUrl] = useState<string>();
  const [failedImageUrl, setFailedImageUrl] = useState<string>();
  const player = useRef<HTMLVideoElement>(null);
  const className = `sign-media sign-media-${size}`;
  const alt = `Sign for ${entry.arabic}${entry.english ? ` (${entry.english})` : ""}`;
  const media = entry.media;
  const videoUrl = media?.type === "video" ? signLibraryMediaUrl(media.url) : undefined;

  useEffect(() => {
    const video = player.current;
    if (!video || !videoUrl || videoUrl === failedVideoUrl) return;
    if (!playing) {
      video.pause();
      return;
    }
    if (video.getAttribute("src") !== videoUrl) video.src = videoUrl;
    void video.play().catch(() => {});
  }, [playing, size, videoUrl, failedVideoUrl]);

  if (videoUrl && videoUrl !== failedVideoUrl) {
    return (
      <div className={className}>
        <video
          ref={player}
          poster={media?.posterUrl ? signLibraryMediaUrl(media.posterUrl) : undefined}
          controls={size === "detail"}
          playsInline
          muted
          loop
          autoPlay={playing}
          preload="none"
          aria-hidden={size === "card"}
          aria-label={size === "detail" ? alt : undefined}
          onError={() => setFailedVideoUrl(videoUrl)}
        />
      </div>
    );
  }

  const imageUrl = media?.type === "image" ? media.url : media?.posterUrl;
  if (imageUrl && imageUrl !== failedImageUrl) {
    return (
      <div className={className}>
        <img
          src={signLibraryMediaUrl(imageUrl)}
          alt={size === "detail" ? alt : ""}
          loading={size === "card" ? "lazy" : "eager"}
          onError={() => setFailedImageUrl(imageUrl)}
        />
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
