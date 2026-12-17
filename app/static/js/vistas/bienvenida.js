// Activar las cuentas de usuario: el dueño crea su cuenta de administrador. Sus datos fiscales
// actuales pasan a ser su primer RFC.
import { api } from "../api.js";
import { el } from "../dom.js";
import { cuenta } from "../estado.js";

export function montar(contenedor) {
  if (!cuenta.puede_activar_cuentas) {
    location.hash = "#/nueva";
    return;
  }
  const correo = el("input", { id: "admin-email", type: "email", autocomplete: "username", required: true });
  const clave = el("input", { id: "admin-password", type: "password", autocomplete: "new-password", required: true,
    "aria-describedby": "ayuda-admin-password" });
  const repetir = el("input", { id: "admin-repetir", type: "password", autocomplete: "new-password", required: true });
  const error = el("p", { clase: "ayuda error", role: "alert" });
  const boton = el("button", { type: "submit", clase: "btn" }, "Crear mi cuenta");
  contenedor.append(
    el("h1", {}, "Activa las cuentas de usuario"),
    el("p", { clase: "subtitulo" }, "Crea tu cuenta de administrador. Después podrás invitar a otras personas; cada una tendrá sus propios RFC y facturas."),
    el("form", { clase: "tarjeta datos", novalidate: true, on: { submit: crear } },
      el("ul", { clase: "lista-pasos" },
        el("li", {}, "Desde ahora entrarás con tu correo y esta contraseña, no con la clave del servidor."),
        el("li", {}, "Tus datos fiscales actuales pasan a ser tu primer RFC."),
        el("li", {}, "El bot de Telegram y la API_KEY siguen funcionando con tu cuenta.")),
      el("div", { clase: "rejilla" },
        el("div", { clase: "campo ancho" }, el("label", { for: "admin-email" }, "Tu correo"), correo),
        el("div", { clase: "campo" }, el("label", { for: "admin-password" }, "Contraseña"), clave,
          el("p", { clase: "ayuda", id: "ayuda-admin-password" }, "Al menos 10 caracteres.")),
        el("div", { clase: "campo" }, el("label", { for: "admin-repetir" }, "Repite la contraseña"), repetir)),
      error,
      el("div", { clase: "acciones" }, boton)));

  async function crear(evento) {
    evento.preventDefault();
    error.textContent = "";
    if (!correo.value.includes("@")) { error.textContent = "Escribe tu correo."; correo.focus(); return; }
    if (clave.value.length < 10) { error.textContent = "La contraseña debe tener al menos 10 caracteres."; clave.focus(); return; }
    if (clave.value !== repetir.value) { error.textContent = "Las contraseñas no coinciden."; repetir.select(); return; }
    boton.disabled = true;
    try {
      await api("POST", "/cuenta/inicial", { email: correo.value.trim(), password: clave.value });
    } catch (e) {
      boton.disabled = false;
      error.textContent = Array.isArray(e.detalle) ? "Revisa el correo." : e.message;
      return;
    }
    location.hash = "#/usuarios";
  }
}
