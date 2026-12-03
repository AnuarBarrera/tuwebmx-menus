# ADR 0002: Sesiones y roles

- Estado: aceptado
- Fecha: 2026-12-02

## Contexto

P0 necesita registro, login y logout propios para el propietario y el operador, y checkout anónimo para el comprador. La spec propone JWT de vida corta, Argon2id, cookie HttpOnly, revocación por fila de sesión y CSRF en mutaciones, y pide que B0 fije el contrato. No hay OAuth, MFA ni recuperación por correo en P0. El aislamiento entre negocios no puede depender de un rol enviado por el cliente.

## Decisión

Contraseñas con Argon2id. Cada sesión es una fila `sessions`. El JWT es de vida corta, viaja en cookie HttpOnly y transporta el id de sesión. La cookie lleva `Secure` en HTTPS y `SameSite=Lax`. Las mutaciones exigen token CSRF.

Se valida firma, algoritmo, expiración, issuer `tuwebmx-menus` y audience `tuwebmx-menus`. No se aceptan roles aportados por el cliente. Membership es la autoridad de permisos. El JWT no se guarda en claro. No hay refresh complejo.

Roles:

- `owner` administra el negocio.
- `operator` atiende pedidos y cambia disponibilidad.
- El comprador anónimo usa rutas públicas.
- El administrador de plataforma no lee secretos ni pedidos de otros tenants.

`DEPLOYMENT_MODE=single` rechaza un segundo negocio cuando ya existe el primero. `saas` permite muchos negocios.

Sin OAuth, MFA ni recuperación por correo en P0.

## Consecuencias

- Logout y revocación invalidan la fila `sessions`. Una firma vigente no basta si la sesión está revocada o vencida.
- El frontend no puede leer la cookie de sesión. Toda mutación autenticada envía el token CSRF.
- Cada petición autorizada resuelve el negocio por la membership del usuario, no por un `business_id` del cuerpo o de la query.
- En `single`, el alta de un segundo negocio falla aunque dos solicitudes lleguen a la vez. En `saas`, un usuario no cruza tenants.
- El administrador de plataforma no es un atajo de lectura de pedidos, exportaciones ni secretos de Pey.
- B0 registra este contrato. La librería Argon2, las tablas y las pruebas de autenticación son de B1. B1 no ha empezado.
