/**
 * Progressive enhancement: facet buttons append phrases into #chat-text.
 * Without this module, buttons are type=button and do not submit.
 */

const SEPARATOR = "; ";

function appendPhrase(textarea, phrase) {
  const current = textarea.value.trimEnd();
  if (!phrase) {
    return;
  }
  if (!current) {
    textarea.value = phrase;
    return;
  }
  const parts = current.split(SEPARATOR).map((p) => p.trim()).filter(Boolean);
  if (parts.length && parts[parts.length - 1] === phrase) {
    return;
  }
  textarea.value = `${current}${SEPARATOR}${phrase}`;
}

function initClarifyCompose() {
  const root = document.querySelector("[data-clarify-compose]");
  const textarea = document.getElementById("chat-text");
  if (!root || !textarea) {
    return;
  }
  root.addEventListener("click", (event) => {
    const target = event.target;
    if (!(target instanceof HTMLElement)) {
      return;
    }
    const button = target.closest("[data-append]");
    if (!(button instanceof HTMLElement) || !root.contains(button)) {
      return;
    }
    const phrase = button.getAttribute("data-append");
    if (!phrase) {
      return;
    }
    appendPhrase(textarea, phrase);
    textarea.focus();
  });
}

initClarifyCompose();
