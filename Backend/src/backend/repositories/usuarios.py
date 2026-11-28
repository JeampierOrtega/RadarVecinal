from __future__ import annotations

from psycopg import Connection

from backend.db import conexion
from backend.repositories.secuencias import siguiente_id
from backend.schemas.usuarios import UsuarioDB

# El rol ya no es una columna de `usuarios`: se obtiene de `roles` con un JOIN y se
# expone con el mismo nombre (`rol`) que espera el modelo Pydantic y la API.
_SELECT = """
    SELECT u.id, u.nombre, u.dni, u.correo, u.clave_hash, r.nombre AS rol,
           u.id_barrio, u.estado, u.fecha_registro, u.institucion,
           u.strikes, u.suspendido_hasta, u.motivo_sancion
      FROM usuarios u
      JOIN roles r ON r.id = u.id_rol
"""

_SECUENCIAS = {
    "vecino": ("v", "seq_usuarios_vecinos"),
    "municipalidad": ("m", "seq_usuarios_municipalidad"),
}


class UsuarioRepository:
    """Usuarios guardados en la tabla `usuarios` de PostgreSQL."""

    def siguiente_id(self, rol: str, conn: Connection | None = None) -> str:
        """Genera `v<n>` o `m<n>` con la secuencia correspondiente."""
        prefijo, secuencia = _SECUENCIAS[rol]
        return siguiente_id(prefijo, secuencia, conn)

    def list(self) -> list[UsuarioDB]:
        with conexion() as conn:
            filas = conn.execute(_SELECT).fetchall()
        return [UsuarioDB(**fila) for fila in filas]

    def get(self, id_usuario: str, conn: Connection | None = None) -> UsuarioDB | None:
        with conexion(conn) as actual:
            fila = actual.execute(
                f"{_SELECT} WHERE u.id = %s", (id_usuario,)
            ).fetchone()
        return UsuarioDB(**fila) if fila else None

    def get_by_correo(self, correo: str) -> UsuarioDB | None:
        with conexion() as conn:
            fila = conn.execute(
                f"{_SELECT} WHERE lower(u.correo) = lower(%s)",
                (correo,),
            ).fetchone()
        return UsuarioDB(**fila) if fila else None

    def get_by_dni(self, dni: str) -> UsuarioDB | None:
        with conexion() as conn:
            fila = conn.execute(
                f"{_SELECT} WHERE u.dni = %s",
                (dni.strip(),),
            ).fetchone()
        return UsuarioDB(**fila) if fila else None

    def add(self, usuario: UsuarioDB) -> UsuarioDB:
        with conexion() as conn:
            conn.execute(
                """
                INSERT INTO usuarios
                    (id, nombre, dni, correo, clave_hash, id_rol, id_barrio, estado,
                     fecha_registro, institucion, strikes, suspendido_hasta, motivo_sancion)
                VALUES (%s, %s, %s, %s, %s,
                        (SELECT id FROM roles WHERE nombre = %s),
                        %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO NOTHING
                """,
                (
                    usuario.id,
                    usuario.nombre,
                    usuario.dni,
                    usuario.correo,
                    usuario.clave_hash,
                    usuario.rol,
                    usuario.id_barrio,
                    usuario.estado,
                    usuario.fecha_registro,
                    usuario.institucion,
                    usuario.strikes,
                    usuario.suspendido_hasta,
                    usuario.motivo_sancion,
                ),
            )
        return usuario

    def update(self, usuario: UsuarioDB) -> UsuarioDB:
        with conexion() as conn:
            conn.execute(
                """
                UPDATE usuarios
                   SET nombre = %s, dni = %s, correo = %s, clave_hash = %s,
                       id_rol = (SELECT id FROM roles WHERE nombre = %s),
                       id_barrio = %s, estado = %s, institucion = %s,
                       strikes = %s, suspendido_hasta = %s, motivo_sancion = %s
                 WHERE id = %s
                """,
                (
                    usuario.nombre,
                    usuario.dni,
                    usuario.correo,
                    usuario.clave_hash,
                    usuario.rol,
                    usuario.id_barrio,
                    usuario.estado,
                    usuario.institucion,
                    usuario.strikes,
                    usuario.suspendido_hasta,
                    usuario.motivo_sancion,
                    usuario.id,
                ),
            )
        return usuario

    def actualizar_clave_hash(self, id_usuario: str, clave_hash: str) -> None:
        """Guarda un hash nuevo (migración transparente al iniciar sesión)."""
        with conexion() as conn:
            conn.execute(
                "UPDATE usuarios SET clave_hash = %s WHERE id = %s",
                (clave_hash, id_usuario),
            )

    def delete(self, id_usuario: str) -> bool:
        with conexion() as conn:
            fila = conn.execute(
                "DELETE FROM usuarios WHERE id = %s RETURNING id", (id_usuario,)
            ).fetchone()
        return fila is not None


usuario_repository = UsuarioRepository()
