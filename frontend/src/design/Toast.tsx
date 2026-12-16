import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import { AlertCircle, AlertTriangle, Check, Info, X } from "lucide-react";
import { Button } from "./Button";
import "./toast.css";

type ToastType = "info" | "success" | "warning" | "error";
type Notice = { id: number; type: ToastType; title: string; description?: string; remaining: number; started: number; closing?: boolean };
let notices: Notice[] = [];
let sequence = 0;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach(listener => listener());
export function toast(type: ToastType, title: string, description?: string) {
    if (notices.some(item => !item.closing && item.type === type && item.title === title && item.description === description)) return;
    notices = [{ id: ++sequence, type, title, description, remaining: type === "error" || type === "warning" ? 10000 : 5000, started: Date.now() }, ...notices];
    emit();
}
function close(id: number) {
    if (!notices.some(item => item.id === id && !item.closing)) return;
    notices = notices.map(item => item.id === id ? { ...item, closing: true } : item);
    emit();
    window.setTimeout(() => { notices = notices.filter(item => item.id !== id); emit(); }, 220);
}

function ToastItem({ item, index, expanded, offset, frontHeight, ownHeight, onMeasure }: {
    item: Notice; index: number; expanded: boolean; offset: number; frontHeight: number; ownHeight: number;
    onMeasure: (id: number, height: number) => void;
}) {
    const content = useRef<HTMLDivElement>(null);
    const dragStart = useRef<number | null>(null);
    const [drag, setDrag] = useState(0);
    const [dragging, setDragging] = useState(false);
    useLayoutEffect(() => {
        const node = content.current;
        if (!node) return;
        const measure = () => onMeasure(item.id, node.offsetHeight);
        measure();
        const observer = new ResizeObserver(measure);
        observer.observe(node);
        return () => observer.disconnect();
    }, [item.id, onMeasure]);
    const Icon = { info: Info, success: Check, warning: AlertTriangle, error: AlertCircle }[item.type];
    const style = {
        "--toast-index": index,
        "--toast-offset": `${expanded ? offset : Math.min(index, 2) * 12}px`,
        "--toast-scale": expanded ? 1 : Math.max(0.9, 1 - index * 0.05),
        "--toast-stack-height": `${expanded ? ownHeight : frontHeight}px`,
        "--toast-delay": `${Math.min(index, 3) * 30}ms`,
        "--toast-drag": `${drag}px`,
    } as CSSProperties;
    return <div className={`toast toast--${item.type}${item.closing ? " is-closing" : ""}${dragging ? " is-dragging" : ""}`} style={style} role={item.type === "error" || item.type === "warning" ? "alert" : "status"}
        onPointerDown={event => {
            if (event.button !== 0 || (event.target as Element).closest("button")) return;
            dragStart.current = event.clientY;
            event.currentTarget.setPointerCapture(event.pointerId);
            setDragging(true);
        }}
        onPointerMove={event => {
            if (dragStart.current === null) return;
            const distance = event.clientY - dragStart.current;
            setDrag(distance < 0 ? Math.max(-32, distance * 0.25) : distance);
        }}
        onPointerUp={event => {
            if (dragStart.current === null) return;
            const distance = event.clientY - dragStart.current;
            dragStart.current = null;
            setDragging(false);
            if (distance > Math.min(80, ownHeight * 0.5)) close(item.id);
            setDrag(0);
        }}
        onPointerCancel={() => { dragStart.current = null; setDragging(false); setDrag(0); }}
    >
        <div className="toast-content" ref={content}>
            <Icon className="toast-icon" size={20} aria-hidden="true" />
            <div className="toast-copy"><strong>{item.title}</strong>{item.description && <div className="toast-description">{item.description}</div>}</div>
            <Button variant="ghost" className="toast-close" aria-label="Закрыть уведомление" onClick={() => close(item.id)}><X size={18} aria-hidden="true" /></Button>
        </div>
    </div>;
}

export function Toaster() {
    const [items, setItems] = useState(notices);
    const [expanded, setExpanded] = useState(false);
    const [heights, setHeights] = useState<Record<number, number>>({});
    const measureRef = useRef((id: number, height: number) => {
        setHeights(current => Math.abs((current[id] ?? 0) - height) < 0.5 ? current : { ...current, [id]: height });
    });
    useEffect(() => { const listener = () => setItems([...notices]); listeners.add(listener); listener(); return () => { listeners.delete(listener); }; }, []);
    useEffect(() => {
        const active = items.filter(item => !item.closing);
        if (!active.length) return;
        const delay = Math.max(0, Math.min(...active.map(item => item.remaining - (Date.now() - item.started))));
        const timer = window.setTimeout(() => { const now = Date.now(); active.filter(item => item.remaining <= now - item.started).forEach(item => close(item.id)); }, delay);
        return () => window.clearTimeout(timer);
    }, [items]);
    if (!items.length) return null;
    const frontHeight = heights[items[0].id] ?? 60;
    let offset = 0;
    const positions = items.map(item => { const current = offset; offset += (heights[item.id] ?? frontHeight) + 12; return current; });
    const viewportHeight = expanded ? offset - 12 : frontHeight + Math.min(items.length - 1, 2) * 12;
    return <div className={`toast-viewport${expanded ? " is-expanded" : ""}`} style={{ height: viewportHeight }} onMouseEnter={() => setExpanded(true)} onMouseLeave={() => setExpanded(false)} onFocus={() => setExpanded(true)} onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setExpanded(false); }} aria-label="Уведомления">
        {items.map((item, index) => <ToastItem key={item.id} item={item} index={index} expanded={expanded} offset={positions[index]} frontHeight={frontHeight} ownHeight={heights[item.id] ?? frontHeight} onMeasure={measureRef.current} />)}
    </div>;
}
