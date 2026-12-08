import { forwardRef, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { AlertTriangle, Calendar, FolderInput, FolderOpen, FolderX, Info, Plus, X } from "lucide-react";
import { Button } from "./design/Button";
import { Checkbox } from "./design/Checkbox";
import { Scrollbar } from "./design/Scrollbar";
import "./startup.css";

export type RecentProject = { path: string; name: string; lastOpened: string; available: boolean };
export const SaveChangesConfirmation = forwardRef<HTMLElement, { busy: boolean; error: string; onCancel: () => void; onDiscard: () => void; onSave: () => void }>(function SaveChangesConfirmation({ busy, error, onCancel, onDiscard, onSave }, ref) {
    return <div className="startup-confirm-backdrop modal-backdrop">
        <section ref={ref} tabIndex={-1} className="modal startup-confirm" role="dialog" aria-modal="true" aria-labelledby="startup-confirm-title">
            <header className="startup-confirm-header"><h2 id="startup-confirm-title">Сохранить изменения?</h2><Button variant="ghost" aria-label="Закрыть" disabled={busy} onClick={onCancel}><X size={16} aria-hidden="true" /></Button></header>
            <p>В текущем проекте есть несохранённые изменения. Сохраните их или продолжите без сохранения.</p>
            {error && <p className="error" role="alert">{error}</p>}
            <footer className="startup-confirm-actions">
                <Button variant="secondary" disabled={busy} onClick={onCancel}>Отмена</Button>
                <span className="startup-confirm-spacer" />
                <Button variant="secondary" disabled={busy} onClick={onDiscard}>Не сохранять</Button>
                <Button variant="primary" disabled={busy} onClick={onSave}>Сохранить</Button>
            </footer>
        </section>
    </div>;
});
type Props = {
    hasRecovery: boolean;
    hasUnsavedChanges: boolean;
    onSave: () => Promise<boolean>;
    onNew: () => Promise<boolean>;
    showStartupWindow: boolean;
    onStartupWindowChange: (enabled: boolean) => Promise<boolean>;
    onContinue: () => void;
    onOpen: (path?: string) => Promise<boolean>;
    onImport: () => Promise<boolean>;
};

function formatRecentDate(value: string) {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return null;
    return {
        time: new Intl.DateTimeFormat("ru-RU", { hour: "2-digit", minute: "2-digit" }).format(date),
        date: new Intl.DateTimeFormat("ru-RU", { dateStyle: "short" }).format(date),
    };
}

export function StartupDialog({ hasRecovery, hasUnsavedChanges, onSave, onNew, showStartupWindow, onStartupWindowChange, onContinue, onOpen, onImport }: Props) {
    const [projects, setProjects] = useState<RecentProject[] | null>(null);
    const [cardWidth, setCardWidth] = useState(260);
    const [error, setError] = useState("");
    const [loadError, setLoadError] = useState(false);
    const [loadAttempt, setLoadAttempt] = useState(0);
    const [busy, setBusy] = useState(false);
    const [preferenceChecked, setPreferenceChecked] = useState(showStartupWindow);
    const busyRef = useRef(false);
    const dialog = useRef<HTMLElement>(null);
    const projectsRef = useRef<HTMLDivElement>(null);
    const [scrollEdges, setScrollEdges] = useState({ top: 0, bottom: 0 });
    const confirmation = useRef<HTMLElement>(null);
    const [pendingAction, setPendingAction] = useState<{ run: () => Promise<boolean>; failure: string } | null>(null);
    const pendingRef = useRef(pendingAction);
    pendingRef.current = pendingAction;
    const closeRef = useRef<() => void>(() => {});
    closeRef.current = () => {
        if (hasRecovery) onContinue();
        else requestAction(async () => {
            if (!await onNew()) throw new Error("Не удалось создать проект.");
            return true;
        }, "Не удалось создать проект.");
    };

    useEffect(() => { setPreferenceChecked(showStartupWindow); }, [showStartupWindow]);

    useLayoutEffect(() => {
        if (!projects?.length) return;
        let cancelled = false;
        const measure = () => {
            if (cancelled) return;
            const canvas = document.createElement("canvas");
            const context = canvas.getContext("2d");
            if (!context) return;
            const font = getComputedStyle(dialog.current ?? document.body).fontFamily;
            context.font = `500 14px ${font}`;
            const widestName = Math.max(...projects.map(item => context.measureText(item.name).width)) + 18;
            context.font = `400 14px ${font}`;
            const warningWidth = projects.some(item => !item.available)
                ? context.measureText("Файл сохранения не найден").width + 58
                : 0;
            const width = Math.ceil(Math.max(184, widestName, warningWidth));
            setCardWidth(Math.min(width, Math.max(184, window.innerWidth - 112)));
        };
        measure();
        void document.fonts?.ready.then(measure);
        window.addEventListener("resize", measure);
        return () => { cancelled = true; window.removeEventListener("resize", measure); };
    }, [projects]);

    useEffect(() => {
        let cancelled = false;
        const api = window.pywebview?.api;
        setLoadError(false);
        setProjects(null);
        if (!api?.recent_projects) { setLoadError(true); return; }
        void api.recent_projects().then(items => { if (!cancelled) setProjects(items); }).catch(() => { if (!cancelled) setLoadError(true); });
        return () => { cancelled = true; };
    }, [loadAttempt]);

    useEffect(() => {
        const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
        dialog.current?.focus();
        const onKey = (event: KeyboardEvent) => {
            if (event.key === "Escape") { event.preventDefault(); event.stopImmediatePropagation(); if (!busyRef.current) { if (pendingRef.current) setPendingAction(null); else closeRef.current(); } return; }
            if (event.key === "Tab" && dialog.current) {
                const controls = Array.from((confirmation.current ?? dialog.current).querySelectorAll<HTMLElement>("button:not(:disabled), input:not(:disabled)"));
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

    useEffect(() => {
        if (pendingAction) confirmation.current?.focus();
    }, [pendingAction]);

    useEffect(() => {
        const content = projectsRef.current;
        if (!content) return;
        const sync = () => {
            const remaining = Math.max(0, content.scrollHeight - content.clientHeight - content.scrollTop);
            const top = Math.min(1, Math.max(0, content.scrollTop / 16));
            const bottom = Math.min(1, remaining / 16);
            setScrollEdges(previous => previous.top === top && previous.bottom === bottom ? previous : { top, bottom });
        };
        const resize = new ResizeObserver(sync);
        resize.observe(content);
        Array.from(content.children).forEach(child => resize.observe(child));
        content.addEventListener("scroll", sync, { passive: true });
        sync();
        return () => { content.removeEventListener("scroll", sync); resize.disconnect(); };
    }, [projects]);

    function requestAction(run: () => Promise<boolean>, failure: string) {
        setError("");
        if (hasUnsavedChanges) setPendingAction({ run, failure });
        else void perform(run, failure);
    }

    async function resolvePending(save: boolean) {
        if (!pendingAction || busyRef.current) return;
        if (save) {
            busyRef.current = true;
            setBusy(true);
            try { if (!await onSave()) return; }
            catch { setError("Не удалось сохранить проект. Попробуйте ещё раз."); return; }
            finally { busyRef.current = false; setBusy(false); }
        }
        const action = pendingAction;
        setPendingAction(null);
        await perform(action.run, action.failure);
    }

    async function perform(action: () => Promise<boolean>, failure: string) {
        if (busyRef.current) return;
        busyRef.current = true;
        setBusy(true);
        setError("");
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
        setPreferenceChecked(enabled);
        setBusy(true);
        try {
            if (!await onStartupWindowChange(enabled)) throw new Error();
            setError("");
        } catch { setPreferenceChecked(showStartupWindow); setError("Не удалось сохранить настройку стартового окна."); }
        finally { busyRef.current = false; setBusy(false); }
    }

    return createPortal(<div className="startup-backdrop">
        <section className={`startup-dialog${projects?.length ? " has-projects" : ""}`} style={{ "--startup-card-width": `${cardWidth}px` } as React.CSSProperties} ref={dialog} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="startup-title">
            <div className="startup-intro">
                <div><h1 id="startup-title">Добро пожаловать в Pallet Lab</h1><p>Создайте новый поддон или откройте проект с компьютера.</p></div>
                {hasRecovery && <p className="startup-recovery"><Info size={16} aria-hidden="true" /> Восстановлены несохранённые изменения. Продолжите работу, чтобы проверить и сохранить проект.</p>}
                <div className="startup-actions">
                    <Button variant="primary" disabled={busy} onClick={() => requestAction(onNew, "Не удалось создать проект.")}><Plus size={16} aria-hidden="true" /> Новый проект</Button>
                    <Button variant="secondary" disabled={busy} onClick={() => requestAction(() => onOpen(), "Не удалось открыть проект.")}><FolderOpen size={16} aria-hidden="true" /> Открыть проект</Button>
                    <Button variant="secondary" disabled={busy} onClick={() => requestAction(onImport, "Не удалось импортировать модель.")}><FolderInput size={16} aria-hidden="true" /> Импорт модели</Button>
                </div>
                <label className="startup-preference"><Checkbox checked={preferenceChecked} disabled={busy} onChange={event => void changePreference(event.target.checked)} /><span>Показывать это окно при запуске</span></label>
            </div>
            <div className="startup-recent">
                <header className="startup-recent-header"><div><h2>Недавние проекты</h2><p>Вернитесь к работе над вашими проектами</p></div><Button variant="ghost" aria-label="Закрыть" disabled={busy} onClick={() => closeRef.current()}><X size={16} aria-hidden="true" /></Button></header>
                <div className="startup-recent-area" aria-busy={projects === null && !loadError}>
                    <div className="startup-scroll-viewport" style={{ "--startup-fade-top": `${scrollEdges.top * 24}px`, "--startup-fade-bottom": `${scrollEdges.bottom * 24}px` } as React.CSSProperties}>
                    <div className="startup-projects-scroll" ref={projectsRef}>
                    {projects?.length ? <div className="startup-grid">{projects.map(item => {
                        const opened = formatRecentDate(item.lastOpened);
                        return <article className={`startup-project${item.available ? "" : " is-missing"}`} key={item.path}>
                            {item.available ? <button type="button" className="startup-project-open" disabled={busy} title={item.path} onClick={() => requestAction(() => onOpen(item.path), "Не удалось открыть проект.")}>
                                <strong>{item.name}</strong>
                                <span className="startup-project-meta">{opened && <><span><svg className="startup-clock" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10" /><line className="startup-clock-hour" x1="12" y1="12" x2="12" y2="6" /><line className="startup-clock-minute" x1="12" y1="12" x2="16" y2="12" /></svg>{opened.time}</span><span><Calendar size={16} aria-hidden="true" />{opened.date}</span></>}</span>
                            </button> : <>
                                <strong className="startup-project-missing-name" title={item.path}>{item.name}</strong>
                                <div className="startup-project-missing-action">
                                    <span className="startup-project-warning" aria-hidden="true"><AlertTriangle size={16} />Файл сохранения не найден</span>
                                    <Button variant="danger" className="startup-project-remove" disabled={busy} aria-label={`Файл сохранения не найден. Убрать ${item.name} из списка`} onClick={() => void remove(item.path)}><X size={16} aria-hidden="true" />Убрать из списка</Button>
                                </div>
                            </>}
                        </article>;
                    })}</div> : <div className="startup-empty">
                        {loadError ? <><AlertTriangle size={24} aria-hidden="true" /><p className="startup-empty-title" role="alert">Не удалось загрузить недавние проекты</p><Button variant="secondary" onClick={() => setLoadAttempt(attempt => attempt + 1)}>Повторить</Button></> : projects === null ? <p role="status">Загружаем проекты…</p> : <><FolderX size={24} aria-hidden="true" /><p className="startup-empty-title">Недавних проектов нет</p><p>Открытые и сохранённые проекты появятся здесь</p></>}
                    </div>}
                    </div>
                    <div className="settings-scroll-edge is-top" style={{ opacity: scrollEdges.top }} aria-hidden="true"><span /><span /><span /></div>
                    <div className="settings-scroll-edge is-bottom" style={{ opacity: scrollEdges.bottom }} aria-hidden="true"><span /><span /><span /></div>
                    </div>
                    {Boolean(projects?.length) && <Scrollbar orientation="vertical" targetRef={projectsRef} ariaLabel="Прокрутка недавних проектов" />}
                </div>
                <div className="startup-recent-footer" role={error ? "alert" : undefined}><Info size={16} aria-hidden="true" /><span>{error || (loadError ? "Повторите загрузку списка проектов" : projects === null ? "Загружаем список проектов" : projects.length === 0 ? "Создайте новый проект или откройте существующий" : "Выберите проект, чтобы продолжить работу")}</span></div>
            </div>
        </section>
        {pendingAction && <SaveChangesConfirmation ref={confirmation} busy={busy} error={error} onCancel={() => setPendingAction(null)} onDiscard={() => void resolvePending(false)} onSave={() => void resolvePending(true)} />}
    </div>, document.body);
}
