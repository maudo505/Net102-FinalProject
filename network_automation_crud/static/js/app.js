const toggle = document.getElementById("themeToggle");
if (toggle) {
  if (localStorage.getItem("netauto-theme") === "dark") document.body.classList.add("dark");
  toggle.addEventListener("click", () => {
    document.body.classList.toggle("dark");
    localStorage.setItem("netauto-theme", document.body.classList.contains("dark") ? "dark" : "light");
  });
}
