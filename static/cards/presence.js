(() => {
  if (document.body.dataset.authenticated !== "true") return;

  const scheme = window.location.protocol === "https:" ? "wss:" : "ws:";
  const socket = new WebSocket(`${scheme}//${window.location.host}/ws/presence/`);
  const labels = {
    online: "En ligne",
    in_game: "En partie",
    offline: "Hors ligne",
  };

  const updatePresence = (userId, status) => {
    document.querySelectorAll(".friend-status").forEach((element) => {
      if (element.dataset.userId === String(userId)) {
        element.dataset.status = status;
        element.textContent = labels[status] || labels.offline;
      }
    });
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
  });
})();
