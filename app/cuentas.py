"""Cuentas de usuario: usuarios, enlaces de invitación y perfiles fiscales (varios RFC).

Mientras la base no tenga usuarios, el servicio funciona como antes (un solo dueño que entra con
la API_KEY). En cuanto existe el primer usuario, el login es con correo y contraseña, y cada
usuario solo ve sus perfiles y sus trabajos.
"""
import base64
import dataclasses
import hashlib
import hmac
import logging
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint, func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Mapped, mapped_column

from . import db
from .config import DatosFiscales
from .db import Base
from .perfil import CAMPOS

log = logging.getLogger("facturacion.cuentas")

VIGENCIA_ENLACE = timedelta(days=7)
MIN_PASSWORD = 10
MAX_PERFILES = 50


class BaseNoDisponible(Exception):
    def __init__(self, mensaje="La base de datos no responde; intenta en un momento."):
        super().__init__(mensaje)


class ErrorCuenta(Exception):
    """Error que se muestra tal cual al usuario, con su código HTTP."""
    def __init__(self, status, mensaje):
        super().__init__(mensaje)
        self.status = status
        self.mensaje = mensaje


def _ahora():
    return datetime.now(timezone.utc)


def _utc(fecha):
    # SQLite devuelve fechas sin zona; se guardan siempre en UTC.
    return fecha if fecha.tzinfo else fecha.replace(tzinfo=timezone.utc)


# ------------------------------------------------------------------ tablas

class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[Optional[str]] = mapped_column(String(200), nullable=True, default=None)
    admin: Mapped[bool] = mapped_column(Boolean, default=False)
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    # Sube al cambiar la contraseña o desactivar la cuenta: invalida las sesiones abiertas.
    version_sesion: Mapped[int] = mapped_column(Integer, default=0)
    creado: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ahora)


class Enlace(Base):
    """Enlace de un solo uso para elegir contraseña (invitación o restablecimiento)."""
    __tablename__ = "enlaces"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), index=True)
    expira: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Perfil(Base):
    """Datos fiscales de un receptor (un RFC). Un usuario puede tener varios."""
    __tablename__ = "perfiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), index=True)
    nombre: Mapped[str] = mapped_column(String(100))
    predeterminado: Mapped[bool] = mapped_column(Boolean, default=False)
    rfc: Mapped[str] = mapped_column(String(13), default="")
    cp: Mapped[str] = mapped_column(String(5), default="")
    razon_social: Mapped[str] = mapped_column(String(300), default="")
    calle: Mapped[str] = mapped_column(String(200), default="")
    num_ext: Mapped[str] = mapped_column(String(50), default="")
    num_int: Mapped[str] = mapped_column(String(50), default="")
    referencia: Mapped[str] = mapped_column(String(200), default="")
    estado: Mapped[str] = mapped_column(String(100), default="")
    municipio: Mapped[str] = mapped_column(String(100), default="")
    colonia: Mapped[str] = mapped_column(String(100), default="")
    email: Mapped[str] = mapped_column(String(254), default="")
    regimen_texto: Mapped[str] = mapped_column(String(200), default="")
    actualizado: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ahora,
                                                  onupdate=_ahora)

    def a_datos(self):
        return DatosFiscales(**{c: getattr(self, c) or "" for c in CAMPOS})

    def a_dict(self):
        return {"id": self.id, "nombre": self.nombre, "predeterminado": self.predeterminado,
                "datos": {c: getattr(self, c) or "" for c in CAMPOS},
                "faltantes": self.a_datos().faltantes()}


class CredencialPortal(Base):
    """Cuenta de un usuario en el portal de un comercio (hoy solo OXXO). La contraseña va cifrada."""
    __tablename__ = "credenciales_portal"
    __table_args__ = (UniqueConstraint("usuario_id", "portal", name="credencial_por_portal"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), index=True)
    portal: Mapped[str] = mapped_column(String(20))
    usuario: Mapped[str] = mapped_column(String(254))
    password_cifrada: Mapped[str] = mapped_column(String(1000))
    actualizado: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ahora,
                                                  onupdate=_ahora)


# ------------------------------------------------------------------ contraseñas

def hash_password(password):
    sal = os.urandom(16)
    h = hashlib.scrypt(password.encode(), salt=sal, n=2 ** 14, r=8, p=1, dklen=32)
    return "scrypt$16384$8$1$" + base64.b64encode(sal).decode() + "$" + base64.b64encode(h).decode()


def verificar_password(password, guardado):
    try:
        _, n, r, p, sal, h = guardado.split("$")
        calculado = hashlib.scrypt(password.encode(), salt=base64.b64decode(sal), n=int(n), r=int(r),
                                   p=int(p), dklen=32)
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(calculado, base64.b64decode(h))


# Si el correo no existe se verifica contra este hash: la respuesta tarda lo mismo y no revela
# qué correos tienen cuenta.
_HASH_FALSO = hash_password(secrets.token_hex(16))


def validar_password(password):
    if len(password) < MIN_PASSWORD:
        raise ErrorCuenta(422, f"La contraseña debe tener al menos {MIN_PASSWORD} caracteres.")
    if len(password) > 200:
        raise ErrorCuenta(422, "La contraseña es demasiado larga.")


def normalizar_email(email):
    return (email or "").strip().lower()


# ------------------------------------------------------------------ sesión de base

def _sesion():
    try:
        return db.nueva_sesion()
    except RuntimeError as e:
        raise BaseNoDisponible() from e


def _con_base(fn):
    """Traduce los errores de la base a BaseNoDisponible (sin el mensaje: puede traer la URL)."""
    def envuelta(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except SQLAlchemyError as e:
            log.warning("Error de base en %s: %s", fn.__name__, type(e).__name__)
            raise BaseNoDisponible() from e
    envuelta.__name__ = fn.__name__
    envuelta.__doc__ = fn.__doc__
    return envuelta


# ------------------------------------------------------------------ modo

_cache = {"motor": None}


@_con_base
def multiusuario():
    """True si la base tiene al menos un usuario. Una vez que hay usuarios no se vuelve atrás
    (las cuentas se desactivan, no se borran), así que el True se guarda en memoria."""
    if not db.configurada():
        return False
    motor = db.motor()
    if _cache["motor"] is motor:
        return True
    with _sesion() as s:
        hay = s.scalar(select(Usuario.id).limit(1)) is not None
    if hay:
        _cache["motor"] = motor
    return hay


@dataclass(frozen=True)
class Actor:
    """Quién hace la petición. id None = el dueño en modo de un solo usuario."""
    id: Optional[int]
    email: str
    admin: bool


DUENO_UNICO = Actor(None, "", True)


@_con_base
def actor_dueno():
    """El dueño del servicio (API_KEY, bot de Telegram): el primer admin activo."""
    if not multiusuario():
        return DUENO_UNICO
    with _sesion() as s:
        u = s.scalar(select(Usuario).where(Usuario.admin, Usuario.activo).order_by(Usuario.id).limit(1))
    if u is None:
        raise ErrorCuenta(503, "No hay ningún administrador activo.")
    return Actor(u.id, u.email, True)


def id_dueno():
    return actor_dueno().id


@_con_base
def actor_por_sesion(usuario_id, version):
    with _sesion() as s:
        u = s.get(Usuario, usuario_id)
    if u is None or not u.activo or u.version_sesion != version or not u.password_hash:
        return None
    return Actor(u.id, u.email, u.admin)


@_con_base
def autenticar(email, password):
    """Devuelve (usuario_id, version_sesion) o None."""
    with _sesion() as s:
        u = s.scalar(select(Usuario).where(Usuario.email == normalizar_email(email)))
    guardado = u.password_hash if u and u.password_hash else _HASH_FALSO
    valido = verificar_password(password, guardado)
    if not valido or u is None or not u.activo or not u.password_hash:
        return None
    return u.id, u.version_sesion


# ------------------------------------------------------------------ alta inicial

@_con_base
def crear_admin_inicial(email, password, datos_actuales):
    """Primera cuenta (admin). Los datos fiscales actuales pasan a ser su primer RFC."""
    validar_password(password)
    with _sesion() as s:
        if s.scalar(select(Usuario.id).limit(1)) is not None:
            raise ErrorCuenta(409, "Ya existen cuentas de usuario.")
        u = Usuario(email=normalizar_email(email), password_hash=hash_password(password), admin=True)
        s.add(u)
        s.flush()
        if datos_actuales is not None and datos_actuales.rfc:
            nombre = (datos_actuales.razon_social or datos_actuales.rfc)[:100]
            s.add(Perfil(usuario_id=u.id, nombre=nombre, predeterminado=True,
                         **dataclasses.asdict(datos_actuales)))
        s.commit()
        log.info("Cuenta de administrador inicial creada (id %s).", u.id)
        return u.id, u.version_sesion


# ------------------------------------------------------------------ enlaces

def _hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _nuevo_enlace(s, usuario_id):
    # Un enlace nuevo invalida los anteriores del mismo usuario.
    for viejo in s.scalars(select(Enlace).where(Enlace.usuario_id == usuario_id)):
        s.delete(viejo)
    token = secrets.token_urlsafe(32)
    s.add(Enlace(token_hash=_hash_token(token), usuario_id=usuario_id, expira=_ahora() + VIGENCIA_ENLACE))
    return token


def _enlace_vigente(s, token):
    if not token or len(token) > 100:
        return None
    e = s.scalar(select(Enlace).where(Enlace.token_hash == _hash_token(token)))
    if e is None or _utc(e.expira) < _ahora():
        return None
    return e


@_con_base
def ver_enlace(token):
    with _sesion() as s:
        e = _enlace_vigente(s, token)
        if e is None:
            return None
        u = s.get(Usuario, e.usuario_id)
        if u is None or not u.activo:
            return None
        return {"email": u.email, "nuevo": not u.password_hash}


@_con_base
def usar_enlace(token, password):
    """Fija la contraseña y consume el enlace. Devuelve (usuario_id, version_sesion)."""
    validar_password(password)
    with _sesion() as s:
        e = _enlace_vigente(s, token)
        u = s.get(Usuario, e.usuario_id) if e else None
        if e is None or u is None or not u.activo:
            raise ErrorCuenta(404, "El enlace no es válido o ya venció. Pide uno nuevo.")
        u.password_hash = hash_password(password)
        u.version_sesion += 1
        s.delete(e)
        s.commit()
        return u.id, u.version_sesion


# ------------------------------------------------------------------ administración

def _usuario_dict(u, pendiente):
    return {"id": u.id, "email": u.email, "admin": u.admin, "activo": u.activo,
            "pendiente": pendiente, "creado": _utc(u.creado).isoformat(timespec="seconds")}


@_con_base
def listar_usuarios():
    with _sesion() as s:
        return [_usuario_dict(u, not u.password_hash)
                for u in s.scalars(select(Usuario).order_by(Usuario.id))]


@_con_base
def invitar(email, admin):
    email = normalizar_email(email)
    with _sesion() as s:
        if s.scalar(select(Usuario.id).where(Usuario.email == email)) is not None:
            raise ErrorCuenta(409, "Ya existe una cuenta con ese correo.")
        u = Usuario(email=email, admin=admin)
        s.add(u)
        try:
            s.flush()
        except IntegrityError:
            raise ErrorCuenta(409, "Ya existe una cuenta con ese correo.")
        token = _nuevo_enlace(s, u.id)
        s.commit()
        return _usuario_dict(u, True), token


@_con_base
def enlace_para(usuario_id):
    with _sesion() as s:
        u = s.get(Usuario, usuario_id)
        if u is None:
            raise ErrorCuenta(404, "Usuario no encontrado.")
        if not u.activo:
            raise ErrorCuenta(409, "La cuenta está desactivada; actívala antes de mandar un enlace.")
        token = _nuevo_enlace(s, u.id)
        s.commit()
        return token


@_con_base
def cambiar_activo(actor, usuario_id, activo):
    if usuario_id == actor.id and not activo:
        raise ErrorCuenta(409, "No puedes desactivar tu propia cuenta.")
    with _sesion() as s:
        u = s.get(Usuario, usuario_id)
        if u is None:
            raise ErrorCuenta(404, "Usuario no encontrado.")
        if u.activo != activo:
            u.activo = activo
            u.version_sesion += 1          # cierra sus sesiones abiertas
            if not activo:
                for e in s.scalars(select(Enlace).where(Enlace.usuario_id == u.id)):
                    s.delete(e)
        s.commit()
        return _usuario_dict(u, not u.password_hash)


# ------------------------------------------------------------------ perfiles

def _perfil_de(s, actor, perfil_id):
    p = s.get(Perfil, perfil_id)
    # Un perfil de otro usuario responde igual que uno que no existe.
    if p is None or p.usuario_id != actor.id:
        raise ErrorCuenta(404, "Perfil no encontrado.")
    return p


def _perfiles(s, actor):
    return list(s.scalars(select(Perfil).where(Perfil.usuario_id == actor.id).order_by(Perfil.id)))


@_con_base
def listar_perfiles(actor):
    with _sesion() as s:
        return [p.a_dict() for p in _perfiles(s, actor)]


@_con_base
def crear_perfil(actor, nombre, campos):
    with _sesion() as s:
        cuantos = s.scalar(select(func.count(Perfil.id)).where(Perfil.usuario_id == actor.id))
        if cuantos >= MAX_PERFILES:
            raise ErrorCuenta(409, f"Máximo {MAX_PERFILES} RFC por cuenta.")
        p = Perfil(usuario_id=actor.id, nombre=nombre, predeterminado=cuantos == 0, **campos)
        s.add(p)
        s.commit()
        return p.a_dict()


@_con_base
def actualizar_perfil(actor, perfil_id, nombre, campos):
    with _sesion() as s:
        p = _perfil_de(s, actor, perfil_id)
        p.nombre = nombre
        for c, v in campos.items():
            setattr(p, c, v)
        s.commit()
        return p.a_dict()


@_con_base
def borrar_perfil(actor, perfil_id):
    with _sesion() as s:
        p = _perfil_de(s, actor, perfil_id)
        era_predeterminado = p.predeterminado
        s.delete(p)
        s.flush()
        if era_predeterminado:
            siguiente = s.scalar(select(Perfil).where(Perfil.usuario_id == actor.id).order_by(Perfil.id).limit(1))
            if siguiente is not None:
                siguiente.predeterminado = True
        s.commit()


@_con_base
def marcar_predeterminado(actor, perfil_id):
    with _sesion() as s:
        elegido = _perfil_de(s, actor, perfil_id)
        for p in _perfiles(s, actor):
            p.predeterminado = p.id == elegido.id
        s.commit()
        return elegido.a_dict()


@_con_base
def datos_de(actor, perfil_id=None):
    """Datos fiscales para facturar: el perfil pedido o el predeterminado del actor."""
    with _sesion() as s:
        if perfil_id is not None:
            return _perfil_de(s, actor, perfil_id).a_datos()
        p = s.scalar(select(Perfil).where(Perfil.usuario_id == actor.id)
                     .order_by(Perfil.predeterminado.desc(), Perfil.id).limit(1))
    if p is None:
        raise ErrorCuenta(409, "Agrega tus datos fiscales (un RFC) antes de facturar.")
    return p.a_datos()


def datos_dueno():
    """Datos con los que factura el dueño (bot de Telegram, API_KEY)."""
    from .perfil import obtener_datos
    actor = actor_dueno()
    if actor.id is None:
        return obtener_datos()
    return datos_de(actor)


# ------------------------------------------------------------------ cuentas de portal

PORTALES = {"oxxo"}


def _fernet():
    """Cifrado con CLAVE_CIFRADO (cualquier texto largo y aleatorio). Si cambia, las cuentas
    guardadas ya no se pueden leer y cada usuario tiene que volver a escribirlas."""
    clave = os.environ.get("CLAVE_CIFRADO", "").strip()
    if len(clave) < 32:
        raise ErrorCuenta(503, "El servidor no tiene CLAVE_CIFRADO (mínimo 32 caracteres); "
                               "no se pueden guardar cuentas de portal.")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(clave.encode()).digest()))


def _credencial(s, actor, portal):
    return s.scalar(select(CredencialPortal).where(CredencialPortal.usuario_id == actor.id,
                                                   CredencialPortal.portal == portal))


@_con_base
def ver_credencial(actor, portal):
    """Solo si hay cuenta y con qué usuario: la contraseña nunca sale del servidor."""
    with _sesion() as s:
        c = _credencial(s, actor, portal)
    return {"configurada": c is not None, "usuario": c.usuario if c else ""}


@_con_base
def guardar_credencial(actor, portal, usuario, password):
    cifrada = _fernet().encrypt(password.encode()).decode()
    with _sesion() as s:
        c = _credencial(s, actor, portal)
        if c is None:
            s.add(CredencialPortal(usuario_id=actor.id, portal=portal, usuario=usuario,
                                   password_cifrada=cifrada))
        else:
            c.usuario = usuario
            c.password_cifrada = cifrada
        s.commit()
    return {"configurada": True, "usuario": usuario}


@_con_base
def borrar_credencial(actor, portal):
    with _sesion() as s:
        c = _credencial(s, actor, portal)
        if c is not None:
            s.delete(c)
            s.commit()


@_con_base
def credencial_para_facturar(actor, portal):
    """(usuario, contraseña) del actor, o None si no guardó cuenta."""
    with _sesion() as s:
        c = _credencial(s, actor, portal)
    if c is None:
        return None
    try:
        return c.usuario, _fernet().decrypt(c.password_cifrada.encode()).decode()
    except InvalidToken:
        raise ErrorCuenta(409, "No se pudo leer tu cuenta de OXXO (cambió la clave del servidor). "
                               "Vuelve a escribirla en Datos fiscales.")
