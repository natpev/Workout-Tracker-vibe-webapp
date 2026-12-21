// SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
// The server renders every recorded point and its accessible table. These
// enhancements use only escaped local text, never HTML from the measurements.
"use strict";
document.querySelectorAll(".progress-series").forEach(section => {
  const tooltip = section.querySelector("[data-chart-tooltip]");
  if (!tooltip) return;

  // Equal sets at the same instant share coordinates. Retain every focusable
  // point, and let repeated taps or arrow keys cycle through the stack.
  const stacks = new Map();
  for (const point of section.querySelectorAll(".chart-point")) {
    const key = [point.getAttribute("cx"), point.getAttribute("cy")].join(",");
    if (!stacks.has(key)) stacks.set(key, []);
    stacks.get(key).push(point);
  }
  let current = null;
  let pinned = false;
  let lastTap = null;

  function hide() {
    tooltip.hidden = true;
    if (current) current.removeAttribute("aria-describedby");
    current = null;
    pinned = false;
    lastTap = null;
  }

  function show(point) {
    if (current && current !== point) current.removeAttribute("aria-describedby");
    current = point;
    tooltip.textContent = point.dataset.tooltip;
    tooltip.hidden = false;
    point.setAttribute("aria-describedby", tooltip.id);
    const dot = point.getBoundingClientRect();
    const box = tooltip.getBoundingClientRect();
    tooltip.style.left = Math.max(8, Math.min(innerWidth - box.width - 8, dot.right + 10)) + "px";
    tooltip.style.top = Math.max(8, Math.min(innerHeight - box.height - 8, dot.top - box.height - 10)) + "px";
  }

  for (const stack of stacks.values()) {
    stack.forEach((point, index) => {
      if (stack.length > 1) {
        point.dataset.tooltip += " · " + (index + 1) + " of " + stack.length + " here · Tap again or use arrow keys";
        point.setAttribute("aria-label", point.dataset.tooltip);
      }
      point.addEventListener("mouseenter", () => {
        if (!pinned) show(point);
      });
      point.addEventListener("mouseleave", () => {
        if (!pinned && document.activeElement !== point) hide();
      });
      point.addEventListener("focus", () => show(point));
      point.addEventListener("blur", hide);
      point.addEventListener("click", event => {
        event.stopPropagation();
        const next = lastTap?.stack === stack ? (lastTap.index + 1) % stack.length : index;
        lastTap = {stack, index: next};
        pinned = true;
        show(stack[next]);
      });
      point.addEventListener("keydown", event => {
        if (event.key === "Escape") hide();
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          show(point);
        }
        if (stack.length > 1 && ["ArrowLeft", "ArrowUp", "ArrowRight", "ArrowDown"].includes(event.key)) {
          event.preventDefault();
          const step = ["ArrowLeft", "ArrowUp"].includes(event.key) ? -1 : 1;
          stack[(index + step + stack.length) % stack.length].focus();
        }
      });
    });
  }
  document.addEventListener("click", hide);
  window.addEventListener("resize", hide);
  // Touch activation can queue a late focus scroll. Keep a visible label attached.
  window.addEventListener("scroll", () => {
    if (!current) return;
    const dot = current.getBoundingClientRect();
    if (dot.bottom < 0 || dot.top > innerHeight || dot.right < 0 || dot.left > innerWidth) hide();
    else show(current);
  }, {passive: true});
});
