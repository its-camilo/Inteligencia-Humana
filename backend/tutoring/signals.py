"""Avisos entre apps sin que `tutoring` conozca a quien escucha (p. ej. `payments`).

Se envían dentro de la transacción de quien cancela. Quien escuche debe hacer cambios solo en la
base de datos y dejar lo externo (llamadas HTTP) para `transaction.on_commit`.
"""
from django.dispatch import Signal

# session_ids: list[int]. Tutorías que acaban de pasar a CANCELLED.
sessions_cancelled = Signal()
# session_id: int, account_id: int. Un aprendiz entregó su cupo; la tutoría sigue para los demás.
learner_left = Signal()
# account_id: int, response_ids: list[int], session_id: int | None. Un aprendiz entregó su cupo. Sus pagos de
# esa clase quedan por reembolsar (el admin lo revisa); nada se devuelve solo.
seat_given_up = Signal()
# session_id: int, account_ids: list[int]. Estas personas acaban de quedar agendadas en la tutoría
# (el tutor solo viene cuando la tutoría se crea; después, cada aprendiz que se inscribe).
session_scheduled = Signal()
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
# session_ids: list[int], actor_id: int | None, exit_account_id: int | None, exit_kind: str. Tutorías canceladas
# porque su cuenta sale de la plataforma: `exit_account_id` es esa cuenta (no recibe avisos) y `exit_kind` dice
# por qué ('DEACTIVATED' o 'TUTOR_REJECTED'). Sin `exit_account_id`, es una cancelación normal.
# (La señal `sessions_cancelled` se envía también en esos casos; sus receptores leen estos campos opcionales.)
# appeal_id: int. Alguien apeló una marca «no asistió» (aviso a quien marcó).
attendance_appealed = Signal()
# appeal_id: int. El administrador resolvió una apelación (aviso a ambas partes).
attendance_appeal_resolved = Signal()
# payment_id: int, account_id: int, post_id: int. Un pago aprobado llegó tarde y no se pudo confirmar el cupo: queda
# por reembolsar manualmente (aviso a quien pagó). Lo envía payments, no tutoring.
paid_seat_refund_pending = Signal()
