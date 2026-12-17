"""Rutas de cuentas: alta inicial, enlaces de invitación, perfiles (RFC) y administración."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from . import cuentas, sesion
from .cuentas import Actor, BaseNoDisponible, ErrorCuenta
from .perfil import PerfilEntrada


class AltaInicial(BaseModel):
    email: EmailStr
    password: str


class TokenEnlace(BaseModel):
    token: str = Field(..., max_length=100)


class UsoEnlace(TokenEnlace):
    password: str


class Invitacion(BaseModel):
    email: EmailStr
    admin: bool = False


class CuentaPortal(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    usuario: str = Field(..., min_length=1, max_length=254)
    password: str = Field(..., min_length=1, max_length=200)


class CambioActivo(BaseModel):
    activo: bool


class PerfilConNombre(PerfilEntrada):
    model_config = ConfigDict(str_strip_whitespace=True)
    nombre: str = Field(..., min_length=1, max_length=100)


def _campos(body):
    campos = body.model_dump(exclude={"nombre"})
    campos["email"] = str(campos["email"])
    return campos


def _llamar(fn, *args):
    try:
        return fn(*args)
    except ErrorCuenta as e:
        raise HTTPException(e.status, e.mensaje)
    except BaseNoDisponible as e:
        raise HTTPException(503, str(e))


def _enlace(request, token):
    # El token va en el fragmento (#): el navegador no lo manda al servidor ni queda en logs.
    return f"{str(request.base_url).rstrip('/')}/app/#/enlace/{token}"


def crear_router(actor_actual, solo_admin, obtener_api_key, datos_actuales):
    router = APIRouter(tags=["cuentas"])

    def multi_requerido():
        if not _llamar(cuentas.multiusuario):
            raise HTTPException(404, "Las cuentas de usuario no están activas.")

    # ------------------------------------------------------------ alta inicial

    @router.post("/cuenta/inicial", status_code=204)
    def alta_inicial(body: AltaInicial, request: Request, response: Response,
                     actor: Actor = Depends(actor_actual)):
        """Crea la primera cuenta (admin) con los datos fiscales actuales como primer RFC.
        Solo el dueño (API_KEY) y solo mientras no haya cuentas."""
        from . import db
        if not db.configurada():
            raise HTTPException(409, "Configura DATABASE_URL para activar las cuentas de usuario.")
        if actor.id is not None:
            raise HTTPException(409, "Ya existen cuentas de usuario.")
        try:
            datos = datos_actuales()
        except Exception:
            datos = None
        identidad = _llamar(cuentas.crear_admin_inicial, str(body.email), body.password, datos)
        sesion.poner_cookie(response, request, obtener_api_key(), *identidad)

    # ------------------------------------------------------------ enlaces (públicos)

    # El token va en el cuerpo, no en la ruta: así no queda en los logs de acceso del servidor.
    @router.post("/enlaces/ver")
    def ver_enlace(body: TokenEnlace):
        info = _llamar(cuentas.ver_enlace, body.token)
        if info is None:
            raise HTTPException(404, "El enlace no es válido o ya venció. Pide uno nuevo.")
        return info

    @router.post("/enlaces/usar", status_code=204)
    def usar_enlace(body: UsoEnlace, request: Request, response: Response):
        api_key = obtener_api_key()
        if not api_key:
            raise HTTPException(503, "El servidor no tiene API_KEY configurada.")
        identidad = _llamar(cuentas.usar_enlace, body.token, body.password)
        sesion.poner_cookie(response, request, api_key, *identidad)

    # ------------------------------------------------------------ perfiles (RFC)

    @router.get("/perfiles", dependencies=[Depends(multi_requerido)])
    def listar_perfiles(actor: Actor = Depends(actor_actual)):
        return _llamar(cuentas.listar_perfiles, actor)

    @router.post("/perfiles", status_code=201, dependencies=[Depends(multi_requerido)])
    def crear_perfil(body: PerfilConNombre, actor: Actor = Depends(actor_actual)):
        return _llamar(cuentas.crear_perfil, actor, body.nombre, _campos(body))

    @router.put("/perfiles/{perfil_id}", dependencies=[Depends(multi_requerido)])
    def actualizar_perfil(perfil_id: int, body: PerfilConNombre, actor: Actor = Depends(actor_actual)):
        return _llamar(cuentas.actualizar_perfil, actor, perfil_id, body.nombre, _campos(body))

    @router.delete("/perfiles/{perfil_id}", status_code=204, dependencies=[Depends(multi_requerido)])
    def borrar_perfil(perfil_id: int, actor: Actor = Depends(actor_actual)):
        _llamar(cuentas.borrar_perfil, actor, perfil_id)

    @router.post("/perfiles/{perfil_id}/predeterminado", dependencies=[Depends(multi_requerido)])
    def predeterminado(perfil_id: int, actor: Actor = Depends(actor_actual)):
        return _llamar(cuentas.marcar_predeterminado, actor, perfil_id)

    # ------------------------------------------------------------ cuentas de portal (OXXO)

    def _portal(portal):
        if portal not in cuentas.PORTALES:
            raise HTTPException(404, "Portal no encontrado.")
        return portal

    @router.get("/credenciales/{portal}", dependencies=[Depends(multi_requerido)])
    def ver_credencial(portal: str, actor: Actor = Depends(actor_actual)):
        return _llamar(cuentas.ver_credencial, actor, _portal(portal))

    @router.put("/credenciales/{portal}", dependencies=[Depends(multi_requerido)])
    def guardar_credencial(portal: str, body: CuentaPortal, actor: Actor = Depends(actor_actual)):
        """Guarda la cuenta del usuario en el portal (la contraseña, cifrada). Nunca se devuelve."""
        return _llamar(cuentas.guardar_credencial, actor, _portal(portal), body.usuario, body.password)

    @router.delete("/credenciales/{portal}", status_code=204, dependencies=[Depends(multi_requerido)])
    def borrar_credencial(portal: str, actor: Actor = Depends(actor_actual)):
        _llamar(cuentas.borrar_credencial, actor, _portal(portal))

    # ------------------------------------------------------------ administración

    admin = [Depends(multi_requerido), Depends(solo_admin)]

    @router.get("/admin/usuarios", dependencies=admin)
    def listar_usuarios():
        return _llamar(cuentas.listar_usuarios)

    @router.post("/admin/usuarios", status_code=201, dependencies=admin)
    def invitar(body: Invitacion, request: Request):
        """Crea la cuenta y devuelve el enlace (válido 7 días) para que la persona elija su
        contraseña. El enlace se manda a mano (WhatsApp, correo)."""
        usuario, token = _llamar(cuentas.invitar, str(body.email), body.admin)
        return {"usuario": usuario, "enlace": _enlace(request, token)}

    @router.post("/admin/usuarios/{usuario_id}/enlace", dependencies=admin)
    def nuevo_enlace(usuario_id: int, request: Request):
        """Enlace nuevo para elegir contraseña (invitación vencida u olvido de contraseña)."""
        return {"enlace": _enlace(request, _llamar(cuentas.enlace_para, usuario_id))}

    @router.patch("/admin/usuarios/{usuario_id}", dependencies=admin)
    def cambiar_activo(usuario_id: int, body: CambioActivo, actor: Actor = Depends(actor_actual)):
        return _llamar(cuentas.cambiar_activo, actor, usuario_id, body.activo)

    return router
