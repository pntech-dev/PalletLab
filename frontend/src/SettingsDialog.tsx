import { toast } from "./design/Toast";
import { useEffect, useRef, useState } from "react";
import {
    Settings,
    Box,
    Info,
    Angle,
    X,
    Copy,
    Check,
    WandSparkles,
    Keyboard,
    Database,
    PenTool,
    ChevronUp,
    ChevronDown,
    Pencil,
    Trash2,
    Plus,
} from "lucide-react";
import { SegmentedControl } from "./design/SegmentedControl";
import { Button } from "./design/Button";
import { CopyButton, CopyButtonIcon } from "./design/CopyButton";
import { UpdateCheckButton } from "./design/UpdateCheckButton";
import { Checkbox } from "./design/Checkbox";
import { Combobox } from "./design/Combobox";
import { MessageBox } from "./design/MessageBox";
import { Scrollbar } from "./design/Scrollbar";
import { Slider } from "./design/Slider";
import { ModelTransparencyPreview } from "./design/ModelTransparencyPreview";
import { StorageClearDialog } from "./design/StorageClearDialog";
import { Tooltip } from "./design/Tooltip";
import { COMMANDS, DEFAULT_SHORTCUTS, formatShortcut, shortcutFromEvent, type CommandId } from "./shortcuts";
import {
    beamSectionId,
    beamSectionLabel,
    beamSectionsMatch,
    DEFAULT_BEAM_SECTIONS,
    validateBeamSectionInput,
} from "./beamSections";
import type { AppSettings } from "./appSettings";
import type { SolidWorksOptions, UpdateStatus } from "./App";

type Section = "general" | "view" | "cad" | "drawings" | "hotkeys" | "storage" | "about";

const SECTIONS: { id: Section; title: string; description: string }[] = [
    {
        id: "general",
        title: "Общие",
        description: "Параметры по умолчанию для новых проектов",
    },
    {
        id: "view",
        title: "Вид и управление",
        description: "Отображение поддона в области 3D-просмотра",
    },
    {
        id: "cad",
        title: "Параметры CAD",
        description: "Шаблоны файлов для экспорта поддона и его деталей",
    },
    { id: "drawings", title: "Параметры чертежей", description: "Настройка информации и параметров на создаваемых чертежах" },
    { id: "hotkeys", title: "Горячие клавиши", description: "Настройте сочетания для быстрых действий" },
    { id: "storage", title: "Память и кеш", description: "Использование дискового пространства и размер кеша моделей" },
    {
        id: "about",
        title: "О программе",
        description: "Pallet Lab — приложение для проектирования поддонов",
    },
];
const SECTION_ICONS = { general: Settings, view: Angle, cad: Box, drawings: PenTool, hotkeys: Keyboard, storage: Database, about: Info };

function formatStorage(bytes: number): string {
    if (bytes < 1_000_000) return `${(bytes / 1000).toFixed(1)} КБ`;
    if (bytes < 1_000_000_000) return `${(bytes / 1_000_000).toFixed(1)} МБ`;
    return `${(bytes / 1_000_000_000).toFixed(2)} ГБ`;
}

function DrawingRequirementsField({ label, value, onChange }: {
    label: string;
    value: string;
    onChange: (value: string) => void;
}) {
    const textareaRef = useRef<HTMLTextAreaElement>(null);
    return (
        <label className="drawing-requirements-field">
            <span>{label}</span>
            <span className="drawing-requirements-input">
                <textarea ref={textareaRef} value={value} onChange={(event) => onChange(event.target.value)} />
                <Scrollbar targetRef={textareaRef} orientation="vertical" ariaLabel={`Прокрутка: ${label}`} />
            </span>
        </label>
    );
}

export function SettingsDialog({
    version,
    settings,
    solidworks,
    initialSection = "general",
    update,
    updateDismissed = false,
    lastUpdateCheck,
    onCheckUpdates,
    onUpdateFound,
    onInstallUpdate,
    onSave,
    onClose,
    onStartGuide,
    canStartGuide,
    onShowWhatsNew,
    hasWhatsNew,
}: {
    version?: string;
    settings: AppSettings;
    solidworks: SolidWorksOptions | null;
    initialSection?: Section;
    update: UpdateStatus;
    updateDismissed?: boolean;
    lastUpdateCheck: string | null;
    onCheckUpdates: () => Promise<void>;
    onUpdateFound?: () => void;
    onInstallUpdate?: () => Promise<void> | void;
    onSave: (
        settings: AppSettings,
        solidworks: SolidWorksOptions | null,
    ) => Promise<boolean>;
    onClose: () => void;
    onStartGuide: () => void;
    canStartGuide: boolean;
    onShowWhatsNew: () => void;
    hasWhatsNew: boolean;
}) {
    const [draft, setDraft] = useState(settings);
    const [newSectionHeight, setNewSectionHeight] = useState("");
    const [newSectionWidth, setNewSectionWidth] = useState("");
    const [sectionFormError, setSectionFormError] = useState<string | null>(null);
    const [editingSectionIndex, setEditingSectionIndex] = useState<number | null>(null);
    const [editSectionHeight, setEditSectionHeight] = useState("");
    const [editSectionWidth, setEditSectionWidth] = useState("");
    const [editSectionError, setEditSectionError] = useState<string | null>(null);
    const [hotkeySearch, setHotkeySearch] = useState("");
    const [recording, setRecording] = useState<CommandId | null>(null);
    const recordingRef = useRef(recording);
    recordingRef.current = recording;
    const [hotkeyError, setHotkeyError] = useState("");
    const [resetHotkeysOpen, setResetHotkeysOpen] = useState(false);
    const [resetSectionsOpen, setResetSectionsOpen] = useState(false);
    const [capturedShortcut, setCapturedShortcut] = useState("");
    const capturedRef = useRef("");
    const parsedCheck = lastUpdateCheck ? new Date(lastUpdateCheck) : null;
    const checkLabel =
        parsedCheck && !Number.isNaN(parsedCheck.getTime())
            ? `Последняя проверка: ${parsedCheck.toLocaleDateString("ru-RU")} в ${parsedCheck.toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" })}`
            : "Проверка ещё не выполнялась";
    const [cadDraft, setCadDraft] = useState<SolidWorksOptions>(
        solidworks ?? {
            partTemplate: "",
            assemblyTemplate: "",
            drawingTemplate: "",
            materialLibrary: "",
            materialName: "",
        },
    );
    const [materials, setMaterials] = useState<string[]>([]);
    const [cadError, setCadError] = useState<string | null>(null);
    const [cadBusy, setCadBusy] = useState(false);
    const [searching, setSearching] = useState(false);
    const [missingFiles, setMissingFiles] = useState({
        partTemplate: false,
        assemblyTemplate: false,
        drawingTemplate: false,
        materialLibrary: false,
    });
    const [searchMessage, setSearchMessage] = useState<string | null>(null);
    const initialCad = useRef(JSON.stringify(cadDraft));
    const materialLoadVersion = useRef(0);
    const loadedLibraryPath = useRef<string | null>(null);
    useEffect(() => {
        if (!solidworks?.materialLibrary) return;
        let cancelled = false;
        const version = ++materialLoadVersion.current;
        void window.pywebview?.api
            ?.solidworks_materials(solidworks.materialLibrary)
            .then((result) => {
                if (cancelled || version !== materialLoadVersion.current)
                    return;
                if (result.ok && result.materials?.length) {
                    loadedLibraryPath.current = solidworks.materialLibrary;
                    setMaterials(result.materials);
                } else
                    setCadError(
                        result.error ??
                            "Не удалось прочитать сохранённую библиотеку материалов SolidWorks.",
                    );
            })
            .catch(() => {
                if (!cancelled && version === materialLoadVersion.current)
                    setCadError(
                        "Не удалось прочитать сохранённую библиотеку материалов SolidWorks.",
                    );
            });
        return () => {
            cancelled = true;
        };
    }, []);
    async function selectTemplate(kind: "part" | "assembly" | "drawing") {
        setCadBusy(true);
        try {
            const result =
                await window.pywebview?.api?.select_solidworks_template(kind);
            if (result?.cancelled) return;
            if (!result?.ok || !result.path) {
                setCadError(
                    result?.error ?? "Не удалось выбрать шаблон SolidWorks.",
                );
                return;
            }
            const field =
                kind === "part"
                    ? "partTemplate"
                    : kind === "assembly"
                      ? "assemblyTemplate"
                      : "drawingTemplate";
            setCadDraft((current) => ({ ...current, [field]: result.path! }));
            setMissingFiles((current) => ({ ...current, [field]: false }));
            setCadError(null);
        } catch {
            setCadError("Не удалось выбрать шаблон SolidWorks.");
        } finally {
            setCadBusy(false);
        }
    }
    function changeLibraryPath(value: string) {
        materialLoadVersion.current += 1;
        setCadBusy(false);
        loadedLibraryPath.current = null;
        setMissingFiles((current) => ({ ...current, materialLibrary: false }));
        setMaterials([]);
        setCadError(null);
        setCadDraft((current) => ({
            ...current,
            materialLibrary: value,
            materialName: "",
        }));
    }
    async function loadTypedLibrary(value: string) {
        const path = value.trim();
        if (!path || path === loadedLibraryPath.current) return;
        const version = ++materialLoadVersion.current;
        setCadBusy(true);
        try {
            const result =
                await window.pywebview?.api?.solidworks_materials(path);
            if (version !== materialLoadVersion.current) return;
            if (!result?.ok || !result.materials?.length) {
                setMissingFiles((current) => ({
                    ...current,
                    materialLibrary: true,
                }));
                setCadError(
                    result?.error ??
                        "Не удалось прочитать библиотеку материалов SolidWorks.",
                );
                return;
            }
            setMissingFiles((current) => ({
                ...current,
                materialLibrary: false,
            }));
            const names = result.materials;
            loadedLibraryPath.current = path;
            setMaterials(names);
            setCadDraft((current) => ({
                ...current,
                materialLibrary: path,
                materialName: names.includes(current.materialName)
                    ? current.materialName
                    : names[0],
            }));
            setCadError(null);
        } catch {
            if (version === materialLoadVersion.current)
                setCadError(
                    "Не удалось прочитать библиотеку материалов SolidWorks.",
                );
        } finally {
            if (version === materialLoadVersion.current) setCadBusy(false);
        }
    }
    async function selectLibrary() {
        setCadBusy(true);
        try {
            const result =
                await window.pywebview?.api?.select_solidworks_material_library();
            if (result?.cancelled) {
                await loadTypedLibrary(cadDraft.materialLibrary);
                return;
            }
            if (
                !result?.ok ||
                !result.materialLibrary ||
                !result.materials?.length
            ) {
                setCadError(
                    result?.error ??
                        "Не удалось прочитать библиотеку материалов SolidWorks.",
                );
                return;
            }
            materialLoadVersion.current += 1;
            const names = result.materials;
            loadedLibraryPath.current = result.materialLibrary;
            setMissingFiles((current) => ({
                ...current,
                materialLibrary: false,
            }));
            setMaterials(names);
            setCadDraft((current) => ({
                ...current,
                materialLibrary: result.materialLibrary!,
                materialName: names.includes(current.materialName)
                    ? current.materialName
                    : names[0],
            }));
            setCadError(null);
        } catch {
            setCadError(
                "Не удалось прочитать библиотеку материалов SolidWorks.",
            );
        } finally {
            setCadBusy(false);
        }
    }
    async function searchCadFiles() {
        materialLoadVersion.current += 1;
        setSearching(true);
        setCadBusy(true);
        setSearchMessage(null);
        setCadError(null);
        try {
            const result =
                await window.pywebview?.api?.discover_cad_templates(cadDraft);
            if (!result?.ok) {
                setCadError(
                    result?.error ?? "Не удалось выполнить поиск шаблонов.",
                );
                return;
            }
            const missing = {
                partTemplate: !result.partTemplate,
                assemblyTemplate: !result.assemblyTemplate,
                drawingTemplate: !result.drawingTemplate,
                materialLibrary: !result.materialLibrary,
            };
            setMissingFiles(missing);
            if (result.materialLibrary) {
                materialLoadVersion.current += 1;
                loadedLibraryPath.current = result.materialLibrary;
                setMaterials(result.materials);
            }
            setCadDraft((current) => ({
                ...current,
                partTemplate:
                    result.partTemplate ??
                    result.configuredPaths?.partTemplate ??
                    current.partTemplate,
                assemblyTemplate:
                    result.assemblyTemplate ??
                    result.configuredPaths?.assemblyTemplate ??
                    current.assemblyTemplate,
                drawingTemplate:
                    result.drawingTemplate ??
                    result.configuredPaths?.drawingTemplate ??
                    current.drawingTemplate,
                materialLibrary:
                    result.materialLibrary ?? current.materialLibrary,
                materialName: result.materialLibrary
                    ? result.materials.includes(current.materialName)
                        ? current.materialName
                        : (result.materials[0] ?? "")
                    : current.materialName,
            }));
            const fallbackUsed = Object.values(result.sources ?? {}).some(
                (source) => source === "saved" || source === "standard",
            );
            const missingMessage = Object.values(missing).some(Boolean)
                ? "Не все файлы найдены. Проверьте отмеченные пути и укажите их вручную."
                : "Файлы найдены. Проверьте пути и сохраните настройки.";
            setSearchMessage(
                fallbackUsed
                    ? `${missingMessage} Не все настройки SolidWorks удалось прочитать: часть путей взята из сохранённых значений или стандартных папок.`
                    : missingMessage,
            );
        } catch {
            setCadError("Не удалось выполнить поиск шаблонов.");
        } finally {
            setSearching(false);
            setCadBusy(false);
        }
    }
    const [saving, setSaving] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [contactMessage, setContactMessage] = useState<{
        text: string;
        ok: boolean;
    } | null>(null);
    const [contactOpenError, setContactOpenError] = useState(false);
    const contactErrorDialog = useRef<HTMLElement>(null);
    const contactTrigger = useRef<HTMLElement | null>(null);
    const repository = (
        import.meta.env.VITE_PROJECT_REPOSITORY_URL ?? ""
    ).trim();
    const email = (import.meta.env.VITE_DEVELOPER_EMAIL ?? "").trim();
    async function copyContactText(value: string): Promise<boolean> {
        try {
            const api = window.pywebview?.api;
            if (api?.copy_text) {
                const result = await api.copy_text(value);
                if (result?.ok) {
                    setContactMessage(null);
                    return true;
                }
                toast("error", "Не удалось скопировать в буфер обмена");
                setContactMessage({
                    ok: false,
                    text:
                        result?.error ??
                        "Не удалось скопировать в буфер обмена.",
                });
                return false;
            }
            if (navigator.clipboard?.writeText) {
                await navigator.clipboard.writeText(value);
                setContactMessage(null);
                return true;
            }
            toast("error", "Не удалось скопировать в буфер обмена");
            setContactMessage({
                ok: false,
                text: "Не удалось скопировать в буфер обмена.",
            });
            return false;
        } catch {
            toast("error", "Не удалось скопировать в буфер обмена");
            setContactMessage({
                ok: false,
                text: "Не удалось скопировать в буфер обмена.",
            });
            return false;
        }
    }
    async function contactAction(
        action: "repository" | "email",
        value: string,
    ) {
        contactTrigger.current =
            document.activeElement instanceof HTMLElement
                ? document.activeElement
                : null;
        try {
            const api = window.pywebview?.api;
            const result = await api?.open_contact(action, value);
            if (!result?.ok) {
                setContactMessage(null);
                toast("error", action === "email" ? "Не удалось открыть почтовое приложение" : "Не удалось открыть ссылку");
                setContactOpenError(true);
            } else {
                setContactMessage(null);
            }
        } catch {
            setContactMessage(null);
            toast("error", action === "email" ? "Не удалось открыть почтовое приложение" : "Не удалось открыть ссылку");
            setContactOpenError(true);
        }
    }
    const save = async () => {
        if (!draft.exportDirectory.trim()) {
            setActive("general");
            setError("Укажите папку экспорта по умолчанию.");
            return;
        }
        if (
            !Number.isInteger(draft.autosaveMinutes) ||
            draft.autosaveMinutes < 1 ||
            draft.autosaveMinutes > 1440
        ) {
            setActive("general");
            setError("Период автосохранения должен быть от 1 до 1440 минут.");
            return;
        }
        if (!Number.isInteger(draft.cacheLimitMb) || draft.cacheLimitMb < 100 || draft.cacheLimitMb > 50000) {
            setActive("storage"); setError("Лимит кеша должен быть от 100 до 50 000 МБ."); return;
        }
        if (!Number.isInteger(draft.logLimitMb) || draft.logLimitMb < 1 || draft.logLimitMb > 50000) {
            setActive("storage"); setError("Лимит лог-файлов должен быть от 1 до 50 000 МБ."); return;
        }
        const cadChanged = JSON.stringify(cadDraft) !== initialCad.current;
        if (
            cadChanged &&
            (missingFiles.partTemplate ||
                missingFiles.assemblyTemplate ||
                missingFiles.drawingTemplate ||
                missingFiles.materialLibrary)
        ) {
            setActive("cad");
            setCadError(
                "Укажите действующие пути к шаблонам и библиотеке материалов.",
            );
            return;
        }
        if (
            cadChanged &&
            [
                cadDraft.partTemplate,
                cadDraft.assemblyTemplate,
                cadDraft.drawingTemplate,
                cadDraft.materialLibrary,
                cadDraft.materialName,
            ].some((value) => !value.trim())
        ) {
            setActive("cad");
            setCadError(
                "Для сохранения настроек SolidWorks выберите шаблоны детали, сборки и чертежа, библиотеку и материал.",
            );
            return;
        }
        setSaving(true);
        try {
            if (await onSave(draft, cadChanged ? cadDraft : null)) onClose();
            else setError("Не удалось сохранить настройки программы.");
        } catch {
            setError("Не удалось сохранить настройки программы.");
        } finally {
            setSaving(false);
        }
    };
    const [active, setActive] = useState<Section>(initialSection);
    const [storage, setStorage] = useState<{ cache: number; logs: number; other: number } | null>(null);
    const [storageError, setStorageError] = useState(false);
    const [cacheLimitInput, setCacheLimitInput] = useState(String(settings.cacheLimitMb));
    const [logLimitInput, setLogLimitInput] = useState(String(settings.logLimitMb));
    const [storageBusy, setStorageBusy] = useState(false);
    const [storageClearCategory, setStorageClearCategory] = useState<"cache" | "logs" | null>(null);
    const [storageActionError, setStorageActionError] = useState("");
    const [limitError, setLimitError] = useState<{ category: "cache" | "logs"; message: string } | null>(null);
    const applyStorageLimit = (category: "cache" | "logs", input: string) => {
        if (!storage) { setLimitError({ category, message: "Не удалось определить занятый объём" }); return; }
        const limit = Number(input);
        if (limit * 1_000_000 < storage[category]) {
            setLimitError({ category, message: `Лимит не может быть меньше занятого объёма (${formatStorage(storage[category])})` });
            return;
        }
        setLimitError(null);
        setDraft(previous => ({ ...previous, [category === "cache" ? "cacheLimitMb" : "logLimitMb"]: limit }));
    };
    const clearStorage = async (category: "cache" | "logs") => {
        const api = window.pywebview?.api;
        if (!api?.clear_storage) { setStorageActionError("Очистка недоступна"); toast("error", "Очистка недоступна"); return false; }
        setStorageBusy(true);
        setStorageActionError("");
        try {
            const result = await api.clear_storage(category);
            setStorage(result.usage);
            if (!result.ok) { setStorageActionError("Не удалось удалить некоторые файлы"); toast("warning", "Очистка завершена частично", "Не удалось удалить некоторые файлы."); }
            else toast("success", category === "cache" ? "Кеш очищен" : "Лог-файлы очищены");
            return result.ok;
        } catch { setStorageActionError("Не удалось выполнить очистку"); toast("error", "Не удалось выполнить очистку"); return false; }
        finally { setStorageBusy(false); }
    };
    useEffect(() => {
        if (active !== "storage") return;
        let cancelled = false;
        const api = window.pywebview?.api;
        if (!api?.storage_usage) { setStorageError(true); return; }
        setStorageError(false);
        void api.storage_usage().then(value => { if (!cancelled) setStorage(value); })
            .catch(() => { if (!cancelled) setStorageError(true); });
        return () => { cancelled = true; };
    }, [active]);
    const dialog = useRef<HTMLElement>(null);
    const contentRef = useRef<HTMLDivElement>(null);
    const [scrollEdges, setScrollEdges] = useState({ top: 0, bottom: 0 });

    useEffect(() => {
        const content = contentRef.current;
        if (!content) return;
        content.scrollTo({ top: 0 });
        const syncEdges = () => {
            const remaining = Math.max(0, content.scrollHeight - content.clientHeight - content.scrollTop);
            const top = Math.min(1, Math.max(0, content.scrollTop / 16));
            const bottom = Math.min(1, remaining / 16);
            setScrollEdges(previous => previous.top === top && previous.bottom === bottom ? previous : { top, bottom });
        };
        const resize = new ResizeObserver(syncEdges);
        resize.observe(content);
        const observeChildren = () => {
            Array.from(content.children).forEach(child => resize.observe(child));
            syncEdges();
        };
        const mutations = new MutationObserver(observeChildren);
        mutations.observe(content, { childList: true, subtree: true, characterData: true });
        observeChildren();
        content.addEventListener("scroll", syncEdges, { passive: true });
        return () => { content.removeEventListener("scroll", syncEdges); mutations.disconnect(); resize.disconnect(); };
    }, [active]);

    useEffect(() => {
        if (!contactOpenError) return;
        contactErrorDialog.current?.focus();
        return () => {
            contactTrigger.current?.focus();
        };
    }, [contactOpenError]);

    useEffect(() => {
        const previouslyFocused =
            document.activeElement instanceof HTMLElement
                ? document.activeElement
                : null;
        dialog.current?.focus();
        const handleKey = (event: KeyboardEvent) => {
            const ownBackdrop = dialog.current?.closest(".modal-backdrop");
            const backdrops = document.querySelectorAll(".modal-backdrop");
            if (ownBackdrop && backdrops[backdrops.length - 1] !== ownBackdrop) {
                return;
            }
            const activeDialog = contactErrorDialog.current ?? dialog.current;
            if (recordingRef.current && event.key === "Escape") {
                event.preventDefault();
                event.stopImmediatePropagation();
                setRecording(null);
                setHotkeyError("");
                return;
            }
            if (event.key === "Escape") {
                event.preventDefault();
                event.stopImmediatePropagation();
                if (contactErrorDialog.current) setContactOpenError(false);
                else onClose();
            }
            if (event.key === "Tab" && activeDialog) {
                const elements = Array.from(
                    activeDialog.querySelectorAll<HTMLElement>(
                        "button:not(:disabled), input:not(:disabled), select:not(:disabled), [tabindex='0']",
                    ),
                );
                if (!elements.length) return;
                const first = elements[0];
                const last = elements[elements.length - 1];
                if (
                    event.shiftKey &&
                    (document.activeElement === first ||
                        document.activeElement === activeDialog)
                ) {
                    event.preventDefault();
                    last.focus();
                } else if (!event.shiftKey && document.activeElement === last) {
                    event.preventDefault();
                    first.focus();
                }
            }
        };
        window.addEventListener("keydown", handleKey, true);
        return () => {
            window.removeEventListener("keydown", handleKey, true);
            previouslyFocused?.focus();
        };
    }, [onClose]);

    const addBeamSection = () => {
        const result = validateBeamSectionInput(
            newSectionHeight,
            newSectionWidth,
            draft.beamSections,
        );
        if (!result.ok) {
            setSectionFormError(result.error);
            return;
        }
        setDraft((current) => ({
            ...current,
            beamSections: [...current.beamSections, result.section],
        }));
        setNewSectionHeight("");
        setNewSectionWidth("");
        setSectionFormError(null);
    };

    const startEditingSection = (index: number) => {
        const current = draft.beamSections[index];
        if (!current) return;
        setEditingSectionIndex(index);
        setEditSectionHeight(String(current.height));
        setEditSectionWidth(String(current.width));
        setEditSectionError(null);
    };

    const saveEditedSection = (index: number) => {
        const result = validateBeamSectionInput(
            editSectionHeight,
            editSectionWidth,
            draft.beamSections,
            index,
        );
        if (!result.ok) {
            setEditSectionError(result.error);
            return;
        }
        setDraft((current) => ({
            ...current,
            beamSections: current.beamSections.map((item, itemIndex) =>
                itemIndex === index ? result.section : item,
            ),
        }));
        setEditingSectionIndex(null);
        setEditSectionError(null);
    };

    const moveBeamSection = (index: number, delta: -1 | 1) => {
        const target = index + delta;
        if (target < 0 || target >= draft.beamSections.length) return;
        setDraft((current) => {
            const next = [...current.beamSections];
            const [item] = next.splice(index, 1);
            next.splice(target, 0, item);
            return { ...current, beamSections: next };
        });
        if (editingSectionIndex === index) setEditingSectionIndex(target);
        else if (editingSectionIndex === target) setEditingSectionIndex(index);
    };

    const removeBeamSection = (index: number) => {
        setDraft((current) => ({
            ...current,
            beamSections: current.beamSections.filter((_, itemIndex) => itemIndex !== index),
        }));
        if (editingSectionIndex === index) {
            setEditingSectionIndex(null);
            setEditSectionError(null);
        } else if (editingSectionIndex !== null && editingSectionIndex > index) {
            setEditingSectionIndex(editingSectionIndex - 1);
        }
        setSectionFormError(null);
    };

    const resetBeamSections = () => {
        setDraft((current) => ({
            ...current,
            beamSections: DEFAULT_BEAM_SECTIONS.map((item) => ({ ...item })),
        }));
        setEditingSectionIndex(null);
        setEditSectionError(null);
        setSectionFormError(null);
    };

    const section = SECTIONS.find((item) => item.id === active)!;
    return (
        <div className="modal-backdrop" role="presentation">
            <section
                ref={dialog}
                tabIndex={-1}
                className="modal settings-modal"
                role="dialog"
                aria-modal="true"
                aria-labelledby="settings-title"
                inert={contactOpenError || resetHotkeysOpen || resetSectionsOpen || storageClearCategory !== null}
            >
                <header className="settings-header">
                    <h2 id="settings-title">Настройки Pallet Lab</h2>
                    <Button
                        variant="ghost"
                        aria-label="Закрыть настройки"
                        onClick={onClose}
                        disabled={saving}
                    >
                        <X size={16} aria-hidden="true" />
                    </Button>
                </header>
                <div className="settings-layout">
                    <nav className="settings-nav" aria-label="Разделы настроек">
                        {SECTIONS.map((item) => {
                            const Icon = SECTION_ICONS[item.id];
                            return (
                                <Button
                                    key={item.id}
                                    variant="ghost"
                                    aria-current={
                                        active === item.id ? "page" : undefined
                                    }
                                    onClick={() => setActive(item.id)}
                                >
                                    <Icon size={16} aria-hidden="true" />
                                    {item.title}
                                </Button>
                            );
                        })}
                    </nav>
                    <div className="settings-section-shell">
                    <header className="settings-section-header">
                        <h3>{section.title}</h3>
                        <p className="settings-description">{section.description}</p>
                    </header>
                    {active === "hotkeys" && (
                        <div className="hotkeys-search hotkeys-search--fixed">
                            <label>Поиск команды<input value={hotkeySearch} placeholder="Введите название команды" onChange={(event) => setHotkeySearch(event.target.value)} /></label>
                            <Button variant="secondary" onClick={() => setResetHotkeysOpen(true)}>Сбросить горячие клавиши</Button>
                        </div>
                    )}
                    <div className="settings-scroll-frame">
                        <div className="settings-scroll-viewport" style={{ "--settings-fade-top": `${scrollEdges.top * 24}px`, "--settings-fade-bottom": `${scrollEdges.bottom * 24}px` } as React.CSSProperties}>
                        <div
                            ref={contentRef}
                            className="settings-content settings-content--standard"
                        >

                            {active === "storage" && (
                                <div className="settings-standard-groups storage-settings">
                                    <section className="settings-group storage-group storage-summary">
                                        <div className="storage-heading"><h4>Занято приложением</h4><strong>{storage ? formatStorage(Object.values(storage).reduce((a, b) => a + b, 0)) : "—"}</strong></div>
                                        {storageError ? <p role="alert">Не удалось получить сведения о памяти.</p> : !storage ? <p>Подсчитываем занятое место…</p> : <>
                                            <div className="storage-bar storage-summary-bar" aria-hidden="true">{([ ["cache", storage.cache], ["logs", storage.logs], ["other", storage.other] ] as const).map(([key, value], index, items) => <span key={key} className={`storage-bar-${key}`} style={{ flexGrow: value / (storage.cache + storage.logs + storage.other || 1), marginRight: value > 0 && items.slice(index + 1).some(([, next]) => next > 0) ? 2 : 0 }} />)}</div>
                                            <div className="storage-legend">{([ ["cache", "Кеш", storage.cache], ["logs", "Лог-файлы", storage.logs], ["other", "Остальные файлы", storage.other] ] as const).map(([key, label, value]) => <div key={key}><span className={`storage-dot storage-bar-${key}`} /><span>{label}<strong>{formatStorage(value)}</strong></span></div>)}</div>
                                        </>}
                                    </section>
                                    <section className="settings-group storage-group">
                                        <h4>Кеш</h4>
                                        <div className="storage-usage-row"><strong>{storage ? formatStorage(storage.cache) : "—"} / {draft.cacheLimitMb.toLocaleString("ru-RU")} МБ</strong><Button variant="secondary" disabled={storageBusy || !storage} onClick={() => setStorageClearCategory("cache")}>Очистить кеш</Button></div>
                                        <div className="storage-bar storage-quota" aria-hidden="true">{storage && <span className={`storage-bar-cache${storage.cache > 0 && storage.cache < draft.cacheLimitMb * 1_000_000 ? " has-divider" : ""}`} style={{ width: `${Math.min(storage.cache / (draft.cacheLimitMb * 1_000_000), 1) * 100}%` }} />}</div>
                                        <div className="storage-input-row"><label className="storage-limit">Размер кеша, МБ<input type="number" min="100" max="50000" step="100" value={cacheLimitInput} onChange={event => { setCacheLimitInput(event.target.value); setLimitError(null); }} /></label><Button disabled={!Number.isInteger(Number(cacheLimitInput)) || Number(cacheLimitInput) < 100 || Number(cacheLimitInput) > 50000 || Number(cacheLimitInput) === draft.cacheLimitMb} onClick={() => applyStorageLimit("cache", cacheLimitInput)}>Применить</Button></div>
                                        {limitError?.category === "cache" && <p className="error" role="alert">{limitError.message}</p>}
                                        <p className="storage-tip"><Info size={16} aria-hidden="true" />При достижении лимита старый кеш будет автоматически удаляться, лимит от 100 до 50 000 МБ</p>
                                    </section>
                                    <section className="settings-group storage-group">
                                        <h4>Лог-файлы</h4>
                                        <div className="storage-usage-row"><strong>{storage ? formatStorage(storage.logs) : "—"} / {draft.logLimitMb.toLocaleString("ru-RU")} МБ</strong><Button variant="secondary" disabled={storageBusy || !storage} onClick={() => setStorageClearCategory("logs")}>Очистить лог-файлы</Button></div>
                                        <div className="storage-bar storage-quota" aria-hidden="true">{storage && <span className={`storage-bar-cache${storage.logs > 0 && storage.logs < draft.logLimitMb * 1_000_000 ? " has-divider" : ""}`} style={{ width: `${Math.min(storage.logs / (draft.logLimitMb * 1_000_000), 1) * 100}%` }} />}</div>
                                        <div className="storage-input-row"><label className="storage-limit">Размер лог-файлов, МБ<input type="number" min="1" max="50000" step="1" value={logLimitInput} onChange={event => { setLogLimitInput(event.target.value); setLimitError(null); }} /></label><Button disabled={!Number.isInteger(Number(logLimitInput)) || Number(logLimitInput) < 1 || Number(logLimitInput) > 50000 || Number(logLimitInput) === draft.logLimitMb} onClick={() => applyStorageLimit("logs", logLimitInput)}>Применить</Button></div>
                                        {limitError?.category === "logs" && <p className="error" role="alert">{limitError.message}</p>}
                                        <p className="storage-tip"><Info size={16} aria-hidden="true" />При превышении лимита старые лог-файлы удаляются, лимит от 1 до 50 000 МБ</p>
                                    </section>
                                    <section className="settings-group storage-group">
                                        <h4>Остальные файлы</h4>
                                        <div className="storage-other"><p>Настройки и другие служебные файлы</p><strong>{storage ? formatStorage(storage.other) : "—"}</strong></div>

                                    </section>
                                    {storageActionError && <p className="error" role="alert">{storageActionError}</p>}
                                </div>
                            )}
                            {active === "hotkeys" && (
                                <div className="hotkeys-settings">
                                    {["Проект", "Редактирование", "Вид и навигация"].map(group => {
                                        const commands = COMMANDS.filter(command => command.group === group && command.name.toLocaleLowerCase("ru").includes(hotkeySearch.trim().toLocaleLowerCase("ru")));
                                        return commands.length ? <section className="hotkeys-group" key={group}><h4>{group}</h4>{commands.map(command => <div className="hotkeys-row" key={command.id}>
                                            <span className="hotkeys-name">{command.name}</span>
                                            {recording === command.id ? <span className="hotkeys-edit"><input className="hotkeys-capture" autoFocus readOnly value={capturedShortcut} aria-label={`Новое сочетание: ${command.name}`} placeholder="Нажмите клавиши" onKeyDown={event => {
                                                event.preventDefault(); event.stopPropagation();
                                                const shortcut = shortcutFromEvent(event.nativeEvent);
                                                if (shortcut) { capturedRef.current = shortcut; setCapturedShortcut(formatShortcut(shortcut)); setHotkeyError(""); }
                                                else if (["Control", "Shift", "Alt"].includes(event.key)) {
                                                    capturedRef.current = "";
                                                    setCapturedShortcut([event.ctrlKey && "Ctrl", event.altKey && "Alt", event.shiftKey && "Shift"].filter(Boolean).join(" + "));
                                                } else { capturedRef.current = ""; setHotkeyError("Используйте букву, цифру, стрелку или F1–F12. Enter и Escape зарезервированы."); }
                                            }} onKeyUp={event => {
                                                event.preventDefault(); event.stopPropagation();
                                                const shortcut = capturedRef.current;
                                                if (!shortcut || ["Control", "Shift", "Alt"].includes(event.key)) return;
                                                const conflict = COMMANDS.find(item => item.id !== command.id && draft.shortcuts[item.id] === shortcut);
                                                if (conflict) { setHotkeyError(`Сочетание уже используется: ${conflict.name}.`); capturedRef.current = ""; return; }
                                                setDraft({ ...draft, shortcuts: { ...draft.shortcuts, [command.id]: shortcut } }); setRecording(null); setHotkeyError(""); capturedRef.current = "";
                                            }} /></span> : <><span className="hotkeys-value"><span className="hotkeys-badge">{formatShortcut(draft.shortcuts[command.id])}</span></span>
                                            <Button variant="tertiary" onClick={() => { setRecording(command.id); setCapturedShortcut(""); capturedRef.current = ""; setHotkeyError(""); }}>Изменить</Button></>}
                                        </div>)}</section> : null;
                                    })}
                                    {!COMMANDS.some(command => command.name.toLocaleLowerCase("ru").includes(hotkeySearch.trim().toLocaleLowerCase("ru"))) && <p>Команды не найдены.</p>}
                                    {hotkeyError && <p role="alert" className="error">{hotkeyError}</p>}
                                </div>
                            )}
                            {active === "general" && (
                                <div className="settings-standard-groups">
                                    <section className="settings-group">
                                        <h4>Параметры поддона</h4>
                                        <div className="settings-segment-field">
                                            <span>
                                                Округление размеров по умолчанию
                                            </span>
                                            <SegmentedControl
                                                label="Округление размеров по умолчанию"
                                                value={draft.rounding}
                                                options={[
                                                    {
                                                        value: "50",
                                                        label: "До 50 мм",
                                                    },
                                                    {
                                                        value: "5",
                                                        label: "До 5 мм",
                                                    },
                                                    {
                                                        value: "none",
                                                        label: "Не округлять",
                                                    },
                                                ]}
                                                onChange={(rounding) =>
                                                    setDraft({
                                                        ...draft,
                                                        rounding,
                                                    })
                                                }
                                            />
                                        </div>
                                    </section>
                                    <section className="settings-group settings-beam-sections">
                                        <div className="beam-sections-header">
                                            <h4>Стандартные сечения бруса</h4>
                                            <p>
                                                Доступны в слоях и инструменте изменения сечения (высота × ширина, мм). Пункт «Свой размер» сохраняется всегда.
                                            </p>
                                        </div>
                                        {draft.beamSections.length === 0 ? (
                                            <p className="beam-sections-empty">
                                                Список пуст — в редакторе будет доступен только вариант «Свой размер».
                                            </p>
                                        ) : (
                                            <div className="beam-sections-list" role="list" aria-label="Стандартные сечения бруса">
                                                {draft.beamSections.map((item, index) => {
                                                    const isEditing = editingSectionIndex === index;
                                                    const label = beamSectionLabel(item);
                                                    return (
                                                        <div className="beam-section-row" role="listitem" key={`${beamSectionId(item)}-${index}`}>
                                                            {isEditing ? (
                                                                <div className="beam-section-edit">
                                                                    <input
                                                                        type="number"
                                                                        min="1"
                                                                        max="5000"
                                                                        step="any"
                                                                        aria-label="Высота сечения, мм"
                                                                        value={editSectionHeight}
                                                                        onChange={(event) => {
                                                                            setEditSectionHeight(event.target.value);
                                                                            setEditSectionError(null);
                                                                        }}
                                                                        onKeyDown={(event) => {
                                                                            if (event.key === "Enter") {
                                                                                event.preventDefault();
                                                                                saveEditedSection(index);
                                                                            } else if (event.key === "Escape") {
                                                                                event.preventDefault();
                                                                                event.stopPropagation();
                                                                                setEditingSectionIndex(null);
                                                                                setEditSectionError(null);
                                                                            }
                                                                        }}
                                                                    />
                                                                    <span className="beam-section-times" aria-hidden="true">×</span>
                                                                    <input
                                                                        type="number"
                                                                        min="1"
                                                                        max="5000"
                                                                        step="any"
                                                                        aria-label="Ширина сечения, мм"
                                                                        value={editSectionWidth}
                                                                        onChange={(event) => {
                                                                            setEditSectionWidth(event.target.value);
                                                                            setEditSectionError(null);
                                                                        }}
                                                                        onKeyDown={(event) => {
                                                                            if (event.key === "Enter") {
                                                                                event.preventDefault();
                                                                                saveEditedSection(index);
                                                                            } else if (event.key === "Escape") {
                                                                                event.preventDefault();
                                                                                event.stopPropagation();
                                                                                setEditingSectionIndex(null);
                                                                                setEditSectionError(null);
                                                                            }
                                                                        }}
                                                                    />
                                                                    <span className="beam-section-unit">мм</span>
                                                                    <div className="beam-section-actions">
                                                                        <Tooltip content="Сохранить">
                                                                            <Button
                                                                                variant="primary"
                                                                                className="beam-section-icon-btn"
                                                                                aria-label={`Сохранить сечение ${label}`}
                                                                                onClick={() => saveEditedSection(index)}
                                                                            >
                                                                                <Check size={14} aria-hidden="true" />
                                                                            </Button>
                                                                        </Tooltip>
                                                                        <Tooltip content="Отмена">
                                                                            <Button
                                                                                variant="ghost"
                                                                                className="beam-section-icon-btn"
                                                                                aria-label="Отменить редактирование"
                                                                                onClick={() => {
                                                                                    setEditingSectionIndex(null);
                                                                                    setEditSectionError(null);
                                                                                }}
                                                                            >
                                                                                <X size={14} aria-hidden="true" />
                                                                            </Button>
                                                                        </Tooltip>
                                                                    </div>
                                                                </div>
                                                            ) : (
                                                                <>
                                                                    <span className="beam-section-label">{label}</span>
                                                                    <div className="beam-section-actions">
                                                                        <Tooltip content="Переместить выше">
                                                                            <Button
                                                                                variant="ghost"
                                                                                className="beam-section-icon-btn"
                                                                                aria-label={`Переместить ${label} выше`}
                                                                                disabled={saving || index === 0}
                                                                                onClick={() => moveBeamSection(index, -1)}
                                                                            >
                                                                                <ChevronUp size={14} aria-hidden="true" />
                                                                            </Button>
                                                                        </Tooltip>
                                                                        <Tooltip content="Переместить ниже">
                                                                            <Button
                                                                                variant="ghost"
                                                                                className="beam-section-icon-btn"
                                                                                aria-label={`Переместить ${label} ниже`}
                                                                                disabled={saving || index === draft.beamSections.length - 1}
                                                                                onClick={() => moveBeamSection(index, 1)}
                                                                            >
                                                                                <ChevronDown size={14} aria-hidden="true" />
                                                                            </Button>
                                                                        </Tooltip>
                                                                        <Tooltip content="Изменить">
                                                                            <Button
                                                                                variant="ghost"
                                                                                className="beam-section-icon-btn"
                                                                                aria-label={`Изменить сечение ${label}`}
                                                                                disabled={saving}
                                                                                onClick={() => startEditingSection(index)}
                                                                            >
                                                                                <Pencil size={14} aria-hidden="true" />
                                                                            </Button>
                                                                        </Tooltip>
                                                                        <Tooltip content="Удалить">
                                                                            <Button
                                                                                variant="ghost"
                                                                                className="beam-section-icon-btn beam-section-delete-btn"
                                                                                aria-label={`Удалить сечение ${label}`}
                                                                                disabled={saving}
                                                                                onClick={() => removeBeamSection(index)}
                                                                            >
                                                                                <Trash2 size={14} aria-hidden="true" />
                                                                            </Button>
                                                                        </Tooltip>
                                                                    </div>
                                                                </>
                                                            )}
                                                        </div>
                                                    );
                                                })}
                                            </div>
                                        )}
                                        {editSectionError && <p className="error" role="alert">{editSectionError}</p>}
                                        <div className="beam-sections-footer">
                                            <div className="beam-sections-add">
                                                <label>
                                                    Высота, мм
                                                    <input
                                                        type="number"
                                                        min="1"
                                                        max="5000"
                                                        step="any"
                                                        placeholder="50"
                                                        value={newSectionHeight}
                                                        disabled={saving}
                                                        onChange={(event) => {
                                                            setNewSectionHeight(event.target.value);
                                                            setSectionFormError(null);
                                                        }}
                                                        onKeyDown={(event) => {
                                                            if (event.key === "Enter") {
                                                                event.preventDefault();
                                                                if (newSectionHeight.trim() && newSectionWidth.trim()) addBeamSection();
                                                            }
                                                        }}
                                                    />
                                                </label>
                                                <span className="beam-section-add-times" aria-hidden="true">×</span>
                                                <label>
                                                    Ширина, мм
                                                    <input
                                                        type="number"
                                                        min="1"
                                                        max="5000"
                                                        step="any"
                                                        placeholder="150"
                                                        value={newSectionWidth}
                                                        disabled={saving}
                                                        onChange={(event) => {
                                                            setNewSectionWidth(event.target.value);
                                                            setSectionFormError(null);
                                                        }}
                                                        onKeyDown={(event) => {
                                                            if (event.key === "Enter") {
                                                                event.preventDefault();
                                                                if (newSectionHeight.trim() && newSectionWidth.trim()) addBeamSection();
                                                            }
                                                        }}
                                                    />
                                                </label>
                                                <Button
                                                    variant="secondary"
                                                    disabled={saving || !newSectionHeight.trim() || !newSectionWidth.trim()}
                                                    onClick={addBeamSection}
                                                >
                                                    <Plus size={14} aria-hidden="true" />
                                                    Добавить
                                                </Button>
                                            </div>
                                            <Button
                                                variant="tertiary"
                                                className="beam-sections-reset"
                                                disabled={saving || beamSectionsMatch(draft.beamSections, DEFAULT_BEAM_SECTIONS)}
                                                onClick={() => setResetSectionsOpen(true)}
                                            >
                                                Сбросить по умолчанию
                                            </Button>
                                        </div>
                                        {sectionFormError && <p className="error" role="alert">{sectionFormError}</p>}
                                    </section>
                                    <section className="settings-group">
                                        <h4>Автосохранение</h4>
                                        <label className="settings-check">
                                            <Checkbox
                                                checked={draft.autosaveEnabled}
                                                onChange={(event) =>
                                                    setDraft({
                                                        ...draft,
                                                        autosaveEnabled:
                                                            event.target
                                                                .checked,
                                                    })
                                                }
                                            />{" "}
                                            Включить автосохранение
                                        </label>
                                        <label>
                                            Период автосохранения, мин
                                            <input
                                                type="number"
                                                min="1"
                                                max="1440"
                                                value={draft.autosaveMinutes}
                                                disabled={
                                                    !draft.autosaveEnabled
                                                }
                                                onChange={(event) =>
                                                    setDraft({
                                                        ...draft,
                                                        autosaveMinutes: Number(
                                                            event.target.value,
                                                        ),
                                                    })
                                                }
                                            />
                                        </label>
                                    </section>
                                    <section className="settings-group">
                                        <h4>Экспорт</h4>
                                        <label className="file-field">
                                            Папка экспорта по умолчанию
                                            <div className="file-field-control">
                                                <input
                                                    value={
                                                        draft.exportDirectory
                                                    }
                                                    placeholder="Путь к папке экспорта"
                                                    onChange={(event) =>
                                                        setDraft({
                                                            ...draft,
                                                            exportDirectory:
                                                                event.target
                                                                    .value,
                                                        })
                                                    }
                                                />
                                                <Tooltip content="Выбрать папку экспорта по умолчанию">
                                                    <Button
                                                        variant="secondary"
                                                        disabled={saving}
                                                        onClick={() =>
                                                            void (async () => {
                                                                try {
                                                                    const result =
                                                                        await window.pywebview?.api?.choose_export_directory();
                                                                    if (
                                                                        result?.cancelled
                                                                    )
                                                                        return;
                                                                    if (
                                                                        !result?.ok ||
                                                                        !result.path
                                                                    ) {
                                                                        setError(
                                                                            result?.error ??
                                                                                "Не удалось выбрать папку экспорта.",
                                                                        );
                                                                        return;
                                                                    }
                                                                    setDraft(
                                                                        (
                                                                            current,
                                                                        ) => ({
                                                                            ...current,
                                                                            exportDirectory:
                                                                                result.path!,
                                                                        }),
                                                                    );
                                                                    setError(
                                                                        null,
                                                                    );
                                                                } catch {
                                                                    setError(
                                                                        "Не удалось выбрать папку экспорта.",
                                                                    );
                                                                }
                                                            })()
                                                        }
                                                    >
                                                        Обзор
                                                    </Button>
                                                </Tooltip>
                                            </div>
                                        </label>
                                    </section>
                                    <section className="settings-group">
                                        <h4>Стартовое окно</h4>
                                        <label className="settings-check">
                                            <Checkbox checked={draft.showStartupWindow} onChange={(event) => setDraft({ ...draft, showStartupWindow: event.target.checked })} />{" "}
                                            Показывать стартовое окно при запуске программы
                                        </label>
                                    </section>
                                </div>
                            )}
                            {active === "view" && (
                                <div className="settings-standard-groups">
                                    <section className="settings-group">
                                        <h4>Размеры и подсказки</h4>
                                        <label className="settings-check">
                                            <Checkbox
                                                checked={draft.showDimensions}
                                                onChange={(event) =>
                                                    setDraft({
                                                        ...draft,
                                                        showDimensions:
                                                            event.target
                                                                .checked,
                                                    })
                                                }
                                            />{" "}
                                            Показывать размерные линии поддона
                                        </label>
                                        <label className="settings-check">
                                            <Checkbox
                                                checked={draft.showGrid}
                                                onChange={(event) =>
                                                    setDraft({
                                                        ...draft,
                                                        showGrid:
                                                            event.target
                                                                .checked,
                                                    })
                                                }
                                            />{" "}
                                            Показывать сетку
                                        </label>
                                    </section>
                                    <section className="settings-group">
                                        <h4>Вид по умолчанию</h4>
                                        <div className="settings-segment-field">
                                            <span>
                                                Вид по умолчанию в области
                                                3D-просмотра
                                            </span>
                                            <SegmentedControl
                                                label="Вид по умолчанию в области 3D-просмотра"
                                                value={draft.camera}
                                                options={[
                                                    {
                                                        value: "isometric",
                                                        label: "Изометрия",
                                                    },
                                                    {
                                                        value: "top",
                                                        label: "Сверху",
                                                    },
                                                    {
                                                        value: "front",
                                                        label: "Спереди",
                                                    },
                                                    {
                                                        value: "side",
                                                        label: "Сбоку",
                                                    },
                                                ]}
                                                onChange={(camera) =>
                                                    setDraft({
                                                        ...draft,
                                                        camera,
                                                    })
                                                }
                                            />
                                        </div>
                                    </section>
                                    <section className="settings-group">
                                        <h4>Параметры модели</h4>
                                        <label className="settings-range">
                                            <span>
                                                Прозрачность по умолчанию
                                            </span>
                                            <Slider
                                                min={0}
                                                max={100}
                                                step={1}
                                                aria-label="Прозрачность по умолчанию"
                                                value={draft.modelTransparency}
                                                onChange={(event) =>
                                                    setDraft({
                                                        ...draft,
                                                        modelTransparency:
                                                            Number(
                                                                event.target
                                                                    .value,
                                                            ),
                                                    })
                                                }
                                            />
                                            <output>
                                                {draft.modelTransparency}%
                                            </output>
                                        </label>
                                        <ModelTransparencyPreview
                                            transparency={
                                                draft.modelTransparency
                                            }
                                        />
                                    </section>
                                </div>
                            )}
                            {active === "drawings" && (
                                <div className="settings-standard-groups drawing-settings">
                                    <section className="settings-group">
                                        <h4>Спецификация</h4>
                                        <label className="settings-check"><Checkbox checked={draft.drawingSpecification} onChange={(event) => setDraft({ ...draft, drawingSpecification: event.target.checked })} /> Создавать таблицу спецификации на чертежах</label>
                                    </section>
                                    <section className="settings-group">
                                        <h4>Технические требования</h4>
                                        <label className="settings-check"><Checkbox checked={draft.drawingRequirements} onChange={(event) => setDraft({ ...draft, drawingRequirements: event.target.checked })} /> Указывать технические требования на чертежах</label>
                                        <div className="drawing-requirements-fields">
                                            <DrawingRequirementsField label="Требования деталей" value={draft.partRequirements} onChange={(partRequirements) => setDraft({ ...draft, partRequirements })} />
                                            <DrawingRequirementsField label="Требования сборок" value={draft.assemblyRequirements} onChange={(assemblyRequirements) => setDraft({ ...draft, assemblyRequirements })} />
                                        </div>
                                    </section>
                                </div>
                            )}
                            {active === "cad" && (
                                <div className="settings-standard-groups settings-cad-groups">
                                    <section
                                        className="settings-cad-search"
                                        aria-label="Автопоиск шаблонов"
                                    >
                                        {searchMessage &&
                                        Object.values(missingFiles).some(
                                            Boolean,
                                        ) ? (
                                            <MessageBox
                                                variant="warning"
                                                role="status"
                                                title="Не все файлы найдены"
                                                text={searchMessage}
                                            />
                                        ) : searchMessage ? (
                                            <MessageBox
                                                variant="info"
                                                role="status"
                                                title="Файлы найдены"
                                                text={searchMessage.replace(
                                                    /^Файлы найдены\.\s*/,
                                                    "",
                                                )}
                                            />
                                        ) : null}
                                        <Tooltip
                                            content="Автоматически найти шаблоны и библиотеку материалов SolidWorks"
                                            className="ui-tooltip-trigger--full"
                                        >
                                            <Button
                                                disabled={cadBusy || saving}
                                                onClick={() =>
                                                    void searchCadFiles()
                                                }
                                            >
                                                <WandSparkles
                                                    size={16}
                                                    aria-hidden="true"
                                                />
                                                {searching
                                                    ? "Поиск…"
                                                    : "Заполнить автоматически"}
                                            </Button>
                                        </Tooltip>
                                    </section>
                                    <section className="settings-group settings-cad-group">
                                        <h4>SolidWorks</h4>
                                        <p>
                                            Выберите шаблоны детали, сборки и
                                            чертежа, библиотеку материалов и
                                            материал для экспорта.
                                        </p>
                                        {initialSection === "cad" &&
                                        (!solidworks ||
                                            [
                                                solidworks.partTemplate,
                                                solidworks.assemblyTemplate,
                                                solidworks.drawingTemplate,
                                                solidworks.materialLibrary,
                                                solidworks.materialName,
                                            ].some(
                                                (value) => !value.trim(),
                                            )) ? (
                                            <p>
                                                Для экспорта в SolidWorks
                                                сначала заполните и сохраните
                                                эти настройки.
                                            </p>
                                        ) : null}
                                        <label className="file-field">
                                            Шаблон детали (.prtdot)
                                            <div className="file-field-control">
                                                <input
                                                    value={
                                                        cadDraft.partTemplate
                                                    }
                                                    placeholder="Не выбран"
                                                    disabled={searching}
                                                    aria-invalid={
                                                        missingFiles.partTemplate
                                                    }
                                                    aria-describedby={
                                                        missingFiles.partTemplate
                                                            ? "part-template-error"
                                                            : undefined
                                                    }
                                                    onChange={(event) => {
                                                        setMissingFiles(
                                                            (current) => ({
                                                                ...current,
                                                                partTemplate: false,
                                                            }),
                                                        );
                                                        setCadDraft(
                                                            (current) => ({
                                                                ...current,
                                                                partTemplate:
                                                                    event.target
                                                                        .value,
                                                            }),
                                                        );
                                                    }}
                                                />
                                                <Tooltip content="Выбрать файл шаблона детали SolidWorks (.prtdot)">
                                                    <Button
                                                        variant="secondary"
                                                        disabled={
                                                            cadBusy || saving
                                                        }
                                                        onClick={() =>
                                                            void selectTemplate(
                                                                "part",
                                                            )
                                                        }
                                                    >
                                                        Обзор
                                                    </Button>
                                                </Tooltip>
                                            </div>
                                            {missingFiles.partTemplate ? (
                                                <span
                                                    id="part-template-error"
                                                    className="field-error"
                                                >
                                                    Шаблон детали не найден.
                                                </span>
                                            ) : null}
                                        </label>
                                        <label className="file-field">
                                            Шаблон сборки (.asmdot)
                                            <div className="file-field-control">
                                                <input
                                                    value={
                                                        cadDraft.assemblyTemplate
                                                    }
                                                    placeholder="Не выбран"
                                                    disabled={searching}
                                                    aria-invalid={
                                                        missingFiles.assemblyTemplate
                                                    }
                                                    aria-describedby={
                                                        missingFiles.assemblyTemplate
                                                            ? "assembly-template-error"
                                                            : undefined
                                                    }
                                                    onChange={(event) => {
                                                        setMissingFiles(
                                                            (current) => ({
                                                                ...current,
                                                                assemblyTemplate: false,
                                                            }),
                                                        );
                                                        setCadDraft(
                                                            (current) => ({
                                                                ...current,
                                                                assemblyTemplate:
                                                                    event.target
                                                                        .value,
                                                            }),
                                                        );
                                                    }}
                                                />
                                                <Tooltip content="Выбрать файл шаблона сборки SolidWorks (.asmdot)">
                                                    <Button
                                                        variant="secondary"
                                                        disabled={
                                                            cadBusy || saving
                                                        }
                                                        onClick={() =>
                                                            void selectTemplate(
                                                                "assembly",
                                                            )
                                                        }
                                                    >
                                                        Обзор
                                                    </Button>
                                                </Tooltip>
                                            </div>
                                            {missingFiles.assemblyTemplate ? (
                                                <span
                                                    id="assembly-template-error"
                                                    className="field-error"
                                                >
                                                    Шаблон сборки не найден.
                                                </span>
                                            ) : null}
                                        </label>
                                        <label className="file-field">
                                            Шаблон чертежа (.drwdot)
                                            <div className="file-field-control">
                                                <input
                                                    value={
                                                        cadDraft.drawingTemplate
                                                    }
                                                    placeholder="Не выбран"
                                                    disabled={searching}
                                                    aria-invalid={
                                                        missingFiles.drawingTemplate
                                                    }
                                                    aria-describedby={
                                                        missingFiles.drawingTemplate
                                                            ? "drawing-template-error"
                                                            : undefined
                                                    }
                                                    onChange={(event) => {
                                                        setMissingFiles(
                                                            (current) => ({
                                                                ...current,
                                                                drawingTemplate: false,
                                                            }),
                                                        );
                                                        setCadDraft(
                                                            (current) => ({
                                                                ...current,
                                                                drawingTemplate:
                                                                    event.target
                                                                        .value,
                                                            }),
                                                        );
                                                    }}
                                                />
                                                <Tooltip content="Выбрать файл шаблона чертежа SolidWorks (.drwdot)">
                                                    <Button
                                                        variant="secondary"
                                                        disabled={
                                                            cadBusy || saving
                                                        }
                                                        onClick={() =>
                                                            void selectTemplate(
                                                                "drawing",
                                                            )
                                                        }
                                                    >
                                                        Обзор
                                                    </Button>
                                                </Tooltip>
                                            </div>
                                            {missingFiles.drawingTemplate ? (
                                                <span
                                                    id="drawing-template-error"
                                                    className="field-error"
                                                >
                                                    Шаблон чертежа не найден.
                                                </span>
                                            ) : null}
                                        </label>
                                        <label className="file-field">
                                            Библиотека материалов (.sldmat)
                                            <div className="file-field-control">
                                                <input
                                                    value={
                                                        cadDraft.materialLibrary
                                                    }
                                                    placeholder="Не выбрана"
                                                    disabled={searching}
                                                    aria-invalid={
                                                        missingFiles.materialLibrary
                                                    }
                                                    aria-describedby={
                                                        missingFiles.materialLibrary
                                                            ? "material-library-error"
                                                            : undefined
                                                    }
                                                    onChange={(event) =>
                                                        changeLibraryPath(
                                                            event.target.value,
                                                        )
                                                    }
                                                    onBlur={(event) => {
                                                        if (
                                                            !(
                                                                event.relatedTarget instanceof
                                                                    HTMLElement &&
                                                                event
                                                                    .relatedTarget
                                                                    .dataset
                                                                    .libraryBrowse
                                                            )
                                                        )
                                                            void loadTypedLibrary(
                                                                event.target
                                                                    .value,
                                                            );
                                                    }}
                                                />
                                                <Tooltip content="Выбрать библиотеку материалов SolidWorks (.sldmat)">
                                                    <Button
                                                        variant="secondary"
                                                        disabled={
                                                            cadBusy || saving
                                                        }
                                                        data-library-browse="true"
                                                        onClick={() =>
                                                            void selectLibrary()
                                                        }
                                                    >
                                                        Обзор
                                                    </Button>
                                                </Tooltip>
                                            </div>
                                            {missingFiles.materialLibrary ? (
                                                <span
                                                    id="material-library-error"
                                                    className="field-error"
                                                >
                                                    Библиотека материалов не
                                                    найдена.
                                                </span>
                                            ) : null}
                                        </label>
                                        <p className="modal-hint">
                                            Стандартный путь:{" "}
                                            <code>
                                                C:\Program Files\SOLIDWORKS
                                                Corp\SOLIDWORKS\lang\russian\sldmaterials\solidworks
                                                materials.sldmat
                                            </code>
                                        </p>
                                        <label className="material-field">
                                            Материал SolidWorks
                                            <Combobox
                                                value={cadDraft.materialName}
                                                placeholder="Сначала выберите библиотеку"
                                                disabled={
                                                    materials.length === 0 ||
                                                    cadBusy ||
                                                    saving
                                                }
                                                options={[
                                                    ...(cadDraft.materialName &&
                                                    !materials.includes(
                                                        cadDraft.materialName,
                                                    )
                                                        ? [
                                                              {
                                                                  value: cadDraft.materialName,
                                                                  label: cadDraft.materialName,
                                                              },
                                                          ]
                                                        : []),
                                                    ...materials.map(
                                                        (name) => ({
                                                            value: name,
                                                            label: name,
                                                        }),
                                                    ),
                                                ]}
                                                onChange={(materialName) =>
                                                    setCadDraft({
                                                        ...cadDraft,
                                                        materialName,
                                                    })
                                                }
                                            />
                                        </label>
                                        {cadError ? (
                                            <p className="error" role="alert">
                                                {cadError}
                                            </p>
                                        ) : null}
                                    </section>
                                </div>
                            )}
                            {active === "about" && (
                                <div className="settings-standard-groups settings-about-groups">
                                    <section className="settings-group">
                                        <h4>Версия ПО</h4>
                                        <div className="settings-version-row">
                                            <p>{version ? `Версия: ${version}` : "Версия недоступна"}</p>
                                            <Button variant="tertiary" onClick={onShowWhatsNew} disabled={!hasWhatsNew || saving || cadBusy}>Что нового?</Button>
                                        </div>
                                    </section>
                                    <section className="settings-group">
                                        <h4>Лицензия и исходный код</h4>
                                        <p>© 2026 Pavel Pashkovich (pntech). PalletLab распространяется по GPL версии 3 без гарантии. Вы можете изменять и распространять программу на условиях лицензии.</p>
                                        <p>Текст лицензии находится в файле _internal/LICENSE в папке приложения. Исходный код и скрипты сборки доступны на странице соответствующего релиза.</p>
                                        <Button variant="secondary" onClick={() => void contactAction("repository", version ? `https://github.com/pntech-dev/PalletLab/releases/tag/v${encodeURIComponent(version)}` : "https://github.com/pntech-dev/PalletLab/releases")}>
                                            Исходный код релиза
                                        </Button>
                                    </section>
                                    <section className="settings-group">
                                        <h4>Ссылки и связь с разработчиком</h4>
                                        <div className="settings-contacts">
                                            <div className="settings-contact">
                                                <div className="settings-contact-field">
                                                    <label>
                                                        Репозиторий
                                                        <input
                                                            readOnly
                                                            value={repository}
                                                            placeholder="Не указан"
                                                        />
                                                    </label>
                                                    <Tooltip content="Скопировать ссылку на репозиторий">
                                                        <CopyButton
                                                            variant="ghost"
                                                            content={repository}
                                                            disabled={
                                                                !repository
                                                            }
                                                            onCopy={
                                                                copyContactText
                                                            }
                                                            aria-label="Скопировать ссылку на репозиторий"
                                                        >
                                                            <CopyButtonIcon
                                                                icon={
                                                                    <Copy
                                                                        size={
                                                                            16
                                                                        }
                                                                        aria-hidden="true"
                                                                    />
                                                                }
                                                                copiedIcon={
                                                                    <Check
                                                                        size={
                                                                            16
                                                                        }
                                                                        aria-hidden="true"
                                                                    />
                                                                }
                                                            />
                                                        </CopyButton>
                                                    </Tooltip>
                                                </div>
                                                <Tooltip
                                                    content="Открыть страницу проекта в браузере"
                                                    className="ui-tooltip-trigger--full"
                                                >
                                                    <Button
                                                        variant="secondary"
                                                        disabled={!repository}
                                                        onClick={() =>
                                                            void contactAction(
                                                                "repository",
                                                                repository,
                                                            )
                                                        }
                                                    >
                                                        Открыть репозиторий
                                                    </Button>
                                                </Tooltip>
                                            </div>
                                            <div className="settings-contact">
                                                <div className="settings-contact-field">
                                                    <label>
                                                        Почта для связи
                                                        <input
                                                            readOnly
                                                            value={email}
                                                            placeholder="Не указана"
                                                        />
                                                    </label>
                                                    <Tooltip content="Скопировать адрес электронной почты">
                                                        <CopyButton
                                                            variant="ghost"
                                                            content={email}
                                                            disabled={!email}
                                                            onCopy={
                                                                copyContactText
                                                            }
                                                            aria-label="Скопировать адрес разработчика"
                                                        >
                                                            <CopyButtonIcon
                                                                icon={
                                                                    <Copy
                                                                        size={
                                                                            16
                                                                        }
                                                                        aria-hidden="true"
                                                                    />
                                                                }
                                                                copiedIcon={
                                                                    <Check
                                                                        size={
                                                                            16
                                                                        }
                                                                        aria-hidden="true"
                                                                    />
                                                                }
                                                            />
                                                        </CopyButton>
                                                    </Tooltip>
                                                </div>
                                                <Tooltip
                                                    content="Написать разработчику по электронной почте"
                                                    className="ui-tooltip-trigger--full"
                                                >
                                                    <Button
                                                        variant="secondary"
                                                        disabled={!email}
                                                        onClick={() =>
                                                            void contactAction(
                                                                "email",
                                                                email,
                                                            )
                                                        }
                                                    >
                                                        Написать разработчику
                                                    </Button>
                                                </Tooltip>
                                            </div>
                                        </div>
                                        {contactMessage ? (
                                            <p
                                                className={
                                                    contactMessage.ok
                                                        ? "success-message"
                                                        : "error"
                                                }
                                                role="status"
                                            >
                                                {contactMessage.text}
                                            </p>
                                        ) : null}
                                    </section>
                                    <section className="settings-group">
                                        <h4>Обновления Pallet Lab</h4>
                                        <label className="settings-check">
                                            <Checkbox
                                                checked={draft.checkUpdates}
                                                onChange={(event) =>
                                                    setDraft({
                                                        ...draft,
                                                        checkUpdates:
                                                            event.target
                                                                .checked,
                                                    })
                                                }
                                            />{" "}
                                            Проверять обновления при каждом
                                            запуске программы
                                        </label>
                                        <div className="settings-update">
                                            <span>{checkLabel}</span>
                                            {(() => {
                                                const hasPendingUpdate =
                                                    update.state === "ready" ||
                                                    (Boolean(updateDismissed) &&
                                                        ((update.state ===
                                                            "available" &&
                                                            !update.manualOnly) ||
                                                            update.state ===
                                                                "failed"));
                                                return (
                                                    <Tooltip
                                                        content={
                                                            hasPendingUpdate
                                                                ? "Проверить наличие новой версии и перейти к установке обновления"
                                                                : "Проверить наличие новой версии Pallet Lab"
                                                        }
                                                    >
                                                        <UpdateCheckButton
                                                            updateState={
                                                                update.state
                                                            }
                                                            onCheck={
                                                                onCheckUpdates
                                                            }
                                                            onUpdateFound={
                                                                onUpdateFound
                                                            }
                                                            installReady={
                                                                hasPendingUpdate
                                                            }
                                                            onInstallUpdate={
                                                                onInstallUpdate
                                                            }
                                                            disabled={[
                                                                "downloading",
                                                                "installing",
                                                            ].includes(
                                                                update.state,
                                                            )}
                                                        />
                                                    </Tooltip>
                                                );
                                            })()}
                                        </div>
                                        <p role="status">
                                            {update.state === "current"
                                                ? "Установлена последняя версия."
                                                : update.state ===
                                                    "check_failed"
                                                  ? "Не удалось проверить обновления. Проверьте подключение и повторите попытку."
                                                  : update.state ===
                                                      "available"
                                                    ? `Доступна версия ${update.version}.${update.manualOnly ? " Для portable-версии скачайте её вручную." : ""}`
                                                    : update.state ===
                                                        "unavailable"
                                                      ? "Автоматические обновления доступны для установленной версии."
                                                      : update.state === "ready"
                                                        ? "Обновление готово к установке."
                                                        : update.state ===
                                                            "downloading"
                                                          ? "Обновление скачивается…"
                                                          : update.state ===
                                                              "failed"
                                                            ? "Не удалось скачать обновление."
                                                            : null}
                                        </p>
                                    </section>
                                    <section className="settings-group">
                                        <h4>Обучение</h4>
                                        <div className="settings-training">
                                            <p>Познакомьтесь с основными возможностями Pallet Lab.</p>
                                            <Button variant="secondary" onClick={onStartGuide} disabled={!canStartGuide || saving || cadBusy}>
                                                Пройти обучение
                                            </Button>
                                        </div>
                                    </section>
                                </div>
                            )}

                        </div>
                        <div className="settings-scroll-edge is-top" style={{ opacity: scrollEdges.top }} aria-hidden="true"><span /><span /><span /></div>
                        <div className="settings-scroll-edge is-bottom" style={{ opacity: scrollEdges.bottom }} aria-hidden="true"><span /><span /><span /></div>
                        </div>
                        <Scrollbar
                            orientation="vertical"
                            targetRef={contentRef}
                            ariaLabel="Прокрутка раздела настроек"
                        />
                    </div>
                    <p className="settings-default-hint settings-fixed-hint"><Info size={16} aria-hidden="true" />{active === "hotkeys" ? "Для подтверждения действий используется Enter (нельзя переназначить)" : active === "storage" ? "Очистка кеша и лог-файлов не удаляет ваши проекты" : active === "drawings" ? "Настройки применяются при следующем создании чертежей" : "Все изменённые параметры «по умолчанию» будут применяться к новым проектам"}</p>
                    </div>
                </div>
                <footer className="modal-actions settings-footer">
                    {error ? (
                        <p className="error settings-save-error" role="alert">
                            {error}
                        </p>
                    ) : null}
                    <Button
                        variant="secondary"
                        onClick={onClose}
                        disabled={saving}
                    >
                        Отменить
                    </Button>
                    <Button
                        onClick={() => void save()}
                        disabled={saving || cadBusy}
                    >
                        Сохранить
                    </Button>
                </footer>
            </section>
            {resetHotkeysOpen && (
                <ConfirmResetDialog
                    titleId="hotkey-reset-title"
                    descriptionId="hotkey-reset-description"
                    title="Сбросить горячие клавиши?"
                    description="Все назначенные вами комбинации вернутся к значениям по умолчанию."
                    warningText="Сохранить текущую конфигурацию после сброса невозможно, текущие настройки будут утеряны."
                    onClose={() => setResetHotkeysOpen(false)}
                    onConfirm={() => { setDraft({ ...draft, shortcuts: { ...DEFAULT_SHORTCUTS } }); setRecording(null); setHotkeyError(""); setResetHotkeysOpen(false); }}
                />
            )}
            {resetSectionsOpen && (
                <ConfirmResetDialog
                    titleId="sections-reset-title"
                    descriptionId="sections-reset-description"
                    title="Сбросить стандартные сечения?"
                    description="Список стандартных сечений бруса вернётся к значениям по умолчанию."
                    warningText="Добавленные и изменённые вами сечения в этом списке будут удалены. Уже открытые и ранее созданные проекты не будут изменнены и будут работать корректно."
                    onClose={() => setResetSectionsOpen(false)}
                    onConfirm={() => { resetBeamSections(); setResetSectionsOpen(false); }}
                />
            )}
            {storageClearCategory && <StorageClearDialog category={storageClearCategory} onClose={() => setStorageClearCategory(null)} onConfirm={() => clearStorage(storageClearCategory)} />}
            {contactOpenError ? (
                <div
                    className="modal-backdrop contact-error-backdrop"
                    role="presentation"
                >
                    <section
                        ref={contactErrorDialog}
                        tabIndex={-1}
                        className="modal result-modal"
                        role="alertdialog"
                        aria-modal="true"
                        aria-labelledby="contact-error-title"
                        aria-describedby="contact-error-description"
                    >
                        <header className="result-header">
                            <h2 id="contact-error-title">Ошибка открытия</h2>
                            <Button
                                variant="ghost"
                                aria-label="Закрыть"
                                onClick={() => setContactOpenError(false)}
                            >
                                <X size={16} aria-hidden="true" />
                            </Button>
                        </header>
                        <MessageBox
                            id="contact-error-description"
                            variant="error"
                            title="Не удалось открыть приложение"
                            text="Программе не удалось открыть приложение по умолчанию"
                        />
                        <footer className="modal-actions">
                            <Button onClick={() => setContactOpenError(false)}>
                                Закрыть
                            </Button>
                        </footer>
                    </section>
                </div>
            ) : null}
        </div>
    );
}

function ConfirmResetDialog({
    titleId,
    descriptionId,
    title,
    description,
    warningText,
    onClose,
    onConfirm,
}: {
    titleId: string;
    descriptionId: string;
    title: string;
    description: string;
    warningText: string;
    onClose: () => void;
    onConfirm: () => void;
}) {
    const dialog = useRef<HTMLElement>(null);
    useEffect(() => {
        const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
        dialog.current?.focus();
        const onKey = (event: KeyboardEvent) => {
            if (event.key === "Escape") { event.preventDefault(); event.stopImmediatePropagation(); onClose(); return; }
            if (event.key !== "Tab" || !dialog.current) return;
            const buttons = Array.from(dialog.current.querySelectorAll<HTMLButtonElement>("button:not(:disabled)"));
            const first = buttons[0], last = buttons[buttons.length - 1];
            if (event.shiftKey && (document.activeElement === first || document.activeElement === dialog.current)) { event.preventDefault(); last?.focus(); }
            else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
        };
        window.addEventListener("keydown", onKey, true);
        return () => { window.removeEventListener("keydown", onKey, true); previous?.focus(); };
    }, [onClose]);
    return <div className="modal-backdrop contact-error-backdrop" role="presentation"><section ref={dialog} tabIndex={-1} className="modal result-modal" role="alertdialog" aria-modal="true" aria-labelledby={titleId} aria-describedby={descriptionId}>
        <header className="result-header"><h2 id={titleId}>{title}</h2><Button variant="ghost" aria-label="Закрыть" onClick={onClose}><X size={16} aria-hidden="true" /></Button></header>
        <p id={descriptionId}>{description}</p>
        <MessageBox variant="warning" title="Сброс отменить нельзя" text={warningText} />
        <footer className="modal-actions"><Button variant="secondary" onClick={onClose}>Отменить</Button><Button variant="danger" onClick={onConfirm}>Сбросить</Button></footer>
    </section></div>;
}
