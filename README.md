# Radar Vecinal

Seguridad ciudadana comunitaria para Huancayo. Dos actores:

- **Vecino**: reporta incidentes, confirma o denuncia reportes, crea y apoya iniciativas.
- **Municipalidad**: revisa reportes, verifica cuentas y responde con acciones.

## Estructura

- `Backend/` — FastAPI + uv + uvicorn, PostgreSQL (psycopg 3, SQL a mano, sin ORM).
- `Frontend/` — Angular 22 con SSR, Bootstrap 5, SweetAlert2 y Leaflet.
- `db/schema.sql` — esquema PostgreSQL v2 (tablas, claves foráneas y restricciones).
- `db/02_barrios.sql` — polígonos de los 9 barrios de Huancayo.
- `db/Vistas.sql` — vistas de reporte para DBeaver (v2).
- `db/migrar_roles_y_relaciones.sql` — migración v1 → v2 para bases con datos.
- `db/historico/` — scripts puntuales ya incorporados; **no ejecutar**.

## Base de datos (Docker)

La base `radar_vecinal` corre en Docker en `localhost:5432`. Las credenciales se leen de
`Backend/.env` (copia `Backend/.env.example` y ajusta los valores; `.env` no se versiona).
`DB_PORT` es opcional y vale `5432` si no se define.

## Base de datos: esquema v2

**Base nueva:** ejecuta `db/schema.sql` (v2), luego `db/02_barrios.sql` y finalmente
`db/Vistas.sql`.

**Base existente:** respaldá con `pg_dump`, detené el backend y ejecuta en DBeaver, en
este orden:

1. `db/migrar_roles_y_relaciones.sql` — crea `roles`/`usuarios.id_rol`, agrega la clave
   `uq_reportes_id_barrio`, corrige el barrio de las acciones, agrega la FK compuesta
   `(id_reporte, id_barrio)`, elimina `acciones.institucion`, elimina
   `iniciativas.id_barrio` y `alertas.id_barrio`, y borra índices redundantes.
2. `db/Vistas.sql` — recrea las vistas v2.

Recién después arranca el backend. Los scripts puntuales anteriores están en
`db/historico/` y **no deben ejecutarse**.

### Qué cambió en v2

- El rol vive en `roles` (`1 = vecino`, `2 = municipalidad`); `usuarios.id_rol` reemplaza
  a `usuarios.rol`. La API sigue devolviendo `rol` igual.
- El barrio de una iniciativa es el de su creador y el de una alerta es el de su autor;
  ya no son columnas propias.
- `alertas` es un historial (una fila por activación). La alerta activa es la que tiene
  `expira > now()` y el servicio garantiza una sola por barrio.
- La institución de una acción sale de la autoridad; si responde a un reporte, debe vivir
  en el barrio del reporte (FK compuesta).
- Un vecino no puede cambiar de barrio si tiene iniciativas en `Propuesta`/`En curso` o
  una alerta activa (HTTP 409).

```powershell
cd "Radar Vecinal\Backend"
uv sync
uv run pytest                     # tests sin tocar PostgreSQL
uv run backend                    # API en http://127.0.0.1:8000/docs

cd "Radar Vecinal\Frontend"
npm install
npm start                         # app en http://localhost:4200
```

Los datos de demostración se cargan solos al arrancar el backend **si las tablas están
vacías**, así que reiniciar no borra los cambios.

## Contraseñas e IDs

- Las claves se guardan con **Argon2id**. El backend acepta los SHA-256 heredados y los
  reemplaza por Argon2id en el primer inicio de sesión correcto.
- Los IDs nuevos son `<prefijo><número>`: `v` (vecinos), `m` (municipalidad), `r`
  (reportes), `a` (acciones), `i` (iniciativas) y `al` (alertas), generados por secuencias
  de PostgreSQL (`seq_*`). Puede haber huecos; es normal.

### Comprobar la migración

En DBeaver, después del `COMMIT`:

```sql
SELECT id, nombre FROM roles ORDER BY id;                              -- 1 vecino, 2 municipalidad

SELECT u.id, r.nombre AS rol
  FROM usuarios u JOIN roles r ON r.id = u.id_rol
 WHERE u.id !~ '^(v|m)[0-9]+$';                                        -- 0 filas

SELECT table_name, column_name
  FROM information_schema.columns
 WHERE table_schema = 'public'
   AND ((table_name = 'usuarios'    AND column_name = 'rol')
     OR (table_name = 'acciones'    AND column_name = 'institucion')
     OR (table_name = 'iniciativas' AND column_name = 'id_barrio')
     OR (table_name = 'alertas'     AND column_name = 'id_barrio'));    -- 0 filas

SELECT conname FROM pg_constraint
 WHERE conname IN ('uq_reportes_id_barrio', 'fk_acciones_reporte');     -- 2 filas

SELECT count(*) FILTER (WHERE clave_hash LIKE '$argon2id$%') AS argon2id,
       count(*) FILTER (WHERE clave_hash ~ '^[0-9a-f]{64}$')  AS sha256
  FROM usuarios;

SELECT sequencename, last_value, is_called
  FROM pg_sequences
 WHERE sequencename LIKE 'seq_%'
 ORDER BY sequencename;
```

Después, iniciá sesión con `vecino@barrio.com` / `123456` y verifica con
`SELECT clave_hash FROM usuarios WHERE correo = 'vecino@barrio.com';` que empieza por
`$argon2id$`.

## Cuentas de demostración

Contraseña para todas: `123456`.

- Vecino: `vecino@barrio.com`
- Municipalidad: `muni@huancayo.gob.pe`

Más detalles del backend en `Backend/README.md`.
