// Elegir contraseña desde un enlace de invitación o de restablecimiento (sin sesión).
import { api } from "../api.js";
import { el } from "../dom.js";
import { reproducir } from "../movimiento.js";

export function montar(contenedor, token) {
  const titulo = el("h1", { id: "titulo-enlace" }, "Elige tu contraseña");
  const correo = el("p", { clase: "ayuda" });
  const clave = el("input", { id: "nueva", type: "password", autocomplete: "new-password", minlength: 10, required: true,
    "aria-describedby": "ayuda-nueva" });
  const repetir = el("input", { id: "repetir", type: "password", autocomplete: "new-password", required: true,
    "aria-describedby": "enlace-error" });
  const error = el("p", { clase: "ayuda error", role: "alert", id: "enlace-error" });
  const boton = el("button", { type: "submit", clase: "btn" }, "Guardar y entrar");
  const formulario = el("form", { clase: "boleto ticket-termico", on: { submit: guardar }, "aria-labelledby": "titulo-enlace" },
    titulo, correo,
    el("div", { clase: "campo" }, el("label", { for: "nueva" }, "Contraseña nueva"), clave,
      el("p", { clase: "ayuda", id: "ayuda-nueva" }, "Al menos 10 caracteres.")),
    el("div", { clase: "campo" }, el("label", { for: "repetir" }, "Repite la contraseña"), repetir, error),
    boton);
  const clip = el("div", { clase: "boleto-clip" }, formulario);
  contenedor.append(el("div", { clase: "login" }, el("div", { clase: "ranura" }, clip)));
  cargar();

  async function cargar() {
    formulario.hidden = true;
    try {
      const r = await api("POST", "/enlaces/ver", { token: token || "" });
      correo.textContent = `Cuenta: ${r.email}`;
      titulo.textContent = r.nuevo ? "Bienvenido a TicketIA" : "Elige tu contraseña";
      formulario.hidden = false;
      clave.focus({ preventScroll: true });
    } catch (e) {
      contenedor.querySelector(".login").replaceChildren(el("div", { clase: "tarjeta" },
        el("h1", {}, "Enlace no válido"),
        el("p", {}, e.status === 404 ? e.message : "No se pudo revisar el enlace; intenta en un momento."),
        el("a", { href: "#/login", clase: "btn sec" }, "Ir a entrar")));
    }
  }

  async function guardar(evento) {
    evento.preventDefault();
    error.textContent = "";
    if (clave.value.length < 10) {
      error.textContent = "La contraseña debe tener al menos 10 caracteres.";
      clave.focus();
      return;
    }
    if (clave.value !== repetir.value) {
      error.textContent = "Las contraseñas no coinciden.";
      reproducir(clip, "temblar");
      repetir.select();
      return;
    }
    boton.disabled = true;
    try {
      await api("POST", "/enlaces/usar", { token, password: clave.value });
    } catch (e) {
      boton.disabled = false;
      error.textContent = e.message;
      return;
    }
    location.hash = "#/perfil";
  }
}
