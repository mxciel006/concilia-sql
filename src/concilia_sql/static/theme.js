// Without a choice, the page follows the theme of the system. The choice made
// with the button is kept in this browser.
const root = document.documentElement;
const systemDark = window.matchMedia("(prefers-color-scheme: dark)");

const saved = localStorage.getItem("theme");
if (saved === "light" || saved === "dark") {
  root.dataset.theme = saved;
}

function otherTheme() {
  const current = root.dataset.theme ?? (systemDark.matches ? "dark" : "light");
  return current === "dark" ? "light" : "dark";
}

document.addEventListener("DOMContentLoaded", () => {
  const button = document.getElementById("theme");
  const showName = () => {
    button.textContent = otherTheme() === "dark" ? "Tema escuro" : "Tema claro";
  };
  button.addEventListener("click", () => {
    root.dataset.theme = otherTheme();
    localStorage.setItem("theme", root.dataset.theme);
    showName();
  });
  systemDark.addEventListener("change", showName);
  showName();
  button.hidden = false;
});
