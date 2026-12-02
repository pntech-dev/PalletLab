import { useId } from "react";
import { Tooltip } from "./Tooltip";

type Option<T extends string> = { value: T; label: string; hint: string };

function ArrayIcon({ value }: { value: string }) {
    return <svg className="beam-mode-icon" viewBox="0 0 24 24" width="24" height="24" fill="none"
        stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        {value === "one" && <><path d="M4 5v14" /><g className="beam-mode-motion beam-mode-motion--forward"><path d="M8 12h11m-4-4 4 4-4 4" /></g></>}
        {value === "both" && <><path d="M12 5v14" /><g className="beam-mode-motion array-motion--left"><path d="M9 12H3m3-3-3 3 3 3" /></g><g className="beam-mode-motion beam-mode-motion--forward"><path d="M15 12h6m-3-3 3 3-3 3" /></g></>}
        {value === "gap" && <><path d="M4 5v14M20 5v14" /><g className="beam-mode-motion array-motion--gap"><path d="M8 12h8m-6-2-2 2 2 2m4-4 2 2-2 2" /></g></>}
        {value === "target" && <><path d="M4 5v14M20 5v14" /><g className="beam-mode-motion beam-mode-motion--forward"><path d="M7 12h9m-3-3 3 3-3 3" /></g></>}
    </svg>;
}

export function ArrayModes<T extends string>({ title, value, options, onChange }: {
    title: string; value: T; options: readonly Option<T>[]; onChange: (value: T) => void;
}) {
    const name = useId();
    return <div className="beam-modes">
        <div className="beam-modes-heading"><span>{title}</span><span className="beam-modes-current">{options.find(item => item.value === value)?.label}</span></div>
        <div className="beam-modes-list" role="radiogroup" aria-label={title}>
            {options.map(option => <Tooltip key={option.value} content={option.hint} side="top" align="center" className="beam-mode-tooltip">
                <label className="beam-mode-option" data-active={option.value === value ? "true" : "false"}>
                    <input type="radio" name={name} checked={option.value === value} onChange={() => onChange(option.value)} aria-label={option.label} />
                    <ArrayIcon value={option.value} />
                </label>
            </Tooltip>)}
        </div>
    </div>;
}
