import { useState } from "react";

const STEPS = [
  { t: "THE MAP", d: "Each square is a 500 m patch of forest around Shaver Lake (2,061 in total). Click one to inspect it." },
  { t: "LAYERS", d: "Condition: how green and moist a patch is. Mortality: how likely surveyors are to map dying trees there. Trend: its greenness direction over five summers." },
  { t: "M2 LAYERS", d: "Vegetation class, an exploratory statistical anomaly flag, and NDVI or NDMI change for summer 2026, from teammate M2. A flag is not a diagnosis." },
  { t: "TIME PLAYER", d: "Play steps through 19 frames: five summers plus experimental autumn, winter and spring views. Colours fade as the forest changes." },
  { t: "COMPARE", d: "The Δ button shows the change between two frames. Green means rose, red means fell." },
  { t: "LIVE", d: "Live shows the last 30 days of satellite data, refreshed in the background. History shows past years." },
  { t: "READ WITH CARE", d: "Scores are relative, not probabilities or diagnoses. Use MODEL for how they were built and tested, and hover the i buttons." },
];

export default function Guide({ onClose }: { onClose: () => void }) {
  const [i, setI] = useState(0);
  const last = i === STEPS.length - 1;
  return (
    <div className="guide" role="dialog" aria-label="Quick tour">
      <div className="glass card">
        <div className="dots">{STEPS.map((_, k) => <span key={k} className={k <= i ? "on" : ""} />)}</div>
        <h3>{STEPS[i].t}</h3>
        <p>{STEPS[i].d}</p>
        <div className="row">
          <button className="btn" onClick={onClose}>Skip</button>
          <span style={{ display: "flex", gap: 8 }}>
            <button className="btn" onClick={() => setI(i - 1)} disabled={i === 0}>Back</button>
            <button className="btn primary" onClick={() => (last ? onClose() : setI(i + 1))}>{last ? "Start" : "Next"}</button>
          </span>
        </div>
      </div>
    </div>
  );
}