async function api(path, opts = {}) {
  const r = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  if (!r.ok) {
    const t = await r.text();
    throw new Error(t || r.statusText);
  }
  const ct = r.headers.get("content-type") || "";
  if (ct.includes("application/json")) return r.json();
  return r.text();
}

function el(html) {
  const t = document.createElement("template");
  t.innerHTML = html.trim();
  return t.content.firstChild;
}

function setRunBadge(running) {
  const b = document.getElementById("run-badge");
  b.textContent = running ? "Running" : "Stopped";
  b.className = running ? "badge badge-on" : "badge badge-off";
  document.getElementById("btn-start").disabled = running;
  document.getElementById("btn-stop").disabled = !running;
}

function transportBoxes() {
  const t = document.getElementById("dest-transport").value;
  document.getElementById("box-https").classList.toggle("hidden", t !== "https");
  document.getElementById("box-syslog").classList.toggle("hidden", t !== "syslog_tls");
}

function destToForm(dest) {
  document.getElementById("dest-transport").value = dest.transport || "https";
  document.getElementById("dest-dry-run").checked = !!dest.dry_run;
  const h = dest.https || {};
  document.getElementById("https-url").value = h.url || "";
  document.getElementById("https-body-mode").value = h.body_mode || "raw_line";
  const auth = (h.headers && h.headers.Authorization) || "";
  document.getElementById("https-auth").value = auth;
  const s = dest.syslog_tls || {};
  document.getElementById("syslog-host").value = s.host || "";
  document.getElementById("syslog-port").value = s.port || 6514;
  document.getElementById("syslog-insecure").checked = !!s.insecure_skip_verify;
  transportBoxes();
}

function formToDest() {
  const transport = document.getElementById("dest-transport").value;
  const dry_run = document.getElementById("dest-dry-run").checked;
  const dest = { transport, dry_run, https: {}, syslog_tls: {} };
  dest.https = {
    url: document.getElementById("https-url").value,
    method: "POST",
    body_mode: document.getElementById("https-body-mode").value,
    headers: {},
    verify: true,
    ca_bundle: "",
  };
  const auth = document.getElementById("https-auth").value.trim();
  if (auth) dest.https.headers.Authorization = auth;
  dest.syslog_tls = {
    host: document.getElementById("syslog-host").value,
    port: Number(document.getElementById("syslog-port").value || 6514),
    sni: "",
    ca_file: "",
    insecure_skip_verify: document.getElementById("syslog-insecure").checked,
  };
  return dest;
}

let pollTimer = null;

function schedulePoll(running) {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
  if (running) pollTimer = setInterval(loadState, 5000);
}

async function loadState() {
  const state = await api("/api/state");
  destToForm(state.destination || {});
  setRunBadge(!!state.running);
  document.getElementById("state-path").textContent = state.state_path
    ? `State: ${state.state_path}`
    : "";
  renderStreams(state);
  schedulePoll(!!state.running);
  return state;
}

function renderStreams(state) {
  const root = document.getElementById("streams");
  const empty = document.getElementById("streams-empty");
  root.innerHTML = "";
  const streams = state.streams || [];
  const counters = state.counters || {};
  empty.style.display = streams.length ? "none" : "block";
  for (const st of streams) {
    const row = el(`
      <div class="stream-row" data-id="${st.id}">
        <div class="stream-meta">
          <div class="stream-title">${st.sample_id}</div>
          <div class="stream-fields">
            <label>Rate /s
              <input type="number" min="0.1" step="0.1" data-field="rate" value="${st.rate}" />
            </label>
            <label>Burst
              <input type="number" min="0.1" step="0.1" data-field="burst" value="${st.burst}" />
            </label>
            <label class="check">
              <input type="checkbox" data-field="enabled" ${st.enabled ? "checked" : ""} />
              Enabled
            </label>
            <label class="check">
              <input type="checkbox" data-field="loop" ${st.loop ? "checked" : ""} />
              Loop file
            </label>
          </div>
          <div class="muted small">Events sent: ${counters[st.id] ?? 0}</div>
        </div>
        <div class="stream-side">
          <button type="button" class="secondary" data-action="apply">Apply</button>
          <button type="button" class="danger" data-action="remove">Remove</button>
        </div>
      </div>
    `);
    root.appendChild(row);
  }

  root.querySelectorAll(".stream-row").forEach((row) => {
    const id = row.getAttribute("data-id");
    row.querySelector('[data-action="remove"]').addEventListener("click", async () => {
      await api(`/api/streams/${id}`, { method: "DELETE" });
      await loadState();
    });
    row.querySelector('[data-action="apply"]').addEventListener("click", async () => {
      const body = {};
      row.querySelectorAll("[data-field]").forEach((inp) => {
        const f = inp.getAttribute("data-field");
        if (inp.type === "checkbox") body[f] = inp.checked;
        else if (f === "rate" || f === "burst") body[f] = parseFloat(inp.value);
      });
      await api(`/api/streams/${id}`, { method: "PATCH", body: JSON.stringify(body) });
      await loadState();
    });
  });
}

async function loadLibrary() {
  const items = await api("/api/library/samples");
  const root = document.getElementById("library");
  root.innerHTML = "";
  for (const s of items) {
    const card = el(`
      <div class="lib-card">
        <header>
          <span class="lib-title">${s.id}</span>
          <span class="muted small">${s.line_count} lines · ${s.format}</span>
        </header>
        <div class="muted small">${s.description || ""}</div>
        <div class="lib-tags">${(s.tags || []).join(", ")}</div>
        <div class="lib-preview" title="${s.preview || ""}">${s.preview || ""}</div>
        <div class="lib-actions">
          <button type="button" class="primary" data-id="${s.id}">Add stream</button>
        </div>
      </div>
    `);
    card.querySelector("button").addEventListener("click", async () => {
      await api("/api/streams", {
        method: "POST",
        body: JSON.stringify({ sample_id: s.id, rate: 5, burst: 1, loop: true }),
      });
      await loadState();
    });
    root.appendChild(card);
  }
}

document.getElementById("dest-transport").addEventListener("change", transportBoxes);

document.getElementById("form-destination").addEventListener("submit", async (e) => {
  e.preventDefault();
  const dest = formToDest();
  await api("/api/destination", { method: "PUT", body: JSON.stringify(dest) });
  await loadState();
});

document.getElementById("btn-start").addEventListener("click", async () => {
  await api("/api/control/start", { method: "POST" });
  await loadState();
});

document.getElementById("btn-stop").addEventListener("click", async () => {
  await api("/api/control/stop", { method: "POST" });
  await loadState();
});

(async () => {
  try {
    await loadLibrary();
    await loadState();
  } catch (e) {
    console.error(e);
    document.getElementById("library").textContent = String(e);
  }
})();
