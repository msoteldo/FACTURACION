"""Webapp con cuentas de usuario: activar, invitar, elegir contraseña, RFC y login con correo."""
import re

from playwright.sync_api import expect

from tests.test_cuentas import CLAVE, PERFIL, activar, invitar


def test_activar_invitar_y_primer_acceso(base_sqlite, pagina_con_sesion, app_url, _navegador):
    p = pagina_con_sesion
    # El dueño activa las cuentas desde el aviso.
    p.get_by_role("link", name="Activa las cuentas de usuario").click()
    p.get_by_label("Tu correo").fill("dueno@example.com")
    p.get_by_label("Contraseña", exact=True).fill(CLAVE)
    p.get_by_label("Repite la contraseña").fill(CLAVE)
    p.get_by_role("button", name="Crear mi cuenta").click()
    expect(p).to_have_url(re.compile("#/usuarios$"))
    expect(p.locator("#cuenta-nombre")).to_have_text("dueno@example.com")
    # Invita a una persona y obtiene su enlace.
    p.get_by_label("Correo de la persona").fill("contador@example.com")
    p.get_by_role("button", name="Crear invitación").click()
    enlace = p.get_by_label("Enlace para contador@example.com").input_value()
    assert "#/enlace/" in enlace
    expect(p.get_by_role("cell", name="Invitación pendiente")).to_be_visible()

    # La persona invitada abre el enlace en otro navegador.
    otro = _navegador.new_context().new_page()
    otro.goto(enlace)
    expect(otro.get_by_text("Cuenta: contador@example.com")).to_be_visible()
    otro.get_by_label("Contraseña nueva").fill(CLAVE)
    otro.get_by_label("Repite la contraseña").fill("no-coincide-123")
    otro.get_by_role("button", name="Guardar y entrar").click()
    expect(otro.get_by_text("Las contraseñas no coinciden.")).to_be_visible()
    otro.get_by_label("Repite la contraseña").fill(CLAVE)
    otro.get_by_role("button", name="Guardar y entrar").click()
    expect(otro).to_have_url(re.compile("#/perfil$"))
    expect(otro.get_by_role("link", name="Usuarios")).to_be_hidden()

    # Agrega su RFC y lo ve en Nueva factura.
    otro.get_by_role("button", name="Agregar RFC").click()
    for id_, valor in PERFIL.items():
        otro.locator(f"#perfil-{id_}").fill(valor)
    otro.get_by_role("button", name="Guardar", exact=True).click()
    expect(otro.get_by_text("CNO010101AB1")).to_be_visible()
    expect(otro.get_by_text("Predeterminado", exact=True)).to_be_visible()
    otro.goto(app_url + "#/nueva")
    expect(otro.get_by_label("Facturar a (RFC)")).to_have_value(re.compile(r"\d+"))
    expect(otro.get_by_role("button", name="OXXO")).to_be_visible()
    # Guarda su cuenta de OXXO; la contraseña no se vuelve a mostrar.
    otro.goto(app_url + "#/perfil")
    otro.get_by_label("Usuario de OXXO").fill("contador@oxxo.mx")
    otro.get_by_label("Contraseña de OXXO").fill("clave-oxxo-1")
    otro.get_by_role("button", name="Guardar cuenta").click()
    expect(otro.get_by_text("Facturas de OXXO con la cuenta contador@oxxo.mx.")).to_be_visible()
    expect(otro.get_by_label("Contraseña de OXXO")).to_have_value("")
    otro.context.close()


def test_login_con_correo(base_sqlite, pagina, app_url):
    activar()
    pagina.goto(app_url)
    pagina.get_by_label("Correo").fill("dueno@example.com")
    pagina.get_by_label("Contraseña").fill("mala-contraseña")
    pagina.get_by_role("button", name="Entrar").click()
    expect(pagina.get_by_text("Correo o contraseña incorrectos.")).to_be_visible()
    pagina.get_by_label("Contraseña").fill(CLAVE)
    pagina.get_by_role("button", name="Entrar").click()
    expect(pagina).to_have_url(re.compile("#/nueva$"))
    expect(pagina.get_by_role("link", name="Usuarios")).to_be_visible()


def test_enlace_invalido(base_sqlite, pagina, app_url):
    activar()
    pagina.goto(app_url + "#/enlace/inventado")
    expect(pagina.get_by_role("heading", name="Enlace no válido")).to_be_visible()


def test_admin_genera_enlace_de_restablecimiento(base_sqlite, pagina, app_url):
    admin = activar()
    invitar(admin, "a@example.com")
    pagina.goto(app_url)
    pagina.get_by_label("Correo").fill("dueno@example.com")
    pagina.get_by_label("Contraseña").fill(CLAVE)
    pagina.get_by_role("button", name="Entrar").click()
    pagina.get_by_role("link", name="Usuarios").click()
    pagina.get_by_role("row", name=re.compile("a@example.com")).get_by_role("button", name="Nuevo enlace").click()
    expect(pagina.get_by_label("Enlace para a@example.com")).to_have_value(re.compile("#/enlace/"))
