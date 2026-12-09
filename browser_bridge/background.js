const BRIDGE_URL = "http://127.0.0.1:38471/state";
const runtimeApi = typeof browser !== "undefined" ? browser.runtime : chrome.runtime;

async function postMediaState(payload) {
  try {
    const response = await fetch(BRIDGE_URL, {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify(payload)
    });

    if (!response.ok) {
      return { ok: false, commands: [] };
    }

    const data = await response.json();
    return {
      ok: Boolean(data && data.ok),
      commands: Array.isArray(data && data.commands) ? data.commands : []
    };
  } catch (_err) {
    // Fail quietly when Nochi is not running or unreachable.
    return { ok: false, commands: [] };
  }
}

runtimeApi.onMessage.addListener((msg, _sender, sendResponse) => {
  if (!msg || msg.type !== "NOCHI_PUSH_STATE") {
    return false;
  }

  postMediaState(msg.payload).then(sendResponse);
  return true;
});
