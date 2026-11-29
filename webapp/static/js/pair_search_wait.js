const pairForm = document.getElementById("pair-generate-form");
const pairBanner = document.getElementById("pair-search-banner");
if (pairForm && pairBanner) {
  let startedAt = 0;

  function tick() {
    const timer = document.getElementById("pair-search-timer");
    if (!timer) return;
    const seconds = Math.max(0, Math.floor((Date.now() - startedAt) / 1000));
    timer.textContent = String(seconds);
    const hint = document.getElementById("pair-search-hint");
    if (hint && seconds > 45) hint.hidden = false;
  }

  pairForm.addEventListener("submit", (event) => {
    const submitter = event.submitter;
    const action = submitter && submitter.formAction ? submitter.formAction : "";
    const isPublish = action.includes("/liquidity-pairs/publish");
    const isGenerate =
      action.includes("/liquidity-pairs/generate") || action === "";
    // «Сохранить текст» отправляет форму на другой адрес — баннер не нужен.
    if (!isGenerate && !isPublish) {
      return;
    }
    const title = document.getElementById("pair-search-title");
    const note = document.getElementById("pair-search-note");
    if (isPublish) {
      if (title) title.textContent = "Отправляю пары в Telegram…";
      if (note) {
        note.textContent =
          "Публикация в группу занимает несколько секунд. Не закрывайте страницу.";
      }
    } else {
      if (title) title.textContent = "Идёт поиск пар ликвидности…";
      if (note) {
        note.textContent =
          "Запрашиваю Raydium API и подбираю пары без повторов. Обычно занимает 10–30 секунд, не закрывайте страницу.";
      }
    }
    startedAt = Date.now();
    pairBanner.hidden = false;
    window.scrollTo({ top: 0, behavior: "smooth" });
    if (submitter) submitter.textContent = isPublish ? "Публикую…" : "Ищу пары…";
    tick();
    window.setInterval(tick, 1000);
    // Отключаем кнопки после того, как браузер начал отправку формы,
    // чтобы не потерять formaction нажатой кнопки.
    window.setTimeout(() => {
      pairForm.querySelectorAll("button[type=submit]").forEach((button) => {
        button.disabled = true;
      });
    }, 0);
  });
}
