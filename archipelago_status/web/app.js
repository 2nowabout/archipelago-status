const COLORS = 8;

function startStatusPage(overlay) {
  const board = document.getElementById("board");
  const message = document.getElementById("message");
  const form = document.getElementById("connect-form");

  if (form) {
    const overlayUrl = document.getElementById("overlay-url");
    overlayUrl.href = `${location.origin}/overlay`;
    overlayUrl.textContent = `${location.origin}/overlay`;
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      message.textContent = "Connecting...";
      const state = await post("/api/connect", {
        server: document.getElementById("server").value,
        slot: document.getElementById("slot").value,
        password: document.getElementById("password").value,
      });
      render(state);
    });
    document.getElementById("disconnect").addEventListener("click", async () => {
      render(await post("/api/disconnect", {}));
    });
  }

  async function refresh() {
    const response = await fetch("/api/state");
    render(await response.json());
  }

  function render(state) {
    if (message) {
      if (state.reconnecting) message.textContent = state.error || "Connection lost, reconnecting...";
      else if (state.error) message.textContent = state.error;
      else if (state.connected) message.textContent = `Connected to ${state.server} as ${state.slot}.`;
      else message.textContent = "Not connected.";
    }
    if (!state.players || state.players.length === 0) {
      board.hidden = !overlay;
      if (overlay) board.innerHTML = `<h2>Multiworld Status</h2><p class="message">Waiting for a connection.</p>`;
      return;
    }
    board.hidden = false;
    const rows = state.players.map((player) => row(player)).join("");
    board.innerHTML = `
      <h2>Multiworld Status</h2>
      <div class="overall">
        <span>${state.players.length} players</span>
        <span class="counts">${formatPercent(state.overall.percent)} (${state.overall.checked}/${state.overall.total}) · ${deathLabel(state.overall.deaths)}</span>
        <div class="bar"><span style="width:${barWidth(state.overall.percent)}%"></span></div>
      </div>
      ${rows}
    `;
  }

  refresh();
  setInterval(refresh, 1000);
}

function row(player) {
  const color = `slot-${((player.slot - 1) % COLORS) + 1}`;
  const presence = player.connected ? "Connected" : "Offline";
  const game = player.game ? `${escapeHtml(player.game)} · ${presence}` : presence;
  return `
    <div class="row">
      <div>
        <div class="name ${color}">${escapeHtml(player.name)}</div>
        <div class="game">${game}</div>
      </div>
      <div class="counts">${formatPercent(player.percent)} (${player.checked}/${player.total})<div class="deaths">${deathLabel(player.deaths)}</div></div>
      <div class="bar"><span style="width:${barWidth(player.percent)}%"></span></div>
    </div>
  `;
}

function deathLabel(value) {
  const deaths = Number(value) || 0;
  return deaths === 1 ? "1 death" : `${deaths} deaths`;
}

function formatPercent(value) {
  return `${Number(value).toFixed(1)}%`;
}

function barWidth(value) {
  return Math.max(0, Math.min(100, Number(value) || 0));
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

async function post(url, body) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return response.json();
}
