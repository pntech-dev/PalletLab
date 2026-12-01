export type ReleaseNote = {
    title: string;
    description: string;
    visual: { type: "placeholder"; label: string } | { type: "image"; src: string; alt: string } | { type: "target"; selector: string; label: string };
};

// Add entries only for releases with an overview. Images can be local imports;
// target selectors should reference stable data attributes on existing controls.
const releases: Record<string, readonly ReleaseNote[]> = {
    "0.5.0-beta": [
        { title: "Знакомство с Pallet Lab", description: "Первоначальный гайд поможет разобраться со слоями, 3D-просмотром и сохранением проекта. Его можно открыть повторно в настройках.", visual: { type: "placeholder", label: "Иллюстрация обучения" } },
        { title: "Подсказки при импорте модели", description: "При первом импорте STEP-модели приложение покажет, как выбрать опорную грань и проверить построенный поддон.", visual: { type: "placeholder", label: "Иллюстрация импорта модели" } },
        { title: "Импорт модели", description: "Откройте STEP-модель оборудования, чтобы построить поддон по его опорам.", visual: { type: "target", selector: '[data-guide="import"]', label: "Показать импорт модели" } },
    ],
};

export function releaseNotesFor(version: string | undefined): readonly ReleaseNote[] {
    return version ? releases[version] ?? [] : [];
}
