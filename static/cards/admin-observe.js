(() => {
  const root = document.getElementById("observer");
  if (!root) return;

  const render = (data) => {
    document.getElementById("observer-current-player").textContent = data.current_player;
    document.getElementById("observer-history").textContent =
      `Dernières actions : ${data.history.join(" · ")}`;

    const scores = document.getElementById("observer-scores");
    scores.replaceChildren();
    data.scores.forEach((entry) => {
      const row = document.createElement("div");
      row.className = "score-row";
      row.textContent = `${entry.name} — ${entry.score} points`;
      scores.append(row);
    });

    const hands = document.getElementById("observer-hands");
    hands.replaceChildren();
    data.players.forEach((player) => {
      const section = document.createElement("article");
      section.className = "mode-card";
      const title = document.createElement("h2");
      title.textContent = `${player.name}${player.is_current ? " — à jouer" : ""}`;
      const hand = document.createElement("div");
      hand.className = "hand observer-hand";
      hand.setAttribute("aria-label", `Main de ${player.name}`);
      player.cards.forEach((card) => {
        const color = ["red", "yellow", "green", "blue"].includes(card.color)
          ? `card-${card.color}`
          : "card-wild";
        const cardElement = document.createElement("div");
        cardElement.className = `sncy-card hand-card ${color}`;
        cardElement.setAttribute("aria-label", card.label);
        const corner = document.createElement("span");
        corner.className = "card-corner";
        corner.textContent = card.label;
        const center = document.createElement("span");
        center.className = "card-center";
        const mark = document.createElement("span");
        mark.className = "card-center-mark";
        mark.textContent = card.label;
        center.append(mark);
        const lower = document.createElement("span");
        lower.className = "card-corner card-corner-lower";
        lower.textContent = card.label;
        cardElement.append(corner, center, lower);
        hand.append(cardElement);
      });
      section.append(title, hand);
      hands.append(section);
    });
  };

  const refresh = async () => {
    try {
      const response = await fetch(document.body.dataset.liveUrl, {
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      if (!response.ok) throw new Error("Observation indisponible.");
      render(await response.json());
      document.getElementById("observer-status").textContent = "";
    } catch {
      document.getElementById("observer-status").textContent =
        "Actualisation temporairement indisponible.";
    } finally {
      window.setTimeout(refresh, 2000);
    }
  };

  refresh();
})();
