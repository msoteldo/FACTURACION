// Enrutador por hash: #/login, #/nueva, #/trabajo/<id>, #/perfil, #/usuarios, #/enlace/<token>,
// #/bienvenida.
// Cada vista exporta montar(contenedor, parametro) y puede devolver una función para desmontarla
// (detener timers y consultas al cambiar de vista).
import { api } from "./api.js";
import { el } from "./dom.js";
import { cuenta } from "./estado.js";
import { reproducir } from "./movimiento.js";
import * as bienvenida from "./vistas/bienvenida.js";
import * as enlace from "./vistas/enlace.js";
import * as login from "./vistas/login.js";
import * as nueva from "./vistas/nueva.js";
import * as perfil from "./vistas/perfil.js";
import * as trabajo from "./vistas/trabajo.js";
import * as usuarios from "./vistas/usuarios.js";

const VISTAS = { login, nueva, trabajo, perfil, usuarios, enlace, bienvenida };
// Vistas sin sesión: entrar y elegir contraseña desde un enlace de invitación.
const PUBLICAS = new Set(["login", "enlace"]);
const contenedor = document.getElementById("vista");
const barra = document.getElementById("barra");
let desmontar = null;
let turno = 0;
let razonCargada = false;

function iniciales(nombre) {
  return nombre.split(/\s+/).filter((p) => /^[A-ZÁÉÍÓÚÑ]/i.test(p)).slice(0, 2).map((p) => p[0]).join("").toUpperCase();
}

function pintarNombre(nombre, siglas) {
  document.getElementById("cuenta-nombre").textContent = nombre;
  const avatar = document.getElementById("avatar");
  avatar.textContent = siglas;
  avatar.hidden = !siglas;
}

// Con cuentas de usuario se muestra el correo. Sin ellas, la razón social, que se pide una sola
// vez por carga de página (GET /perfil toca la base).
async function cargarCuenta() {
  barra.querySelector("[data-vista='usuarios']").hidden = !(cuenta.multiusuario && cuenta.admin);
  pintarAvisoCuentas();
  if (cuenta.multiusuario) {
    pintarNombre(cuenta.email, cuenta.email.slice(0, 1).toUpperCase());
    return;
  }
  if (razonCargada) return;
  razonCargada = true;
  try {
    const r = await api("GET", "/perfil");
    const nombre = (r.datos && r.datos.razon_social) || "";
    pintarNombre(nombre, iniciales(nombre));
  } catch {
    razonCargada = false;               // sin base o sin sesión: se reintenta en la siguiente carga
  }
}

// Con base de datos y sin cuentas, el dueño puede activar las cuentas de usuario.
function pintarAvisoCuentas() {
  const aviso = document.getElementById("aviso-cuentas");
  const mostrar = cuenta.puede_activar_cuentas && location.hash !== "#/bienvenida";
  aviso.hidden = !mostrar;
  if (mostrar && !aviso.childElementCount) {
    aviso.append(el("span", {}, "Ya puedes invitar a otras personas a TicketIA. "),
      el("a", { href: "#/bienvenida" }, "Activa las cuentas de usuario"));
  }
}

function marcarPestana(nombre) {
  barra.querySelectorAll("[data-vista]").forEach((a) => {
    if (a.dataset.vista === nombre) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
}

async function navegar() {
  const [nombre, parametro] = location.hash.replace(/^#\/?/, "").split("/");
  if (!VISTAS[nombre]) {
    location.hash = "#/nueva";
    return;
  }
  const mio = ++turno;
  if (desmontar) desmontar();
  desmontar = null;
  contenedor.replaceChildren();
  barra.hidden = PUBLICAS.has(nombre);
  document.getElementById("aviso-cuentas").hidden = true;
  marcarPestana(nombre);
  if (!PUBLICAS.has(nombre)) {
    let r;
    try {
      r = await api("GET", "/sesion");  // sin sesión, api() manda a #/login
    } catch {
      return;
    }
    if (mio !== turno) return;          // el usuario ya cambió de vista
    Object.assign(cuenta, r);
    cargarCuenta();
  }
  desmontar = VISTAS[nombre].montar(contenedor, parametro ? decodeURIComponent(parametro) : undefined) || null;
  reproducir(contenedor, "entrando");
  // Lectores de pantalla: el foco va al título de la pantalla nueva (en el login, al campo).
  const titulo = contenedor.querySelector("h1");
  if (titulo && !PUBLICAS.has(nombre)) {
    titulo.tabIndex = -1;
    titulo.focus({ preventScroll: true });
  }
}

document.getElementById("salir").addEventListener("click", async () => {
  try { await api("DELETE", "/sesion"); } catch { /* la cookie se borra igual al vencer */ }
  razonCargada = false;                 // la siguiente sesión puede ser de otra cuenta
  location.hash = "#/login";
});

window.addEventListener("hashchange", navegar);
navegar();
