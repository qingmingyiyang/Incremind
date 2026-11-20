import { isAndroidWorkbench, readDeviceCredential } from '../api/deviceTransport';

export const LATEST_ANDROID_SHELL = 6;
const LEGACY_ANDROID_SHELL = 5;
const ANDROID_FILE_SHELL = 6;
export const ANDROID_SHARE_HISTORY_SHELL = 6;

function androidShellBuild() {
  const agent = globalThis.navigator?.userAgent || '';
  const build = Number(agent.match(/(?:^|\s)IncremindShell\/([1-9]\d*)(?=\s|$)/)?.[1]);
  return Number.isSafeInteger(build) ? build : LEGACY_ANDROID_SHELL;
}

export function clientCapabilities() {
  const android = !globalThis.electronAPI?.backendBaseUrl &&
    (isAndroidWorkbench() || readDeviceCredential()?.mobile === true);
  const shell = android ? androidShellBuild() : null;
  return {
    externalAgent: !android,
    skillExport: !android,
    devicePairing: !android,
    userAdmin: !android,
    recording: !android || shell >= ANDROID_FILE_SHELL,
    download: !android || shell >= ANDROID_FILE_SHELL,
    popupLogin: !android,
    shell,
  };
}
