from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from psycopg import Connection

from backend.db import conexion
from backend.repositories.secuencias import siguiente_id
from backend.schemas.paneles import Alerta

# El barrio de una alerta es el barrio de quien la activó. `alertas` ya no guarda
# `id_barrio`: cada activación es una fila del historial y la alerta activa es la
# que todavía no expiró.
_SELECT_ALERTAS = """
    SELECT a.id, u.id_barrio AS id_barrio, a.inicio, a.expira, a.id_usuario,
           u.nombre AS autor_nombre, u.dni AS autor_dni,
           b.nombre AS nombre_barrio,
           round(extract(epoch FROM (a.expira - now())) / 60.0, 1) AS minutos_restantes
      FROM alertas a
      JOIN usuarios u ON u.id = a.id_usuario
      JOIN barrios b ON b.id = u.id_barrio
"""


class AlertaRepository:
    """Historial de alertas de barrio guardado en la tabla `alertas`."""

    def siguiente_id(self, conn: Connection | None = None) -> str:
        return siguiente_id("al", "seq_alertas", conn)

    @contextmanager
    def transaccion(self) -> Iterator[Connection]:
        """Abre una transacción para la activación (lock + comprobación + inserción)."""
        with conexion() as conn:
            yield conn

    def bloquear_barrio(self, id_barrio: str, conn: Connection) -> None:
        """Serializa las activaciones del mismo barrio hasta el final de la transacción."""
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (id_barrio,))

    def list(self) -> list[Alerta]:
        """Solo las alertas activas (expira > now())."""
        with conexion() as conn:
            filas = conn.execute(
                f"{_SELECT_ALERTAS} WHERE a.expira > now() ORDER BY a.inicio DESC"
            ).fetchall()
        return [Alerta(**fila) for fila in filas]

    def get(self, id_barrio: str, conn: Connection | None = None) -> Alerta | None:
        """Alerta activa más reciente del barrio, o None si no hay ninguna."""
        with conexion(conn) as actual:
            fila = actual.execute(
                f"{_SELECT_ALERTAS} WHERE u.id_barrio = %s AND a.expira > now() "
                "ORDER BY a.inicio DESC LIMIT 1",
                (id_barrio,),
            ).fetchone()
        return Alerta(**fila) if fila else None

    def get_por_id(self, id_alerta: str, conn: Connection | None = None) -> Alerta | None:
        with conexion(conn) as actual:
            fila = actual.execute(
                f"{_SELECT_ALERTAS} WHERE a.id = %s",
                (id_alerta,),
            ).fetchone()
        return Alerta(**fila) if fila else None

    def set(self, alerta: Alerta, conn: Connection | None = None) -> Alerta:
        """Inserta una activación nueva (cada llamada deja una fila en el historial)."""
        with conexion(conn) as actual:
            actual.execute(
                """
                INSERT INTO alertas (id, id_usuario, inicio, expira)
                VALUES (%s, %s, %s, %s)
                """,
                (alerta.id, alerta.id_usuario, alerta.inicio, alerta.expira),
            )
            fila = actual.execute(
                f"{_SELECT_ALERTAS} WHERE a.id = %s",
                (alerta.id,),
            ).fetchone()
        return Alerta(**fila)

    def delete(self, id_alerta: str) -> bool:
        with conexion() as conn:
            fila = conn.execute(
                "DELETE FROM alertas WHERE id = %s RETURNING id", (id_alerta,)
            ).fetchone()
        return fila is not None

    def tiene_activa_de(self, id_usuario: str) -> bool:
        """¿El usuario tiene una alerta vigente? (bloquea el cambio de barrio)."""
        with conexion() as conn:
            fila = conn.execute(
                """
                SELECT EXISTS (
                    SELECT 1 FROM alertas
                     WHERE id_usuario = %s AND expira > now()
                ) AS existe
                """,
                (id_usuario,),
            ).fetchone()
        return bool(fila["existe"])


alerta_repository = AlertaRepository()
