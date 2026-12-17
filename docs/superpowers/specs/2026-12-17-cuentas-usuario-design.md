# Cuentas de usuario (multiusuario): diseño

**Fecha:** 2026-12-17
**Estado:** aprobado en conversación e implementado.
**Reemplaza a:** `docs/superpowers/plans/2026-10-27-multiusuario.md`, escrito antes de la webapp y la base de datos.

## Decisiones

- **Login con correo y contraseña.** Contraseña con scrypt (biblioteca estándar), mínimo 10 caracteres.
- **Registro solo por invitación.** El admin crea la cuenta y la app devuelve un enlace de un solo uso
  (7 días) que se manda a mano: no hay servicio de correo. El mismo mecanismo sirve para restablecer
  la contraseña.
- **Varios RFC por usuario**, uno predeterminado. Al facturar se elige el RFC (`perfil_id`).
- **Telegram y `X-API-Key`** actúan como el primer administrador activo (el dueño).
- **OXXO** sin cuenta: solo los trabajos del dueño inician sesión con la cuenta del servidor. Los
  demás facturan como invitados (datos fiscales y correo capturados en el formulario).

## Transición

Mientras la base no tenga usuarios, todo funciona como antes (contraseña = `API_KEY`, `/perfil` de una
fila). `POST /cuenta/inicial` (solo el dueño, una sola vez) crea el admin y copia los datos fiscales
vigentes como su primer RFC. Desde ahí, las sesiones del modo anterior dejan de valer.

## Sesión

Cookie firmada `usuario.versión.expiración.HMAC` (clave derivada de `API_KEY`, 12 h). Subir
`version_sesion` (nueva contraseña, cuenta desactivada) cierra las sesiones del usuario. Se mantienen
SameSite=Strict, el header anti-CSRF y el límite de intentos.

## Aislamiento

Cada trabajo guarda `usuario_id`. El trabajo o el RFC de otro usuario responde 404, igual que uno que
no existe. El candado de "ticket duplicado" es por usuario.

## Fuera de alcance

Cobro, registro abierto, Telegram por usuario, historial
persistente de trabajos y envío de correos.
