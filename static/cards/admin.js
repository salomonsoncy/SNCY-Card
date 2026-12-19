(() => {
  const container = document.getElementById("admin-games");
  if (!container) return;

  const renderGames = (games) => {
    container.replaceChildren();
    if (!games.length) {
      const empty = document.createElement("p");
      empty.className = "muted";
      empty.textContent = "Aucune partie en cours.";
      container.append(empty);
      return;
    }
    games.forEach((game) => {
      const article = document.createElement("article");
      article.className = "admin-game";
      const title = document.createElement("h3");
      title.textContent = `Partie ${game.code} — tour de ${game.current_player}`;
      const players = document.createElement("p");
      players.textContent = game.players
        .map((player) => `${player.name}: ${player.card_count} cartes${player.connected ? "" : " (déconnecté)"}`)
        .join(" · ");
      const scores = document.createElement("p");
      scores.textContent = `Scores : ${game.scores.map((entry) => `${entry.name} ${entry.score}`).join(" · ")}`;
      const history = document.createElement("p");
      history.textContent = `Actions : ${game.recent_actions.join(" · ")}`;
      const observe = document.createElement("a");
      observe.className = "button button-secondary";
      observe.href = `/gestion/partie/${encodeURIComponent(game.code)}/`;
      observe.textContent = "Observer en lecture seule";
      article.append(title, players, scores, history, observe);
      container.append(article);
    });
  };

  const refresh = async () => {
    try {
      const response = await fetch(document.body.dataset.liveUrl, {
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      if (!response.ok) return;
      const data = await response.json();
      document.getElementById("connected-count").textContent = data.connected_players.length;
      document.getElementById("connected-names").textContent = data.connected_players.join(" · ");
      renderGames(data.games);
    } catch {
      document.getElementById("connected-names").textContent =
        "Actualisation temporairement indisponible.";
    } finally {
      window.setTimeout(refresh, 2000);
    }
  };

  refresh();
})();
