import type { ReferenceMode } from "./viewportSelection";

export const BEAM_PLACEMENT_MODES: readonly { value: ReferenceMode; label: string }[] = [
    { value: "base", label: "От нулевой точки" },
    { value: "face", label: "От выбранной грани" },
    { value: "between", label: "Между двумя гранями" },
    { value: "under-support", label: "Под опорой оборудования" },
];

export function availableBeamPlacementModes(hasModel: boolean) {
    return BEAM_PLACEMENT_MODES.filter(mode => hasModel || mode.value !== "under-support");
}
