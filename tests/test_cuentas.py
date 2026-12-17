"""Cuentas de usuario: alta inicial, invitaciones, login con correo, RFC por usuario y aislamiento."""
import dataclasses

import pytest
from fastapi.testclient import TestClient

from app import cuentas, main, sesion
from app.config import DatosFiscales
from tests.test_api import H

FETCH = {"X-Requested-With": "fetch"}
CLAVE = "contraseña-larga-1"
PERFIL = {"nombre": "Club Norte", "rfc": "CNO010101AB1", "cp": "64000", "razon_social": "CLUB NORTE",
          "calle": "Av. Uno", "num_ext": "10", "estado": "Nuevo León", "municipio": "Monterrey",
          "colonia": "Centro", "email": "norte@example.com"}
FACTURA = {"tc": "9906455555555555555555", "tr": "03388", "uso_cfdi": "G01", "forma_pago": "28",
           "metodo_entrega": "descarga"}


@pytest.fixture(autouse=True)
def _base(base_sqlite):
    sesion.limite.reiniciar()
    yield
    sesion.limite.reiniciar()


def nuevo():
    return TestClient(main.app)


def activar(email="dueno@example.com", password=CLAVE):
    """Alta inicial con la API_KEY; devuelve un cliente con la sesión del admin."""
    c = nuevo()
    r = c.post("/cuenta/inicial", headers=H, json={"email": email, "password": password})
    assert r.status_code == 204, r.text
    return c


def entrar(email, password=CLAVE):
    c = nuevo()
    r = c.post("/sesion", json={"email": email, "password": password})
    return c, r


def invitar(admin, email, es_admin=False):
    r = admin.post("/admin/usuarios", headers=FETCH, json={"email": email, "admin": es_admin})
    assert r.status_code == 201, r.text
    return r.json()["enlace"].split("#/enlace/")[1]


def usuario(admin, email):
    """Invita y acepta: devuelve un cliente con la sesión del nuevo usuario."""
    c = nuevo()
    assert c.post("/enlaces/usar", json={"token": invitar(admin, email), "password": CLAVE}).status_code == 204
    return c


def cancelar_todo():
    for t in list(main.gestor.trabajos.values()):
        main.gestor.cancelar(t.id)


# ------------------------------------------------------------------ contraseñas

def test_hash_de_contraseña():
    h = cuentas.hash_password("una-clave-segura")
    assert h.startswith("scrypt$") and "una-clave-segura" not in h
    assert cuentas.verificar_password("una-clave-segura", h)
    assert not cuentas.verificar_password("otra-clave", h)
    assert not cuentas.verificar_password("x", "basura")


# ------------------------------------------------------------------ alta inicial

def test_sin_cuentas_funciona_como_antes():
    assert nuevo().get("/sesion/modo").json() == {"multiusuario": False}
    c = nuevo()
    assert c.post("/sesion", json={"password": "clave-de-prueba"}).status_code == 204
    r = c.get("/sesion").json()
    assert r["multiusuario"] is False and r["puede_activar_cuentas"] is True


def test_alta_inicial_copia_los_datos_fiscales_y_cambia_el_login():
    admin = activar("Dueno@Example.com ")
    assert nuevo().get("/sesion/modo").json() == {"multiusuario": True}
    yo = admin.get("/sesion").json()
    assert yo["email"] == "dueno@example.com" and yo["admin"] is True
    perfiles = admin.get("/perfiles").json()
    assert len(perfiles) == 1 and perfiles[0]["predeterminado"]
    assert perfiles[0]["datos"]["rfc"] == DatosFiscales.desde_env().rfc
    # La API_KEY ya no sirve como contraseña web; el correo sí.
    assert entrar("", "clave-de-prueba")[1].status_code == 401
    assert entrar("dueno@example.com")[1].status_code == 204
    # Solo una vez.
    r = nuevo().post("/cuenta/inicial", headers=H, json={"email": "otro@example.com", "password": CLAVE})
    assert r.status_code == 409


def test_alta_inicial_pide_contraseña_larga():
    r = nuevo().post("/cuenta/inicial", headers=H, json={"email": "a@example.com", "password": "corta"})
    assert r.status_code == 422 and "10 caracteres" in r.json()["detail"]


def test_sesion_vieja_de_api_key_deja_de_valer():
    c = nuevo()
    c.post("/sesion", json={"password": "clave-de-prueba"})
    activar()
    assert c.get("/sesion").status_code == 401


def test_api_key_actua_como_el_admin():
    activar()
    r = nuevo().get("/sesion", headers=H).json()
    assert r["email"] == "dueno@example.com" and r["admin"] is True


# ------------------------------------------------------------------ invitaciones

def test_invitacion_y_primer_acceso():
    admin = activar()
    token = invitar(admin, "contador@example.com")
    assert nuevo().post("/enlaces/ver", json={"token": token}).json() == {"email": "contador@example.com", "nuevo": True}
    assert entrar("contador@example.com")[1].status_code == 401          # aún sin contraseña
    c = nuevo()
    assert c.post("/enlaces/usar", json={"token": token, "password": CLAVE}).status_code == 204
    assert c.get("/sesion").json()["email"] == "contador@example.com"   # queda con sesión
    assert nuevo().post("/enlaces/ver", json={"token": token}).status_code == 404           # un solo uso
    assert entrar("contador@example.com")[1].status_code == 204


def test_enlace_vencido_o_inventado():
    admin = activar()
    token = invitar(admin, "a@example.com")
    assert nuevo().post("/enlaces/ver", json={"token": "inventado"}).status_code == 404
    with cuentas.db.nueva_sesion() as s:
        for e in s.scalars(cuentas.select(cuentas.Enlace)):
            e.expira = cuentas._ahora() - cuentas.timedelta(seconds=1)
        s.commit()
    assert nuevo().post("/enlaces/usar", json={"token": token, "password": CLAVE}).status_code == 404


def test_restablecer_contraseña_cierra_sesiones_y_anula_enlace_anterior():
    admin = activar()
    c = usuario(admin, "a@example.com")
    uid = next(u["id"] for u in admin.get("/admin/usuarios").json() if u["email"] == "a@example.com")
    viejo = admin.post(f"/admin/usuarios/{uid}/enlace", headers=FETCH).json()["enlace"].split("#/enlace/")[1]
    nuevo_token = admin.post(f"/admin/usuarios/{uid}/enlace", headers=FETCH).json()["enlace"].split("#/enlace/")[1]
    assert nuevo().post("/enlaces/ver", json={"token": viejo}).status_code == 404
    assert nuevo().post("/enlaces/ver", json={"token": nuevo_token}).json()["nuevo"] is False
    assert nuevo().post("/enlaces/usar", json={"token": nuevo_token, "password": "otra-clave-larga"}).status_code == 204
    assert c.get("/sesion").status_code == 401                           # su sesión anterior se cerró
    assert entrar("a@example.com")[1].status_code == 401
    assert entrar("a@example.com", "otra-clave-larga")[1].status_code == 204


def test_correo_repetido():
    admin = activar()
    invitar(admin, "a@example.com")
    r = admin.post("/admin/usuarios", headers=FETCH, json={"email": "A@example.com"})
    assert r.status_code == 409


def test_desactivar_cierra_sesion_y_bloquea_login():
    admin = activar()
    c = usuario(admin, "a@example.com")
    uid = next(u["id"] for u in admin.get("/admin/usuarios").json() if u["email"] == "a@example.com")
    assert admin.patch(f"/admin/usuarios/{uid}", headers=FETCH, json={"activo": False}).status_code == 200
    assert c.get("/sesion").status_code == 401
    assert entrar("a@example.com")[1].status_code == 401
    yo = admin.get("/admin/usuarios").json()[0]["id"]
    r = admin.patch(f"/admin/usuarios/{yo}", headers=FETCH, json={"activo": False})
    assert r.status_code == 409


def test_solo_admin_administra():
    admin = activar()
    c = usuario(admin, "a@example.com")
    assert c.get("/admin/usuarios").status_code == 403
    assert c.post("/admin/usuarios", headers=FETCH, json={"email": "b@example.com"}).status_code == 403
    assert c.post("/diagnostico/portal", headers=FETCH).status_code == 403


def test_login_malo_cuenta_para_el_limite():
    activar()
    for _ in range(5):
        assert entrar("dueno@example.com", "mala-contraseña")[1].status_code == 401
    assert entrar("dueno@example.com")[1].status_code == 429


def test_cookie_exige_header_anti_csrf():
    admin = activar()
    assert admin.post("/admin/usuarios", json={"email": "b@example.com"}).status_code == 403


# ------------------------------------------------------------------ perfiles y aislamiento

def test_perfiles_por_usuario():
    admin = activar()
    c = usuario(admin, "a@example.com")
    assert c.get("/perfiles").json() == []
    p1 = c.post("/perfiles", headers=FETCH, json=PERFIL).json()
    p2 = c.post("/perfiles", headers=FETCH, json={**PERFIL, "nombre": "Club Sur", "rfc": "CSU010101AB1"}).json()
    assert p1["predeterminado"] and not p2["predeterminado"]
    assert c.post(f"/perfiles/{p2['id']}/predeterminado", headers=FETCH).json()["predeterminado"]
    assert [p["predeterminado"] for p in c.get("/perfiles").json()] == [False, True]
    # El admin no ve ni toca los RFC del usuario.
    assert len(admin.get("/perfiles").json()) == 1
    assert admin.put(f"/perfiles/{p1['id']}", headers=FETCH, json=PERFIL).status_code == 404
    assert admin.delete(f"/perfiles/{p1['id']}", headers=FETCH).status_code == 404
    # Al borrar el predeterminado, otro toma su lugar.
    assert c.delete(f"/perfiles/{p2['id']}", headers=FETCH).status_code == 204
    assert c.get("/perfiles").json()[0]["predeterminado"]


def test_perfil_legado_no_aplica_con_cuentas():
    admin = activar()
    assert admin.get("/perfil").status_code == 409


def test_sin_rfc_no_se_factura():
    admin = activar()
    c = usuario(admin, "a@example.com")
    r = c.post("/facturas", headers=FETCH, json=FACTURA)
    assert r.status_code == 409 and "RFC" in r.json()["detail"]


def test_trabajos_aislados_por_usuario():
    admin = activar()
    a = usuario(admin, "a@example.com")
    b = usuario(admin, "b@example.com")
    pa = a.post("/perfiles", headers=FETCH, json=PERFIL).json()
    b.post("/perfiles", headers=FETCH, json={**PERFIL, "rfc": "BBB010101AB1"})
    try:
        t = a.post("/facturas", headers=FETCH, json=FACTURA).json()
        trabajo = main.gestor.obtener(t["id"])
        assert trabajo.datos.rfc == "CNO010101AB1" and trabajo.usuario_id is not None
        assert a.get(f"/facturas/{t['id']}").status_code == 200
        for metodo, ruta in [("get", ""), ("post", "/cancelar"), ("get", "/archivos/x.png")]:
            r = getattr(b, metodo)(f"/facturas/{t['id']}{ruta}", headers=FETCH)
            assert r.status_code == 404, ruta
        r = b.post(f"/facturas/{t['id']}/respuesta", headers=FETCH, json={"pregunta_id": 1, "respuesta": "x"})
        assert r.status_code == 404
        assert admin.get(f"/facturas/{t['id']}").status_code == 404
        # El mismo ticket de otro usuario no choca con el candado de duplicados.
        r = b.post("/facturas", headers=FETCH, json=FACTURA)
        assert r.status_code == 202
        # Un RFC de otro usuario no se puede usar.
        r = b.post("/facturas", headers=FETCH, json={**FACTURA, "tc": "9906411111111111111111",
                                                     "perfil_id": pa["id"]})
        assert r.status_code == 404
    finally:
        cancelar_todo()


OXXO = {"fecha": "2026-12-01", "folio": "1", "id_venta": "A1", "total": 10, "uso_cfdi": "G01"}


def test_oxxo_pide_la_cuenta_del_usuario():
    admin = activar()
    c = usuario(admin, "a@example.com")
    c.post("/perfiles", headers=FETCH, json=PERFIL)
    r = c.post("/facturas/oxxo", headers=FETCH, json=OXXO)
    assert r.status_code == 409 and "cuenta de OXXO" in r.json()["detail"]


def test_cuenta_de_oxxo_cifrada_y_por_usuario():
    admin = activar()
    a = usuario(admin, "a@example.com")
    b = usuario(admin, "b@example.com")
    a.post("/perfiles", headers=FETCH, json=PERFIL)
    assert a.get("/credenciales/oxxo").json() == {"configurada": False, "usuario": ""}
    r = a.put("/credenciales/oxxo", headers=FETCH, json={"usuario": "a@oxxo.mx", "password": "clave-oxxo-1"})
    assert r.json() == {"configurada": True, "usuario": "a@oxxo.mx"}
    assert "clave-oxxo-1" not in a.get("/credenciales/oxxo").text
    with cuentas.db.nueva_sesion() as s:
        guardada = s.scalar(cuentas.select(cuentas.CredencialPortal))
    assert guardada.password_cifrada and "clave-oxxo-1" not in guardada.password_cifrada
    # Cada quien ve solo la suya.
    assert b.get("/credenciales/oxxo").json()["configurada"] is False
    try:
        t = a.post("/facturas/oxxo", headers=FETCH, json=OXXO).json()
        assert main.gestor.obtener(t["id"]).credenciales == ("a@oxxo.mx", "clave-oxxo-1")
        assert "clave-oxxo-1" not in str(a.get(f"/facturas/{t['id']}").json())
    finally:
        cancelar_todo()
    assert a.delete("/credenciales/oxxo", headers=FETCH).status_code == 204
    assert a.get("/credenciales/oxxo").json()["configurada"] is False
    assert a.get("/credenciales/walmart").status_code == 404


def test_admin_sin_cuenta_propia_usa_la_del_servidor():
    admin = activar()
    try:
        t = admin.post("/facturas/oxxo", headers=FETCH, json=OXXO).json()
        assert main.gestor.obtener(t["id"]).credenciales is None
    finally:
        cancelar_todo()


def test_sin_clave_de_cifrado_no_se_guarda(monkeypatch):
    admin = activar()
    monkeypatch.delenv("CLAVE_CIFRADO")
    r = admin.put("/credenciales/oxxo", headers=FETCH, json={"usuario": "x", "password": "y"})
    assert r.status_code == 503 and "CLAVE_CIFRADO" in r.json()["detail"]


def test_si_cambia_la_clave_de_cifrado_pide_volver_a_escribirla(monkeypatch):
    admin = activar()
    a = usuario(admin, "a@example.com")
    a.post("/perfiles", headers=FETCH, json=PERFIL)
    a.put("/credenciales/oxxo", headers=FETCH, json={"usuario": "a@oxxo.mx", "password": "clave-oxxo-1"})
    monkeypatch.setenv("CLAVE_CIFRADO", "otra-clave-de-cifrado-distinta-de-32-caracteres")
    r = a.post("/facturas/oxxo", headers=FETCH, json=OXXO)
    assert r.status_code == 409 and "Vuelve a escribirla" in r.json()["detail"]


def test_datos_del_dueno_para_telegram():
    activar()
    assert cuentas.datos_dueno().rfc == DatosFiscales.desde_env().rfc
    assert cuentas.id_dueno() is not None


def test_base_caida_responde_503(monkeypatch):
    admin = activar()

    def caida(*a, **k):
        raise cuentas.BaseNoDisponible()
    monkeypatch.setattr(cuentas, "actor_por_sesion", caida)
    assert admin.get("/sesion").status_code == 503


def test_sin_api_key_no_hay_alta(monkeypatch):
    monkeypatch.setattr(main, "ajustes", dataclasses.replace(main.ajustes, api_key=""))
    r = nuevo().post("/cuenta/inicial", headers=H, json={"email": "a@example.com", "password": CLAVE})
    assert r.status_code == 503
