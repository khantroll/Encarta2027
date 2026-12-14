// Shell-only script (trusted, served from the shell origin). Archive content never runs scripts.
document.getElementById("back").addEventListener("click", () => history.back());
document.getElementById("forward").addEventListener("click", () => history.forward());
