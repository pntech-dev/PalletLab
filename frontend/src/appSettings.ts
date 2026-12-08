import { DEFAULT_SHORTCUTS, type Shortcuts } from "./shortcuts.ts";
import { DEFAULT_BEAM_SECTIONS, type BeamSectionPreset } from "./beamSections.ts";
import type { Project } from "./App";
import type { CameraPreset } from "./PalletViewport";

export type AppSettings = {
    drawingSpecification: boolean;
    drawingRequirements: boolean;
    partRequirements: string;
    assemblyRequirements: string;
    shortcuts: Shortcuts;
    rounding: "50" | "5" | "none";
    autosaveEnabled: boolean;
    autosaveMinutes: number;
    showDimensions: boolean;
    showGrid: boolean;
    camera: CameraPreset;
    modelTransparency: number;
    checkUpdates: boolean;
    showStartupWindow: boolean;
    exportDirectory: string;
    cacheLimitMb: number;
    logLimitMb: number;
    beamSections: BeamSectionPreset[];
};

export const DEFAULT_SETTINGS: AppSettings = {
    drawingSpecification: true,
    drawingRequirements: true,
    partRequirements: "1. *Размеры для справок.\n2. Острые кромки притупить.\n3. Общие допуски по ГОСТ 30893.1: Н14, h14, ±IТ14/2.\n4. Общие допуски формы и расположения — ГОСТ 30893.2—К.\n5. Остальные ТТ по СТБ 1014-95.",
    assemblyRequirements: "1. *Размеры для справок.\n2. Сварные соединения по ГОСТ 14771-76.\n3. Острые кромки притупить.\n4. Общие допуски по ГОСТ 30893.1: Н14, h14, ±IТ14/2.\n5. Общие допуски формы и расположения — ГОСТ 30893.2—К.\n6. Остальные ТТ по СТБ 1022-96.\n7. Все сварные швы зачистить Rz40.",
    shortcuts: DEFAULT_SHORTCUTS,
    rounding: "50",
    autosaveEnabled: true,
    autosaveMinutes: 1,
    showDimensions: true,
    showGrid: true,
    camera: "isometric",
    modelTransparency: 80,
    checkUpdates: true,
    showStartupWindow: true,
    exportDirectory: "",
    cacheLimitMb: 5000,
    logLimitMb: 300,
    beamSections: DEFAULT_BEAM_SECTIONS.map((item) => ({ ...item })),
};

export function projectWithDefaults(
    project: Project,
    settings: AppSettings,
): Project {
    const direction = <
        T extends { round_pallet_size: boolean; rounding_step: 5 | 50 },
    >(
        value: T,
    ): T => ({
        ...value,
        round_pallet_size: settings.rounding !== "none",
        rounding_step: settings.rounding === "50" ? 50 : 5,
    });
    return {
        ...project,
        pallet: {
            ...project.pallet,
            rounding_step:
                settings.rounding === "none"
                    ? 0
                    : settings.rounding === "50"
                      ? 50
                      : 5,
            length: direction(project.pallet.length),
            width: direction(project.pallet.width),
            layers: project.pallet.layers.map((layer) => ({
                ...layer,
                direction: direction(layer.direction),
            })),
        },
        view: {
            ...project.view,
            camera: settings.camera,
            show_length_dimensions: settings.showDimensions,
            show_width_dimensions: settings.showDimensions,
            show_grid: settings.showGrid,
        },
    };
}
export function projectWithChangedDefaults(
    project: Project,
    previous: AppSettings,
    next: AppSettings,
): Project {
    const defaults = projectWithDefaults(project, next);
    return {
        ...project,
        pallet:
            previous.rounding === next.rounding
                ? project.pallet
                : defaults.pallet,
        view: {
            ...project.view,
            ...(previous.camera === next.camera
                ? {}
                : { camera: defaults.view.camera }),
            ...(previous.showDimensions === next.showDimensions
                ? {}
                : {
                      show_length_dimensions:
                          defaults.view.show_length_dimensions,
                      show_width_dimensions:
                          defaults.view.show_width_dimensions,
                  }),
            ...(previous.showGrid === next.showGrid
                ? {}
                : { show_grid: defaults.view.show_grid }),
        },
    };
}

export function applyDefaultsIfUnmodified(
    project: Project,
    baseline: string | null,
    previous: AppSettings,
    next: AppSettings,
): Project | null {
    if (baseline === null || JSON.stringify(project) !== baseline) return null;
    return projectWithChangedDefaults(project, previous, next);
}
