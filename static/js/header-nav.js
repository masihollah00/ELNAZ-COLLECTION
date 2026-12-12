(() => {
  const button = document.getElementById("mobileMenu");
  const nav = document.getElementById("mainNav");
  if (!button || !nav) return;
  const closeMenu = () => {
    nav.classList.remove("open");
    button.setAttribute("aria-expanded", "false");
    button.setAttribute("aria-label", "باز کردن منو");
  };
  const syncMenu = () => {
    const isOpen = nav.classList.contains("open");
    button.setAttribute("aria-expanded", String(isOpen));
    button.setAttribute("aria-label", isOpen ? "بستن منو" : "باز کردن منو");
  };
  button.addEventListener("click", syncMenu);
  nav.addEventListener("click", event => {
    if (event.target.closest("a")) closeMenu();
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && nav.classList.contains("open")) {
      closeMenu();
      button.focus();
    }
  });
  document.addEventListener("click", event => {
    if (window.matchMedia("(max-width: 820px)").matches &&
        nav.classList.contains("open") &&
        !nav.contains(event.target) && !button.contains(event.target)) closeMenu();
  });
  window.addEventListener("resize", () => {
    if (!window.matchMedia("(max-width: 820px)").matches) closeMenu();
  });
})();