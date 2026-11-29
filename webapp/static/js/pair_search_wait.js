const pairForm = document.getElementById("pair-generate-form");
const pairProgress = document.getElementById("pair-progress");

if (pairForm && pairProgress) {
  const title = document.getElementById("pair-progress-title");
  const note = document.getElementById("pair-progress-note");
  const timer = document.getElementById("pair-progress-timer");
  const hint = document.getElementById("pair-progress-hint");

  const MODES = {
    generate: {
      title: "Ищу пары ликвидности…",
      note: "Запрашиваю Raydium API и подбираю пары без повторов. Обычно занимает 10–30 секунд, не закрывайте страницу.",
      button: "Ищу пары…",
      slowAfter: 45,
    },
    save: {
      title: "Сохраняю текст…",
      note: "Отправляю текст пар в CRM. Обычно занимает меньше секунды.",
      button: "Сохраняю…",
      slowAfter: 10,
    },
    publish: {
      title: "Публикую пары в Telegram…",
      note: "Отправляю сообщение в группу. Обычно занимает несколько секунд, не закрывайте страницу.",
      button: "Публикую…",
      slowAfter: 30,
    },
  };

  let startedAt = 0;
  let slowAfter = 45;
  let intervalId = null;
  let state = "idle";
  let pendingButton = null;
  let allowNativeSubmit = false;

  function tick() {
    if (!timer) return;
    const seconds = Math.max(0, Math.floor((Date.now() - startedAt) / 1000));
    timer.textContent = String(seconds);
    if (hint && seconds > slowAfter) hint.hidden = false;
  }

  function resetProgress() {
    if (intervalId !== null) {
      window.clearInterval(intervalId);
      intervalId = null;
    }
    pairProgress.hidden = true;
    pairForm.removeAttribute("aria-busy");
    pairForm.querySelectorAll("button[data-progress]").forEach((button) => {
      if (button.dataset.originalText) {
        button.textContent = button.dataset.originalText;
        delete button.dataset.originalText;
      }
    });
    state = "idle";
    pendingButton = null;
    allowNativeSubmit = false;
  }

  function showProgress(button, mode) {
    const config = MODES[mode];
    if (title) title.textContent = config.title;
    if (note) note.textContent = config.note;
    if (timer) timer.textContent = "0";
    if (hint) hint.hidden = true;
    slowAfter = config.slowAfter;
    startedAt = Date.now();
    pairProgress.hidden = false;
    pairForm.setAttribute("aria-busy", "true");
    if (button) {
      if (!button.dataset.originalText) {
        button.dataset.originalText = button.textContent;
      }
      button.textContent = config.button;
    }
    if (intervalId !== null) window.clearInterval(intervalId);
    intervalId = window.setInterval(tick, 1000);
    tick();
  }

  // При возврате на страницу из кеша браузера сбрасываем зависший прогресс.
  window.addEventListener("pageshow", resetProgress);

  pairForm.addEventListener("submit", (event) => {
    if (allowNativeSubmit) {
      allowNativeSubmit = false;
      return;
    }

    const button = event.submitter || pendingButton;
    const mode = button && button.dataset.progress;
    if (!mode || !MODES[mode]) {
      return;
    }

    event.preventDefault();
    if (state !== "idle") return;

    state = "pending";
    pendingButton = button;
    showProgress(button, mode);

    // Даём браузеру отрисовать прогресс до отправки запроса. Для сохранения
    // пауза чуть больше, иначе ответ приходит быстрее, чем виден статус.
    const delay = mode === "save" ? 400 : 80;
    window.setTimeout(() => {
      if (state !== "pending") return;
      state = "sending";
      allowNativeSubmit = true;
      try {
        if (typeof pairForm.requestSubmit === "function") {
          pairForm.requestSubmit(button);
          // Сбрасываем флаг на случай, если форма не прошла валидацию
          // и навигация не началась.
          window.setTimeout(() => {
            allowNativeSubmit = false;
          }, 0);
        } else {
          if (button && button.formAction) pairForm.action = button.formAction;
          pairForm.submit();
          allowNativeSubmit = false;
        }
      } catch (error) {
        resetProgress();
      }
    }, delay);
  });
}
