import { useState, type ReactNode, type SyntheticEvent } from "react";
import { ChevronUp, Info } from "lucide-react";
import { Tooltip, TooltipProvider } from "./Tooltip";

type Props = {
    title: ReactNode;
    children: ReactNode;
    actions: ReactNode;
    className?: string;
};

function stopViewportPropagation(event: SyntheticEvent) {
    event.stopPropagation();
}

/** Shared surface for contextual 3D editing tools. */
export function Hud({ title, children, actions, className = "" }: Props) {
    const [collapsed, setCollapsed] = useState(false);
    return (
        <div
            className={`manual-hud ${className}`}
            data-collapsed={collapsed ? "true" : "false"}
            onPointerDown={stopViewportPropagation}
            // OrbitControls listens for pointer release on document. A drag
            // started on the canvas may finish over this HUD or a portalled menu.
            // Let release/cancellation reach it so the camera cannot stay dragging.
            onMouseDown={stopViewportPropagation}
            onTouchStart={stopViewportPropagation}
            onWheel={stopViewportPropagation}
            onClick={stopViewportPropagation}
            onContextMenu={stopViewportPropagation}
        >
            <TooltipProvider delay={350}>
                <button type="button" className="hud-header" aria-expanded={!collapsed}
                    aria-label={collapsed ? "Развернуть панель" : "Свернуть панель"}
                    onClick={() => setCollapsed(value => !value)}>
                    <strong className="hud-title">{title}</strong>
                    <Tooltip className="hud-collapse" content={collapsed ? "Развернуть панель" : "Свернуть панель"} side="top" align="center">
                        <ChevronUp className="hud-collapse-icon" size={16} aria-hidden="true" />
                    </Tooltip>
                </button>
            </TooltipProvider>
            <div className="hud-reveal" inert={collapsed} aria-hidden={collapsed}>
                <div className="hud-reveal-clip">
                    <div className="hud-reveal-content">
                        <div className="hud-content">{children}</div>
                        <div className="hud-actions">{actions}</div>
                    </div>
                </div>
            </div>
        </div>
    );
}

export function HudHint({
    id,
    children,
}: {
    id?: string;
    children: ReactNode;
}) {
    return (
        <p className="hud-hint" id={id}>
            <Info size={16} aria-hidden="true" />
            <span>{children}</span>
        </p>
    );
}
