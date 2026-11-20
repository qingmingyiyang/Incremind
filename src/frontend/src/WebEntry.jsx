import { lazy, Suspense, useEffect, useState } from "react";
import { AppRouter } from "./AppRouter";
import { DeviceGate } from './features/settings/DeviceGate';
import { CaptureEntry } from './features/capture/CaptureEntry';
const PetApp = lazy(() => import("./App").then((module) => ({ default: module.App })));

function readSurface() {
  const params = new URLSearchParams(window.location.hash.slice(1));
  return params.get('view') === 'rebuild-pet' ? 'pet' : params.has('capture') || params.has('capture-error') ? 'capture' : 'main';
}
export function WebEntry() {
  const [petSurface] = useState(() => readSurface() === 'pet');
  const [surface, setSurface] = useState(readSurface);
  useEffect(() => {
    // 桌面窗口的初始身份固定，手机分享仍可在主窗口内进出。
    if (petSurface) return undefined;
    const changed = () => {
      const next = readSurface();
      if (next !== 'pet') setSurface(next);
    };
    window.addEventListener('hashchange', changed);
    return () => window.removeEventListener('hashchange', changed);
  }, [petSurface]);
  return surface === "pet"
    ? <Suspense fallback={null}><PetApp initialSurface="pet" /></Suspense>
    : <DeviceGate>{surface === 'capture' ? <CaptureEntry /> : <AppRouter />}</DeviceGate>;
}
