document.addEventListener("DOMContentLoaded", function () {
  document.querySelectorAll(".flash-close").forEach(function (btn) {
    btn.addEventListener("click", function () {
      btn.parentElement.remove();
    });
  });

  document.querySelectorAll("tr[data-href]").forEach(function (row) {
    row.addEventListener("click", function (event) {
      if (event.target.closest("a")) return;
      window.location.href = row.dataset.href;
    });
  });

  document.querySelectorAll("[data-confirm]").forEach(function (el) {
    el.addEventListener("click", function (event) {
      if (!window.confirm(el.dataset.confirm)) event.preventDefault();
    });
  });

  var filters = document.getElementById("filters");
  if (filters) {
    filters.querySelectorAll("select").forEach(function (select) {
      select.addEventListener("change", function () {
        filters.submit();
      });
    });
  }

  document.querySelectorAll("textarea[data-counter]").forEach(function (area) {
    var out = document.getElementById(area.dataset.counter);
    if (!out) return;
    var update = function () {
      out.textContent = area.value.length;
    };
    area.addEventListener("input", update);
    update();
  });
});

document.addEventListener("DOMContentLoaded", function () {
  var switches = document.querySelectorAll("[data-theme-toggle]");
  var isDark = function () { return document.documentElement.getAttribute("data-theme") === "dark"; };
  var sync = function () {
    switches.forEach(function (sw) {
      sw.setAttribute("aria-checked", isDark() ? "true" : "false");
      var tip = isDark() ? "Жарық режимге ауысу" : "Қараңғы режимге ауысу";
      sw.setAttribute("aria-label", tip);
    });
  };
  switches.forEach(function (sw) {
    sw.addEventListener("click", function () {
      var next = isDark() ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      try { localStorage.setItem("hd-theme", next); } catch (e) { /* сақтау мүмкін болмаса да жұмыс істейді */ }
      sync();
    });
  });
  sync();
});

document.addEventListener("click", function (event) {
  var btn = event.target.closest && event.target.closest("[data-pw-toggle]");
  if (!btn) return;
  event.preventDefault();
  var wrap = btn.closest(".pw-wrap");
  var input = wrap && wrap.querySelector("input");
  if (!input) return;
  var show = input.type === "password";
  input.type = show ? "text" : "password";
  btn.classList.toggle("is-shown", show);
  btn.setAttribute("aria-pressed", show ? "true" : "false");
  btn.setAttribute("aria-label", show ? "Құпиясөзді жасыру" : "Құпиясөзді көрсету");
});
ы
document.addEventListener("DOMContentLoaded", function () {
  var toggle = document.getElementById("menu-toggle");
  if (!toggle) return;
  var body = document.body;
  var setOpen = function (open) {
    body.classList.toggle("nav-open", open);
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
  };
  toggle.addEventListener("click", function () {
    setOpen(!body.classList.contains("nav-open"));
  });
  document.querySelectorAll("[data-nav-close]").forEach(function (el) {
    el.addEventListener("click", function () { setOpen(false); });
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") setOpen(false);
  });
});
