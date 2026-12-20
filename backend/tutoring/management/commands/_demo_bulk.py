"""Volumen de los datos demo: cuentas generadas y publicaciones con sesiones, reseñas y pagos.

`seed_demo` llama a `seed_bulk` después de los escenarios con nombre propio (comunidad, Valeria
y Camilo). Crea las cuentas que faltan hasta llegar a 40 cuentas demo y luego las publicaciones que
faltan hasta llegar a 83 publicaciones de cuentas demo. Camilo no cuenta como demo: si existe, sus
publicaciones se suman aparte y el total de demo se mantiene.

Todo sale de un generador con semilla fija: correr el seed dos veces da los mismos datos.
Las publicaciones futuras pasan por `services` (BR-06 a BR-10). Las pasadas se escriben directo,
porque los servicios solo agendan fechas futuras.
"""
import random
import unicodedata
from datetime import timedelta

from django.core.management.base import CommandError
from django.utils import timezone

from config.errors import DomainError
from payments.models import Payment
from reviews.models import Review
from tutoring import services
from tutoring.demo_data import PEOPLE, at
from tutoring.models import Post, PostResponse, SessionParticipant, TutoringSession

TOTAL_ACCOUNTS = 40
TOTAL_POSTS = 83  # incluye la oferta gratuita extra y las dos de prueba de Calendar en _demo_scenarios (demo.*)
NUM_TUTORS = 12
SEED = 20261210
HOURS = [8, 9, 10, 11, 14, 15, 16, 17]

FIRST_NAMES = [
    'Ana', 'Carlos', 'Diana', 'Esteban', 'Gabriela', 'Hernán', 'Isabel', 'Jorge', 'Karen', 'Luis',
    'Mónica', 'Nelson', 'Olga', 'Pablo', 'Raquel', 'Rubén', 'Tatiana', 'Ulises', 'Vanessa', 'Wilson',
    'Ximena', 'Yesid', 'Zulma', 'Adriana', 'Bernardo', 'Clara', 'Emilio', 'Fabiola', 'Gustavo', 'Helena',
]
LAST_NAMES = [
    'Acosta', 'Barrera', 'Cruz', 'Duarte', 'Escobar', 'Fonseca', 'Guerrero', 'Hurtado', 'Ibáñez', 'Jaramillo',
    'Lozano', 'Montoya', 'Niño', 'Orjuela', 'Pedraza', 'Ramírez', 'Sierra', 'Uribe', 'Valencia', 'Wilches',
    'Yepes', 'Zambrano', 'Anaya', 'Bohórquez', 'Cortés', 'Delgado', 'Estrada', 'Forero', 'Galindo', 'Hoyos',
]
FACULTY_PROGRAMS = [
    ('Ingeniería', 'Ingeniería Electrónica'), ('Ingeniería', 'Ingeniería Industrial'),
    ('Ciencias', 'Biología'), ('Ciencias', 'Estadística'), ('Ciencias Humanas', 'Antropología'),
    ('Ciencias Económicas', 'Economía'), ('Artes', 'Artes Escénicas'), ('Medicina', 'Enfermería'),
    ('Ciencias Humanas', 'Lingüística'),
]
AREAS = {
    'Académico': ['Cálculo diferencial', 'Cálculo integral', 'Álgebra lineal', 'Física mecánica',
                  'Programación', 'Probabilidad y estadística', 'Química básica', 'Inglés',
                  'Lectura y escritura académica'],
    'Artístico': ['Guitarra', 'Dibujo', 'Teatro e improvisación'],
    'Deportivo': ['Natación', 'Salsa', 'Ajedrez'],
}
PLACES = [
    'Biblioteca Central, sala grupal 4', 'Edificio 404, salón 201', 'Facultad de Ciencias, aula 3',
    'Coliseo, sala 2', 'Facultad de Artes, taller 1', 'Edificio 411, salón 302', 'Edificio 310, salón 110',
]
TOPICS = [
    'ejercicios de repaso', 'taller práctico', 'parcial resuelto paso a paso', 'dudas del último tema',
    'problemas tipo examen', 'práctica guiada',
]
BIO_TEMPLATES = [
    'Estudiante de {program}. Tutorías de {a} y {b} con ejercicios cortos y revisión de los errores más comunes.',
    'Monitor de {a} y {b}. Cada sesión empieza con un ejercicio que resuelve quien aprende, no yo.',
    'Me formo en {program} y enseño {a} y {b}. Traer los intentos hechos ayuda a avanzar más rápido.',
]
RESPONSE_MESSAGES = [
    'Puedo ayudarte con este tema; lo he enseñado antes con ejemplos cortos.',
    'Tengo experiencia con este tema y puedo preparar ejercicios de repaso.',
    'Me interesa y tengo disponibilidad en ese horario, con ejemplos resueltos.',
]
PAST_MESSAGES = [
    'Quiero practicar los ejercicios que no me salieron en clase.',
    'Llevo el taller a medias y necesito ver en qué me equivoco.',
    'Me sirve repasar antes del parcial con alguien que explique despacio.',
]
REVIEW_COMMENTS = [
    'Explicó con paciencia y con ejemplos claros.',
    'La sesión fue útil; me llevo ejercicios para practicar.',
    'Llegó puntual y resolvimos todas mis dudas.',
    'Buen ritmo, aunque quería más tiempo para los problemas.',
    'Muy clara. Recomiendo esta tutoría.',
    'Sesión práctica y bien organizada.',
]
PAYMENT_METHODS = ['CARD', 'PSE', 'NEQUI']
PRICES_OFFER = [15000, 16000, 18000, 20000]  # mínimo pagado de $15.000 (tutoring/limits.py)
PRICES_REQUEST = [20000, 25000, 30000, 35000]
# (tipo de publicación, cantidad). Suman 59; las publicaciones que falten se agregan como oferta futura.
QUOTAS = [
    ('past_offer', 14), ('past_request', 5), ('future_offer', 22), ('future_request', 9),
    ('direct_pending', 4), ('direct_accepted', 3), ('direct_declined', 1), ('cancelled', 1),
]


def _slug(text: str) -> str:
    plain = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode().lower()
    return ''.join(ch for ch in plain if ch.isalnum())


def generate_people(rng: random.Random) -> list[dict]:
    """Personas en el formato de `demo_data.PEOPLE`. Las primeras NUM_TUTORS son tutoras."""
    count = TOTAL_ACCOUNTS - len(PEOPLE)  # las cuentas de los escenarios con nombre propio ya existen
    firsts = rng.sample(FIRST_NAMES, count)
    lasts = rng.sample(LAST_NAMES, count)
    areas = list(AREAS)
    people = []
    for i in range(count):
        faculty, program = rng.choice(FACULTY_PROGRAMS)
        person = {
            'user': f'demo.{_slug(firsts[i])[0]}{_slug(lasts[i])}',
            'name': f'{firsts[i]} {lasts[i]}', 'faculty': faculty, 'program': program,
            'semester': rng.randint(1, 10),
            'interests': rng.sample(areas, rng.randint(1, 2)),
        }
        if i < NUM_TUTORS:
            area = rng.choice(areas)
            subjects = rng.sample(AREAS[area], 2)
            person['interests'] = [area]
            person['subjects'] = subjects
            person['bio'] = rng.choice(BIO_TEMPLATES).format(program=program, a=subjects[0], b=subjects[1])
            days = rng.sample(range(1, 29), rng.randint(2, 3))
            person['availability'] = [(day, hour, hour + 3)
                                      for day, hour in zip(days, rng.choices([8, 9, 14, 15, 16], k=len(days)))]
        people.append(person)
    return people


def _plan(extra: int) -> list[str]:
    kinds = [kind for kind, quota in QUOTAS for _ in range(quota)]
    if extra < len(kinds):
        raise CommandError(f'Faltan {extra} publicaciones; el plan necesita al menos {len(kinds)}.')
    kinds += ['future_offer'] * (extra - len(kinds))
    return kinds


class _Bulk:
    def __init__(self, seed, rng: random.Random, spec: dict):
        self.seed = seed
        self.rng = rng
        self.spec = spec  # Account -> dict de la persona
        self.tutors = [acc for acc, person in spec.items() if person.get('bio')]
        self.newcomers = list(spec)
        self.refs = 0

    # Elección de personas y horarios

    def tutor(self, exclude=None):
        return self.rng.choice([t for t in self.tutors if t != exclude])

    def learner(self, exclude=None):
        return self.rng.choice([a for a in self.newcomers if a != exclude])

    def subject_of(self, account) -> str:
        subjects = self.spec[account].get('subjects')
        return self.rng.choice(subjects) if subjects else self.rng.choice(sum(AREAS.values(), []))

    @staticmethod
    def is_free(account, start, end, exclude_post=None) -> bool:
        try:
            services.assert_free(account, start, end, 'x', exclude_post=exclude_post)
            return True
        except DomainError:
            return False

    def future_slot(self, accounts, minutes: int):
        for _ in range(80):
            start = at(self.rng.randint(1, 28), self.rng.choice(HOURS))
            end = start + timedelta(minutes=minutes)
            if all(self.is_free(acc, start, end) for acc in accounts):
                return start, end
        raise CommandError('No hay horario libre para una publicación de ejemplo.')

    def past_slot(self, minutes: int):
        start = at(-self.rng.randint(1, 28), self.rng.choice(HOURS))
        return start, start + timedelta(minutes=minutes)

    def minutes(self) -> int:
        return self.rng.choice([60, 90, 120])

    def reference(self) -> str:
        self.refs += 1
        return f'SEED-{self.refs:05d}'

    # Datos de la publicación

    def fields(self, subject: str, prices: list[int], start, end) -> dict:
        in_person = self.rng.random() < 0.6
        return {
            'subject': subject,
            'title': f'{subject}: {self.rng.choice(TOPICS)}'[:120],
            'description': 'Sesión de ejemplo: traigan el material del curso y las dudas concretas.',
            'modality': Post.Modality.IN_PERSON if in_person else Post.Modality.VIRTUAL,
            'place': self.rng.choice(PLACES) if in_person else '',
            'price': self.rng.choice(prices),
            'starts_at': start, 'ends_at': end,
        }

    # Pagos y reseñas

    def pay(self, session: TutoringSession, payer, status: str) -> None:
        paid = status == Payment.Status.APPROVED
        Payment.objects.create(
            session=session, payer=payer, reference=self.reference(),
            amount_in_cents=session.post.price * 100, status=status,
            wompi_transaction_id=f'demo-tx-{self.refs:05d}' if paid else '',
            payment_method=self.rng.choice(PAYMENT_METHODS) if status != Payment.Status.PENDING else '',
            paid_at=session.post.starts_at if paid else None,
        )

    def review(self, session: TutoringSession, learner, tutor) -> None:
        if self.rng.random() >= 0.85:
            return
        rating = self.rng.choices([5, 4, 3, 2, 1], weights=[40, 35, 15, 6, 4])[0]
        review = Review.objects.create(session=session, reviewer=learner, tutor=tutor, rating=rating,
                                       comment=self.rng.choice(REVIEW_COMMENTS + ['']))
        if rating <= 2 and self.rng.random() < 0.5:
            review.status = Review.Status.HIDDEN
            review.moderation_reason = 'Comentario fuera de tema'
            review.moderated_at = timezone.now()
            review.save(update_fields=['status', 'moderation_reason', 'moderated_at'])

    # Tipos de publicación

    def past_offer(self) -> None:
        tutor = self.tutor()
        learners = self.rng.sample([a for a in self.newcomers if a != tutor], self.rng.randint(1, 4))
        minutes = self.minutes()
        start, end = self.past_slot(minutes)
        data = self.fields(self.subject_of(tutor), PRICES_OFFER, start, end)
        post = self.seed.past(tutor, learners, self.rng.choice(PAST_MESSAGES), **data)
        session = post.sessions.get()
        for learner in learners:
            self.pay(session, learner, Payment.Status.APPROVED)
            self.review(session, learner, tutor)

    def past_request(self) -> None:
        learner = self.learner()
        tutor = self.tutor(exclude=learner)
        start, end = self.past_slot(self.minutes())
        data = self.fields(self.subject_of(tutor), PRICES_REQUEST, start, end)
        subject = self.seed.subject[data.pop('subject')]
        post = Post.objects.create(author=learner, target_tutor=None, type=Post.Type.REQUEST,
                                   subject=subject, capacity=1, status=Post.Status.FULL, **data)
        PostResponse.objects.create(post=post, responder=tutor, message=self.rng.choice(RESPONSE_MESSAGES),
                                    status=PostResponse.Status.ACCEPTED, responded_at=start - timedelta(days=1))
        session = TutoringSession.objects.create(post=post, place_or_link=post.place,
                                                 status=TutoringSession.Status.COMPLETED, completed_at=end)
        SessionParticipant.objects.create(session=session, account=tutor, role=SessionParticipant.Role.TUTOR)
        SessionParticipant.objects.create(session=session, account=learner, role=SessionParticipant.Role.LEARNER)
        self.pay(session, learner, Payment.Status.APPROVED)
        self.review(session, learner, tutor)

    def future_offer(self) -> None:
        tutor = self.tutor()
        capacity = self.rng.randint(2, 6)
        start, end = self.future_slot([tutor], self.minutes())
        data = self.fields(self.subject_of(tutor), PRICES_OFFER, start, end)
        post = self.seed.post(tutor, type=Post.Type.OFFER, capacity=capacity, **data)
        candidates = self.rng.sample([a for a in self.newcomers if a != tutor], self.rng.randint(0, capacity))
        enrolled = []
        for learner in candidates:
            post.refresh_from_db()
            if post.status != Post.Status.OPEN or not self.is_free(learner, start, end):
                continue
            self.seed.respond(learner, post, self.rng.choice(PAST_MESSAGES))
            enrolled.append(learner)
        if enrolled:
            session = post.sessions.get()
            for learner in enrolled:
                roll = self.rng.random()
                if roll < 0.6:
                    self.pay(session, learner, Payment.Status.APPROVED)
                elif roll < 0.75:
                    self.pay(session, learner, Payment.Status.PENDING)
                elif roll < 0.85:
                    self.pay(session, learner, Payment.Status.DECLINED)

    def future_request(self) -> None:
        learner = self.learner()
        start, end = self.future_slot([learner], self.minutes())
        data = self.fields(self.rng.choice(sum(AREAS.values(), [])), PRICES_REQUEST, start, end)
        post = self.seed.post(learner, type=Post.Type.REQUEST, **data)
        for tutor in self.rng.sample([t for t in self.tutors if t != learner], self.rng.randint(0, 2)):
            if self.is_free(tutor, start, end):
                self.seed.respond(tutor, post, self.rng.choice(RESPONSE_MESSAGES))

    def _direct(self):
        tutor = self.tutor()
        person = self.spec[tutor]
        day, hour, _ = self.rng.choice(person['availability'])
        start, end = at(day, hour), at(day, hour + 1)
        learner = next((a for a in self.rng.sample(self.newcomers, len(self.newcomers))
                        if a != tutor and self.is_free(a, start, end)), None)
        if learner is None:
            return None
        subject = self.rng.choice(person['subjects'])
        data = self.fields(subject, PRICES_REQUEST, start, end)
        post = self.seed.direct(learner, tutor, **data)
        return post, learner, tutor

    def direct_pending(self) -> None:
        self._direct()

    def direct_accepted(self) -> None:
        made = self._direct()
        if made is None:
            return
        post, learner, tutor = made
        if not (self.is_free(tutor, post.starts_at, post.ends_at)
                and self.is_free(learner, post.starts_at, post.ends_at)):
            return
        services.answer_direct_request(tutor, post.pk, True, charge=False)  # datos de ejemplo: sin cobro
        self.pay(post.sessions.get(), learner, Payment.Status.APPROVED)

    def direct_declined(self) -> None:
        made = self._direct()
        if made is not None:
            services.answer_direct_request(made[2], made[0].pk, False)

    def cancelled(self) -> None:
        """Oferta retirada con tutoría cancelada y el pago ya devuelto."""
        tutor = self.tutor()
        learner = self.learner(exclude=tutor)
        start, end = self.past_slot(self.minutes())
        data = self.fields(self.subject_of(tutor), PRICES_OFFER, start, end)
        subject = self.seed.subject[data.pop('subject')]
        post = Post.objects.create(author=tutor, type=Post.Type.OFFER, subject=subject, capacity=1,
                                   status=Post.Status.CANCELLED, **data)
        session = TutoringSession.objects.create(post=post, place_or_link=post.place,
                                                 status=TutoringSession.Status.CANCELLED)
        SessionParticipant.objects.create(session=session, account=tutor, role=SessionParticipant.Role.TUTOR)
        SessionParticipant.objects.create(session=session, account=learner, role=SessionParticipant.Role.LEARNER)
        PostResponse.objects.create(post=post, responder=learner, message=self.rng.choice(PAST_MESSAGES),
                                    status=PostResponse.Status.ACCEPTED, responded_at=start - timedelta(days=2))
        Payment.objects.create(
            session=session, payer=learner, reference=self.reference(), amount_in_cents=post.price * 100,
            status=Payment.Status.APPROVED, refund_status=Payment.Refund.REFUNDED,
            refund_id=f'demo-refund-{self.refs:05d}', wompi_transaction_id=f'demo-tx-{self.refs:05d}',
            payment_method='CARD', paid_at=start - timedelta(days=2), refunded_at=timezone.now(),
        )


def seed_bulk(seed) -> None:
    """Crea las cuentas generadas y las publicaciones que faltan hasta TOTAL_POSTS."""
    rng = random.Random(SEED)
    spec = {}
    for person in generate_people(rng):
        spec[seed.create_person(person)] = person
    current = Post.objects.filter(author__email__startswith='demo.').count()
    bulk = _Bulk(seed, rng, spec)
    kinds = _plan(TOTAL_POSTS - current)
    rng.shuffle(kinds)
    handlers = {
        'past_offer': bulk.past_offer, 'past_request': bulk.past_request, 'future_offer': bulk.future_offer,
        'future_request': bulk.future_request, 'direct_pending': bulk.direct_pending,
        'direct_accepted': bulk.direct_accepted, 'direct_declined': bulk.direct_declined,
        'cancelled': bulk.cancelled,
    }
    for kind in kinds:
        handlers[kind]()
