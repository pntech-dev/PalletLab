import workspace from "./assets/screenshots/workspace.jpg";
import layers from "./assets/screenshots/layers.jpg";
import beamEditing from "./assets/screenshots/beam-editing.jpg";
import equipmentModel from "./assets/screenshots/equipment-model.jpg";
import cadExport from "./assets/screenshots/cad-export.jpg";

export type ReleaseNote = {
    title: string;
    description: string;
    visual: { type: "placeholder"; label: string } | { type: "image"; src: string; alt: string } | { type: "target"; selector: string; label: string };
};

// Add entries only for releases with an overview. Images can be local imports;
// target selectors should reference stable data attributes on existing controls.
const releases: Record<string, readonly ReleaseNote[]> = {
    "0.5.0-beta": [
        { title: "Новый PalletLab", description: "Обновлённое рабочее пространство объединяет редактор, трёхмерную модель, размеры и сведения о материалах.", visual: { type: "image", src: workspace, alt: "Рабочее пространство PalletLab с трёхмерной моделью поддона" } },
        { title: "Работа со слоями", description: "Добавляйте и дублируйте слои, меняйте их порядок и сечение брусьев, скрывайте или блокируйте отдельные слои.", visual: { type: "image", src: layers, alt: "Редактор слоёв поддона" } },
        { title: "Редактирование в 3D", description: "Добавляйте и удаляйте брусья, создавайте массивы, меняйте сечения и расстояния непосредственно в области просмотра.", visual: { type: "image", src: beamEditing, alt: "Добавление бруса с предпросмотром в 3D" } },
        { title: "Построение по модели", description: "Импортируйте STEP, детали и сборки SolidWorks или КОМПАС-3D и постройте поддон по опорам оборудования. Повторную загрузку ускоряет кэш.", visual: { type: "image", src: equipmentModel, alt: "Модель оборудования на рассчитанном поддоне" } },
        { title: "Экспорт в CAD", description: "Выберите SolidWorks или КОМПАС-3D и создайте нужные детали, сборки и чертежи. Состав экспорта и параметры чертежей можно настроить.", visual: { type: "image", src: cadExport, alt: "Окно выбора состава экспорта в CAD" } },
    ],
};

export function releaseNotesFor(version: string | undefined): readonly ReleaseNote[] {
    return version ? releases[version] ?? [] : [];
}
