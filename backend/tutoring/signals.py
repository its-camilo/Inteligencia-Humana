"""Avisos entre apps sin que `tutoring` conozca a quien escucha (p. ej. `payments`).

Se envían dentro de la transacción de quien cancela. Quien escuche debe hacer cambios solo en la
base de datos y dejar lo externo (llamadas HTTP) para `transaction.on_commit`.
"""
from django.dispatch import Signal

# session_ids: list[int]. Tutorías que acaban de pasar a CANCELLED.
sessions_cancelled = Signal()
# session_id: int, account_id: int. Un aprendiz entregó su cupo; la tutoría sigue para los demás.
learner_left = Signal()
