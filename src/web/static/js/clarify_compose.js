/**
 * Progressive enhancement: facet buttons ([data-append]) append phrases into
 * #chat-text instead of submitting. Without this module the buttons are submit
 * buttons of a POST form and send their value as a turn (noscript fallback).
 *
 * Applied-filter toggles inside [data-refilter-phrase]: checking one while
 * #chat-text is empty fills it with that phrase so the required field lets the
 * form resend with the remaining filters; unchecking all clears the phrase only
 * if it is still the untouched auto-filled value. User-typed text is never
 * overwritten. Without JS the user types any text.
 */

const SEPARATOR = "; ";
const ROOT_SELECTOR = "[data-clarify-compose]";
const BUTTON_SELECTOR = "[data-append]";
const REFILTER_SELECTOR = "[data-refilter-phrase]";
const TOGGLE_SELECTOR = ".applied-filters__toggle";

// Programmatic value changes bypass the textarea maxlength; the server cuts too.
function setLimited(textarea, value) {
  const max = textarea.maxLength;
  textarea.value = max > 0 ? value.slice(0, max) : value;
}

function appendPhrase(textarea, phrase) {
  const current = textarea.value.trimEnd();
  if (!phrase) {
    return;
  }
  if (!current || current === textarea.dataset.autoPhrase) {
    delete textarea.dataset.autoPhrase;
    setLimited(textarea, phrase);
    return;
  }
  const parts = current.split(SEPARATOR).map((p) => p.trim()).filter(Boolean);
  if (parts.length && parts[parts.length - 1] === phrase) {
    return;
  }
  setLimited(textarea, `${current}${SEPARATOR}${phrase}`);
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
    const phrase = button.getAttribute("data-append");
    if (!phrase) {
      return;
    }
    appendPhrase(textarea, phrase);
    textarea.focus();
  });
}

function bindRefilter(fieldset, textarea) {
  const phrase = fieldset.getAttribute("data-refilter-phrase");
  if (!phrase) {
    return;
  }
  fieldset.addEventListener("change", (event) => {
    const target = event.target;
    if (!(target instanceof HTMLInputElement) || !target.matches(TOGGLE_SELECTOR)) {
      return;
    }
    const anyChecked = Array.from(fieldset.querySelectorAll(TOGGLE_SELECTOR)).some(
      (toggle) => toggle instanceof HTMLInputElement && toggle.checked,
    );
    if (anyChecked) {
      if (!textarea.value.trim()) {
        setLimited(textarea, phrase);
        textarea.dataset.autoPhrase = textarea.value;
      }
      return;
    }
    if (textarea.value === textarea.dataset.autoPhrase) {
      textarea.value = "";
    }
    delete textarea.dataset.autoPhrase;
  });
}

function initClarifyCompose() {
  const textarea = document.getElementById("chat-text");
  if (!(textarea instanceof HTMLTextAreaElement)) {
    return;
  }
  document.querySelectorAll(ROOT_SELECTOR).forEach((root) => bindRoot(root, textarea));
  document.querySelectorAll(REFILTER_SELECTOR).forEach((fieldset) => bindRefilter(fieldset, textarea));
}

initClarifyCompose();
