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
    // «Сохранить текст» отправляет форму на другой адрес — баннер поиска не нужен.
    if (
      submitter &&
      submitter.formAction &&
      !submitter.formAction.includes("/liquidity-pairs/generate")
    ) {
      return;
    }
    startedAt = Date.now();
    pairBanner.hidden = false;
    window.scrollTo({ top: 0, behavior: "smooth" });
    if (submitter) submitter.textContent = "Ищу пары…";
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
