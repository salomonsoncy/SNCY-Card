(() => {
  if (document.body.dataset.authenticated !== "true") return;

  const scheme = window.location.protocol === "https:" ? "wss:" : "ws:";
  const socket = new WebSocket(`${scheme}//${window.location.host}/ws/presence/`);
  const labels = {
    online: "En ligne",
    in_game: "En partie",
    offline: "Hors ligne",
  };
  let activeInvitationToken = null;

  const updatePresence = (userId, status) => {
    document.querySelectorAll(".friend-status").forEach((element) => {
      if (element.dataset.userId === String(userId)) {
        element.dataset.status = status;
        element.textContent = labels[status] || labels.offline;
      }
    });
  };

  const showInvitation = (message) => {
    const notice = document.getElementById("friend-notice");
    if (!notice) return;
    activeInvitationToken = message.token;
    notice.replaceChildren();
    const text = document.createElement("span");
    text.textContent = `${message.username} vous invite à jouer.`;
    notice.append(text);
    ["accept", "decline"].forEach((action) => {
      const form = document.createElement("form");
      form.method = "post";
      form.action = document.body.dataset[`direct${action === "accept" ? "Accept" : "Decline"}Template`]
        .replace("TOKEN", encodeURIComponent(message.token));
      const csrf = document.querySelector("#direct-invite-csrf [name=csrfmiddlewaretoken]");
      if (csrf) {
        const hidden = document.createElement("input");
        hidden.type = "hidden";
        hidden.name = "csrfmiddlewaretoken";
        hidden.value = csrf.value;
        form.append(hidden);
      }
      const button = document.createElement("button");
      button.className = `button ${action === "accept" ? "button-primary" : "button-outline"}`;
      button.type = "submit";
      button.textContent = action === "accept" ? "Accepter" : "Refuser";
      form.append(button);
      notice.append(form);
    });
    notice.hidden = false;
    window.setTimeout(() => {
      if (activeInvitationToken !== message.token) return;
      activeInvitationToken = null;
      notice.replaceChildren(document.createTextNode("Cette invitation a expiré."));
    }, (message.expires_in || 60) * 1000);
  };

  socket.addEventListener("message", (event) => {
    const message = JSON.parse(event.data);
    if (message.type === "presence" && message.user_id) {
      updatePresence(message.user_id, message.status);
    }
    if (message.type === "presence.init") {
      message.friends.forEach((friend) =>
        updatePresence(friend.user_id, friend.status),
      );
    }
    if (message.type === "notification" && message.event === "friend_request") {
      const notice = document.getElementById("friend-notice");
      if (notice) {
        notice.hidden = false;
        notice.textContent = `${message.username} vous a envoyé une demande d’ami. Consultez votre liste d’amis.`;
      }
    }
    if (message.type === "notification" && message.event === "direct_invite") {
      showInvitation(message);
    }
    if (message.type === "notification" && message.event === "direct_game_started") {
      window.location.assign(message.url);
    }
    if (message.type === "notification" && message.event === "direct_invite_busy") {
      const notice = document.getElementById("friend-notice");
      if (notice) {
        notice.hidden = false;
        notice.textContent = `${message.username} vous a invité, mais vous êtes déjà en partie.`;
      }
    }
    if (message.type === "notification" && message.event === "direct_invite_declined") {
      const notice = document.getElementById("friend-notice");
      if (notice) {
        notice.hidden = false;
        notice.textContent = `${message.username} a refusé l’invitation.`;
      }
    }
    if (
      message.type === "notification" &&
      message.event === "direct_invite_closed" &&
      activeInvitationToken === message.token
    ) {
      const notice = document.getElementById("friend-notice");
      if (notice) {
        activeInvitationToken = null;
        notice.hidden = false;
        notice.textContent = "Cette invitation a été utilisée par un autre joueur.";
      }
    }
  });
})();
