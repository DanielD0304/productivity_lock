const element = id => document.getElementById(id);
const connection = element("connection");
const standalone = navigator.standalone || matchMedia("(display-mode: standalone)").matches;

function showState(state, title, description) {
  connection.dataset.state = state;
  element("state").textContent = title;
  element("message").textContent = description;
  element("retry").hidden = state === "checking" || state === "ready";
  element("open").hidden = state !== "ready";
}

async function checkConnection() {
  showState("checking", "Verbindung wird geprüft …", "Lass Tailscale eingeschaltet und den PC wach.");
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 8000);
  try {
    // This small dashboard asset requires a session and reads no personal data.
    const response = await fetch("/shell.js", {
      credentials: "same-origin", cache: "no-store", redirect: "error", signal: controller.signal,
    });
    if (response.status === 403) {
      showState("cookie", "PC erreicht, Kopplung fehlt", "Öffne den QR-Code erneut in einem normalen Tab. Erlaube Cookies für Prod Lock.");
    } else if (!response.ok || !response.headers.get("Content-Type")?.includes("javascript")) {
      showState("server", "Dashboard nicht verfügbar", "Prüfe, ob Prod Lock auf deinem PC läuft, und versuche es erneut.");
    } else if (standalone) {
      location.replace("/");
    } else {
      showState("ready", "Mit dem PC verbunden", "Dieses Gerät kann jetzt auf dein Dashboard zugreifen.");
    }
  } catch {
    showState("offline", "PC nicht erreichbar", "Ist der PC wach und Tailscale auf beiden Geräten verbunden?");
  } finally {
    clearTimeout(timeout);
  }
}

// The phone server uses HTTP inside Tailscale. Clipboard API may be unavailable.
function copyAddress(button, address, success) {
  const feedback = button.nextElementSibling;
  const field = document.createElement("input");
  field.type = "text";
  field.readOnly = true;
  field.value = address;
  field.setAttribute("aria-label", "Adresse zum Kopieren");
  feedback.replaceChildren(field);
  field.focus({ preventScroll: true });
  field.select();
  field.setSelectionRange(0, address.length);
  let copied = false;
  try { copied = document.execCommand("copy"); } catch { /* Manual copy below. */ }
  if (copied) {
    feedback.textContent = success;
    button.focus({ preventScroll: true });
  } else {
    feedback.append("Gedrückt halten und „Kopieren“ wählen.");
    field.addEventListener("blur", () => feedback.replaceChildren(), { once: true });
  }
}

element("copy-profile").addEventListener("click", event => {
  copyAddress(event.currentTarget, element("profile").href, "Kopiert. Jetzt in Safari einfügen.");
});
element("copy-status").addEventListener("click", event => {
  const status = new URL("/status", location.origin);
  const credential = new URLSearchParams(location.search).get("token");
  if (!credential) {
    event.currentTarget.nextElementSibling.textContent = "Öffne die Einrichtung über den QR-Code.";
    return;
  }
  status.searchParams.set("token", credential);
  copyAddress(event.currentTarget, status.href, "Kopiert. Nur in Kurzbefehle einfügen.");
});
element("retry").addEventListener("click", checkConnection);
checkConnection();
