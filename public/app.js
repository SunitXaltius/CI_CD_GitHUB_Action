document.addEventListener("DOMContentLoaded", () => {
  const info = document.getElementById("runtime-info");
  const btn = document.getElementById("cta");

  if (info) {
    const now = new Date().toISOString();
    info.textContent = `Client runtime initialized at ${now}`;
  }

  if (btn) {
    btn.addEventListener("click", () => alert("It works! 🚀"));
  }
});
