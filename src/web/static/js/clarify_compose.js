/**
 * Progressive enhancement: facet buttons ([data-append]) and filter-chip cancel
 * buttons ([data-remove-phrase]) append phrases into #chat-text instead of submitting.
 * Without this module the buttons are submit buttons of a POST form and send
 * their value as a turn (noscript fallback).
 */

const SEPARATOR = "; ";
const ROOT_SELECTOR = "[data-clarify-compose], [data-filters-compose]";
const BUTTON_SELECTOR = "[data-append], [data-remove-phrase]";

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

function bindRoot(root, textarea) {
  root.addEventListener("click", (event) => {
    const target = event.target;
    if (!(target instanceof Element)) {
      return;
    }
    const button = target.closest(BUTTON_SELECTOR);
    if (!(button instanceof HTMLElement) || !root.contains(button)) {
      return;
    }
    event.preventDefault();
    const phrase = button.getAttribute("data-append") ?? button.getAttribute("data-remove-phrase");
    if (!phrase) {
      return;
    }
    appendPhrase(textarea, phrase);
    textarea.focus();
  });
}

function initClarifyCompose() {
  const textarea = document.getElementById("chat-text");
  if (!(textarea instanceof HTMLTextAreaElement)) {
    return;
  }
  document.querySelectorAll(ROOT_SELECTOR).forEach((root) => bindRoot(root, textarea));
}

initClarifyCompose();
