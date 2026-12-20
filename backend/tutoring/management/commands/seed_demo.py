"""python manage.py seed_demo — cuentas y publicaciones de ejemplo, con fechas relativas a hoy.

Personas ficticias. Correos con el prefijo "demo." para no confundirlos con reales.
Se puede correr varias veces: borra y vuelve a crear lo que creó.

Hay 40 cuentas demo de 6 facultades, con tutores de materias académicas, artísticas y deportivas.
Hay 83 publicaciones de cuentas demo (sin contar las de Camilo): abiertas a futuro con postulaciones
pendientes y cupos parciales, tutorías realizadas con sus reseñas, pagos aprobados, pendientes y
rechazados, y algunas solicitudes directas aceptadas, rechazadas o pendientes. Una tutoría retirada
muestra un pago devuelto.

Valeria Rojas Peña (demo.vrojas) publica además dos ofertas gratuitas abiertas, sin inscritos, para
probar la sincronización con Google Calendar: mañana a las 19:00 y pasado mañana a las 18:00 (hora de
Bogotá), de una hora cada una.

La cuenta de prueba prueba@unal.edu.co (sin privilegios de administración) es tutora validada y publica
tres ofertas gratuitas con cupo: hoy a las 21:00, mañana a las 19:00 y pasado mañana a las 18:00. Si la de
hoy ya cierra la inscripción (menos de 30 minutos para las 21:00), pasa a mañana a las 21:00. Su contraseña
no la pone el seed: ver `create_demo_account` en docs/ADMINISTRACION.md.

Valeria Rojas Peña (demo.vrojas) es el perfil de referencia: cuatro tutorías realizadas como tutora,
una como aprendiza, dos programadas como tutora y dos como aprendiza, además de solicitudes
pendientes, postulaciones y solicitudes directas.

Si existe la cuenta real clagosm@unal.edu.co (Camilo), también la enriquece: perfil de tutor, tres
publicaciones propias abiertas (incluye una oferta gratuita), cuatro tutorías realizadas como tutor, tres programadas, postulaciones
propias y recibidas pendientes, y solicitudes directas. Nunca la crea. Correr de nuevo reemplaza solo
lo sembrado.
"""
from datetime import timedelta

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.availability import slot_for
from accounts.models import Account, AvailabilitySlot, TutorProfile
from catalog.models import Category, Subject
from tutoring import services, synthetic
from tutoring.demo_data import PEOPLE, at
from tutoring.management.commands import _demo_bulk, _demo_prueba, _demo_scenarios
from tutoring.models import Post, PostResponse, SessionParticipant, TutoringSession


def record_past_session(post: Post, tutor: Account, learners: list[Account], message: str) -> None:
    """Tutoría ya realizada. Se escribe directo porque los servicios solo agendan fechas futuras.

    La capacidad queda igual al número de aprendices: una publicación pasada no tiene cupos libres.
    """
    session = TutoringSession.objects.create(post=post, place_or_link=post.place,
                                             status=TutoringSession.Status.COMPLETED)
    SessionParticipant.objects.create(session=session, account=tutor, role=SessionParticipant.Role.TUTOR)
    for learner in learners:
        PostResponse.objects.create(post=post, responder=learner, message=message,
                                    status=PostResponse.Status.ACCEPTED,
                                    responded_at=post.starts_at - timedelta(days=1))
        SessionParticipant.objects.create(session=session, account=learner,
                                          role=SessionParticipant.Role.LEARNER)
    post.capacity = len(learners)
    post.status = Post.Status.FULL
    post.save(update_fields=['status', 'capacity'])


class Command(BaseCommand):
    help = 'Crea datos de ejemplo para probar la plataforma.'

    @transaction.atomic
    def handle(self, *args, **options):
        call_command('loaddata', 'catalog', verbosity=0)
        synthetic.disable()
        self.subject = {s.name: s for s in Subject.objects.all()}
        self.people: dict[str, Account] = {}
        self.posts: dict[str, Post] = {}
        self.create_people()
        _demo_scenarios.seed_community(self)
        _demo_scenarios.seed_valeria(self)
        _demo_scenarios.seed_calendar_test(self)
        _demo_scenarios.seed_camilo(self)
        _demo_bulk.seed_bulk(self)
        _demo_prueba.seed_prueba()  # prueba@unal.edu.co: tutora validada y tres ofertas gratuitas (sin contraseña)

        self.stdout.write(self.style.SUCCESS(
            f'Listo: {len(self.people)} cuentas demo.*@unal.edu.co y '
            f'{Post.objects.filter(author__email__startswith="demo.").count()} publicaciones.'))

    # Helpers. Todos reciben cuentas ya cargadas y materias por nombre.

    def post(self, author: Account, **data) -> Post:
        data['subject'] = self.subject[data['subject']]
        data.setdefault('capacity', 1)
        data.setdefault('place', '')
        return services.create_post(author, data)

    def direct(self, author: Account, tutor: Account, **data) -> Post:
        data['subject'] = self.subject[data['subject']]
        data.setdefault('place', '')
        return services.create_direct_request(author, tutor, data)

    def past(self, author: Account, learners: list[Account], message: str, **data) -> Post:
        """Publicación ya realizada: sus aprendices quedan aceptados y la sesión, completada."""
        data['subject'] = self.subject[data.pop('subject')]
        data.setdefault('place', '')
        post = Post.objects.create(author=author, type=Post.Type.OFFER, status=Post.Status.OPEN,
                                   capacity=len(learners), **data)
        record_past_session(post, author, learners, message)
        return post

    def respond(self, actor: Account, post: Post, message: str = '') -> None:
        # Los datos de ejemplo no cobran: la inscripción queda agendada de inmediato, como antes del pago.
        services.respond(actor, post.pk, message, charge=False)

    def create_people(self) -> None:
        for person in PEOPLE:
            self.create_person(person)

    def create_person(self, person: dict) -> Account:
        email = f"{person['user']}@unal.edu.co"
        account = Account(username=email, email=email, full_name=person['name'],
                          faculty=person['faculty'], program=person['program'],
                          semester=person['semester'], data_consent_at=timezone.now())
        account.set_unusable_password()
        account.save()
        self.people[person['user']] = account
        account.interest_categories.set(Category.objects.filter(name__in=person['interests']))
        if person.get('bio'):
            profile = TutorProfile.objects.create(account=account, bio=person['bio'], active=True,
                                                approval_status=TutorProfile.Approval.APPROVED)
            profile.subjects.set([self.subject[name] for name in person['subjects']])
            AvailabilitySlot.objects.bulk_create(
                slot_for(profile, at(d, h1), at(d, h2))
                for d, h1, h2 in person['availability'])
        return account
