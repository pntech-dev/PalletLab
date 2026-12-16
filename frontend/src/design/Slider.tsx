import type { CSSProperties, InputHTMLAttributes } from "react";

type Props = Omit<
    InputHTMLAttributes<HTMLInputElement>,
    "type" | "value" | "min" | "max"
> & {
    value: number;
    min: number;
    max: number;
    visible?: boolean;
};

/** Native range input with a token-based track and thumb. */
export function Slider({
    value,
    min,
    max,
    style,
    className = "",
    visible = true,
    ...props
}: Props) {
    const fraction =
        max > min ? Math.max(0, Math.min(1, (value - min) / (max - min))) : 0;
    const sliderStyle = {
        "--slider-progress": `${fraction * 100}%`,
        "--slider-fraction": fraction,
    } as CSSProperties;
    return (
        <span className={`ui-slider-wrap${visible ? " ui-slider--visible" : ""}`} style={sliderStyle}>
            <input
                {...props}
                className={`ui-slider ${className}`}
                type="range"
                min={min}
                max={max}
                value={value}
                style={style}
            />
            <span className="ui-slider-indicator" aria-hidden="true" />
        </span>
    );
}
