const TRIGGER_SELECTOR = "button:not(:disabled), .layer-drag-handle";
const ANIMATING_CLASS = "is-icon-animating";

function isCssAnimation(animation: Animation): animation is CSSAnimation {
    return typeof CSSAnimation !== "undefined"
        ? animation instanceof CSSAnimation
        : "animationName" in animation;
}

/**
 * Keeps hover-triggered CSS keyframe icon animations running to completion
 * even if the pointer leaves the button before the animation finishes.
 */
export function installIconHoverAnimations(): () => void {
    const activeFrames = new WeakMap<HTMLElement, number>();

    const onPointerOver = (event: PointerEvent) => {
        if (event.pointerType === "touch") return;
        const target = event.target;
        if (!(target instanceof Element)) return;
        const trigger = target.closest<HTMLElement>(TRIGGER_SELECTOR);
        if (!trigger) return;
        if (
            event.relatedTarget instanceof Node &&
            trigger.contains(event.relatedTarget)
        ) {
            return;
        }
        if (trigger.classList.contains(ANIMATING_CLASS)) return;

        trigger.classList.add(ANIMATING_CLASS);
        const frameId = window.requestAnimationFrame(() => {
            activeFrames.delete(trigger);
            const animations =
                typeof trigger.getAnimations === "function"
                    ? trigger
                          .getAnimations({ subtree: true })
                          .filter(isCssAnimation)
                    : [];
            if (animations.length === 0) {
                trigger.classList.remove(ANIMATING_CLASS);
                return;
            }
            void Promise.allSettled(
                animations.map((animation) => animation.finished),
            ).then(() => {
                trigger.classList.remove(ANIMATING_CLASS);
            });
        });
        activeFrames.set(trigger, frameId);
    };

    document.addEventListener("pointerover", onPointerOver, true);
    return () => {
        document.removeEventListener("pointerover", onPointerOver, true);
    };
}
