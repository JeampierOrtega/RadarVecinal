"""Pruebas del esquema v2: roles, barrios derivados e institución de la autoridad.

Todas usan conexiones y repositorios simulados: no tocan PostgreSQL.
"""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from backend.repositories.acciones import AccionRepository
from backend.repositories.alertas import AlertaRepository
from backend.repositories.iniciativas import IniciativaRepository
from backend.repositories.usuarios import UsuarioRepository
from backend.schemas.acciones import Accion
from backend.schemas.barrios import Barrio
from backend.schemas.iniciativas import Iniciativa
from backend.schemas.usuarios import UsuarioDB, UsuarioUpdate
from backend.services.alertas import AlertaService
from backend.services.exceptions import ConflictoError
from backend.services.usuarios import UsuarioService


# ---------------------------------------------------------------------------
# Utilidades: conexión falsa que registra el SQL y devuelve filas fijas
# ---------------------------------------------------------------------------
class ResultadoFalso:
    def __init__(self, filas: list[dict]) -> None:
        self._filas = filas

    def fetchone(self):
        return self._filas[0] if self._filas else None

    def fetchall(self):
        return self._filas


class ConexionFalsa:
    def __init__(self, filas: list[dict] | None = None) -> None:
        self.filas = list(filas or [])
        self.consultas: list[tuple[str, tuple | None]] = []

    def execute(self, sql: str, parametros=None):
        self.consultas.append((sql, parametros))
        return ResultadoFalso(self.filas)


def _conexion_simulada(conn):
    @contextmanager
    def _conexion(_=None):
        yield conn

    return _conexion


def _sql(consulta: tuple[str, tuple | None]) -> str:
    return " ".join(consulta[0].split())


def _fila_usuario(rol: str = "vecino") -> dict:
    return {
        "id": "v1" if rol == "vecino" else "m1",
        "nombre": "Usuario Test",
        "dni": "40000001",
        "correo": "test@barrio.com",
        "clave_hash": "hash",
        "rol": rol,
        "id_barrio": "b1" if rol == "vecino" else None,
        "estado": "Verificado",
        "fecha_registro": datetime.now(UTC) - timedelta(days=10),
        "institucion": None if rol == "vecino" else "Municipalidad",
        "strikes": 0,
        "suspendido_hasta": None,
        "motivo_sancion": None,
    }


def _usuario(rol: str = "vecino", id_barrio: str | None = "b1") -> UsuarioDB:
    datos = _fila_usuario(rol)
    datos["id_barrio"] = id_barrio
    return UsuarioDB(**datos)


def _barrio(id_barrio: str = "b1") -> Barrio:
    return Barrio(
        id=id_barrio,
        nombre=f"Barrio {id_barrio}",
        poligono=[(-12.06, -75.20), (-12.04, -75.20), (-12.04, -75.18), (-12.06, -75.18)],
    )


# ---------------------------------------------------------------------------
# 1. El rol vive en la tabla roles y se sigue exponiendo como vecino/municipalidad
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("rol", ["vecino", "municipalidad"])
def test_rol_se_obtiene_con_join_y_se_expone_igual(monkeypatch, rol):
    conn = ConexionFalsa([_fila_usuario(rol)])
    monkeypatch.setattr("backend.repositories.usuarios.conexion", _conexion_simulada(conn))

    usuario = UsuarioRepository().get("v1" if rol == "vecino" else "m1")

    assert usuario is not None
    assert usuario.rol == rol
    sql = _sql(conn.consultas[0])
    assert "JOIN roles r ON r.id = u.id_rol" in sql
    assert "r.nombre AS rol" in sql


def test_insert_y_update_de_usuario_usan_id_rol(monkeypatch):
    conn = ConexionFalsa()
    monkeypatch.setattr("backend.repositories.usuarios.conexion", _conexion_simulada(conn))
    repo = UsuarioRepository()
    usuario = _usuario()

    repo.add(usuario)
    insert_sql, insert_params = conn.consultas[0]
    assert "id_rol" in insert_sql
    assert "(SELECT id FROM roles WHERE nombre = %s)" in insert_sql
    assert "(id, nombre, dni, correo, clave_hash, id_rol" in " ".join(insert_sql.split())
    assert insert_params[5] == "vecino"

    repo.update(usuario)
    update_sql, update_params = conn.consultas[1]
    assert "id_rol = (SELECT id FROM roles WHERE nombre = %s)" in update_sql
    assert update_params[4] == "vecino"


# ---------------------------------------------------------------------------
# 2. El barrio de una iniciativa sale de su creador
# ---------------------------------------------------------------------------
def test_iniciativa_obtiene_el_barrio_del_creador(monkeypatch):
    fila = {
        "id": "i1",
        "id_barrio": "b2",
        "id_creador": "v11",
        "titulo": "Iniciativa",
        "descripcion": "Descripción",
        "meta": "10 vecinos",
        "estado": "Propuesta",
        "temperatura_al_cumplir": None,
        "participantes": 3,
    }
    conn = ConexionFalsa([fila])
    monkeypatch.setattr("backend.repositories.iniciativas.conexion", _conexion_simulada(conn))

    iniciativa = IniciativaRepository().get("i1")

    assert iniciativa is not None
    assert iniciativa.id_barrio == "b2"
    sql = _sql(conn.consultas[0])
    assert "u.id_barrio AS id_barrio" in sql
    assert "JOIN usuarios u ON u.id = i.id_creador" in sql


def test_insert_de_iniciativa_no_escribe_id_barrio(monkeypatch):
    fila = {
        "id": "i1",
        "id_barrio": "b2",
        "id_creador": "v11",
        "titulo": "Iniciativa",
        "descripcion": "Descripción",
        "meta": "10 vecinos",
        "estado": "Propuesta",
        "temperatura_al_cumplir": None,
        "participantes": 0,
    }
    conn = ConexionFalsa([fila])
    monkeypatch.setattr("backend.repositories.iniciativas.conexion", _conexion_simulada(conn))

    repo = IniciativaRepository()
    repo.add(
        Iniciativa(
            id="i1",
            id_barrio="b2",
            id_creador="v11",
            titulo="Iniciativa",
            descripcion="Descripción",
            meta="10 vecinos",
            estado="Propuesta",
            participantes=0,
        )
    )

    insert_sql, insert_params = conn.consultas[0]
    assert "id_barrio" not in insert_sql
    assert len(insert_params) == 7


# ---------------------------------------------------------------------------
# 3. La institución de una acción sale de la autoridad
# ---------------------------------------------------------------------------
def test_accion_obtiene_institucion_de_la_autoridad(monkeypatch):
    fila = {
        "id": "a1",
        "id_barrio": "b1",
        "id_autoridad": "m1",
        "institucion": "Serenazgo Municipal",
        "tipo": "Otro",
        "titulo": "Acción",
        "descripcion": "Descripción",
        "fecha": datetime.now(UTC),
        "estado": "Planificada",
        "fotos": [],
        "id_reporte": None,
        "fecha_registro": datetime.now(UTC),
        "temperatura_al_completar": None,
    }
    conn = ConexionFalsa([fila])
    monkeypatch.setattr("backend.repositories.acciones.conexion", _conexion_simulada(conn))

    accion = AccionRepository().get("a1")

    assert accion is not None
    assert accion.institucion == "Serenazgo Municipal"
    sql = _sql(conn.consultas[0])
    assert "coalesce(u.institucion, 'Municipalidad') AS institucion" in sql
    assert "JOIN usuarios u ON u.id = a.id_autoridad" in sql


def test_insert_de_accion_no_escribe_institucion(monkeypatch):
    fila = {
        "id": "a1",
        "id_barrio": "b1",
        "id_autoridad": "m1",
        "institucion": "Municipalidad",
        "tipo": "Otro",
        "titulo": "Acción",
        "descripcion": "Descripción",
        "fecha": datetime.now(UTC),
        "estado": "Planificada",
        "fotos": [],
        "id_reporte": None,
        "fecha_registro": datetime.now(UTC),
        "temperatura_al_completar": None,
    }
    conn = ConexionFalsa([fila])
    monkeypatch.setattr("backend.repositories.acciones.conexion", _conexion_simulada(conn))

    AccionRepository().add(
        Accion(
            id="a1",
            id_barrio="b1",
            id_autoridad="m1",
            institucion="Serenazgo Municipal",  # solo para la respuesta, no se guarda
            tipo="Otro",
            titulo="Acción",
            descripcion="Descripción",
            fecha=datetime.now(UTC),
            estado="Planificada",
            fotos=[],
            fecha_registro=datetime.now(UTC),
        )
    )

    insert_sql, insert_params = conn.consultas[0]
    assert "institucion" not in insert_sql
    assert len(insert_params) == 12


def test_update_de_accion_tampoco_escribe_institucion(monkeypatch):
    fila = {
        "id": "a1",
        "id_barrio": "b1",
        "id_autoridad": "m1",
        "institucion": "Serenazgo Municipal",
        "tipo": "Otro",
        "titulo": "Acción",
        "descripcion": "Descripción",
        "fecha": datetime.now(UTC),
        "estado": "Planificada",
        "fotos": [],
        "id_reporte": None,
        "fecha_registro": datetime.now(UTC),
        "temperatura_al_completar": None,
    }
    conn = ConexionFalsa([fila])
    monkeypatch.setattr("backend.repositories.acciones.conexion", _conexion_simulada(conn))

    accion = AccionRepository().update(
        Accion(
            id="a1",
            id_barrio="b1",
            id_autoridad="m1",
            institucion="Texto que el cliente intenta imponer",
            tipo="Otro",
            titulo="Acción",
            descripcion="Descripción",
            fecha=datetime.now(UTC),
            estado="Planificada",
            fotos=[],
            fecha_registro=datetime.now(UTC),
        )
    )

    update_sql, update_params = conn.consultas[0]
    assert "institucion" not in update_sql
    assert len(update_params) == 10
    # La respuesta sale del JOIN con la autoridad, no del objeto recibido.
    assert accion.institucion == "Serenazgo Municipal"


# ---------------------------------------------------------------------------
# 4. Alertas: solo activas, barrio del autor y una activa por barrio
# ---------------------------------------------------------------------------
def test_consultas_de_alertas_filtran_activas_y_usan_el_barrio_del_autor(monkeypatch):
    fila = {
        "id": "al1",
        "id_barrio": "b1",
        "inicio": datetime.now(UTC),
        "expira": datetime.now(UTC) + timedelta(minutes=30),
        "id_usuario": "v1",
        "autor_nombre": "Vecino Test",
        "autor_dni": "40000001",
        "nombre_barrio": "Torre Torre",
        "minutos_restantes": 30.0,
    }
    conn = ConexionFalsa([fila])
    monkeypatch.setattr("backend.repositories.alertas.conexion", _conexion_simulada(conn))

    repo = AlertaRepository()
    assert repo.get("b1") is not None
    get_sql = _sql(conn.consultas[0])
    assert "JOIN usuarios u ON u.id = a.id_usuario" in get_sql
    assert "u.id_barrio AS id_barrio" in get_sql
    assert "a.expira > now()" in get_sql
    assert "ORDER BY a.inicio DESC LIMIT 1" in get_sql

    assert repo.list()
    list_sql = _sql(conn.consultas[1])
    assert "a.expira > now()" in list_sql


def test_alerta_set_inserta_una_fila_de_historial(monkeypatch):
    ahora = datetime.now(UTC)
    fila = {
        "id": "al7",
        "id_barrio": "b1",
        "inicio": ahora,
        "expira": ahora + timedelta(minutes=30),
        "id_usuario": "v1",
        "autor_nombre": "Vecino Test",
        "autor_dni": "40000001",
        "nombre_barrio": "Torre Torre",
        "minutos_restantes": 30.0,
    }
    conn = ConexionFalsa([fila])
    monkeypatch.setattr("backend.repositories.alertas.conexion", _conexion_simulada(conn))

    from backend.schemas.paneles import Alerta

    creada = AlertaRepository().set(
        Alerta(
            id="al7",
            id_barrio="b1",
            inicio=ahora,
            expira=ahora + timedelta(minutes=30),
            id_usuario="v1",
        )
    )

    insert_sql, insert_params = conn.consultas[0]
    assert "INSERT INTO alertas (id, id_usuario, inicio, expira)" in _sql(
        (insert_sql, insert_params)
    )
    assert "ON CONFLICT" not in insert_sql  # cada activación es una fila nueva
    assert "id_barrio" not in insert_sql
    assert insert_params == ("al7", "v1", ahora, ahora + timedelta(minutes=30))
    assert creada.id == "al7"


def test_repositorios_detectan_dependencias_que_bloquean_el_cambio_de_barrio(monkeypatch):
    conn = ConexionFalsa([{"existe": True}])
    monkeypatch.setattr("backend.repositories.alertas.conexion", _conexion_simulada(conn))
    monkeypatch.setattr("backend.repositories.iniciativas.conexion", _conexion_simulada(conn))

    assert AlertaRepository().tiene_activa_de("v1") is True
    alerta_sql = _sql(conn.consultas[0])
    assert "expira > now()" in alerta_sql
    assert conn.consultas[0][1] == ("v1",)

    assert IniciativaRepository().tiene_abiertas_de("v1") is True
    iniciativa_sql = _sql(conn.consultas[1])
    assert "id_creador = %s" in iniciativa_sql
    assert "estado IN ('Propuesta', 'En curso')" in iniciativa_sql
    assert conn.consultas[1][1] == ("v1",)


class RepoAlertasFalso:
    """Repositorio en memoria con la misma interfaz que usa AlertaService."""

    def __init__(self) -> None:
        self.alertas: list = []
        self.locks: list[str] = []
        self.transacciones = 0
        self._secuencia = 0

    @contextmanager
    def transaccion(self):
        self.transacciones += 1
        yield self

    def bloquear_barrio(self, id_barrio: str, conn) -> None:
        self.locks.append(id_barrio)

    def siguiente_id(self, conn=None) -> str:
        self._secuencia += 1
        return f"al{self._secuencia}"

    def get(self, id_barrio: str, conn=None):
        ahora = datetime.now(UTC)
        activas = [
            a for a in self.alertas if a.id_barrio == id_barrio and a.expira > ahora
        ]
        return max(activas, key=lambda a: a.inicio) if activas else None

    def set(self, alerta, conn=None):
        self.alertas.append(alerta)
        return alerta


def test_activar_dos_veces_en_el_mismo_barrio_devuelve_la_misma_alerta():
    repo = RepoAlertasFalso()
    servicio = AlertaService(repository=repo)
    vecino = _usuario()

    primera = servicio.activar(vecino)
    segunda = servicio.activar(vecino)

    assert primera.id == segunda.id
    assert len(repo.alertas) == 1
    assert repo.locks == ["b1", "b1"]  # el lock se toma en cada intento
    assert repo.transacciones == 2


def test_alerta_expirada_permite_crear_otra():
    repo = RepoAlertasFalso()
    ahora = datetime.now(UTC)
    from backend.schemas.paneles import Alerta

    repo.alertas.append(
        Alerta(
            id="al_vieja",
            id_barrio="b1",
            inicio=ahora - timedelta(minutes=40),
            expira=ahora - timedelta(minutes=10),
            id_usuario="v1",
        )
    )
    servicio = AlertaService(repository=repo)

    nueva = servicio.activar(_usuario())

    assert nueva.id == "al1"
    assert len(repo.alertas) == 2
    assert repo.locks == ["b1"]


# ---------------------------------------------------------------------------
# 5. Cambio de barrio: bloqueado con iniciativas abiertas o alerta activa
# ---------------------------------------------------------------------------
def _servicio_usuarios(iniciativas_abiertas: bool, alerta_activa: bool):
    repo = MagicMock()
    repo.get.return_value = _usuario()
    repo.update.side_effect = lambda u: u
    barrios = MagicMock()
    barrios.get.side_effect = lambda id_barrio: _barrio(id_barrio)
    iniciativas = MagicMock()
    iniciativas.tiene_abiertas_de.return_value = iniciativas_abiertas
    alertas = MagicMock()
    alertas.tiene_activa_de.return_value = alerta_activa
    return (
        UsuarioService(
            repository=repo,
            barrios=barrios,
            iniciativas=iniciativas,
            alertas=alertas,
        ),
        repo,
    )


def test_cambio_de_barrio_con_iniciativas_abiertas_da_conflicto():
    servicio, repo = _servicio_usuarios(iniciativas_abiertas=True, alerta_activa=False)
    actor = _usuario()

    with pytest.raises(ConflictoError) as exc:
        servicio.actualizar(
            "v1", UsuarioUpdate(nombre="Vecino Test", id_barrio="b2"), actor
        )

    assert "iniciativas" in str(exc.value)
    assert "Propuesta" in str(exc.value)
    repo.update.assert_not_called()


def test_cambio_de_barrio_con_alerta_activa_da_conflicto():
    servicio, repo = _servicio_usuarios(iniciativas_abiertas=False, alerta_activa=True)
    actor = _usuario()

    with pytest.raises(ConflictoError) as exc:
        servicio.actualizar(
            "v1", UsuarioUpdate(nombre="Vecino Test", id_barrio="b2"), actor
        )

    assert "alerta activa" in str(exc.value)
    repo.update.assert_not_called()


def test_cambio_de_barrio_sin_pendientes_se_permite():
    servicio, repo = _servicio_usuarios(iniciativas_abiertas=False, alerta_activa=False)
    actor = _usuario()

    actualizado = servicio.actualizar(
        "v1", UsuarioUpdate(nombre="Vecino Test", id_barrio="b2"), actor
    )

    assert actualizado.id_barrio == "b2"
    repo.update.assert_called_once()


def test_mismo_barrio_no_bloquea_aunque_haya_iniciativas_o_alerta():
    servicio, repo = _servicio_usuarios(iniciativas_abiertas=True, alerta_activa=True)
    actor = _usuario()

    actualizado = servicio.actualizar(
        "v1", UsuarioUpdate(nombre="Vecino Test", id_barrio="b1"), actor
    )

    assert actualizado.id_barrio == "b1"
    repo.update.assert_called_once()
