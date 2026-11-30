// Profil fotoğrafı: seçilen resim tarayıcıda kare kırpılıp 256 piksele küçültülür, JPG olarak yüklenir.
(function () {
  var input = document.querySelector("[data-avatar-upload]");
  if (!input) return;
  var err = document.querySelector("[data-avatar-error]");
  input.addEventListener("change", function () {
    var file = input.files && input.files[0];
    if (!file) return;
    var reader = new FileReader();
    reader.onload = function () {
      var img = new Image();
      img.onload = function () {
        var side = Math.min(img.naturalWidth, img.naturalHeight);
        var c = document.createElement("canvas");
        c.width = c.height = 256;
        c.getContext("2d").drawImage(img, (img.naturalWidth - side) / 2, (img.naturalHeight - side) / 2, side, side, 0, 0, 256, 256);
        c.toBlob(function (blob) {
          var fd = new FormData();
          fd.append("foto", blob, "foto.jpg");
          fetch(input.dataset.avatarUpload, { method: "POST", credentials: "same-origin", body: fd })
            .then(function (r) { if (r.ok) location.reload(); else err.hidden = false; })
            .catch(function () { err.hidden = false; });
        }, "image/jpeg", 0.86);
      };
      img.onerror = function () { err.hidden = false; };
      img.src = reader.result;
    };
    reader.readAsDataURL(file);
  });
})();
