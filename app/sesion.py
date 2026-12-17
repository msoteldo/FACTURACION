"""Sesión de la webapp con una cookie firmada.

Con un solo usuario la contraseña es la API_KEY; con cuentas de usuario, correo y contraseña.
El token es "<usuario>.<versión>.<expiración>.<HMAC-SHA256>" con una clave derivada de la
API_KEY: cambiar la API_KEY invalida todas las sesiones, y subir la versión del usuario
(cambio de contraseña, cuenta desactivada) invalida las suyas.
"""
import hashlib
import hmac
import secrets
import threading
import time
from collections import deque

from fastapi import APIRouter, HTTPException, Request, Response
from typing import Optional

from pydantic import BaseModel

from . import cuentas

COOKIE = "sesion"
DURACION_S = 12 * 3600


def clave_firma(api_key):
    return hmac.new(api_key.encode(), b"sesion-web", hashlib.sha256).digest()


def _firma(api_key, cuerpo):
    return hmac.new(clave_firma(api_key), cuerpo.encode(), hashlib.sha256).hexdigest()


def crear_token(api_key, ahora, usuario_id=0, version=0):
    """usuario_id 0 = el dueño en modo de un solo usuario (entra con la API_KEY)."""
    cuerpo = f"{int(usuario_id)}.{int(version)}.{int(ahora) + DURACION_S}"
    return f"{cuerpo}.{_firma(api_key, cuerpo)}"


def leer_token(token, api_key, ahora):
    """(usuario_id, version) si el token es auténtico y no ha vencido; si no, None."""
    partes = (token or "").split(".")
    if len(partes) != 4 or not all(x.isdigit() for x in partes[:3]) or not api_key:
        return None
    cuerpo = ".".join(partes[:3])
    if not secrets.compare_digest(partes[3].encode(), _firma(api_key, cuerpo).encode()):
        return None
    if int(partes[2]) < ahora:
        return None
    return int(partes[0]), int(partes[1])


def token_valido(token, api_key, ahora):
    return leer_token(token, api_key, ahora) is not None


def limpiar_clave(valor):
    """Tolera espacios o comillas que se cuelan al copiar y pegar la clave."""
    return (valor or "").strip().strip("\"'")


def ip_cliente(request):
    """IP para el límite de intentos: la última de X-Forwarded-For, que es la que agrega el
    proxy de Render. Las anteriores las manda el cliente y podría inventarlas para brincarse
    el límite (uvicorn con --forwarded-allow-ips='*' toma la primera)."""
    reenviada = request.headers.get("x-forwarded-for", "")
    ultima = reenviada.split(",")[-1].strip()
    return ultima or (request.client.host if request.client else "?")


class LimiteIntentos:
    """Cuenta logins fallidos por IP y en total, en una ventana deslizante (en memoria: un
    solo worker). El tope global frena a quien rote IPs; con un solo usuario no estorba."""

    def __init__(self, maximo=5, ventana_s=60, maximo_global=20):
        self.maximo = maximo
        self.ventana_s = ventana_s
        self.maximo_global = maximo_global
        self._fallos = {}
        self._global = deque()
        self._lock = threading.Lock()

    def _purgar(self, fallos, ahora):
        while fallos and fallos[0] <= ahora - self.ventana_s:
            fallos.popleft()

    def _limpiar(self, ahora):
        # Se barren todas las IPs: son pocas, porque el tope global corta los fallos en cada
        # ventana, y así no se acumulan en memoria las que ya no intentan.
        self._purgar(self._global, ahora)
        for ip in list(self._fallos):
            self._purgar(self._fallos[ip], ahora)
            if not self._fallos[ip]:
                del self._fallos[ip]

    def bloqueado(self, ip, ahora):
        with self._lock:
            self._limpiar(ahora)
            return (len(self._fallos.get(ip, ())) >= self.maximo
                    or len(self._global) >= self.maximo_global)

    def fallo(self, ip, ahora):
        with self._lock:
            self._limpiar(ahora)
            self._fallos.setdefault(ip, deque()).append(ahora)
            self._global.append(ahora)

    def reiniciar(self):
        with self._lock:
            self._fallos.clear()
            self._global.clear()


limite = LimiteIntentos()


class Entrada(BaseModel):
    email: Optional[str] = None
    password: str


def poner_cookie(response, request, api_key, usuario_id=0, version=0):
    response.set_cookie(COOKIE, crear_token(api_key, time.time(), usuario_id, version),
                        max_age=DURACION_S, path="/", httponly=True, samesite="strict",
                        secure=request.url.scheme == "https")


def crear_router(obtener_api_key):
    """obtener_api_key se llama en cada petición, así un cambio de ajustes aplica de inmediato."""
    router = APIRouter(tags=["sesion"])

    @router.get("/sesion/modo")
    def modo():
        """Público: la pantalla de login necesita saber si pide correo."""
        try:
            return {"multiusuario": cuentas.multiusuario()}
        except cuentas.BaseNoDisponible as e:
            raise HTTPException(503, str(e))

    @router.post("/sesion", status_code=204)
    def entrar(body: Entrada, request: Request, response: Response):
        api_key = obtener_api_key()
        if not api_key:
            raise HTTPException(503, "El servidor no tiene API_KEY configurada; se rechazan todas las solicitudes.")
        ip = ip_cliente(request)
        ahora = time.time()
        if limite.bloqueado(ip, ahora):
            raise HTTPException(429, "Demasiados intentos; espera un minuto.")
        try:
            multi = cuentas.multiusuario()
            if multi:
                identidad = cuentas.autenticar(body.email or "", body.password)
        except cuentas.BaseNoDisponible as e:
            raise HTTPException(503, str(e))
        if multi:
            if identidad is None:
                limite.fallo(ip, ahora)
                raise HTTPException(401, "Correo o contraseña incorrectos.")
            poner_cookie(response, request, api_key, *identidad)
            return
        if not secrets.compare_digest(limpiar_clave(body.password).encode(), api_key.encode()):
            limite.fallo(ip, ahora)
            raise HTTPException(401, "Contraseña incorrecta.")
        poner_cookie(response, request, api_key)

    @router.delete("/sesion", status_code=204)
    def salir(response: Response):
        response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict")

    return router
