// Small UI behaviours shared by every page.
(() => {
  // Show / hide password
  document.querySelectorAll(".pw-toggle").forEach((btn) => {
    btn.addEventListener("click", () => {
      const input = btn.previousElementSibling;
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.textContent = show ? "Hide" : "Show";
      btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
    });
  });

  // Whole table rows are links
  document.querySelectorAll("tr[data-href]").forEach((row) => {
    row.tabIndex = 0;
    const go = () => (location.href = row.dataset.href);
    row.addEventListener("click", go);
    row.addEventListener("keydown", (e) => e.key === "Enter" && go());
  });

  // Count-up numbers on the referral tiles
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  document.querySelectorAll("[data-count]").forEach((el) => {
    const target = +el.dataset.count;
    if (reduce || !target) return;
    const start = performance.now(), dur = 700;
    const tick = (t) => {
      const p = Math.min(1, (t - start) / dur);
      el.textContent = Math.round(target * (1 - Math.pow(1 - p, 3)));
      if (p < 1) requestAnimationFrame(tick);
    };
    el.textContent = "0";
    requestAnimationFrame(tick);
  });

  // Prevent double submits and show progress on forms
  document.querySelectorAll("form.form").forEach((f) =>
    f.addEventListener("submit", () => {
      const b = f.querySelector("button:not([type=button])");
      if (b) { b.disabled = true; b.textContent = "Please wait…"; }
    })
  );
})();
