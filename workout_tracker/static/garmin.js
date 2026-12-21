// SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
// Keep native CSRF-protected POSTs. Guard only the submitted action so Disconnect
// remains available during verification. No script reads or transmits the key.
for (const form of document.querySelectorAll("form[data-garmin]")) {
  const status = form.querySelector('[role="status"]');
  const buttons = Array.from(form.elements).filter(node => node.tagName === "BUTTON");

  form.addEventListener("submit", event => {
    if (form.dataset.pending) {
      event.preventDefault();
      return;
    }
    form.dataset.pending = "true";
    // Native disabled buttons would omit the submitted action from the request.
    for (const button of buttons) button.setAttribute("aria-disabled", "true");
    status.textContent = form.dataset.garmin;
  });

  // Browsers can restore the old document when the user returns via Back.
  window.addEventListener("pageshow", () => {
    delete form.dataset.pending;
    for (const button of buttons) button.removeAttribute("aria-disabled");
    status.textContent = "";
  });
}
