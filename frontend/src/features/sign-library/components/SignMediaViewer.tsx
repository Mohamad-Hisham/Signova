import { useEffect, useState } from "react";
import { Droplets, Hand, ImageOff } from "lucide-react";
import type { SignWord } from "../types/signLibrary.types";

type Props = {
  word: SignWord;
  size?: "card" | "detail";
};

export default function SignMediaViewer({ word, size = "card" }: Props) {
  const className = `sign-media sign-media-${size}`;
  const alt = `${word.arabicWord}${word.englishWord ? ` (${word.englishWord})` : ""} sign media`;
  const [mediaFailed, setMediaFailed] = useState(false);

  useEffect(() => {
    setMediaFailed(false);
  }, [word.imageUrl]);

  if (word.imageUrl && !mediaFailed && word.mediaType === "image") {
    return (
      <div className={className}>
        <img
          src={word.imageUrl}
          alt={alt}
          loading="lazy"
          onError={() => setMediaFailed(true)}
        />
        {!word.isApproved && (
          <span className="sign-media-label">Illustrative Preview</span>
        )}
      </div>
    );
  }

  if (word.imageUrl && !mediaFailed && word.mediaType === "video") {
    return (
      <div className={className}>
        <video
          src={word.imageUrl}
          controls
          playsInline
          aria-label={alt}
          onError={() => setMediaFailed(true)}
        />
        {!word.isApproved && (
          <span className="sign-media-label">Illustrative Preview</span>
        )}
      </div>
    );
  }

  if (word.mediaType === "illustration" && !mediaFailed) {
    return (
      <div
        className={`${className} sign-media-illustration`}
        role="img"
        aria-label={`${alt}. Illustrative visual only; no approved sign demonstration is available.`}
      >
        <div className="sign-art-orbit sign-art-orbit-one" />
        <div className="sign-art-orbit sign-art-orbit-two" />
        <Droplets className="sign-art-drop" size={size === "detail" ? 62 : 46} />
        <Hand className="sign-art-hand" size={size === "detail" ? 105 : 76} strokeWidth={1.3} />
        <span className="sign-media-label">Illustrative Preview</span>
        <span className="sign-media-caption">
          Not an approved sign demonstration
        </span>
      </div>
    );
  }

  return (
    <div className={`${className} sign-media-missing`} role="img" aria-label={`No sign media available for ${word.arabicWord}`}>
      <ImageOff size={size === "detail" ? 40 : 30} aria-hidden="true" />
      <span>No sign media available</span>
    </div>
  );
}
