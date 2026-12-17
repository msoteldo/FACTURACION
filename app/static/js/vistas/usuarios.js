// Administración: invitar personas, mandar enlaces para elegir contraseña y desactivar cuentas.
// No hay envío de correos: el enlace se copia y se manda a mano (WhatsApp, correo).
import { api } from "../api.js";
import { el, vaciar } from "../dom.js";
import { cuenta } from "../estado.js";
import { avisar } from "../toast.js";

export function montar(contenedor) {
  if (!cuenta.multiusuario || !cuenta.admin) {
    location.hash = "#/nueva";
    return;
  }
  const correo = el("input", { id: "invitar-email", type: "email", autocomplete: "off", required: true });
  const esAdmin = el("input", { id: "invitar-admin", type: "checkbox" });
  const error = el("p", { clase: "ayuda error", role: "alert" });
  const enlace = el("div", { "aria-live": "polite" });
  const lista = el("div", { clase: "usuarios-lista" });
  contenedor.append(
    el("h1", {}, "Usuarios"),
    el("p", { clase: "subtitulo" }, "Invita a otras personas. Cada una tiene sus propios RFC y solo ve sus facturas."),
    el("form", { clase: "tarjeta datos", novalidate: true, on: { submit: invitar } },
      el("div", { clase: "rejilla" },
        el("div", { clase: "campo ancho" }, el("label", { for: "invitar-email" }, "Correo de la persona"), correo),
        el("label", { clase: "casilla", for: "invitar-admin" }, esAdmin, " Administrador (puede invitar y usar OXXO)")),
      error,
      el("div", { clase: "acciones" }, el("button", { type: "submit", clase: "btn" }, "Crear invitación"))),
    enlace,
    lista);
  cargar();

  function mostrarEnlace(url, para) {
    const campo = el("input", { type: "text", readonly: true, value: url, clase: "mono", "aria-label": `Enlace para ${para}` });
    vaciar(enlace, el("div", { clase: "tarjeta enlace-generado" },
      el("p", {}, `Manda este enlace a ${para}. Sirve una sola vez y vence en 7 días.`),
      el("div", { clase: "enlace-copiar" }, campo,
        el("button", { type: "button", clase: "btn sec", on: { click: () => copiar(campo) } }, "Copiar"))));
    campo.focus();
    campo.select();
  }

  async function copiar(campo) {
    try {
      await navigator.clipboard.writeText(campo.value);
      avisar("Enlace copiado.");
    } catch {
      campo.select();
      avisar("Selecciona el enlace y cópialo.", "error");
    }
  }

  async function cargar() {
    let usuarios;
    try {
      usuarios = await api("GET", "/admin/usuarios");
    } catch (e) {
      if (e.status !== 401) avisar(e.message, "error");
      return;
    }
    vaciar(lista, el("table", { clase: "tabla" },
      el("thead", {}, el("tr", {}, el("th", {}, "Correo"), el("th", {}, "Rol"), el("th", {}, "Estado"), el("th", {}, el("span", { clase: "solo-lector" }, "Acciones")))),
      el("tbody", {}, usuarios.map((u) => el("tr", {},
        el("td", {}, u.email),
        el("td", {}, u.admin ? "Administrador" : "Usuario"),
        el("td", {}, !u.activo ? "Desactivado" : u.pendiente ? "Invitación pendiente" : "Activo"),
        el("td", {}, el("div", { clase: "acciones-fila" },
          u.activo ? el("button", { type: "button", clase: "btn sec chico", on: { click: () => nuevoEnlace(u) } },
            u.pendiente ? "Nuevo enlace" : "Restablecer contraseña") : null,
          u.email === cuenta.email ? null : el("button", { type: "button", clase: "btn sec chico",
            on: { click: () => cambiarActivo(u) } }, u.activo ? "Desactivar" : "Activar"))))))));
  }

  async function invitar(evento) {
    evento.preventDefault();
    error.textContent = "";
    if (!correo.value.includes("@")) { error.textContent = "Escribe un correo válido."; correo.focus(); return; }
    try {
      const r = await api("POST", "/admin/usuarios", { email: correo.value.trim(), admin: esAdmin.checked });
      mostrarEnlace(r.enlace, r.usuario.email);
      correo.value = "";
      esAdmin.checked = false;
      cargar();
    } catch (e) {
      error.textContent = Array.isArray(e.detalle) ? "Escribe un correo válido." : e.message;
    }
  }

  async function nuevoEnlace(u) {
    try {
      const r = await api("POST", `/admin/usuarios/${u.id}/enlace`);
      mostrarEnlace(r.enlace, u.email);
    } catch (e) {
      avisar(e.message, "error");
    }
  }

  async function cambiarActivo(u) {
    try {
      await api("PATCH", `/admin/usuarios/${u.id}`, { activo: !u.activo });
      avisar(u.activo ? `Cuenta de ${u.email} desactivada.` : `Cuenta de ${u.email} activada.`);
      cargar();
    } catch (e) {
      avisar(e.message, "error");
    }
  }
}
