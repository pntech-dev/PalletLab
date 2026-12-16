import { useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { Button } from "./Button";
import { MessageBox } from "./MessageBox";

type Props = {
    category: "cache" | "logs";
    onClose: () => void;
    onConfirm: () => Promise<boolean>;
};

export function StorageClearDialog({ category, onClose, onConfirm }: Props) {
    const dialog = useRef<HTMLElement>(null);
    const closeRef = useRef(onClose);
    closeRef.current = onClose;
    const busyRef = useRef(false);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState(false);
    const isCache = category === "cache";

    useEffect(() => {
        const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
        dialog.current?.focus();
        const onKey = (event: KeyboardEvent) => {
            if (event.key === "Escape") {
                event.preventDefault();
                event.stopImmediatePropagation();
                if (!busyRef.current) closeRef.current();
                return;
            }
            if (event.key !== "Tab" || !dialog.current) return;
            const buttons = Array.from(dialog.current.querySelectorAll<HTMLButtonElement>("button:not(:disabled)"));
            const first = buttons[0], last = buttons[buttons.length - 1];
            if (event.shiftKey && (document.activeElement === first || document.activeElement === dialog.current)) {
                event.preventDefault();
                last?.focus();
            } else if (!event.shiftKey && document.activeElement === last) {
                event.preventDefault();
                first?.focus();
            }
        };
        window.addEventListener("keydown", onKey, true);
        return () => {
            window.removeEventListener("keydown", onKey, true);
            window.requestAnimationFrame(() => { if (previous?.isConnected) previous.focus(); });
        };
    }, []);

    async function confirm() {
        if (busyRef.current) return;
        busyRef.current = true;
        setBusy(true);
        setError(false);
        try {
            if (await onConfirm()) { onClose(); return; }
        } catch {
            // Keep the dialog open so that the user can retry or cancel.
        }
        busyRef.current = false;
        setBusy(false);
        setError(true);
    }

    return (
        <div className="modal-backdrop contact-error-backdrop" role="presentation">
            <section ref={dialog} tabIndex={-1} className="modal reset-modal" role="alertdialog" aria-modal="true" aria-labelledby="storage-clear-title" aria-describedby="storage-clear-description">
                <header className="reset-header">
                    <h2 id="storage-clear-title">{isCache ? "Очистить кеш приложения?" : "Очистить лог-файлы?"}</h2>
                    <Button variant="ghost" aria-label="Закрыть" disabled={busy} onClick={onClose}><X size={16} aria-hidden="true" /></Button>
                </header>
                <p id="storage-clear-description">{isCache ? "Все сохранённые кеш-файлы будут безвозвратно удалены." : "Все сохранённые журналы событий и ошибок будут удалены."}</p>
                <MessageBox variant="warning" title="Удалённые файлы вернуть нельзя" text={isCache ? "Ваши проекты и построенные в них поддоны останутся. Кеш импортированных 3D-моделей будет создан заново при следующем открытии, если исходные файлы доступны." : "Очистка не повлияет на проекты и настройки, но история сбоев для диагностики и отправки в поддержку не сохранится."} />
                {error && <p className="error" role="alert">Не удалось удалить некоторые файлы. Попробуйте ещё раз.</p>}
                <footer className="modal-actions">
                    <Button variant="secondary" disabled={busy} onClick={onClose}>Отменить</Button>
                    <Button variant="danger" disabled={busy} onClick={() => void confirm()}>{busy ? "Очистка…" : "Очистить"}</Button>
                </footer>
            </section>
        </div>
    );
}
