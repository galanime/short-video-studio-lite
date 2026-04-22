import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, ArrowRight, BookOpen, Sparkles, X } from "lucide-react";

export type TourStep = {
  id: string;
  title: string;
  description: string;
  detail: string;
  target?: string;
  placement?: "center" | "left" | "right" | "bottom";
};

type OnboardingOverlayProps = {
  open: boolean;
  steps: TourStep[];
  currentIndex: number;
  onClose: () => void;
  onNext: () => void;
  onPrev: () => void;
  onComplete: () => void;
};

type Rect = {
  top: number;
  left: number;
  width: number;
  height: number;
};

export function OnboardingOverlay(props: OnboardingOverlayProps) {
  const step = props.steps[props.currentIndex];
  const [targetRect, setTargetRect] = useState<Rect | null>(null);

  useEffect(() => {
    if (!props.open || !step?.target) {
      setTargetRect(null);
      return;
    }

    const updateRect = () => {
      const element = document.querySelector<HTMLElement>(`[data-tour="${step.target}"]`);
      if (!element) {
        setTargetRect(null);
        return;
      }
      const rect = element.getBoundingClientRect();
      setTargetRect({
        top: rect.top,
        left: rect.left,
        width: rect.width,
        height: rect.height,
      });
    };

    updateRect();
    window.addEventListener("resize", updateRect);
    window.addEventListener("scroll", updateRect, true);
    return () => {
      window.removeEventListener("resize", updateRect);
      window.removeEventListener("scroll", updateRect, true);
    };
  }, [props.open, step?.target]);

  const cardStyle = useMemo(() => {
    if (!targetRect || !step?.target || step.placement === "center") {
      return {
        top: "50%",
        left: "50%",
        transform: "translate(-50%, -50%)",
      };
    }

    const maxWidth = 380;
    const viewportWidth = window.innerWidth;
    const viewportHeight = window.innerHeight;
    const gap = 24;

    if (step.placement === "left") {
      return {
        top: `${Math.max(24, targetRect.top)}px`,
        left: `${Math.max(24, targetRect.left - maxWidth - gap)}px`,
      };
    }

    if (step.placement === "bottom") {
      return {
        top: `${Math.min(viewportHeight - 260, targetRect.top + targetRect.height + gap)}px`,
        left: `${Math.min(viewportWidth - maxWidth - 24, Math.max(24, targetRect.left))}px`,
      };
    }

    return {
      top: `${Math.max(24, targetRect.top)}px`,
      left: `${Math.min(viewportWidth - maxWidth - 24, targetRect.left + targetRect.width + gap)}px`,
    };
  }, [step, targetRect]);

  if (!props.open || !step) {
    return null;
  }

  return (
    <div className="tour-root">
      <div className="tour-backdrop" />
      {targetRect ? (
        <div
          className="tour-highlight"
          style={{
            top: `${targetRect.top - 12}px`,
            left: `${targetRect.left - 12}px`,
            width: `${targetRect.width + 24}px`,
            height: `${targetRect.height + 24}px`,
          }}
        />
      ) : null}
      <div className="tour-card" style={cardStyle}>
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="rounded-2xl bg-accent-500/20 p-2 text-accent-300">
              <BookOpen size={18} />
            </div>
            <div>
              <p className="text-xs uppercase tracking-[0.22em] text-accent-300">首次使用引导</p>
              <h3 className="mt-1 text-xl font-semibold text-white">{step.title}</h3>
            </div>
          </div>
          <button className="tour-close" onClick={props.onClose}>
            <X size={16} />
          </button>
        </div>

        <p className="mt-5 text-sm leading-7 text-zinc-200">{step.description}</p>
        <div className="mt-4 rounded-3xl border border-zinc-800 bg-zinc-950/70 p-4 text-sm leading-7 text-zinc-400">
          {step.detail}
        </div>

        <div className="mt-5 flex items-center gap-2">
          {props.steps.map((item, index) => (
            <span key={item.id} className={`tour-dot ${index === props.currentIndex ? "tour-dot-active" : ""}`} />
          ))}
        </div>

        <div className="mt-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs uppercase tracking-[0.2em] text-zinc-500">
            <Sparkles size={14} />
            第 {props.currentIndex + 1} / {props.steps.length} 步
          </div>
          <div className="flex flex-wrap gap-3">
            <button className="studio-secondary" onClick={props.onPrev} disabled={props.currentIndex === 0}>
              <ArrowLeft size={14} />
              上一步
            </button>
            {props.currentIndex < props.steps.length - 1 ? (
              <button className="studio-primary" onClick={props.onNext}>
                下一步
                <ArrowRight size={14} />
              </button>
            ) : (
              <button className="studio-primary" onClick={props.onComplete}>
                开始使用
                <ArrowRight size={14} />
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
