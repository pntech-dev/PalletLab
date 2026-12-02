import { useId } from "react";
import type { ReferenceMode } from "../viewportSelection";
import { availableBeamPlacementModes } from "../beamPlacementModes";
import { Tooltip } from "./Tooltip";

const modeHints: Record<ReferenceMode, string> = {
    base: "От нулевой точки — укажите расстояние от начала слоя.",
    face: "От выбранной грани — выберите грань бруса и укажите расстояние.",
    between: "Между двумя гранями — выберите две грани для размещения бруса между ними.",
    "under-support": "Под опорой — выберите нижнюю грань опоры оборудования и слои.",
};

/** Four diagrams share Lucide's 24px grid, rounded ends and 2px stroke. */
function PlacementIcon({ mode }: { mode: ReferenceMode }) {
    return <svg className={`beam-mode-icon beam-mode-icon--${mode}`} viewBox="0 0 24 24"
        width="24" height="24" fill="none" stroke="currentColor" strokeWidth="1.8"
        strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        {mode === "base" && <>
            <path d="M4 5v14" /><circle cx="4" cy="12" r="1" fill="currentColor" stroke="none" />
            <g className="beam-mode-motion beam-mode-motion--forward"><path d="M7 12h8m-3-3 3 3-3 3" /></g>
            <path d="M19 5v14" />
        </>}
        {mode === "face" && <>
            <path d="M5 4v16M3 7l2-2 2 2M3 17l2 2 2-2" />
            <g className="beam-mode-motion beam-mode-motion--forward"><path d="M9 12h7m-3-3 3 3-3 3" /></g>
            <path d="M20 5v14" />
        </>}
        {mode === "between" && <>
            <path d="M3 5v14M21 5v14" />
            <g className="beam-mode-motion beam-mode-motion--in-left"><path d="M6 12h4m-2-2 2 2-2 2" /></g>
            <g className="beam-mode-motion beam-mode-motion--in-right"><path d="M18 12h-4m2-2-2 2 2 2" /></g>
            <path d="M12 7v10" />
        </>}
        {mode === "under-support" && <>
            <path d="M9 3h6v4H9zM12 7v3m-4 0h8l2 3H6z" />
            <g className="beam-mode-motion beam-mode-motion--support"><rect x="4" y="17" width="16" height="3" rx="1" /></g>
            <path d="M12 14v1" />
        </>}
    </svg>;
}

/** Visible single-choice toolbar; native radios provide arrow-key navigation. */
export function BeamPlacementModes({ value, hasModel, onChange }: {
    value: ReferenceMode;
    hasModel: boolean;
    onChange: (mode: ReferenceMode) => void;
}) {
    const name = useId();
    const modes = availableBeamPlacementModes(hasModel);
    const selected = modes.find(mode => mode.value === value);
    return <div className="beam-modes">
        <div className="beam-modes-heading">
            <span>Режим размещения</span>
            <span className="beam-modes-current">{selected?.label}</span>
        </div>
        <div className="beam-modes-list" role="radiogroup" aria-label="Режим размещения бруса">
            {modes.map(mode => <Tooltip key={mode.value} content={modeHints[mode.value]} side="top" align="center" className="beam-mode-tooltip">
                <label className="beam-mode-option" data-active={mode.value === value ? "true" : "false"}>
                    <input type="radio" name={name} value={mode.value} aria-label={mode.label}
                        checked={mode.value === value} onChange={() => onChange(mode.value)} />
                    <PlacementIcon mode={mode.value} />
                </label>
            </Tooltip>)}
        </div>
    </div>;
}
