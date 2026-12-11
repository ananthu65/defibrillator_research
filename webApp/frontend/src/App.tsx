import { useState } from "react";

import { AdaConnection } from "./components/AdaConnection";
import { NavigationRail, type NavDestination } from "./components/NavigationRail";
import { ReviewRun } from "./components/ReviewRun";
import { VideoDropZone } from "./components/VideoDropZone";

const destinations: NavDestination[] = [
  { id: "review", label: "Review" },
];

if (import.meta.env.DEV) destinations.push({ id: "ada", label: "Ada connection" });

export default function App() {
  const [activeNav, setActiveNav] = useState("review");
  const [file, setFile] = useState<File | null>(null);

  const showAda = import.meta.env.DEV && activeNav === "ada";

  return (
    <div className="app">
      <NavigationRail
        destinations={destinations}
        activeId={activeNav}
        onSelect={setActiveNav}
      />
      <main className="content">
        {showAda ? (
          <AdaConnection />
        ) : (
          <>
            <h1 className="review-title">Video review</h1>
            <div className="camera-views">
              <section className="review-setup" aria-labelledby="video-title">
                <h2 id="video-title" className="section-title">Select a video</h2>
                <VideoDropZone file={file} onFileChange={setFile} />
              </section>
              {import.meta.env.DEV ? <ReviewRun file={file} /> : (
                <section className="review-setup" aria-labelledby="results-title">
                  <h2 id="results-title" className="section-title">Assessment results</h2>
                  <p className="review-setup__description">Use the local review app to run an assessment on Ada.</p>
                </section>
              )}
            </div>

          </>
        )}
      </main>
    </div>
  );
}
