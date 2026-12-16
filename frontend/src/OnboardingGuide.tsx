import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { MoveLeft, MoveRight, X } from "lucide-react";
import { Button } from "./design/Button";
import "./onboarding.css";

const steps = [
    { target: '[data-guide="viewport"]', title: "Ваш поддон в 3D", text: "Здесь отображается конструкция поддона. При изменении параметров модель пересчитывается автоматически." },
    { target: '.layer-card.is-expanded .layer-card-header', title: "Слои поддона", text: "Поддон состоит из слоёв. Выберите слой в редакторе, чтобы настроить его брусья." },
    { target: '[data-guide="layer-settings"]', title: "Параметры слоя", text: "Задайте направление и сечение брусьев, расстояния между опорами и до краёв объекта. Все размеры указаны в миллиметрах." },
    { target: '[data-guide="layers-toolbar"], .layer-add-button', title: "Управление слоями", text: "Добавляйте, копируйте и удаляйте слои. Менять их порядок можно перетаскиванием." },
    { target: '[data-guide="margins"]', title: "Отступы и габариты", text: "Укажите отступы от объекта до краёв поддона. Ниже можно выбрать правило округления его габаритов." },
    { target: '[aria-label="Инструменты области просмотра"]', title: "Редактирование в 3D", text: "Добавляйте и удаляйте брусья, меняйте их сечение и расстояния между опорами. Кнопки отмены и повтора помогут исправить действие." },
    { target: '[data-guide="import"]', title: "Построение по модели", text: "Загрузите STEP-модель оборудования и выберите нижнюю грань опоры, чтобы построить поддон по модели." },
    { target: '[data-guide="project-actions"]', title: "Сохранение и экспорт", text: "Сохраните проект, чтобы вернуться к нему позже. Через «Экспорт» можно создать модели и чертежи для SolidWorks или КОМПАС-3D." },
] as const;

const importSteps = [
    { target: '[data-guide="viewport"]', title: "Ваш поддон в 3D", text: "Нажмите на плоскую нижнюю грань опоры оборудования. Грань под курсором подсвечивается; по ней программа определит положение поддона." },
    { target: '[data-guide="viewport"]', title: "Слои поддона", text: "Поддон построен по найденным опорам в плоскости выбранной грани. Проверьте расположение опор и конструкцию в 3D." },
    { target: '[data-guide="layers-toolbar"]', title: "Параметры слоя", text: "Измените сечение брусьев, отступы и округление в редакторе. Поддон перестроится с учётом найденных опор." },
] as const;

type Rect = { left: number; top: number; width: number; height: number };

export function OnboardingGuide({ onClose, onComplete, variant = "general", initialIndex = 0, onSelectSupport }: { onClose: () => void; onComplete: () => Promise<boolean>; variant?: "general" | "import"; initialIndex?: number; onSelectSupport?: () => void }) {
    const [index, setIndex] = useState(initialIndex);
    const [completing, setCompleting] = useState(false);
    const [completionError, setCompletionError] = useState(false);
    const [rect, setRect] = useState<Rect | null>(null);
    const [cardHeight, setCardHeight] = useState(260);
    const cardRef = useRef<HTMLElement>(null);
    const currentSteps = variant === "import" ? importSteps : steps;
    const step = currentSteps[index];

    useLayoutEffect(() => {
        const editor = document.querySelector<HTMLElement>(".directions");
        if (!editor) return;
        const scrollTop = editor.scrollTop;
        const scrollLeft = editor.scrollLeft;
        return () => { editor.scrollTop = scrollTop; editor.scrollLeft = scrollLeft; };
    }, []);

    useLayoutEffect(() => {
        const targets = Array.from(document.querySelectorAll<HTMLElement>(step.target));
        const target = targets[0];
        const scroll = target?.closest<HTMLElement>(".directions");
        if (target && scroll) {
            // Bring the whole group into view, including the add-layer button.
            const clip = scroll.getBoundingClientRect();
            const bounds = targets.map(item => item.getBoundingClientRect());
            const top = Math.min(...bounds.map(item => item.top)) - 6;
            const bottom = Math.max(...bounds.map(item => item.bottom)) + 6;
            if (top < clip.top || bottom - top > clip.height) scroll.scrollTop += top - clip.top;
            else if (bottom > clip.bottom) scroll.scrollTop += bottom - clip.bottom;
        } else {
            target?.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "instant" });
        }
        const measure = () => {
            const elements = Array.from(document.querySelectorAll<HTMLElement>(step.target));
            const element = elements[0];
            if (!element) { setRect(null); return; }
            const bounds = elements.map(item => item.getBoundingClientRect());
            const clip = element.closest<HTMLElement>(".directions")?.getBoundingClientRect();
            const left = Math.max(0, Math.min(...bounds.map(item => item.left)) - 6, clip?.left ?? 0);
            const top = Math.max(0, Math.min(...bounds.map(item => item.top)) - 6, clip?.top ?? 0);
            // The editor floats above the viewport; exclude it from the first step.
            const editor = index === 0 ? document.querySelector<HTMLElement>(".editor-panel") : null;
            const editorLeft = editor?.getBoundingClientRect().left ?? window.innerWidth;
            const right = Math.min(window.innerWidth, Math.max(...bounds.map(item => item.right)) + 6, clip?.right ?? window.innerWidth, editorLeft - (editor ? 6 : 0));
            const bottom = Math.min(window.innerHeight, Math.max(...bounds.map(item => item.bottom)) + 6, clip?.bottom ?? window.innerHeight);
            const next = { left, top, width: Math.max(0, right - left), height: Math.max(0, bottom - top) };
            setRect(current => current && (Object.keys(next) as (keyof Rect)[]).every(key => Math.abs(current[key] - next[key]) < 0.5) ? current : next);
        };
        measure();
        const observer = new ResizeObserver(measure);
        targets.forEach(item => observer.observe(item));
        const editor = index === 0 ? document.querySelector<HTMLElement>(".editor-panel") : null;
        if (editor) observer.observe(editor);
        const mutation = new MutationObserver(measure);
        const workspace = document.querySelector(".workspace");
        if (workspace) mutation.observe(workspace, { childList: true, subtree: true });
        window.addEventListener("resize", measure);
        window.addEventListener("scroll", measure, true);
        return () => { observer.disconnect(); mutation.disconnect(); window.removeEventListener("resize", measure); window.removeEventListener("scroll", measure, true); };
    }, [index, step]);

    useLayoutEffect(() => {
        const card = cardRef.current;
        if (!card) return;
        const measureCard = () => setCardHeight(card.offsetHeight);
        measureCard();
        const observer = new ResizeObserver(measureCard);
        observer.observe(card);
        return () => observer.disconnect();
    }, []);

    useEffect(() => {
        cardRef.current?.querySelector<HTMLButtonElement>(".guide-next")?.focus({ preventScroll: true });
        const onKey = (event: KeyboardEvent) => {
            if (event.key === "Escape") { event.preventDefault(); event.stopImmediatePropagation(); if (!completing) void finishGuide(); return; }
            if (event.key === "Tab") {
                const buttons = Array.from(cardRef.current?.querySelectorAll<HTMLButtonElement>("button:not(:disabled)") ?? []);
                const current = buttons.indexOf(document.activeElement as HTMLButtonElement);
                if (buttons.length) { event.preventDefault(); buttons[(current + (event.shiftKey ? -1 : 1) + buttons.length) % buttons.length].focus(); }
            }
            event.stopImmediatePropagation();
        };
        window.addEventListener("keydown", onKey, true);
        return () => window.removeEventListener("keydown", onKey, true);
    }, [index, onClose, onComplete, completing]);

    async function finishGuide() {
        if (completing) return;
        setCompleting(true);
        setCompletionError(false);
        try {
            if (await onComplete()) { onClose(); return; }
        } catch {
            // Keep the guide open so the user can retry saving completion.
        }
        setCompletionError(true);
        setCompleting(false);
    }

    const cardWidth = Math.min(variant === "import" ? 415 : 383, window.innerWidth - 32);
    const gap = 18;
    let left = (window.innerWidth - cardWidth) / 2;
    let top = (window.innerHeight - cardHeight) / 2;
    if (rect && rect.width && rect.height) {
        if (rect.left + rect.width + gap + cardWidth <= window.innerWidth - 16) { left = rect.left + rect.width + gap; top = index === 0 ? rect.top + (rect.height - cardHeight) / 2 : rect.top; }
        else if (rect.left - gap - cardWidth >= 16) { left = rect.left - gap - cardWidth; top = rect.top; }
        else if (rect.top + rect.height + gap + cardHeight <= window.innerHeight - 16) { left = rect.left; top = rect.top + rect.height + gap; }
        else if (rect.top - gap - cardHeight >= 16) { left = rect.left; top = rect.top - gap - cardHeight; }
        else { left = rect.left + (rect.width - cardWidth) / 2; top = rect.top + rect.height - cardHeight - 20; }
    }
    left = Math.max(16, Math.min(left, window.innerWidth - cardWidth - 16));
    top = Math.max(16, Math.min(top, window.innerHeight - cardHeight - 16));

    return createPortal(
        <div className="guide-overlay">
            {rect && rect.width > 0 && rect.height > 0 ? <div className="guide-spotlight" style={rect} /> : <div className="guide-backdrop" />}
            <section ref={cardRef} className="guide-card" role="dialog" aria-modal="true" aria-labelledby="guide-title" aria-describedby="guide-description" style={{ left, top, width: cardWidth }}>
                <div className="guide-header">
                    <span className="guide-label">{variant === "import" ? "Построение по модели" : "Знакомство с Pallet Lab"}</span>
                    <Button variant="ghost" className="guide-close" onClick={() => void finishGuide()} disabled={completing} aria-label="Пропустить гайд"><X size={16} aria-hidden="true" /></Button>
                </div>
                <div className="guide-copy"><h2 id="guide-title">{step.title}</h2><p id="guide-description">{step.text}</p></div>
                <div className="guide-progress" role="progressbar" aria-label="Прогресс обучения" aria-valuemin={1} aria-valuemax={currentSteps.length} aria-valuenow={index + 1}>
                    <div className="guide-progress-track"><span style={{ width: `${((index + 1) / currentSteps.length) * 100}%` }} /></div>
                    <span className="guide-counter">{index + 1} / {currentSteps.length}</span>
                </div>
                {completionError && <p className="guide-error" role="alert">Не удалось сохранить статус обучения. Попробуйте ещё раз.</p>}
                <div className="guide-footer">
                    <Button variant="ghost" onClick={() => void finishGuide()} disabled={completing}>Пропустить</Button>
                    <div className="guide-navigation">
                        <Button variant="secondary" disabled={completing || index === 0} onClick={() => { setCompletionError(false); setIndex(value => value - 1); }}><MoveLeft size={16} aria-hidden="true" /> Назад</Button>
                        <Button className="guide-next" variant="primary" disabled={completing} onClick={() => index === currentSteps.length - 1 ? void finishGuide() : variant === "import" && index === 0 && initialIndex === 0 && onSelectSupport ? onSelectSupport() : setIndex(value => value + 1)}>{completing ? "Сохранение…" : index === currentSteps.length - 1 ? "Завершить" : variant === "import" && index === 0 && initialIndex === 0 ? "Выбрать грань" : "Далее"}{index < currentSteps.length - 1 && <MoveRight size={16} aria-hidden="true" />}</Button>
                    </div>
                </div>
            </section>
        </div>, document.body,
    );
}
