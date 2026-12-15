// Started from the home screen, this page is only the door: its address brought the token, the server set the cookie.
if (navigator.standalone || matchMedia("(display-mode: standalone)").matches) location.replace("/");

const field = document.getElementById("status-url");
const button = document.getElementById("copy");
field.textContent = `${location.origin}/status${location.search}`;
button.addEventListener("click", () => {
  // navigator.clipboard needs https, so select the address and copy it the old way.
  getSelection().selectAllChildren(field);
  button.textContent = document.execCommand("copy") ? "Kopiert" : "Markiert, jetzt kopieren";
});
