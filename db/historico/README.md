# Scripts históricos — NO ejecutar

Estos scripts ya fueron incorporados al esquema v2 (`db/schema.sql`) o a la migración
`db/migrar_roles_y_relaciones.sql`. Se conservan solo como referencia histórica.

**No los ejecutes sobre una base actual.** Algunos hacen `ALTER TABLE`, borran columnas
o reinsertan datos con el modelo viejo y pueden romper el esquema v2.

| Script | Qué hacía | Dónde quedó incorporado |
| --- | --- | --- |
| `actualizar_barrios.sql` | Cargaba/actualizaba los polígonos de los barrios. | `db/02_barrios.sql` |
| `actualizar_coordenadas_reportes.sql` | Movía reportes demo a calles reales. | `db/regenerar_datos_huancayo.sql` |
| `agregar_dni_y_codigos_barrio.sql` | Agregaba `dni` y la tabla `codigos_barrio`. | `db/schema.sql` |
| `moderacion_y_alertas.sql` | Agregaba columnas de moderación y la tabla `alertas` v1. | `db/schema.sql` (alertas v2) |
| `migrar_argon2_y_secuencias.sql` | Migraba hashes SHA-256 a Argon2id y creaba las secuencias. | `db/schema.sql` y `db/migrar_roles_y_relaciones.sql` |

## Orden correcto

- **Base nueva:** ejecutar `db/schema.sql` (v2) y luego `db/02_barrios.sql`.
- **Base existente:** respaldar con `pg_dump`, detener el backend y ejecutar en DBeaver,
  en este orden, `db/migrar_roles_y_relaciones.sql` y `db/Vistas.sql`.
- `db/regenerar_datos_huancayo.sql` es opcional y solo para volver a sembrar reportes demo.
