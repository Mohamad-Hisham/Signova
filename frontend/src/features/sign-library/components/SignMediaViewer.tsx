import { useEffect, useRef, useState } from "react";
import { ImageOff } from "lucide-react";
import { signLibraryMediaUrl } from "../../../api/client";
import type { SignEntry } from "../../../api/contracts";

type Props = {
  entry: SignEntry;
  size?: "card" | "detail";
  playing?: boolean;
};

/**
 * Show the entry's video or reference image with loading and failure fallback appropriate to its
 * display size.
 *
 * @param props - Sign entry, optional card or detail sizing, and whether video should be playing.
 * @returns React element for active media, a poster, or the unavailable placeholder.
 */
export default function SignMediaViewer({ entry, size = "card", playing = false }: Props) {
  const [failedVideoUrl, setFailedVideoUrl] = useState<string>();
  const [failedImageUrl, setFailedImageUrl] = useState<string>();
  const player = useRef<HTMLVideoElement>(null);
  const className = `sign-media sign-media-${size}`;
  const alt = `Sign for ${entry.arabic}${entry.english ? ` (${entry.english})` : ""}`;
  const media = entry.media;
  const videoUrl = media?.type === "video" ? signLibraryMediaUrl(media.url) : undefined;

  /** Synchronize the active video URL and playback state when the entry or its visibility changes. */
  useEffect(() => {
    const video = player.current;
    if (!video || !videoUrl || videoUrl === failedVideoUrl) return;
    if (!playing) {
      video.pause();
      return;
    }
    if (video.getAttribute("src") !== videoUrl) video.src = videoUrl;
    /**
     * Ignore an autoplay promise rejection and let the media element report load errors
     * separately.
     */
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
          /**
           * Mark the current video source as failed so the component can fall back to a poster or
           * placeholder.
           */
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
          /** Mark the current image as failed so the placeholder can be shown. */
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
