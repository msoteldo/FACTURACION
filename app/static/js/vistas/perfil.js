// Datos fiscales del receptor. Se guardan en la base y aplican a las facturas nuevas.
// Sin cuentas de usuario hay un solo juego de datos; con cuentas, cada usuario tiene varios RFC.
import { api } from "../api.js";
import { confirmar } from "../dialogo.js";
import { el, icono, vaciar } from "../dom.js";
import { cuenta } from "../estado.js";
import { avisar } from "../toast.js";

// [id, etiqueta, ayuda, opcional, monoespaciada, ancho completo]
const GRUPOS = [
  ["Contribuyente", [
    ["rfc", "RFC", "12 caracteres para empresas, 13 para personas.", false, true, false],
    ["regimen_texto", "Régimen fiscal", "Tal como aparece en el portal, p. ej. General de Ley Personas Morales.", false, false, false],
    ["razon_social", "Razón social", "Tal como aparece en tu constancia de situación fiscal.", false, false, true],
    ["email", "Correo para recibir facturas", "Los comercios mandan aquí el XML y el PDF.", false, false, false],
  ]],
  ["Domicilio fiscal", [
    ["cp", "Código postal (CP)", "5 dígitos.", false, true, false],
    ["colonia", "Colonia", "", false, false, false],
    ["calle", "Calle", "", false, false, false],
    ["num_ext", "Número exterior", "", false, false, false],
    ["num_int", "Número interior", "Opcional.", true, false, false],
    ["referencia", "Referencia", "Opcional.", true, false, false],
    ["municipio", "Municipio o alcaldía", "", false, false, false],
    ["estado", "Estado", "", false, false, false],
  ]],
];
// Los 422 de FastAPI vienen en inglés; se traducen por campo.
const MENSAJES = {
  rfc: "Debe tener 12 o 13 letras y números, sin espacios.",
  cp: "Debe tener 5 dígitos.",
  email: "Escribe un correo válido, p. ej. facturas@tuempresa.mx.",
};
const CAMPOS = GRUPOS.flatMap(([, campos]) => campos.map(([id]) => id));
const VOLVER_MS = 2400;

// Tarjetas con los campos del formulario. Con `conNombre` agrega el nombre del RFC.
function construirCampos(conNombre) {
  const controles = {};
  const errores = {};
  const grupos = (conNombre ? [["RFC", [["nombre", "Nombre para reconocerlo", "P. ej. Club Norte. Solo lo ves tú.", false, false, true]]], ...GRUPOS] : GRUPOS)
    .map(([titulo, campos]) => el("div", { clase: "tarjeta" }, el("fieldset", {},
    el("legend", {}, titulo),
    el("div", { clase: "rejilla" }, campos.map(([id, etiqueta, ayuda, opcional, mono, ancho]) => {
      controles[id] = el("input", { id: `perfil-${id}`, name: id, type: id === "email" ? "email" : "text",
        required: !opcional, clase: mono ? "mono" : undefined, inputmode: id === "cp" ? "numeric" : undefined,
        autocomplete: id === "email" ? "email" : id === "cp" ? "postal-code" : "off",
        "aria-describedby": `error-${id} ayuda-${id}` });
      errores[id] = el("p", { id: `error-${id}`, clase: "campo-error" });
      return el("div", { clase: ancho ? "campo ancho" : "campo" },
        el("label", { for: `perfil-${id}` }, etiqueta), controles[id], errores[id],
        ayuda ? el("p", { id: `ayuda-${id}`, clase: "ayuda" }, ayuda) : null);
    })))));
  return { grupos, controles, errores, ids: conNombre ? ["nombre", ...CAMPOS] : CAMPOS };
}

// Marca los errores 422 campo por campo. Devuelve true si eran de validación.
function marcarErrores(e, { controles, errores }, estado) {
  if (e.status !== 422 || !Array.isArray(e.detalle)) return false;
  let primero = null;
  for (const d of e.detalle) {
    const id = d.loc[d.loc.length - 1];
    if (errores[id]) {
      errores[id].textContent = MENSAJES[id] || "Este campo es obligatorio.";
      primero = primero || controles[id];
    }
  }
  estado.textContent = "Revisa los campos marcados.";
  if (primero) primero.focus();
  return true;
}

export function montar(contenedor) {
  return cuenta.multiusuario ? montarVarios(contenedor) : montarUno(contenedor);
}

function montarUno(contenedor) {
  const aviso = el("div");
  const { grupos, controles, errores } = construirCampos(false);
  const textoBoton = el("span", { clase: "boton-texto" }, "Guardar");
  const boton = el("button", { type: "submit", clase: "btn guardar" }, textoBoton);
  const estado = el("span", { clase: "ayuda", role: "status" });
  const formulario = el("form", { clase: "datos", novalidate: true, on: { submit: guardar } },
    aviso, grupos, el("div", { clase: "acciones" }, boton, estado));
  contenedor.append(
    el("h1", {}, "Datos fiscales"),
    el("p", { clase: "subtitulo" }, "Con estos datos se llena el portal de cada comercio. Aplican a las facturas nuevas."),
    formulario);
  cargar();

  function pintarOrigen(origen) {
    vaciar(aviso, origen === "entorno"
      ? el("div", { clase: "aviso" }, icono("info"),
          el("span", {}, "Estos datos vienen de la configuración del servidor. Guarda para poder editarlos aquí."))
      : null);
  }

  async function cargar() {
    try {
      const r = await api("GET", "/perfil");
      for (const id of CAMPOS) controles[id].value = r.datos[id] ?? "";
      pintarOrigen(r.origen);
    } catch (e) {
      if (e.status !== 401) avisar(e.message, "error");
    }
  }

  function cambiarTexto(texto) {
    // El cambio de texto del botón se suaviza con un desenfoque breve (solo opacity y filter).
    textoBoton.classList.add("cambiando");
    setTimeout(() => {
      textoBoton.textContent = texto;
      textoBoton.classList.remove("cambiando");
    }, 120);
  }

  async function guardar(evento) {
    evento.preventDefault();
    for (const id of CAMPOS) errores[id].textContent = "";
    estado.textContent = "";
    const cuerpo = Object.fromEntries(CAMPOS.map((id) => [id, controles[id].value]));
    boton.disabled = true;
    try {
      const r = await api("PUT", "/perfil", cuerpo);
      pintarOrigen(r.origen);
      cambiarTexto("Guardado ✓");
      setTimeout(() => cambiarTexto("Guardar"), VOLVER_MS);
      avisar("Datos guardados. Aplican a las facturas nuevas.");
    } catch (e) {
      if (!marcarErrores(e, { controles, errores }, estado) && e.status !== 401) avisar(e.message, "error");
    } finally {
      boton.disabled = false;
    }
  }
}

// ------------------------------------------------------------------ varios RFC

function montarVarios(contenedor) {
  const cuerpo = el("div", { clase: "perfiles" });
  const oxxo = el("div", { clase: "perfiles" });
  contenedor.append(
    el("h1", {}, "Datos fiscales"),
    el("p", { clase: "subtitulo" }, "Tus RFC. Al facturar eliges con cuál; el predeterminado ya viene elegido."),
    cuerpo,
    el("h2", { clase: "seccion" }, "Cuenta de OXXO"),
    oxxo);
  lista();
  cuentaOxxo();

  // OXXO factura con una cuenta de "usuario frecuente" de su portal. Cada quien guarda la suya;
  // la contraseña se guarda cifrada y nunca se vuelve a mostrar.
  async function cuentaOxxo() {
    let estado;
    try {
      estado = await api("GET", "/credenciales/oxxo");
    } catch (e) {
      if (e.status !== 401) avisar(e.message, "error");
      return;
    }
    const usuario = el("input", { id: "oxxo-usuario", type: "text", autocomplete: "off", value: estado.usuario, required: true });
    const clave = el("input", { id: "oxxo-password", type: "password", autocomplete: "new-password", required: true,
      placeholder: estado.configurada ? "Guardada · escribe otra para cambiarla" : "" });
    const error = el("p", { clase: "ayuda error", role: "alert" });
    vaciar(oxxo, el("form", { clase: "tarjeta datos", novalidate: true, on: { submit: guardar } },
      el("p", { clase: "ayuda" }, estado.configurada
        ? `Facturas de OXXO con la cuenta ${estado.usuario}.`
        : "Para facturar tickets de OXXO, escribe tu cuenta del portal de facturación de OXXO (usuario frecuente)."),
      el("div", { clase: "rejilla" },
        el("div", { clase: "campo" }, el("label", { for: "oxxo-usuario" }, "Usuario de OXXO"), usuario),
        el("div", { clase: "campo" }, el("label", { for: "oxxo-password" }, "Contraseña de OXXO"), clave)),
      error,
      el("div", { clase: "acciones" },
        el("button", { type: "submit", clase: "btn sec" }, estado.configurada ? "Cambiar cuenta" : "Guardar cuenta"),
        estado.configurada ? el("button", { type: "button", clase: "btn sec", on: { click: quitar } }, "Quitar") : null)));

    async function guardar(evento) {
      evento.preventDefault();
      error.textContent = "";
      if (!usuario.value.trim() || !clave.value) {
        error.textContent = "Escribe el usuario y la contraseña de OXXO.";
        return;
      }
      try {
        await api("PUT", "/credenciales/oxxo", { usuario: usuario.value.trim(), password: clave.value });
        avisar("Cuenta de OXXO guardada.");
        cuentaOxxo();
      } catch (e) {
        error.textContent = e.message;
      }
    }

    async function quitar() {
      const si = await confirmar({ titulo: "¿Quitar tu cuenta de OXXO?", texto: "Ya no podrás facturar tickets de OXXO hasta que la escribas de nuevo.",
        aceptar: "Quitar" });
      if (!si) return;
      try {
        await api("DELETE", "/credenciales/oxxo");
        avisar("Cuenta de OXXO quitada.");
        cuentaOxxo();
      } catch (e) {
        avisar(e.message, "error");
      }
    }
  }

  async function lista() {
    let perfiles;
    try {
      perfiles = await api("GET", "/perfiles");
    } catch (e) {
      if (e.status !== 401) avisar(e.message, "error");
      return;
    }
    const agregar = el("button", { type: "button", clase: "btn", on: { click: () => editar(null) } }, "Agregar RFC");
    if (!perfiles.length) {
      vaciar(cuerpo, el("div", { clase: "tarjeta vacio" },
        el("p", {}, "Aún no tienes RFC. Agrega uno para poder facturar."), agregar));
      return;
    }
    vaciar(cuerpo, el("ul", { clase: "lista-perfiles" }, perfiles.map((p) => el("li", { clase: "tarjeta perfil-tarjeta" },
      el("div", { clase: "perfil-titulo" }, el("b", {}, p.nombre),
        p.predeterminado ? el("span", { clase: "etiqueta" }, "Predeterminado") : null),
      el("p", { clase: "mono" }, p.datos.rfc),
      el("p", { clase: "tenue" }, p.datos.razon_social),
      p.faltantes.length ? el("p", { clase: "ayuda error" }, `Faltan: ${p.faltantes.join(", ")}`) : null,
      el("div", { clase: "acciones" },
        el("button", { type: "button", clase: "btn sec chico", on: { click: () => editar(p) } }, "Editar"),
        p.predeterminado ? null : el("button", { type: "button", clase: "btn sec chico",
          on: { click: () => predeterminado(p) } }, "Usar por defecto"),
        el("button", { type: "button", clase: "btn sec chico", on: { click: () => borrar(p) } }, "Borrar"))))),
      el("div", { clase: "acciones" }, agregar));
  }

  async function predeterminado(p) {
    try {
      await api("POST", `/perfiles/${p.id}/predeterminado`);
      lista();
    } catch (e) {
      avisar(e.message, "error");
    }
  }

  async function borrar(p) {
    const si = await confirmar({ titulo: `¿Borrar ${p.nombre}?`, texto: `Ya no podrás facturar con el RFC ${p.datos.rfc} hasta que lo agregues de nuevo.`,
      aceptar: "Borrar" });
    if (!si) return;
    try {
      await api("DELETE", `/perfiles/${p.id}`);
      avisar("RFC borrado.");
      lista();
    } catch (e) {
      avisar(e.message, "error");
    }
  }

  function editar(p) {
    const formulario = construirCampos(true);
    const { grupos, controles, errores, ids } = formulario;
    for (const id of ids) controles[id].value = p ? (id === "nombre" ? p.nombre : p.datos[id] ?? "") : "";
    if (!p) controles.regimen_texto.value = "General de Ley Personas Morales";
    const estado = el("span", { clase: "ayuda", role: "status" });
    const boton = el("button", { type: "submit", clase: "btn guardar" }, "Guardar");
    vaciar(cuerpo, el("form", { clase: "datos", novalidate: true, on: { submit: guardar } },
      el("h2", {}, p ? `Editar ${p.nombre}` : "Nuevo RFC"),
      grupos,
      el("div", { clase: "acciones" }, boton,
        el("button", { type: "button", clase: "btn sec", on: { click: lista } }, "Cancelar"), estado)));
    controles.nombre.focus();

    async function guardar(evento) {
      evento.preventDefault();
      for (const id of ids) errores[id].textContent = "";
      estado.textContent = "";
      const datos = Object.fromEntries(ids.map((id) => [id, controles[id].value]));
      boton.disabled = true;
      try {
        await api(p ? "PUT" : "POST", p ? `/perfiles/${p.id}` : "/perfiles", datos);
        avisar(p ? "RFC actualizado. Aplica a las facturas nuevas." : "RFC agregado.");
        lista();
      } catch (e) {
        boton.disabled = false;
        if (!marcarErrores(e, formulario, estado) && e.status !== 401) avisar(e.message, "error");
      }
    }
  }
}
