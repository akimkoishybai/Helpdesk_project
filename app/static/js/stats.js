(function () {
  function formatHours(value) {
    if (value === null || value === undefined) return "—";
    if (value < 1) return Math.round(value * 60) + " мин";
    return value.toFixed(1) + " сағ";
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function renderBars(id, items, valueKey, formatter) {
    var box = document.getElementById(id);
    box.innerHTML = "";
    var max = Math.max.apply(null, items.map(function (i) { return i[valueKey] || 0; }).concat([1]));
    items.forEach(function (item) {
      var value = item[valueKey];
      var row = el("div", "bar-row");
      var track = el("div", "bar-track");
      var fill = el("div", "bar-fill");
      track.appendChild(fill);
      row.appendChild(el("span", "", item.label));
      row.appendChild(track);
      row.appendChild(el("span", "bar-val", formatter(value)));
      box.appendChild(row);
      requestAnimationFrame(function () {
        fill.style.width = ((value || 0) / max * 100) + "%";
      });
    });
  }

  function renderKpis(data) {
    var box = document.getElementById("kpis");
    var cards = [
      ["Барлық өтінім", data.total, "s-blue"],
      ["Ашық өтінім", data.open, "s-amber"],
      ["Мерзімі өткен", data.overdue, "s-red"],
      ["Орташа орындау уақыты", formatHours(data.avg_hours), "s-cyan"],
      ["SLA сақталды", data.sla_percent === null ? "—" : data.sla_percent + "%", "s-green"]
    ];
    box.innerHTML = "";
    cards.forEach(function (c) {
      var card = el("div", "stat static " + c[2]);
      card.appendChild(el("span", "", c[0]));
      card.appendChild(el("strong", "", String(c[1])));
      box.appendChild(card);
    });
  }

  function renderDaily(days) {
    var box = document.getElementById("daily");
    box.innerHTML = "";
    var max = Math.max.apply(null, days.map(function (d) { return Math.max(d.created, d.resolved); }).concat([1]));
    days.forEach(function (day) {
      var col = el("div", "col");
      var bars = el("div", "col-bars");
      [["created", day.created], ["resolved", day.resolved]].forEach(function (pair) {
        var bar = el("div", "col-bar " + pair[0]);
        bar.title = (pair[0] === "created" ? "Құрылған: " : "Шешілген: ") + pair[1];
        bars.appendChild(bar);
        requestAnimationFrame(function () {
          bar.style.height = (pair[1] / max * 100) + "%";
        });
      });
      col.appendChild(bars);
      col.appendChild(el("small", "", day.date));
      box.appendChild(col);
    });
  }

  function renderStaff(rows) {
    var body = document.getElementById("staff");
    body.innerHTML = "";
    rows.forEach(function (r) {
      var tr = document.createElement("tr");
      [r.name, r.assigned, r.resolved, formatHours(r.avg_hours)].forEach(function (value) {
        tr.appendChild(el("td", "", String(value)));
      });
      body.appendChild(tr);
    });
  }

  function load() {
    fetch("/api/stats", { headers: { Accept: "application/json" }, credentials: "same-origin" })
      .then(function (response) {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.json();
      })
      .then(function (data) {
        renderKpis(data);
        renderBars("by-status", data.by_status, "count", String);
        renderBars("by-priority", data.by_priority, "count", String);
        renderBars("by-category", data.by_category, "count", String);
        renderBars("avg-category", data.avg_by_category, "hours", formatHours);
        renderDaily(data.daily);
        renderStaff(data.staff);
      })
      .catch(function (err) {
        document.getElementById("kpis").textContent = "Статистиканы жүктеу қатесі: " + err.message;
      });
  }

  load();
  setInterval(load, 30000);
})();
