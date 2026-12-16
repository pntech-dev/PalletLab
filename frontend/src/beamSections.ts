export type BeamSectionPreset = {
    height: number;
    width: number;
};

export const CUSTOM_SECTION_ID = "custom";

export const DEFAULT_BEAM_SECTIONS: BeamSectionPreset[] = [
    { height: 70, width: 50 },
    { height: 25, width: 100 },
    { height: 100, width: 100 },
    { height: 100, width: 200 },
];

export function beamSectionId(section: BeamSectionPreset): string {
    return `${section.height}x${section.width}`;
}

export function beamSectionLabel(section: BeamSectionPreset): string {
    return `${section.height} × ${section.width} мм`;
}

export function normalizeBeamSections(value: unknown): BeamSectionPreset[] {
    if (!Array.isArray(value)) {
        return DEFAULT_BEAM_SECTIONS.map((item) => ({ ...item }));
    }
    const seen = new Set<string>();
    const result: BeamSectionPreset[] = [];
    for (const item of value) {
        if (!item || typeof item !== "object") continue;
        const height = Number((item as { height?: unknown }).height);
        const width = Number((item as { width?: unknown }).width);
        if (
            !Number.isFinite(height) ||
            !Number.isFinite(width) ||
            height < 1 ||
            height > 5000 ||
            width < 1 ||
            width > 5000
        ) {
            continue;
        }
        const normalized = { height, width };
        const id = beamSectionId(normalized);
        if (seen.has(id)) continue;
        seen.add(id);
        result.push(normalized);
        if (result.length >= 100) break;
    }
    return result;
}

export function beamSectionOptions(
    sections: readonly BeamSectionPreset[],
): { value: string; label: string }[] {
    return [
        ...sections.map((section) => ({
            value: beamSectionId(section),
            label: beamSectionLabel(section),
        })),
        { value: CUSTOM_SECTION_ID, label: "Свой размер" },
    ];
}

export function findBeamSectionById(
    presetId: string,
    sections: readonly BeamSectionPreset[],
): BeamSectionPreset | undefined {
    return sections.find((section) => beamSectionId(section) === presetId);
}

export function sectionPresetForDimensions(
    height: number,
    width: number,
    sections: readonly BeamSectionPreset[],
): string {
    const match = sections.find(
        (section) => section.height === height && section.width === width,
    );
    return match ? beamSectionId(match) : CUSTOM_SECTION_ID;
}

export function beamSectionsMatch(
    a: readonly BeamSectionPreset[],
    b: readonly BeamSectionPreset[],
): boolean {
    if (a.length !== b.length) return false;
    return a.every(
        (item, index) =>
            item.height === b[index].height && item.width === b[index].width,
    );
}

export function validateBeamSectionInput(
    heightText: string,
    widthText: string,
    existing: readonly BeamSectionPreset[],
    ignoreIndex?: number,
): { ok: true; section: BeamSectionPreset } | { ok: false; error: string } {
    const parse = (raw: string) => {
        const trimmed = raw.trim().replace(",", ".");
        if (!trimmed) return Number.NaN;
        return Number(trimmed);
    };
    const height = parse(heightText);
    const width = parse(widthText);
    if (
        !Number.isFinite(height) ||
        !Number.isFinite(width) ||
        height < 1 ||
        height > 5000 ||
        width < 1 ||
        width > 5000
    ) {
        return {
            ok: false,
            error: "Укажите высоту и ширину от 1 до 5000 мм.",
        };
    }
    if (existing.length >= 100 && ignoreIndex === undefined) {
        return {
            ok: false,
            error: "Можно сохранить не более 100 стандартных сечений.",
        };
    }
    const duplicate = existing.some(
        (item, index) =>
            index !== ignoreIndex &&
            item.height === height &&
            item.width === width,
    );
    if (duplicate) {
        return {
            ok: false,
            error: `Сечение ${height} × ${width} мм уже есть в списке.`,
        };
    }
    return { ok: true, section: { height, width } };
}
