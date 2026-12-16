import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { MoveLeft, MoveRight, Image, X } from "lucide-react";
import { Button } from "./design/Button";
import type { ReleaseNote } from "./releaseNotes";
import "./whatsNew.css";

export function WhatsNewDialog({ version, notes, onDismiss, onShowTarget }: { version: string; notes: readonly ReleaseNote[]; onDismiss: () => Promise<boolean>; onShowTarget: (selector: string) => void }) {
    const [index, setIndex] = useState(0);
    const [saving, setSaving] = useState(false);
    const [error, setError] = useState(false);
    const dialog = useRef<HTMLElement>(null);
    const busy = useRef(false);

    async function dismiss(target?: string) {
        if (busy.current) return;
        busy.current = true;
        setSaving(true);
        setError(false);
        try {
            if (await onDismiss()) {
                if (target) onShowTarget(target);
                return;
            }
        } catch { /* Leave the dialog open for a retry. */ }
        busy.current = false;
        setSaving(false);
        setError(true);
    }

    useEffect(() => {
        dialog.current?.querySelector<HTMLButtonElement>(".whats-new-next")?.focus({ preventScroll: true });
        const keydown = (event: KeyboardEvent) => {
            if (event.key === "Escape") { event.preventDefault(); event.stopImmediatePropagation(); void dismiss(); return; }
            if (event.key === "Tab") {
                const buttons = Array.from(dialog.current?.querySelectorAll<HTMLButtonElement>("button:not(:disabled)") ?? []);
                if (buttons.length) {
                    event.preventDefault();
                    const current = buttons.indexOf(document.activeElement as HTMLButtonElement);
                    buttons[(current + (event.shiftKey ? -1 : 1) + buttons.length) % buttons.length].focus();
                }
            }
            event.stopImmediatePropagation();
        };
        window.addEventListener("keydown", keydown, true);
        return () => window.removeEventListener("keydown", keydown, true);
    }, [index, onDismiss]);

    return createPortal(<div className="whats-new-backdrop">
        <section className="whats-new-dialog" ref={dialog} role="dialog" aria-modal="true" aria-labelledby="whats-new-title" aria-describedby="whats-new-description">
            <header className="whats-new-header">
                <h2 id="whats-new-title">Что нового • Pallet Lab {version}</h2>
                <Button variant="ghost" className="whats-new-close" aria-label="Закрыть обзор" disabled={saving} onClick={() => void dismiss()}><X size={16} aria-hidden="true" /></Button>
            </header>
            <div className="whats-new-slides">
                {notes.map((note, slideIndex) => (
                    <div className={`whats-new-slide ${slideIndex === index ? "is-active" : slideIndex < index ? "is-before" : "is-after"}`} key={slideIndex} aria-hidden={slideIndex !== index} inert={slideIndex !== index}>
                        <div className="whats-new-visual">
                            {note.visual.type === "image" ? <img src={note.visual.src} alt={note.visual.alt} /> : note.visual.type === "placeholder" ? <div className="whats-new-placeholder"><Image size={24} aria-hidden="true" /><span className="sr-only">{note.visual.label}</span></div> : <div className="whats-new-placeholder"><Image size={24} aria-hidden="true" /><Button variant="secondary" disabled={saving} onClick={() => void dismiss(note.visual.type === "target" ? note.visual.selector : undefined)}>{note.visual.label}</Button></div>}
                        </div>
                        <div className="whats-new-content">
                            <div className="whats-new-content-heading"><h3>{note.title}</h3><span className="whats-new-counter">{slideIndex + 1} / {notes.length}</span></div>
                            <p id={slideIndex === index ? "whats-new-description" : undefined}>{note.description}</p>
                        </div>
                    </div>
                ))}
            </div>
            {error && <p className="whats-new-error" role="alert">Не удалось сохранить статус просмотра. Попробуйте ещё раз.</p>}
            <footer className="whats-new-footer">
                <Button variant="ghost" disabled={saving} onClick={() => void dismiss()}>Пропустить</Button>
                <div className="whats-new-navigation">
                    <Button variant="secondary" disabled={saving || index === 0} onClick={() => setIndex(value => value - 1)}><MoveLeft size={16} aria-hidden="true" /> Назад</Button>
                    <Button className="whats-new-next" variant="primary" disabled={saving} onClick={() => index === notes.length - 1 ? void dismiss() : setIndex(value => value + 1)}>{saving ? "Сохранение…" : index === notes.length - 1 ? "Завершить" : "Далее"}{index < notes.length - 1 && <MoveRight size={16} aria-hidden="true" />}</Button>
                </div>
            </footer>
        </section>
    </div>, document.body);
}
