/**
 * Простые события смены: любой экран может попросить открыть модалку смены
 * (кнопка «Открыть смену» в сообщении «Смена не открыта»).
 */
type Listener = () => void;

let listeners: Listener[] = [];

export function onOpenShiftRequest(fn: Listener): () => void {
  listeners.push(fn);
  return () => {
    listeners = listeners.filter((l) => l !== fn);
  };
}

export function requestOpenShift() {
  listeners.forEach((fn) => {
    try {
      fn();
    } catch {
      // игнорируем
    }
  });
}
