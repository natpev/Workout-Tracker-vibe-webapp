// SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
// Replace only the preview for the latest selection. Never submit a stale exercise.
"use strict";
(() => {
  const select = document.getElementById("ego-exercise");
  const form = document.getElementById("ego-select-form");
  const button = document.getElementById("ego-select-button");
  const preview = document.getElementById("ego-preview");
  let sequence = 0;

  async function loadPreview() {
    const current = ++sequence;
    const value = select.value;
    button.disabled = true;
    preview.replaceChildren();
    history.replaceState(null, "", location.pathname);
    if (!value) return;

    preview.textContent = "Loading exercise…";
    try {
      const url = new URL(location.href);
      url.searchParams.set("exercise", value);
      const response = await fetch(url, {credentials: "same-origin"});
      if (!response.ok) throw new Error();
      const page = new DOMParser().parseFromString(await response.text(), "text/html");
      if (current !== sequence) return;
      preview.replaceChildren(...page.getElementById("ego-preview").childNodes);
      form.action = form.dataset.recordBase + encodeURIComponent(value);
      button.disabled = false;
      history.replaceState(null, "", url);
    } catch {
      if (current !== sequence) return;
      const retry = document.createElement("button");
      retry.type = "button";
      retry.textContent = "Retry";
      retry.addEventListener("click", loadPreview, {once: true});
      preview.replaceChildren("Could not load the exercise. ", retry);
    }
  }

  select.addEventListener("change", loadPreview);
  form.addEventListener("submit", () => { button.disabled = true; });
  window.addEventListener("pageshow", event => {
    if (event.persisted) loadPreview();
  });
})();
