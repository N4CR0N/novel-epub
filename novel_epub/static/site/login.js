// Giriş: şifreyi göster/gizle.
(function () {
  var b = document.querySelector("[data-reveal]");
  if (!b) return;
  var input = document.getElementById(b.getAttribute("aria-controls"));
  b.addEventListener("click", function () {
    var show = input.type === "password";
    input.type = show ? "text" : "password";
    b.setAttribute("aria-pressed", show ? "true" : "false");
    b.textContent = show ? "Gizle" : "Göster";
    input.focus();
  });
})();
