(() => {
  const body = document.body;
  const room = body.dataset.room;
  if (!room) return;

  const byId = (id) => document.getElementById(id);
  const socketUrl = `${location.protocol === "https:" ? "wss:" : "ws:"}//${location.host}/ws/rooms/${room}/`;
  const connection = byId("connection");
  const notice = byId("notice");
  const colorDialog = byId("color-dialog");
  let socket;
  let state;
  let reconnectDelay = 700;
  let pendingCardId = null;

  const send = (payload) => {
    if (!socket || socket.readyState !== WebSocket.OPEN) {
      showNotice("Connexion interrompue. Reconnexion en cours…");
      return;
    }
    socket.send(JSON.stringify(payload));
  };
  const showNotice = (message) => {
    notice.textContent = message || "";
    if (message) window.setTimeout(() => {
      if (notice.textContent === message) notice.textContent = "";
    }, 4200);
  };
  const connect = () => {
    socket = new WebSocket(socketUrl);
    socket.addEventListener("open", () => {
      reconnectDelay = 700;
      connection.className = "connection online";
      connection.querySelector("span").textContent = "En ligne";
    });
    socket.addEventListener("message", (event) => {
      let message;
      try { message = JSON.parse(event.data); } catch { return; }
      if (message.type === "state") {
        state = message.data;
        render();
      } else if (message.type === "error") {
        showNotice(message.message);
      }
    });
    socket.addEventListener("close", (event) => {
      connection.className = "connection offline";
      connection.querySelector("span").textContent = event.code === 4404 ? "Salle indisponible" : "Reconnexion…";
      if (event.code !== 4404) {
        window.setTimeout(connect, reconnectDelay);
        reconnectDelay = Math.min(reconnectDelay * 1.7, 5000);
      }
    });
  };

  const cardElement = (card, className = "hand-card") => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `${className} ${card.color ? `card-${card.color}` : `card-${state.current_color}`}`;
    if (className === "playing-card") button.id = "top-card";
    button.setAttribute("aria-label", `${card.label}${card.color ? ` ${card.color}` : ""}`);
    if (className === "playing-card") {
      button.textContent = card.label;
      return button;
    }
    const label = document.createElement("span");
    label.className = "card-label";
    label.textContent = card.label;
    button.append(label);
    button.dataset.cardId = card.id;
    return button;
  };

  const render = () => {
    if (!state) return;
    const lobby = byId("lobby");
    const game = byId("game");
    const isLobby = state.status === "lobby";
    lobby.hidden = !isLobby;
    game.hidden = isLobby;
    if (isLobby) {
      const players = byId("lobby-players");
      players.replaceChildren();
      state.players.forEach((player) => {
        const row = document.createElement("div");
        row.className = "lobby-player";
        const name = document.createElement("strong");
        name.textContent = player.name + (player.is_you ? " (vous)" : "");
        const status = document.createElement("span");
        status.textContent = player.connected ? "Prêt" : "Reconnexion…";
        row.append(name, status);
        players.append(row);
      });
      byId("start-game").hidden = !state.can_start;
      byId("lobby-hint").textContent = state.host
        ? (state.players.length < 2 ? "La partie démarre dès 2 joueurs." : "Tous les joueurs sont là ? Lancez la partie.")
        : "En attente du lancement par l'hôte.";
      return;
    }

    const you = state.players.find((player) => player.is_you);
    const myTurn = Boolean(you && you.is_current);
    byId("turn-label").textContent = state.round_over
      ? (state.game_over ? "Partie terminée" : "Manche terminée")
      : myTurn ? "À vous de jouer" : `Au tour de ${state.players.find((player) => player.is_current)?.name || "…"}`;
    byId("opponents").replaceChildren();
    state.players.filter((player) => !player.is_you).forEach((player) => {
      const item = document.createElement("div");
      item.className = `opponent${player.is_current ? " is-current" : ""}`;
      const avatar = document.createElement("span");
      avatar.className = "avatar";
      avatar.textContent = player.name.slice(0, 1).toUpperCase();
      const meta = document.createElement("div");
      meta.className = "opponent-meta";
      const name = document.createElement("div");
      name.className = "opponent-name";
      name.textContent = player.name;
      const count = document.createElement("div");
      count.className = "opponent-count";
      count.textContent = `${player.count} carte${player.count > 1 ? "s" : ""}`;
      meta.append(name, count);
      item.append(avatar, meta);
      byId("opponents").append(item);
    });

    byId("draw-count").textContent = state.draw_count;
    byId("top-card").replaceWith(cardElement(state.top, "playing-card"));
    byId("current-color").textContent = `Couleur active : ${state.current_color_name}`;
    byId("hand-count").textContent = state.hand.length;
    const hand = byId("hand");
    hand.replaceChildren();
    state.hand.forEach((card, index) => {
      const button = cardElement(card);
      button.style.setProperty("--card-angle", `${(index - (state.hand.length - 1) / 2) * 1.5}deg`);
      button.disabled = !myTurn || state.round_over || Boolean(state.challenge) ||
        (state.draw_offer_id ? card.id !== state.draw_offer_id : false);
      if (state.draw_offer_id === card.id) button.classList.add("is-offered");
      button.addEventListener("click", () => {
        if (["wild", "wild4", "shuffle"].includes(card.kind)) {
          pendingCardId = card.id;
          colorDialog.showModal();
        } else {
          send({ action: "play", card_id: card.id, declare_uno: byId("declare-uno").checked });
        }
      });
      hand.append(button);
    });
    byId("draw-pile").disabled = !myTurn || state.round_over || Boolean(state.challenge || state.draw_offer_id);
    byId("draw-pile").onclick = () => send({ action: "draw" });
    byId("draw-button").hidden = !myTurn || state.round_over || Boolean(state.challenge || state.draw_offer_id);
    byId("draw-button").onclick = () => send({ action: "draw" });
    byId("pass-button").hidden = !myTurn || state.round_over || !state.draw_offer_id;
    byId("pass-button").onclick = () => send({ action: "pass" });
    byId("challenge-button").hidden = !myTurn || !state.challenge;
    byId("accept-button").hidden = !myTurn || !state.challenge;
    byId("challenge-button").onclick = () => send({ action: "challenge" });
    byId("accept-button").onclick = () => send({ action: "accept" });
    byId("call-uno").hidden = !myTurn || !state.uno_pending;
    byId("call-uno").onclick = () => send({ action: "call_uno" });
    byId("uno-control").hidden = !myTurn || state.hand.length !== 2;
    byId("new-round").hidden = !state.round_over || state.game_over || !state.is_host;
    byId("new-round").onclick = () => send({ action: "new_round" });
    byId("round-result").hidden = !state.round_over;
    if (state.round_over) {
      byId("winner-line").textContent = state.winner === null
        ? "La partie s'est arrêtée."
        : `${state.players[state.winner]?.name || "Le joueur"} remporte la manche${state.game_over ? " et la partie !" : " !"}`;
      const scores = byId("scores");
      scores.replaceChildren();
      state.scores.forEach((score) => {
        const row = document.createElement("div");
        row.className = "score-row";
        const name = document.createElement("span");
        name.textContent = score.name;
        const value = document.createElement("strong");
        value.textContent = `${score.score} pts`;
        row.append(name, value);
        scores.append(row);
      });
    }
    const history = byId("history");
    history.replaceChildren();
    state.history.forEach((entry) => {
      const line = document.createElement("li");
      line.textContent = entry;
      history.append(line);
    });
  };

  byId("start-game").addEventListener("click", () => send({ action: "start" }));
  byId("color-dialog").querySelectorAll("[data-color]").forEach((button) => {
    button.addEventListener("click", () => {
      colorDialog.close();
      if (pendingCardId) send({ action: "play", card_id: pendingCardId, color: button.dataset.color, declare_uno: byId("declare-uno").checked });
      pendingCardId = null;
    });
  });
  byId("copy-code").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(room);
      byId("copy-code").textContent = "Copié !";
      window.setTimeout(() => { byId("copy-code").textContent = "Copier"; }, 1500);
    } catch { showNotice(`Code de la salle : ${room}`); }
  });
  connect();
})();
