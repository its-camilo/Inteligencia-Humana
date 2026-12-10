"""Avisos entre apps sin que `tutoring` conozca a quien escucha (p. ej. `payments`).

Se envían dentro de la transacción de quien cancela. Quien escuche debe hacer cambios solo en la
base de datos y dejar lo externo (llamadas HTTP) para `transaction.on_commit`.
"""
from django.dispatch import Signal

# session_ids: list[int]. Tutorías que acaban de pasar a CANCELLED.
sessions_cancelled = Signal()
# session_id: int, account_id: int. Un aprendiz entregó su cupo; la tutoría sigue para los demás.
learner_left = Signal()
# account_id: int, response_ids: list[int], session_id: int | None. Un aprendiz entregó su cupo o liberó una
# reserva. Sus pagos de esa clase quedan por reembolsar (el admin lo revisa); nada se devuelve solo.
seat_given_up = Signal()
# session_id: int, account_ids: list[int]. Estas personas acaban de quedar agendadas en la tutoría
# (el tutor solo viene cuando la tutoría se crea; después, cada aprendiz que se inscribe).
session_scheduled = Signal()
# session_id: int, old_starts_at, old_ends_at. Las dos partes acordaron otro horario; el nuevo ya está en la publicación.
session_rescheduled = Signal()
# --- Avisos dentro de la app (centro de notificaciones). Se envían en la transacción de quien actúa. ---
# post_id: int. Alguien le pidió una tutoría directa a un tutor (post.target_tutor).
direct_request_created = Signal()
# post_id: int, response_id: int. Alguien se postuló a una solicitud abierta o tomó un cupo de una oferta.
post_responded = Signal()
# post_id: int, accepted: bool. El tutor aceptó o rechazó una solicitud directa.
direct_request_answered = Signal()
# post_id: int, accepted_response_id: int, rejected_response_ids: list[int]. El autor eligió una postulación.
application_chosen = Signal()
# post_id: int, account_id: int. Una persona de la lista de espera obtuvo cupo.
waitlist_promoted = Signal()
