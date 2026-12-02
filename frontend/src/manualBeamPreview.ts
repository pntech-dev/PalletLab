/** Center of a beam measured from the zero point, in millimeters. */
export function manualBeamBaseCenter(distance: number, width: number): number {
    return distance + (distance < 0 ? -width / 2 : width / 2);
}
