// Benachrichtigungen auf diesem Gerät ein- und ausschalten.
const supported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const installed = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;

const decode = (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
const current = async () => (await navigator.serviceWorker.getRegistration())?.pushManager.getSubscription();

/** on, off, denied, install (iPhone: erst zum Home-Bildschirm), https oder unsupported */
export async function pushState() {
  if (!isSecureContext) return "https";
  if (ios && !installed) return "install";
  if (!supported) return "unsupported";
  if (Notification.permission === "denied") return "denied";
  return Notification.permission === "granted" && await current() ? "on" : "off";
}

const same = (buf, key) => {
  const a = new Uint8Array(buf || 0);
  return a.length === key.length && a.every((v, i) => v === key[i]);
};

async function subscribe(key, save, welcome) {
  const late = new Promise((_, no) => setTimeout(() => no(new Error("Service Worker fehlt")), 5000));
  const reg = await Promise.race([navigator.serviceWorker.ready, late]), raw = decode(key);
  let sub = await reg.pushManager.getSubscription();
  if (sub && !same(sub.options.applicationServerKey, raw)) { await sub.unsubscribe(); sub = null; } // Server neu aufgesetzt
  sub ||= await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: raw });
  const { endpoint, keys } = sub.toJSON();
  await save({ endpoint, keys, welcome });
}

/** Muss direkt aus einem Fingertipp heraus laufen, sonst fragt das iPhone nicht. */
export async function enablePush(key, save) {
  const answer = await Notification.requestPermission();
  if (answer !== "granted") throw new Error("Ohne deine Erlaubnis kann PrintChat dir nichts melden.");
  try { await subscribe(key, save, true); } catch (e) {
    if (e.status !== undefined) { await (await current())?.unsubscribe(); throw e; }
    throw new Error("Der Push-Dienst deines Browsers antwortet nicht. Bitte später noch einmal.");
  }
}

export const testPush = (key, save) => subscribe(key, save, true);

/** Nach dem Anmelden: ein vorhandenes Abo wieder mit dem Konto verbinden. */
export async function syncPush(key, save) {
  if (await pushState() === "on") await subscribe(key, save, false);
}

export async function disablePush() {
  if (supported) await (await current())?.unsubscribe();
}
