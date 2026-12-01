import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { FolderInput, FolderOpen, Info, Plus, X } from "lucide-react";
import { Button } from "./design/Button";
import { Checkbox } from "./design/Checkbox";
import "./startup.css";

export type RecentProject = { path: string; name: string; lastOpened: string; available: boolean };
type ExampleProject = RecentProject & { example: true; details?: string };
const EXAMPLE_PROJECTS: ExampleProject[] = [
    { path: "example-assembly", name: "Поддон для оборудования.palletlab.json", lastOpened: "2026-11-30T12:07:00", available: true, example: true, details: "25 деталей" },
    { path: "example-machine", name: "Поддон для станка.palletlab.json", lastOpened: "2026-11-28T15:20:00", available: true, example: true, details: "18 деталей" },
    { path: "example-large", name: "Транспортный поддон.palletlab.json", lastOpened: "2026-11-25T10:35:00", available: true, example: true, details: "32 детали" },
    { path: "example-missing", name: "Проект упаковки.palletlab.json", lastOpened: "", available: false, example: true },
];
const isExampleProject = (project: RecentProject): project is ExampleProject => "example" in project && project.example === true;
type Props = {
    hasRecovery: boolean;
    openedFromHeader: boolean;
    hasUnsavedChanges: boolean;
    showStartupWindow: boolean;
    onStartupWindowChange: (enabled: boolean) => Promise<boolean>;
    onContinue: () => void;
    onOpen: (path?: string) => Promise<boolean>;
    onImport: () => Promise<boolean>;
};

function formatRecentDate(value: string) {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? "" : new Intl.DateTimeFormat("ru-RU", { dateStyle: "short", timeStyle: "short" }).format(date);
}

export function StartupDialog({ hasRecovery, openedFromHeader, hasUnsavedChanges, showStartupWindow, onStartupWindowChange, onContinue, onOpen, onImport }: Props) {
    const [projects, setProjects] = useState<RecentProject[] | null>(null);
    const [error, setError] = useState("");
    const [notice, setNotice] = useState("");
    const [examples, setExamples] = useState(EXAMPLE_PROJECTS);
    const [busy, setBusy] = useState(false);
    const busyRef = useRef(false);
    const dialog = useRef<HTMLElement>(null);
    const closeRef = useRef(onContinue);
    closeRef.current = onContinue;
    const visibleProjects = projects === null ? [] : [...projects, ...examples];
    const protectProject = hasRecovery || (openedFromHeader && hasUnsavedChanges);

    useEffect(() => {
        let cancelled = false;
        const api = window.pywebview?.api;
        if (!api?.recent_projects) { setError("Не удалось загрузить список проектов."); return; }
        void api.recent_projects().then(items => { if (!cancelled) setProjects(items); }).catch(() => { if (!cancelled) setError("Не удалось загрузить список проектов."); });
        return () => { cancelled = true; };
    }, []);

    useEffect(() => {
        const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
        dialog.current?.focus();
        const onKey = (event: KeyboardEvent) => {
            if (event.key === "Escape") { event.preventDefault(); event.stopImmediatePropagation(); if (!busyRef.current) closeRef.current(); return; }
            if (event.key === "Tab" && dialog.current) {
                const controls = Array.from(dialog.current.querySelectorAll<HTMLElement>("button:not(:disabled), input:not(:disabled)"));
                if (controls.length) {
                    const current = controls.indexOf(document.activeElement as HTMLElement);
                    if (current < 0 || (event.shiftKey && current === 0) || (!event.shiftKey && current === controls.length - 1)) {
                        event.preventDefault();
                        (event.shiftKey ? controls[controls.length - 1] : controls[0]).focus();
                    }
                }
            }
            event.stopImmediatePropagation();
        };
        window.addEventListener("keydown", onKey, true);
        return () => { window.removeEventListener("keydown", onKey, true); previousFocus?.focus(); };
    }, []);

    async function perform(action: () => Promise<boolean>, failure: string) {
        if (busyRef.current) return;
        busyRef.current = true;
        setBusy(true);
        setError("");
        setNotice("");
        try { if (await action()) onContinue(); }
        catch {
            setError(failure);
            try { setProjects(await window.pywebview?.api?.recent_projects() ?? []); }
            catch { /* Keep the last known list if it cannot be refreshed. */ }
        }
        finally { busyRef.current = false; setBusy(false); }
    }

    async function remove(path: string) {
        const api = window.pywebview?.api;
        if (!api || busyRef.current) return;
        busyRef.current = true;
        setBusy(true);
        try {
            if (!(await api.remove_recent_project(path)).ok) throw new Error();
            setProjects(items => items?.filter(item => item.path !== path) ?? []);
            setError("");
        } catch { setError("Не удалось убрать проект из списка."); }
        finally { busyRef.current = false; setBusy(false); }
    }

    async function changePreference(enabled: boolean) {
        if (busyRef.current) return;
        busyRef.current = true;
        setBusy(true);
        try {
            if (!await onStartupWindowChange(enabled)) throw new Error();
            setError("");
        } catch { setError("Не удалось сохранить настройку стартового окна."); }
        finally { busyRef.current = false; setBusy(false); }
    }

    return createPortal(<div className="startup-backdrop">
        <section className="startup-dialog" ref={dialog} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="startup-title">
            <div className="startup-intro">
                <div><h1 id="startup-title">Добро пожаловать<br />в Pallet Lab</h1><p>Создайте новый поддон или откройте проект с компьютера.</p></div>
                {hasRecovery && <p className="startup-recovery"><Info size={16} aria-hidden="true" /> Восстановлены несохранённые изменения. Продолжите работу, чтобы проверить и сохранить проект.</p>}
                {!hasRecovery && protectProject && <p className="startup-recovery"><Info size={16} aria-hidden="true" /> В текущем проекте есть несохранённые изменения. Продолжите работу и сохраните проект, чтобы открыть другой.</p>}
                <div className="startup-actions">
                    <Button variant="primary" disabled={busy} onClick={onContinue}>{hasRecovery || openedFromHeader ? "Продолжить работу" : <><Plus size={16} aria-hidden="true" /> Новый проект</>}</Button>
                    <Button variant="secondary" disabled={busy || protectProject} onClick={() => void perform(() => onOpen(), "Не удалось открыть проект.")}><FolderOpen size={16} aria-hidden="true" /> Открыть проект</Button>
                    <Button variant="secondary" disabled={busy || protectProject} onClick={() => void perform(onImport, "Не удалось импортировать модель.")}><FolderInput size={16} aria-hidden="true" /> Импорт модели</Button>
                </div>
                <label className="startup-preference"><Checkbox checked={showStartupWindow} disabled={busy} onChange={event => void changePreference(event.target.checked)} /><span>Показывать это окно при запуске</span></label>
            </div>
            <div className="startup-recent">
                <header className="startup-recent-header"><div><h2>Недавние проекты</h2><p>Вернитесь к работе над вашими проектами</p></div><Button variant="ghost" aria-label="Закрыть" disabled={busy} onClick={onContinue}><X size={16} aria-hidden="true" /></Button></header>
                <div className="startup-recent-area" aria-busy={projects === null && !error}>
                    {visibleProjects.length ? <div className="startup-grid">{visibleProjects.map(item => <article className={`startup-project${item.available ? "" : " is-missing"}`} key={item.path}>
                        {item.available ? <button type="button" className="startup-project-open" disabled={busy || (protectProject && !isExampleProject(item))} title={isExampleProject(item) ? "Пример карточки проекта" : item.path} onClick={() => isExampleProject(item) ? (setError(""), setNotice("Это пример карточки — откройте или сохраните проект, чтобы увидеть его здесь.")) : void perform(() => onOpen(item.path), "Не удалось открыть проект.")}><span className="startup-project-main"><strong>{item.name}</strong>{isExampleProject(item) && <span>{item.details}</span>}</span><span className="startup-project-meta">{isExampleProject(item) && <span>Пример</span>}<span>{formatRecentDate(item.lastOpened)}</span></span></button> : <><div className="startup-project-missing" title={isExampleProject(item) ? "Пример недоступного проекта" : item.path}><strong>{item.name}</strong><span>{isExampleProject(item) ? "Пример · файл не найден" : "Файл не найден"}</span></div><Button variant="ghost" disabled={busy} onClick={() => isExampleProject(item) ? setExamples(current => current.filter(example => example.path !== item.path)) : void remove(item.path)}>Убрать из списка</Button></>}
                    </article>)}</div> : <div className="startup-empty"><FolderOpen size={24} aria-hidden="true" /><p>{error ? "Список недоступен" : projects === null ? "Загружаем проекты…" : "Здесь появятся проекты, с которыми вы работали."}</p></div>}
                </div>
                <div className="startup-recent-footer" role={error ? "alert" : notice ? "status" : undefined}><Info size={16} aria-hidden="true" /><span>{error || notice || (protectProject ? "Сначала сохраните текущий проект" : "Выберите проект, чтобы продолжить работу")}</span></div>
            </div>
        </section>
    </div>, document.body);
}
