# Backend – Radar Vecinal

FastAPI + uv + uvicorn. Los datos se guardan en **PostgreSQL** mediante psycopg 3
(pool de conexiones, SQL escrito a mano y parametrizado; sin ORM).

## 1. Base de datos en Docker

La base `radar_vecinal` corre en Docker y escucha en `localhost:5432`.

```bash
docker start <nombre-del-contenedor>
```

Si necesitas crear la base desde cero, ejecuta el esquema v2 y luego los barrios
(¡el esquema elimina y vuelve a crear las tablas!):

```bash
docker exec -i <nombre-del-contenedor> psql -U radar -d radar_vecinal < ../db/schema.sql
docker exec -i <nombre-del-contenedor> psql -U radar -d radar_vecinal < ../db/02_barrios.sql
```

La aplicación **no** crea tablas ni barrios: asume que `db/schema.sql` y `db/02_barrios.sql`
ya se ejecutaron. `schema.sql` también inserta los dos roles (`1 = vecino`, `2 = municipalidad`).

## 2. Variables de entorno

Copia el ejemplo y ajusta los valores de tu contenedor:

```bash
cp .env.example .env
```

| Variable      | Obligatoria | Valor por defecto |
| ------------- | ----------- | ----------------- |
| `DB_HOST`     | Sí          | —                 |
| `DB_NAME`     | Sí          | —                 |
| `DB_USER`     | Sí          | —                 |
| `DB_PASSWORD` | Sí          | —                 |
| `DB_PORT`     | No          | `5432`            |

`.env` está en `.gitignore`; no subas credenciales reales al repositorio.

## 3. Migración de una base existente (esquema v2)

El backend nuevo espera el esquema v2: tabla `roles`, `usuarios.id_rol`, iniciativas y
alertas sin `id_barrio`, acciones sin `institucion` y la FK compuesta de acciones hacia
reportes. En una base que ya tiene datos:

1. Respaldá la base con un `pg_dump` completo de `radar_vecinal`.
2. **Detené el backend.**
3. En DBeaver ejecutá `db/migrar_roles_y_relaciones.sql` (es re-ejecutable y va en una
   transacción). Crea `roles`/`id_rol`, agrega `uq_reportes_id_barrio`, corrige el barrio
   de las acciones, agrega la FK compuesta, elimina `acciones.institucion`, elimina
   `iniciativas.id_barrio` y `alertas.id_barrio` (reasignando creadores/autores demo) y
   borra los índices redundantes.
4. Ejecutá `db/Vistas.sql` para recrear las vistas v2 (`v_usuarios`, `v_acciones`,
   `v_iniciativas`, `v_alertas_activas`, etc.).
5. Verificá con las consultas de abajo.
6. Recién entonces `uv run backend`.

Los scripts puntuales anteriores (`migrar_argon2_y_secuencias.sql`,
`agregar_dni_y_codigos_barrio.sql`, etc.) están en `db/historico/` y **no deben
ejecutarse**: ya están incorporados al esquema o a la migración v2.

En una base nueva, `db/schema.sql` (v2) + `db/02_barrios.sql` ya crean todo; no hace falta
la migración.

### Comprobar en DBeaver

```sql
-- Roles: deben ser exactamente 1 = vecino y 2 = municipalidad
SELECT id, nombre FROM roles ORDER BY id;

-- Columnas viejas: no debe devolver filas
SELECT table_name, column_name
  FROM information_schema.columns
 WHERE table_schema = 'public'
   AND ((table_name = 'usuarios'  AND column_name = 'rol')
     OR (table_name = 'acciones'  AND column_name = 'institucion')
     OR (table_name = 'iniciativas' AND column_name = 'id_barrio')
     OR (table_name = 'alertas'   AND column_name = 'id_barrio'));

-- Restricciones nuevas: deben aparecer uq_reportes_id_barrio y fk_acciones_reporte
SELECT conname FROM pg_constraint
 WHERE conname IN ('uq_reportes_id_barrio', 'fk_acciones_reporte');

-- IDs de usuario fuera de formato: debe devolver 0 filas
SELECT u.id, r.nombre AS rol
  FROM usuarios u JOIN roles r ON r.id = u.id_rol
 WHERE u.id !~ '^(v|m)[0-9]+$';

-- Hashes
SELECT count(*) FILTER (WHERE clave_hash LIKE '$argon2id$%') AS argon2id,
       count(*) FILTER (WHERE clave_hash ~ '^[0-9a-f]{64}$')  AS sha256
  FROM usuarios;

-- Secuencias
SELECT sequencename, last_value, is_called
  FROM pg_sequences
 WHERE sequencename LIKE 'seq_%'
 ORDER BY sequencename;
```

Luego iniciá sesión con `vecino@barrio.com` / `123456`; el hash de esa cuenta debe empezar
por `$argon2id$`. Las cuentas con otras claves se migran solas en su próximo login.

## 4. Arranque

```bash
uv sync
uv run pytest        # tests de hash e IDs; no tocan PostgreSQL
uv run backend
```

Al iniciar, el lifespan abre el pool de conexiones y carga los datos de demostración
**solo si las tablas están vacías** (`INSERT ... ON CONFLICT DO NOTHING`). Reiniciar el
backend no borra lo que hayas creado. Después de la carga, el backend ajusta las seis
secuencias con `setval` para que los IDs nuevos no choquen con los fijos de la demo.

Docs interactivas: <http://127.0.0.1:8000/docs>

## 5. Contraseñas, IDs y modelo v2

- `src/backend/core/seguridad.py` centraliza el hashing: Argon2id con los parámetros por
  defecto de `argon2-cffi`. Los SHA-256 heredados se aceptan una vez y se reemplazan por
  Argon2id al iniciar sesión correctamente.
- Los IDs nuevos usan `<prefijo><número>`: `v`, `m`, `r`, `a`, `i` y `al`, generados con
  `nextval` de `seq_usuarios_vecinos`, `seq_usuarios_municipalidad`, `seq_reportes`,
  `seq_acciones`, `seq_iniciativas` y `seq_alertas`. Puede haber huecos.
- El rol vive en `roles` y `usuarios.id_rol`; la API sigue devolviendo
  `rol: "vecino" | "municipalidad"` (JOIN en el repositorio).
- El barrio de una iniciativa es el de su creador y el de una alerta es el de quien la
  activó. No se guardan como columnas: salen de `usuarios.id_barrio` con JOIN.
- `alertas` es un historial: cada activación es una fila y la activa es la que tiene
  `expira > now()`. El servicio garantiza una sola activa por barrio con
  `pg_advisory_xact_lock(hashtext(id_barrio))` dentro de una transacción.
- La institución de una acción sale de `usuarios.institucion` de su autoridad
  (`COALESCE(..., 'Municipalidad')`). Si la acción responde a un reporte, la FK compuesta
  `(id_reporte, id_barrio)` exige el barrio del reporte.
- Cambiar de barrio con iniciativas en `Propuesta`/`En curso` o con una alerta activa
  devuelve **409**; sin esas dependencias se permite.

## Cuentas de demostración

Todas usan la contraseña `123456`:

- Vecino: `vecino@barrio.com`
- Municipalidad: `muni@huancayo.gob.pe`
