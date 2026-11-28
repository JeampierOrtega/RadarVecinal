from datetime import UTC, datetime, timedelta

from backend.repositories.alertas import AlertaRepository, alerta_repository
from backend.schemas.paneles import Alerta
from backend.schemas.usuarios import UsuarioDB
from backend.services.exceptions import NoEncontradoError, SolicitudIncorrectaError
from backend.services.usuarios import usuario_service

DURACION_ALERTA = timedelta(minutes=30)


class AlertaService:
    """Alertas de barrio: un vecino activa una y el barrio queda 'EN ALERTA' 30 minutos.

    Cada activación se guarda como una fila nueva (historial). La regla de "una sola
    alerta activa por barrio" se garantiza en `activar()` con un lock de asesoría
    transaccional sobre el barrio y una comprobación dentro de la misma transacción.
    """

    def __init__(self, repository: AlertaRepository | None = None) -> None:
        self._repository = repository or alerta_repository

    def activas(self) -> list[Alerta]:
        ahora = datetime.now(UTC)
        return [a for a in self._repository.list() if a.expira > ahora]

    def activar(self, usuario: UsuarioDB) -> Alerta:
        if usuario.id_barrio is None:
            raise SolicitudIncorrectaError("No tienes un barrio asignado.")
        ahora = datetime.now(UTC)

        # Todo en una transacción: el lock serializa a los vecinos del mismo barrio,
        # la comprobación evita duplicados y la inserción deja el historial.
        with self._repository.transaccion() as conn:
            self._repository.bloquear_barrio(usuario.id_barrio, conn)
            previa = self._repository.get(usuario.id_barrio, conn)
            if previa is not None and previa.expira > ahora:
                # Una alerta activa nunca se extiende: dura siempre 30 minutos.
                return previa
            alerta = Alerta(
                id=self._repository.siguiente_id(conn),
                id_barrio=usuario.id_barrio,
                inicio=ahora,
                expira=ahora + DURACION_ALERTA,
                id_usuario=usuario.id,
            )
            return self._repository.set(alerta, conn)

    def cancelar(self, id_alerta: str, motivo: str) -> dict[str, str]:
        alerta = self._repository.get_por_id(id_alerta)
        if alerta is None:
            raise NoEncontradoError("una alerta", id_alerta)

        if motivo == "falsa_alarma" and alerta.id_usuario:
            usuario_service.registrar_strike(
                alerta.id_usuario,
                f"Falsa alarma de pánico activada en barrio {alerta.nombre_barrio or alerta.id_barrio}",
            )
            mensaje = "Alerta cancelada por falsa alarma (+1 strike aplicado al autor)."
        else:
            mensaje = "Alerta atendida con éxito."

        self._repository.delete(id_alerta)
        return {"detail": mensaje}


alerta_service = AlertaService()
