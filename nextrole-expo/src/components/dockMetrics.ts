// Measured height of the floating dock and whether the keyboard hides it, shared with the scroll clearance.
import { useEffect, useState, useSyncExternalStore } from 'react';
import { Keyboard } from 'react-native';

let height = 0;
const listeners = new Set<() => void>();

export function setDockHeight(next: number): void {
  if (next === height) return;
  height = next;
  listeners.forEach((listener) => listener());
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
};

export const useDockHeight = () => useSyncExternalStore(subscribe, () => height);

export function useKeyboardOpen(): boolean {
  const [open, setOpen] = useState(() => Keyboard.isVisible());
  useEffect(() => {
    const shown = Keyboard.addListener('keyboardDidShow', () => setOpen(true));
    const hidden = Keyboard.addListener('keyboardDidHide', () => setOpen(false));
    return () => {
      shown.remove();
      hidden.remove();
    };
  }, []);
  return open;
}
