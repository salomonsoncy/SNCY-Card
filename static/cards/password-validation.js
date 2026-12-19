(() => {
  const form = document.getElementById("registration-form");
  if (!form) return;

  const username = document.getElementById("id_username");
  const email = document.getElementById("id_email");
  const password = document.getElementById("id_password1");
  const confirmation = document.getElementById("id_password2");
  const submitButton = document.getElementById("register-submit");
  const toggleButton = document.getElementById("toggle-password-visibility");
  const matchMessage = document.getElementById("password-match");
  const checkMessage = document.getElementById("password-check-message");
  const csrfToken = form.querySelector("[name=csrfmiddlewaretoken]").value;
  const ruleItems = new Map(
    Array.from(form.querySelectorAll("[data-rule]")).map((item) => [
      item.dataset.rule,
      item,
    ]),
  );
  const otherDigitRanges = [
    [0x00b2, 0x00b3], [0x00b9, 0x00b9], [0x1369, 0x1371], [0x19da, 0x19da],
    [0x2070, 0x2070], [0x2074, 0x2079], [0x2080, 0x2089], [0x2460, 0x2468],
    [0x2474, 0x247c], [0x2488, 0x2490], [0x24ea, 0x24ea], [0x24f5, 0x24fd],
    [0x24ff, 0x24ff], [0x2776, 0x277e], [0x2780, 0x2788], [0x278a, 0x2792],
    [0x10a40, 0x10a43], [0x10e60, 0x10e68], [0x11052, 0x1105a],
    [0x1f100, 0x1f10a],
  ];
  const decimalDigit = /^\p{Decimal_Number}$/u;
  const serverRules = { similar: false, common: false };
  let debounceTimer;
  let requestController;
  let requestSequence = 0;
  let requestPending = false;

  function setRule(name, valid) {
    const item = ruleItems.get(name);
    if (!item) return;
    item.dataset.valid = String(valid);
    item.querySelector(".password-rule-state").textContent = valid ? "✓" : "✗";
  }

  function isDjangoDigit(character) {
    const codePoint = character.codePointAt(0);
    return (
      decimalDigit.test(character) ||
      otherDigitRanges.some(([first, last]) => codePoint >= first && codePoint <= last)
    );
  }

  function isValidForSubmit() {
    const localRulesValid =
      Array.from(password.value).length >= 12 &&
      !(password.value && Array.from(password.value).every(isDjangoDigit));
    const confirmationMatches =
      confirmation.value.length > 0 && password.value === confirmation.value;
    return (
      localRulesValid &&
      serverRules.similar &&
      serverRules.common &&
      confirmationMatches &&
      !requestPending
    );
  }

  function updateFormState() {
    const passwordValue = password.value;
    const characters = Array.from(passwordValue);
    setRule("length", characters.length >= 12);
    setRule(
      "numeric",
      passwordValue.length > 0 && !characters.every(isDjangoDigit),
    );

    const hasConfirmation = confirmation.value.length > 0;
    const matches =
      hasConfirmation && passwordValue === confirmation.value;
    matchMessage.textContent = hasConfirmation
      ? matches
        ? "Les mots de passe correspondent"
        : "Ils sont différents"
      : "";
    if (hasConfirmation) {
      matchMessage.dataset.match = String(matches);
    } else {
      delete matchMessage.dataset.match;
    }

    submitButton.disabled = !isValidForSubmit();
  }

  function resetServerRules() {
    serverRules.similar = false;
    serverRules.common = false;
    setRule("similar", false);
    setRule("common", false);
  }

  async function checkServerRules(sequence) {
    const passwordValue = password.value;
    const usernameValue = username.value;
    if (!passwordValue || !usernameValue.trim()) return;

    requestController = new AbortController();
    requestPending = true;
    checkMessage.textContent = "Vérification en cours…";
    updateFormState();

    const body = new URLSearchParams({
      username: usernameValue,
      email: email.value,
      password: passwordValue,
    });
    try {
      const response = await fetch(form.dataset.validationUrl, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
          "X-CSRFToken": csrfToken,
        },
        body,
        signal: requestController.signal,
      });
      const result = await response.json();
      if (sequence !== requestSequence) return;
      if (!response.ok) {
        throw new Error(result.error || "Vérification indisponible.");
      }

      serverRules.similar = result.similar === true;
      serverRules.common = result.common === true;
      setRule("similar", serverRules.similar);
      setRule("common", serverRules.common);
      checkMessage.textContent = "";
    } catch (error) {
      if (error.name !== "AbortError" && sequence === requestSequence) {
        resetServerRules();
        checkMessage.textContent =
          error.message || "Vérification momentanément indisponible.";
      }
    } finally {
      if (sequence === requestSequence) {
        requestPending = false;
        updateFormState();
      }
    }
  }

  function scheduleServerCheck() {
    window.clearTimeout(debounceTimer);
    if (requestController) requestController.abort();
    requestSequence += 1;
    requestPending = false;
    resetServerRules();
    updateFormState();

    if (!password.value || !username.value.trim()) {
      checkMessage.textContent = "";
      return;
    }

    checkMessage.textContent = "Vérification en attente…";
    const sequence = requestSequence;
    debounceTimer = window.setTimeout(
      () => checkServerRules(sequence),
      300,
    );
  }

  username.addEventListener("input", scheduleServerCheck);
  email.addEventListener("input", scheduleServerCheck);
  password.addEventListener("input", () => {
    updateFormState();
    scheduleServerCheck();
  });
  confirmation.addEventListener("input", updateFormState);

  toggleButton.addEventListener("click", () => {
    const reveal = password.type === "password";
    password.type = reveal ? "text" : "password";
    confirmation.type = reveal ? "text" : "password";
    toggleButton.textContent = reveal ? "Masquer" : "Afficher";
    toggleButton.setAttribute("aria-pressed", String(reveal));
  });

  form.addEventListener("submit", (event) => {
    updateFormState();
    if (!isValidForSubmit()) event.preventDefault();
  });

  updateFormState();
  if (username.value || email.value || password.value) scheduleServerCheck();
})();
