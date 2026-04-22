type ToastKind = "success" | "error" | "info";

export type ToastItem = {
  id: number;
  kind: ToastKind;
  title: string;
  message: string;
};

type ToastViewportProps = {
  items: ToastItem[];
  onDismiss: (id: number) => void;
};

export function ToastViewport(props: ToastViewportProps) {
  return (
    <div className="toast-viewport">
      {props.items.map((item) => (
        <div key={item.id} className={`toast-card toast-${item.kind}`}>
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="text-sm font-semibold text-white">{item.title}</p>
              <p className="mt-2 text-sm leading-6 text-zinc-300">{item.message}</p>
            </div>
            <button className="toast-dismiss" onClick={() => props.onDismiss(item.id)}>
              ×
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
