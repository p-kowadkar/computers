// Blink comparator and nothing else. No network, no dependencies.
(function () {
  "use strict";
  function show(name) {
    document.querySelectorAll("[data-frame]").forEach(function (frame) {
      frame.hidden = frame.dataset.frame !== name;
    });
    document.querySelectorAll("[data-blink]").forEach(function (button) {
      button.setAttribute("aria-pressed", button.dataset.blink === name ? "true" : "false");
    });
  }
  document.querySelectorAll("[data-blink]").forEach(function (button) {
    button.addEventListener("click", function () { show(button.dataset.blink); });
  });
  document.addEventListener("keydown", function (event) {
    if (event.key.toLowerCase() !== "b" || /INPUT|TEXTAREA|SELECT/.test(event.target.tagName)) return;
    var visible = document.querySelector("[data-frame]:not([hidden])");
    show(visible && visible.dataset.frame === "plate" ? "modern" : "plate");
  });
  if (document.querySelector("[data-frame]")) show("plate");
})();
