const form = document.querySelector("#account-form");
const message = document.querySelector("#form-message");
const username = document.querySelector("#username");

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const value = username.value.trim();

  // This is only a usability check. The backend must validate all input.
  if (!/^[a-zA-Z0-9._-]{1,64}$/.test(value)) {
    message.textContent = "Enter a valid username.";
    return;
  }

  message.textContent = `Prototype address: ${value}@${window.MAIL_CONFIG.emailDomain}`;
});
