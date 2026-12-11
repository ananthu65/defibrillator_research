import { useRef } from "react";

import { AttachFileIcon } from "./icons";

type VideoDropZoneProps = {
  file: File | null;
  onFileChange: (file: File) => void;
};

export function VideoDropZone({ file, onFileChange }: VideoDropZoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  return (
    <div className="drop-zone">
      <AttachFileIcon width={32} height={32} />
      <p className="drop-zone__name" aria-live="polite">{file?.name ?? "No video selected"}</p>
      <p className="drop-zone__hint">The video stays on this PC until you start the upload.</p>
      <button
        type="button"
        className="outline-button"
        onClick={() => inputRef.current?.click()}
      >
        {file ? "Choose another video" : "Choose video"}
      </button>
      <input
        ref={inputRef}
        type="file"
        accept="video/*"
        hidden
        onChange={(event) => {
          const selected = event.target.files?.[0];
          if (selected) onFileChange(selected);
        }}
      />
    </div>
  );
}
