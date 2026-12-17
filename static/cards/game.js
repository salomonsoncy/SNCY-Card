(() => {
  const body = document.body;
  const room = body.dataset.room;
  if (!room) return;

  const byId = (id) => document.getElementById(id);
  const socketUrl = `${location.protocol === "https:" ? "wss:" : "ws:"}//${location.host}/ws/rooms/${room}/`;
  const connection = byId("connection");
  const notice = byId("notice");
  const colorDialog = byId("color-dialog");
  const animationLayer = byId("animation-layer");
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let socket;
  let state;
  let reconnectDelay = 700;
  let pendingCardId = null;
  let pendingAction = false;
  let animationBatchCount = 0;
  let animationQueue = Promise.resolve();
  let aiTimer = null;
  let scheduledAiTurn = null;

  const isBusy = () => pendingAction || animationBatchCount > 0;
  const delay = (milliseconds) => new Promise((resolve) => window.setTimeout(resolve, milliseconds));
  const send = (payload) => {
    const isAiContinuation = payload.action === "continue_ai";
    const isUnoAnnouncement = payload.action === "announce_uno";
    if (animationBatchCount > 0 || (pendingAction && !isAiContinuation)) return;
    if (state?.ai_turn_pending && !isAiContinuation && !isUnoAnnouncement) return;
    if (!socket || socket.readyState !== WebSocket.OPEN) {
      showNotice("Connexion interrompue. Reconnexion en cours…");
      return;
    }
    if (!isAiContinuation && !isUnoAnnouncement && aiTimer !== null) {
      window.clearTimeout(aiTimer);
      aiTimer = null;
      scheduledAiTurn = null;
    }
    pendingAction = true;
    socket.send(JSON.stringify(payload));
    updateControls();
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
        pendingAction = false;
        acceptState(message.data);
      } else if (message.type === "error") {
        pendingAction = false;
        updateControls();
        showNotice(message.message);
      }
    });
    socket.addEventListener("close", (event) => {
      pendingAction = false;
      connection.className = "connection offline";
      connection.querySelector("span").textContent = event.code === 4404 ? "Salle indisponible" : "Reconnexion…";
      updateControls();
      if (event.code !== 4404) {
        window.setTimeout(connect, reconnectDelay);
        reconnectDelay = Math.min(reconnectDelay * 1.7, 5000);
      }
    });
  };

  const shortLabel = (card) => {
    if (card.kind === "number") return String(card.value);
    return {
      draw2: "+2",
      reverse: "↻",
      skip: "⊘",
      wild: "✦",
      wild4: "+4",
      shuffle: "⤨",
    }[card.kind] || card.label;
  };

  const cardElement = (card, className = "sncy-card hand-card") => {
    const button = document.createElement("button");
    const colorClass = card.color || "wild";
    button.type = "button";
    button.className = `${className} card-${colorClass}`;
    if (className.includes("playing-card")) button.id = "top-card";
    button.setAttribute("aria-label", `${card.label}${card.color ? ` ${card.color}` : ""}`);

    const corner = document.createElement("span");
    corner.className = "card-corner";
    corner.textContent = shortLabel(card);
    const glyph = document.createElement("span");
    glyph.className = `color-glyph${card.color ? ` glyph-${card.color}` : ""}`;
    glyph.setAttribute("aria-hidden", "true");
    const center = document.createElement("span");
    center.className = `card-center${card.color ? "" : " wild-emblem"}`;
    const mark = document.createElement("span");
    mark.className = "card-center-mark";
    mark.textContent = shortLabel(card);
    center.append(mark);
    const lowerCorner = document.createElement("span");
    lowerCorner.className = "card-corner card-corner-lower";
    lowerCorner.textContent = shortLabel(card);
    button.append(corner, glyph, center, lowerCorner);

    if (className.includes("hand-card")) button.dataset.cardId = card.id;
    return button;
  };

  const opponentStack = (playerIndex) => document.querySelector(
    `.opponent-card-stack[data-player-index="${playerIndex}"]`,
  );
  const rectOf = (element) => {
    if (!element || element.hidden) return null;
    const rect = element.getBoundingClientRect();
    if (!rect.width || !rect.height) return null;
    return { left: rect.left, top: rect.top, width: rect.width, height: rect.height };
  };
  const rectForCard = (cardId) => {
    const card = Array.from(byId("hand").querySelectorAll("[data-card-id]"))
      .find((element) => element.dataset.cardId === cardId);
    return rectOf(card);
  };

  const getTransitions = (oldState, nextState) => {
    if (reducedMotion || nextState.status !== "game") return [];
    if (nextState.deal_animation) {
      const plans = [];
      const handCards = nextState.hand;
      const cardCounts = nextState.players.map((player) => player.is_you ? handCards.length : player.count);
      const deliveryCount = cardCounts.reduce((total, count) => total + count, 0);
      const rounds = Math.max(...cardCounts);
      for (let round = 0; round < rounds; round += 1) {
        for (let playerIndex = 0; playerIndex < nextState.players.length; playerIndex += 1) {
          if (round >= cardCounts[playerIndex]) continue;
          const card = nextState.players[playerIndex].is_you ? handCards[round] : null;
          plans.push({
            source: { type: "draw" },
            destination: nextState.players[playerIndex].is_you
              ? { type: "hand", cardId: card?.id }
              : { type: "opponent", playerIndex },
            card,
            fromBack: true,
            faceUp: Boolean(card),
            deal: true,
          });
        }
      }
      return plans.map((plan) => ({ ...plan, deliveryCount }));
    }
    if (!oldState || oldState.status !== "game" || (oldState.round_over && !nextState.round_over)) return [];

    const plans = [];
    const previousIds = new Set(oldState.hand.map((card) => card.id));
    const nextIds = new Set(nextState.hand.map((card) => card.id));
    const newlyDrawn = nextState.hand.filter((card) => !previousIds.has(card.id));
    if (newlyDrawn.length) {
      newlyDrawn.forEach((card) => {
        plans.push({
          source: { type: "draw" },
          destination: { type: "hand", cardId: card.id },
          card,
          fromBack: true,
          faceUp: true,
          draw: true,
          multiple: newlyDrawn.length > 1,
        });
      });
    }

    if (nextState.top?.id !== oldState.top?.id) {
      const activeOpponent = oldState.players.findIndex((player) => player.is_current && !player.is_you);
      const drewThenPlayed = activeOpponent >= 0 &&
        oldState.players[activeOpponent].count === nextState.players[activeOpponent]?.count;
      if (drewThenPlayed) {
        plans.push({
          source: { type: "draw" },
          destination: { type: "opponent", playerIndex: activeOpponent },
          card: null,
          fromBack: true,
          faceUp: false,
          draw: true,
          multiple: false,
        });
        plans.push({
          source: { type: "opponent", playerIndex: activeOpponent },
          destination: { type: "top" },
          card: nextState.top,
          fromBack: true,
          faceUp: true,
          play: true,
          afterPrevious: true,
        });
      } else {
        const removedCard = oldState.hand.find((card) => !nextIds.has(card.id));
        let from = removedCard ? rectForCard(removedCard.id) : null;
        let source;
        if (!from) {
          const playerIndex = oldState.players.findIndex((player) => player.is_current && !player.is_you);
          from = playerIndex >= 0 ? rectOf(opponentStack(playerIndex)) : null;
          if (playerIndex >= 0) source = { type: "opponent", playerIndex };
        }
        if (from) plans.push({
          from,
          source,
          destination: { type: "top" },
          card: nextState.top,
          fromBack: false,
          faceUp: true,
          play: true,
        });
      }
    }

    nextState.players.forEach((player, playerIndex) => {
      if (player.is_you) return;
      const count = player.count - (oldState.players[playerIndex]?.count ?? player.count);
      if (count > 0) {
        for (let index = 0; index < count; index += 1) {
          plans.push({
            source: { type: "draw" },
            destination: { type: "opponent", playerIndex },
            card: null,
            fromBack: true,
            faceUp: false,
            draw: true,
            multiple: count > 1,
          });
        }
      }
    });
    return plans;
  };

  const resolveTransitions = (plans) => plans.map((plan) => {
    const from = plan.from || (
      plan.source?.type === "draw"
        ? rectOf(byId("draw-pile"))
        : plan.source?.type === "opponent"
          ? rectOf(opponentStack(plan.source.playerIndex))
          : null
    );
    let target;
    if (plan.destination?.type === "hand") {
      target = Array.from(byId("hand").querySelectorAll("[data-card-id]"))
        .find((element) => element.dataset.cardId === plan.destination.cardId);
    } else if (plan.destination?.type === "opponent") {
      target = opponentStack(plan.destination.playerIndex);
    } else if (plan.destination?.type === "top") {
      target = byId("top-card");
    }
    return { ...plan, from, target };
  }).filter((plan) => plan.from && plan.target && rectOf(plan.target));

  const makeFlightCard = (plan) => {
    const flight = document.createElement("div");
    flight.className = `flight-card${plan.fromBack ? " is-hidden" : ""}`;
    const front = document.createElement("div");
    front.className = "flight-face";
    const back = document.createElement("div");
    back.className = "flight-back sncy-card-back";
    const logo = document.createElement("span");
    logo.textContent = "SNCY";
    back.append(logo);
    if (plan.card) {
      const art = cardElement(plan.card, "sncy-card flight-art");
      front.append(art);
    }
    flight.append(front, back);
    return flight;
  };

  const animateFlight = async (plan, duration) => {
    const targetRect = rectOf(plan.target);
    if (!targetRect || !plan.from || typeof Element.prototype.animate !== "function") return;
    const flight = makeFlightCard(plan);
    flight.style.left = `${plan.from.left}px`;
    flight.style.top = `${plan.from.top}px`;
    flight.style.width = `${plan.from.width}px`;
    flight.style.height = `${plan.from.height}px`;
    animationLayer.append(flight);
    plan.target.classList.add("is-flight-target");
    const dx = targetRect.left - plan.from.left;
    const dy = targetRect.top - plan.from.top;
    const sx = targetRect.width / plan.from.width;
    const sy = targetRect.height / plan.from.height;
    const turnStart = plan.fromBack ? 180 : 0;
    const turnEnd = plan.faceUp ? 0 : 180;
    const rotation = plan.play ? 9 : 0;
    try {
      await flight.animate(
        [
          { transform: `translate(0, 0) scale(1, 1) rotate(${rotation * -1}deg) rotateY(${turnStart}deg)` },
          { transform: `translate(${dx}px, ${dy}px) scale(${sx}, ${sy}) rotate(${rotation}deg) rotateY(${turnEnd}deg)` },
        ],
        { duration, easing: "cubic-bezier(.22,.72,.24,1)", fill: "forwards" },
      ).finished;
    } catch (error) {
      if (error.name !== "AbortError") throw error;
    } finally {
      flight.remove();
      plan.target.classList.remove("is-flight-target");
    }
  };

  const playTransitions = (plans, kind) => {
    if (!plans.length || reducedMotion) return Promise.resolve();
    animationBatchCount += 1;
    updateControls();
    animationQueue = animationQueue.then(async () => {
      const dealing = kind === "deal";
      const interval = dealing
        ? Math.min(120, Math.floor(1800 / Math.max(1, plans[0].deliveryCount)))
        : plans.some((plan) => plan.multiple) ? 120 : 0;
      const duration = dealing ? 160 : plans.some((plan) => plan.play) ? 300 : plans.some((plan) => plan.draw) ? 350 : 300;
      const running = [];
      for (let index = 0; index < plans.length; index += 1) {
        if (index) await delay(interval);
        if (plans[index].afterPrevious) await Promise.all(running.splice(0));
        const [resolved] = resolveTransitions([plans[index]]);
        if (resolved) running.push(animateFlight(resolved, duration));
      }
      await Promise.all(running);
    }).catch((error) => {
      animationLayer.replaceChildren();
      console.error("Card animation failed", error);
    }).finally(() => {
      animationBatchCount -= 1;
      updateControls();
    });
    return animationQueue;
  };

  const scheduleAiTurn = (nextState, animation) => {
    if (!nextState.ai_turn_pending || !nextState.ai_turn_id) {
      if (aiTimer !== null) window.clearTimeout(aiTimer);
      aiTimer = null;
      scheduledAiTurn = null;
      return;
    }
    const turnId = nextState.ai_turn_id;
    if (scheduledAiTurn === turnId) return;
    if (aiTimer !== null) window.clearTimeout(aiTimer);
    aiTimer = null;
    scheduledAiTurn = turnId;
    animation.then(() => {
      if (state?.ai_turn_id !== turnId || !state.ai_turn_pending) return;
      aiTimer = window.setTimeout(() => {
        aiTimer = null;
        if (state?.ai_turn_id === turnId && state.ai_turn_pending) {
          send({ action: "continue_ai", turn_id: turnId });
        }
      }, 700);
    });
  };

  const acceptState = (nextState) => {
    const oldState = state;
    const newAnnouncement = nextState.history.find((entry) =>
      entry.endsWith("annonce SNCY !") && !oldState?.history.includes(entry)
    );
    if (newAnnouncement) showNotice(newAnnouncement);
    const plans = getTransitions(oldState, nextState);
    const kind = nextState.deal_animation ? "deal" : "action";
    state = nextState;
    render();
    const animation = playTransitions(plans, kind);
    scheduleAiTurn(nextState, animation);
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
      updateControls();
      return;
    }

    const me = state.players.find((player) => player.is_you);
    const myTurn = Boolean(me && me.is_current);
    byId("turn-label").textContent = state.round_over
      ? (state.game_over ? "Partie terminée" : "Manche terminée")
      : myTurn ? "À vous de jouer" : `Au tour de ${state.players.find((player) => player.is_current)?.name || "…"}`;
    const opponents = byId("opponents");
    opponents.replaceChildren();
    state.players.forEach((player, index) => {
      if (player.is_you) return;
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
      const stack = document.createElement("div");
      stack.className = "opponent-card-stack sncy-card-back";
      stack.dataset.playerIndex = index;
      stack.setAttribute("aria-label", `Dos des ${player.count} cartes de ${player.name}`);
      meta.append(name, count);
      item.append(avatar, meta, stack);
      item.dataset.playerIndex = index;
      opponents.append(item);
    });

    byId("draw-count").textContent = state.draw_count;
    byId("top-card").replaceWith(cardElement(state.top, "sncy-card playing-card"));
    byId("current-color").textContent = `Couleur active : ${state.current_color_name}`;
    byId("hand-count").textContent = state.hand.length;
    const hand = byId("hand");
    hand.replaceChildren();
    state.hand.forEach((card, index) => {
      const button = cardElement(card);
      button.style.setProperty("--card-angle", `${(index - (state.hand.length - 1) / 2) * 1.5}deg`);
      if (state.draw_offer_id === card.id) button.classList.add("is-offered");
      button.addEventListener("click", () => {
        if (isBusy()) return;
        if (["wild", "wild4", "shuffle"].includes(card.kind)) {
          pendingCardId = card.id;
          colorDialog.showModal();
        } else {
          send({ action: "play", card_id: card.id });
        }
      });
      hand.append(button);
    });
    byId("draw-pile").onclick = () => send({ action: "draw" });
    byId("draw-button").onclick = () => send({ action: "draw" });
    byId("pass-button").onclick = () => send({ action: "pass" });
    byId("challenge-button").onclick = () => send({ action: "challenge" });
    byId("accept-button").onclick = () => send({ action: "accept" });
    byId("call-uno").onclick = () => send({ action: "call_uno" });
    byId("new-round").onclick = () => send({ action: "new_round" });
    byId("draw-button").hidden = !myTurn || state.round_over || Boolean(state.challenge || state.draw_offer_id);
    byId("pass-button").hidden = !myTurn || state.round_over || !state.draw_offer_id;
    byId("challenge-button").hidden = !myTurn || !state.challenge;
    byId("accept-button").hidden = !myTurn || !state.challenge;
    byId("call-uno").hidden = !myTurn || !state.uno_pending;
    byId("uno-control").hidden = !state.uno_announce_required;
    byId("new-round").hidden = !state.round_over || state.game_over || !state.is_host;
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
    updateControls();
  };

  const updateControls = () => {
    const busy = isBusy();
    const aiTurnPending = Boolean(state?.ai_turn_pending);
    byId("start-game").disabled = busy || aiTurnPending;
    byId("draw-pile").disabled = busy || aiTurnPending || !state || state.status !== "game" ||
      !state.players.find((player) => player.is_you)?.is_current ||
      state.round_over || Boolean(state.challenge || state.draw_offer_id);
    ["draw-button", "pass-button", "challenge-button", "accept-button", "call-uno", "new-round"]
      .forEach((id) => { byId(id).disabled = busy || aiTurnPending; });
    byId("declare-uno").disabled = busy || !state?.uno_announce_required;
    byId("hand").querySelectorAll("button").forEach((button) => {
      const card = state?.hand.find((item) => item.id === button.dataset.cardId);
      const myTurn = Boolean(state?.players.find((player) => player.is_you)?.is_current);
      button.disabled = busy || aiTurnPending || !myTurn || state.round_over || Boolean(state.challenge) ||
        (state.draw_offer_id ? card?.id !== state.draw_offer_id : false);
    });
  };

  byId("start-game").addEventListener("click", () => send({ action: "start" }));
  byId("declare-uno").addEventListener("click", () => send({ action: "announce_uno" }));
  colorDialog.querySelectorAll("[data-color]").forEach((button) => {
    button.addEventListener("click", () => {
      colorDialog.close();
      if (pendingCardId) send({ action: "play", card_id: pendingCardId, color: button.dataset.color });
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
  window.addEventListener("pagehide", () => {
    if (aiTimer !== null) window.clearTimeout(aiTimer);
    aiTimer = null;
    scheduledAiTurn = null;
    if (socket?.readyState === WebSocket.OPEN) socket.close();
  });
  connect();
})();
