from __future__ import annotations

from psycopg import Connection

from backend.db import conexion
from backend.repositories.secuencias import siguiente_id
from backend.schemas.acciones import Accion

# La institución ya no es una columna de `acciones`: se obtiene de la autoridad.
# La FK compuesta (id_reporte, id_barrio) garantiza que una acción ligada a un
# reporte viva en el mismo barrio que el reporte.
_SELECT = """
    SELECT a.id, a.id_barrio, a.id_autoridad,
           coalesce(u.institucion, 'Municipalidad') AS institucion,
           a.tipo, a.titulo, a.descripcion, a.fecha,
           a.estado, a.fotos, a.id_reporte, a.fecha_registro,
           a.temperatura_al_completar
      FROM acciones a
      JOIN usuarios u ON u.id = a.id_autoridad
"""


class AccionRepository:
    """Acciones municipales y noticias leídas, guardadas en PostgreSQL."""

    def siguiente_id(self, conn: Connection | None = None) -> str:
        return siguiente_id("a", "seq_acciones", conn)

    def list(self) -> list[Accion]:
        with conexion() as conn:
            filas = conn.execute(_SELECT).fetchall()
        return [Accion(**fila) for fila in filas]

    def get(self, id_accion: str, conn: Connection | None = None) -> Accion | None:
        with conexion(conn) as actual:
            fila = actual.execute(
                f"{_SELECT} WHERE a.id = %s", (id_accion,)
            ).fetchone()
        return Accion(**fila) if fila else None

    def add(self, accion: Accion) -> Accion:
        with conexion() as conn:
            conn.execute(
                """
                INSERT INTO acciones
                    (id, id_barrio, id_autoridad, tipo, titulo,
                     descripcion, fecha, estado, fotos, id_reporte, fecha_registro,
                     temperatura_al_completar)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO NOTHING
                """,
                (
                    accion.id,
                    accion.id_barrio,
                    accion.id_autoridad,
                    accion.tipo,
                    accion.titulo,
                    accion.descripcion,
                    accion.fecha,
                    accion.estado,
                    accion.fotos,
                    accion.id_reporte,
                    accion.fecha_registro,
                    accion.temperatura_al_completar,
                ),
            )
            fila = conn.execute(f"{_SELECT} WHERE a.id = %s", (accion.id,)).fetchone()
        return Accion(**fila)

    def update(self, accion: Accion) -> Accion:
        with conexion() as conn:
            conn.execute(
                """
                UPDATE acciones
                   SET id_barrio = %s, tipo = %s, titulo = %s,
                       descripcion = %s, fecha = %s, estado = %s, fotos = %s,
                       id_reporte = %s, temperatura_al_completar = %s
                 WHERE id = %s
                """,
                (
                    accion.id_barrio,
                    accion.tipo,
                    accion.titulo,
                    accion.descripcion,
                    accion.fecha,
                    accion.estado,
                    accion.fotos,
                    accion.id_reporte,
                    accion.temperatura_al_completar,
                    accion.id,
                ),
            )
            fila = conn.execute(f"{_SELECT} WHERE a.id = %s", (accion.id,)).fetchone()
        return Accion(**fila)

    def delete(self, id_accion: str) -> bool:
        # Las noticias leídas asociadas se borran en cascada.
        with conexion() as conn:
            fila = conn.execute(
                "DELETE FROM acciones WHERE id = %s RETURNING id", (id_accion,)
            ).fetchone()
        return fila is not None

    # --- noticias leídas ---
    def leidas_de(self, id_usuario: str) -> set[str]:
        with conexion() as conn:
            filas = conn.execute(
                "SELECT id_accion FROM noticias_leidas WHERE id_usuario = %s",
                (id_usuario,),
            ).fetchall()
        return {fila["id_accion"] for fila in filas}

    def marcar_leidas(self, id_usuario: str, ids_acciones: list[str]) -> None:
        """Marca como leídas varias noticias en una sola sentencia (idempotente)."""
        if not ids_acciones:
            return
        with conexion() as conn:
            conn.execute(
                """
                INSERT INTO noticias_leidas (id_usuario, id_accion)
                SELECT %s, id FROM acciones WHERE id = ANY(%s)
                ON CONFLICT DO NOTHING
                """,
                (id_usuario, ids_acciones),
            )


accion_repository = AccionRepository()
