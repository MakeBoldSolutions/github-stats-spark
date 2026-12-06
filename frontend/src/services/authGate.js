// On the self-hosted stack generated data (/data/, /output/) needs sign-in.
// A 401 from one of those paths sends the browser to the administrator
// sign-in, drops any offline copy of the data, and reloads the dashboard once
// sign-in succeeds. Static hosts (GitHub Pages) never answer 401, so this does
// nothing there.

import { hashForSection } from "@/config/sections";
import { offlineStorage } from "@/services/offlineStorage";

const RETURN_KEY = "spark-signin-return";

export function isProtectedDataUrl(input, origin) {
  const raw = typeof input === "string" ? input : input?.url || "";
  try {
    const url = new URL(raw, origin);
    if (url.origin !== origin) return false;
    return /^\/(data|output)\//.test(url.pathname);
  } catch {
    return false;
  }
}

export function sendToSignIn(win = window) {
  try {
    win.sessionStorage.setItem(RETURN_KEY, "1");
  } catch {
    // Storage unavailable: sign-in still works, the page just does not reload.
  }
  offlineStorage.clear().catch(() => {});
  const hash = `#${hashForSection("admin")}`;
  if (win.location.hash !== hash) win.location.hash = hash;
}

/** Wrap fetch so a 401 from generated data leads to sign-in. */
export function installSignInRedirect(win = window) {
  const original = win.fetch.bind(win);
  let redirected = false;
  win.fetch = async (input, init) => {
    const response = await original(input, init);
    if (
      response.status === 401 &&
      !redirected &&
      isProtectedDataUrl(input, win.location.origin)
    ) {
      redirected = true;
      sendToSignIn(win);
    }
    return response;
  };
  return () => {
    win.fetch = original;
  };
}

/** After sign-in: reload the dashboard if a 401 sent the browser here. */
export function resumeAfterSignIn(win = window) {
  let pending;
  try {
    pending = win.sessionStorage.getItem(RETURN_KEY) === "1";
    win.sessionStorage.removeItem(RETURN_KEY);
  } catch {
    return false;
  }
  if (!pending) return false;
  win.location.hash = "";
  win.location.reload();
  return true;
}

/** After sign-out: no copy of the data stays in this browser's offline store. */
export function forgetDataAfterSignOut() {
  return offlineStorage.clear().catch(() => {});
}
