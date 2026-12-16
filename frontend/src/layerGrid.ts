import type { Direction } from "./App";

type Section = { layer_id: string; index: number; height: number; width: number };
type SupportKey = [string, number] | null | undefined;
type Manual = { first: SupportKey; second: SupportKey; reference?: SupportKey; second_reference?: SupportKey };

/** Preserve edge identities when the number of internal support beams changes. */
export function updateGridReferences(
    layerId: string, direction: Direction, distances: number[],
    sections: Section[] | undefined, manual: Manual[] | undefined,
) {
    const oldCount = (direction.support_positions?.length ?? direction.support_distances.length + 1) + 2;
    const newCount = distances.length + 3;
    const changed = oldCount !== newCount;
    const blocked = changed && !!manual?.some((beam) =>
        [beam.first, beam.second, beam.reference, beam.second_reference].some((key) => key?.[0] === layerId));
    const keep = (index: number) => index === oldCount - 1 || index < newCount - 1;
    const remap = (index: number) => index === oldCount - 1 ? newCount - 1 : index;
    return {
        changed, blocked,
        hidden: changed ? (direction.hidden_beam_indices ?? []).filter(keep).map(remap) : direction.hidden_beam_indices,
        sections: changed ? sections?.filter((section) => section.layer_id !== layerId || keep(section.index))
            .map((section) => section.layer_id === layerId ? { ...section, index: remap(section.index) } : section) : sections,
    };
}
