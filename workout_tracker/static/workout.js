// SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
// Loaded only by workout/discard templates. Browser input -> revision-checked
// Flask POST -> SQLite commit -> acknowledged Saved/progress. Input remains in
// the page on failure; no previous performance is ever copied into a field.
"use strict";
(() => {
  const dialog = document.getElementById("discard-dialog");
  if (dialog) {
    // Explicit acknowledgment gates OK; Cancel and Escape never submit discard.
    const ack = document.getElementById("discard-ack");
    const ok = document.getElementById("discard-ok");
    ack.addEventListener("change", () => { ok.disabled = !ack.checked; });
    dialog.removeAttribute("open");
    dialog.showModal();
    dialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      window.location.assign(document.getElementById("discard-cancel").href);
    });
    return;
  }
  const form = document.getElementById("workout-form");
  if (!form) return;
  // Focus only on an ordinary new page navigation. Reload/back restoration,
  // validation redisplay and later autosaves never steal the user's focus.
  const navigation = performance.getEntriesByType('navigation')[0];
  if (form.dataset.initialFocus === 'true' && (!navigation || navigation.type === 'navigate') &&
      (!document.activeElement || document.activeElement === document.body)) {
    const first = form.querySelector('[name=weight],[name=minutes],[name=seconds],input[data-set-input]');
    if (first) first.focus({preventScroll: true});
  }
  const repState = (input) => {
    const blank = input.value === '';
    const valid = /^[0-9]{1,9}$/.test(input.value) && Number(input.value) <= 10000;
    input.dataset.repState = blank ? 'empty' : valid ? 'recorded' : 'invalid';
    const label = input.closest('label').querySelector('[data-rep-status]');
    if (label) label.textContent = blank ? 'Not recorded' : valid ? '✓ Recorded' : 'Check value';
    if (!blank && !valid) input.setAttribute('aria-invalid', 'true');
  };
  form.querySelectorAll('[data-actual-reps]').forEach(input => {
    repState(input);
    input.addEventListener('input', () => repState(input));
  });
  // Native Tab order already follows weight then sets. Mobile Next/Enter uses
  // the same order without submitting a half-entered exercise.
  const entryInputs = [...form.querySelectorAll('[name=weight],[name=minutes],[name=seconds],[data-actual-reps],input[data-set-input]')];
  entryInputs.forEach((input,index) => input.addEventListener('keydown', event => {
    if (event.key !== 'Enter') return;
    event.preventDefault();
    if (entryInputs[index+1]) entryInputs[index+1].focus();
    else {
      const next = document.querySelector('[data-navigation-action="next"]') || form.querySelector('button[formaction]');
      if (next) next.focus();
    }
  }));
  // Live set status is inferred by the server. No client-side status dropdown
  // or disabled fields can discard measurements while typing or autosaving.
  const status = document.getElementById("save-status");
  const revision = form.elements.namedItem("revision");
  const cursor = form.elements.namedItem("current_position");
  let navigationAction = "";
  let dirty = false, sequence = 0, timer, draining = null;
  let conflict = false, submitting = false, allowSubmit = false;

  // Keep the template's stable descriptions (including hints). The same note
  // can describe both duration parts or several controls in an incomplete set.
  const notes = [...form.querySelectorAll("[data-field-error]")];
  const described = [...form.querySelectorAll("input[aria-describedby]")].map(input => ({
    input,
    errors: input.getAttribute("aria-describedby").split(/\s+/)
      .map(id => document.getElementById(id)).filter(node => node?.hasAttribute("data-field-error"))
  }));
  const fieldErrors = (errors = {}) => {
    for (const note of notes) {
      const message = errors[note.dataset.fieldError] || "";
      note.hidden = !message;
      if (note.textContent !== message) note.textContent = message;
    }
    for (const {input, errors} of described) {
      const invalid = errors.some(note => !note.hidden) || input.dataset.repState === "invalid";
      input.setAttribute("aria-invalid", String(invalid));
    }
  };

  // Normalize a duration only after leaving BOTH controls in that set.
  // Replacing one part while typing "90" could add an extra minute on save.
  const groups = [...form.querySelectorAll(".duration")]
    .map(pair => [...pair.querySelectorAll("input")])
    .filter(inputs => inputs.length === 2)
    .map(inputs => ({inputs, acknowledged: null}));
  const weightInput = form.elements.namedItem("weight");
  if (weightInput) groups.push({inputs: [weightInput], acknowledged: null});

  const normalize = (group, nextFocus = null) => {
    const {inputs, acknowledged} = group;
    if (!acknowledged || inputs.includes(document.activeElement) || inputs.includes(nextFocus)) return;
    if (!inputs.every(input => input.value === acknowledged.raw.get(input.name))) return;
    for (const input of inputs) {
      const value = acknowledged.data[input.name];
      if (value !== input.value) input.value = value;
    }
    group.acknowledged = null;
  };

  // Acknowledgments advance the revision even if the user has already edited
  // again. Only the latest one can update the controls or show Saved.
  const saveSnapshot = async () => {
    const sentSequence = sequence;
    const body = new URLSearchParams(new FormData(form));
    // Only an explicit Next action may raise the saved navigation checkpoint.
    body.set("navigation_action", navigationAction);
    status.textContent = "Saving…";
    const response = await fetch(form.dataset.autosave, {
      method: "POST", body, credentials: "same-origin", headers: {"Accept": "application/json"}
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      // A validation refusal did not advance the revision. If the user
      // already edited again, let the drain loop validate the new input.
      if (response.status === 400 && data.fields && sequence !== sentSequence) return;
      if (sequence === sentSequence) fieldErrors(data.fields);
      if (response.status === 409) conflict = true;
      throw new Error(data.error || `Save failed (${response.status}). Reload if your session expired.`);
    }
    if (data.entry_id !== body.get("entry_id") || data.revision !== Number(body.get("revision")) + 1 ||
        !Number.isSafeInteger(data.revision) || !Number.isSafeInteger(data.completed) ||
        !Number.isSafeInteger(data.total) || !Number.isSafeInteger(data.navigation_progress) ||
        data.navigation_progress < 0 || data.navigation_progress > data.total || data.completed < 0 || data.completed > data.total ||
        typeof data.updated_at !== "string" || typeof data.increase !== "boolean" ||
        groups.some(group => group.inputs.some(input => typeof data[input.name] !== "string"))) {
      throw new Error("Invalid server acknowledgment.");
    }
    revision.value = String(data.revision);
    document.querySelectorAll("[data-entry-state]").forEach((element) => {
      if (element.dataset.entryState === data.entry_id) element.textContent = data.measurement_display;
    });
    document.getElementById("workout-progress").value = data.navigation_progress;
    if (data.completed !== 0) document.getElementById("all-skipped-confirmation").hidden = true;
    document.getElementById("confirmed-at").textContent = data.updated_at;
    if (sequence === sentSequence) {
      cursor.value = String(data.current_position);
      navigationAction = "";
      for (const group of groups) {
        group.acknowledged = {raw: body, data};
        normalize(group);
      }
      const increase = form.elements.namedItem("increase");
      if (document.activeElement !== increase) increase.checked = data.increase;
      fieldErrors();
      dirty = false;
      status.textContent = "✓ Saved";
      status.dataset.state = "saved";
      document.getElementById("save-error").hidden = true;
    } else {
      status.textContent = "Saving newer changes…";
    }
  };

  const drain = async () => {
    try {
      while (dirty) await saveSnapshot();
      return true;
    } catch (error) {
      // A rejected Next must not accidentally advance the checkpoint
      // when a later edit triggers an ordinary autosave.
      navigationAction = "";
      cursor.value = String(document.getElementById("workout-progress").value);
      status.textContent = "Save failed";
      status.dataset.state = "error";
      const detail = document.getElementById("save-error");
      detail.hidden = false;
      detail.textContent = `Not saved: ${error.message} Your input is still visible; earlier confirmed saves are retained. Stay here and retry Save draft, or reload after copying unsaved input.`;
      return false;
    }
  };

  const flush = (position = null, action = "") => {
    // Serialize fetches; edits typed while awaiting a response are saved next.
    // Never replace newer local text with a normalized response for older text.
    clearTimeout(timer);
    if (position !== null && position !== undefined) {
      navigationAction = action || "jump";
      cursor.value = String(position);
      dirty = true;
      sequence += 1;
    }
    if (conflict) return Promise.resolve(false);
    if (draining) return draining;
    // All callers share one draining promise. Debounce, navigation and Finish
    // cannot accidentally issue concurrent requests with the same revision.
    draining = drain().finally(() => { draining = null; });
    return draining;
  };

  for (const group of groups) {
    for (const input of group.inputs) {
      input.addEventListener("blur", event => {
        if (group.acknowledged) normalize(group, event.relatedTarget);
        else if (!group.inputs.includes(event.relatedTarget)) void flush();
      });
    }
  }

  const measurementInputs = [...form.querySelectorAll(
    "[name=weight],[name=minutes],[name=seconds],[name=increase],[data-actual-reps],[data-set-input]"
  )];
  const changed = (input) => {
    // Mark unsaved immediately, not only once the debounce request begins.
    for (const group of groups) {
      if (group.inputs.includes(input)) group.acknowledged = null;
    }
    dirty = true;
    sequence += 1;
    status.textContent = conflict ? "Save failed" : "Unsaved";
    clearTimeout(timer);
    timer = setTimeout(() => { void flush(); }, 300);
  };
  measurementInputs.forEach(input => input.addEventListener("input", () => changed(input)));
  // The form can paint before this deferred script downloads. Recover edits
  // made during that gap using the original rendered defaults; never rewrite
  // the user's text or focus. Unchanged pages send no extra autosave request.
  if (measurementInputs.some(input => input.type === "checkbox"
      ? input.checked !== input.defaultChecked : input.value !== input.defaultValue)) {
    changed(null);
  }
  form.addEventListener("submit", async (event) => {
    if (allowSubmit) return;
    event.preventDefault();
    const submitter = event.submitter;
    if (submitting) return;
    submitting = true;
    // Persist pending changes before the normal atomic save/finish POST. The
    // server revalidates its revision and includes any final form input as well.
    if (await flush()) {
      allowSubmit = true;
      // Even an already-resolved flush must leave the native submit dispatch
      // before requesting submission again; browsers ignore reentrant submits.
      setTimeout(() => {
        if (submitter) form.requestSubmit(submitter);
        else form.requestSubmit();
      }, 0);
    } else {
      submitting = false;
    }
  });
  document.querySelectorAll("[data-workout-nav],[data-workout-leave]").forEach((link) => {
    link.addEventListener("click", async (event) => {
      event.preventDefault();
      if (submitting) return;
      submitting = true;
      if (await flush(link.dataset.position, link.dataset.navigationAction || "jump")) window.location.assign(link.href);
      else submitting = false;
    });
  });
  const jump = document.getElementById("exercise-jump");
  jump.addEventListener("change", async () => {
    if (submitting) return;
    submitting = true;
    if (await flush(jump.value, "jump")) window.location.assign(jump.selectedOptions[0].dataset.url);
    else submitting = false;
  });
  window.addEventListener("beforeunload", (event) => {
    // Closing a browser cannot guarantee an in-flight request reached SQLite.
    // Warn on unsaved input; never label it Saved before acknowledgment.
    if (dirty) { event.preventDefault(); event.returnValue = ""; }
  });
})();
