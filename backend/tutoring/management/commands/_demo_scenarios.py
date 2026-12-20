"""Escenarios de los datos de ejemplo: publicaciones, postulaciones y tutorías de cada cuenta demo.

Cada función recibe el comando `seed_demo` (parámetro seed) y usa sus helpers: post, direct, past, respond.
"""
from tutoring import services
from tutoring.demo_data import (
    at, CAMILO_BIO, CAMILO_FACULTY, CAMILO_INTERESTS, CAMILO_NAME, CAMILO_PROGRAM, CAMILO_SEMESTER,
    CAMILO_SUBJECTS, CAMILO_PAST_DETERMINANTS_TITLE, CAMILO_PAST_DICTIONARIES_TITLE,
    CAMILO_PAST_INTEGRAL_TITLE, CAMILO_PAST_LIMITS_TITLE, CAMILO_REQUEST_TITLE, CAMILO_OFFER_TITLE,
    CAMILO_FREE_OFFER_TITLE, CAMILO_AVAILABILITY,
)
from tutoring import synthetic
from accounts.availability import slot_for
from accounts.models import Account, AvailabilitySlot, TutorProfile
from catalog.models import Category


def seed_community(seed) -> None:
    """Publicaciones de las cuentas demo que no son Valeria ni Camilo, y sus respuestas."""
    P = seed.people
    seed.posts['a1'] = seed.post(
        P['demo.aquintero'], type='REQUEST', subject='Cálculo integral',
        title='Integrales por partes antes del segundo parcial',
        description='Llevo el taller 4 resuelto a medias; necesito ver en qué me equivoco.',
        modality='IN_PERSON', place='Biblioteca Central, sala grupal 2', price=35000,
        starts_at=at(2, 15), ends_at=at(2, 17))
    seed.posts['l1'] = seed.post(
        P['demo.lbenitez'], type='REQUEST', subject='Lectura y escritura académica',
        title='Revisión de un ensayo argumentativo de 5 páginas',
        description='Busco ayuda con la estructura y las citas en APA.',
        modality='VIRTUAL', price=25000, starts_at=at(1, 18), ends_at=at(1, 19, 30))
    seed.posts['j1'] = seed.post(
        P['demo.jcastano'], type='OFFER', subject='Cálculo diferencial',
        title='Repaso grupal de límites y derivadas',
        description='Resolvemos el parcial del semestre pasado paso a paso.',
        modality='IN_PERSON', place='Edificio 404, salón 205', price=15000, capacity=8,
        starts_at=at(3, 14), ends_at=at(3, 16))
    seed.posts['free_demo'] = seed.post(
        P['demo.jcastano'], type='OFFER', subject='Cálculo diferencial',
        title='Tutoría gratuita de prueba (demo)',
        description='Oferta sin costo para probar inscripción sin Wompi.',
        modality='VIRTUAL', price=0, capacity=6, starts_at=at(4, 16), ends_at=at(4, 18))
    seed.posts['s1'] = seed.post(
        P['demo.smora'], type='OFFER', subject='Física mecánica',
        title='Dinámica: diagramas de cuerpo libre',
        description='Problemas tipo parcial. Cupo pequeño para que todos pasen al tablero.',
        modality='IN_PERSON', place='Edificio 405, salón 112', price=18000, capacity=6,
        starts_at=at(5, 14), ends_at=at(5, 16))
    seed.posts['m1'] = seed.post(
        P['demo.mospina'], type='OFFER', subject='Guitarra',
        title='Guitarra desde cero: acordes abiertos y primer ritmo',
        description='Trae tu guitarra; si no tienes, avísame en el mensaje.',
        modality='IN_PERSON', place='Facultad de Artes, plazoleta del Conservatorio', price=16000,
        capacity=5, starts_at=at(4, 16), ends_at=at(4, 17, 30))
    seed.posts['n1'] = seed.post(
        P['demo.ncardenas'], type='OFFER', subject='Química básica',
        title='Estequiometría: balanceo y cálculo de moles',
        description='Un ejercicio de laboratorio por tema, con las tablas del curso.',
        modality='IN_PERSON', place='Facultad de Ciencias, laboratorio de química 2', price=18000, capacity=3,
        starts_at=at(8, 9), ends_at=at(8, 11))
    seed.posts['g2'] = seed.post(
        P['demo.sgomez'], type='OFFER', subject='Lectura y escritura académica',
        title='Taller de citas APA y estructura del ensayo',
        description='Traigan un texto propio; revisamos citas y la tesis en vivo.',
        modality='IN_PERSON', place='Biblioteca Central, sala grupal 3', price=15000, capacity=4,
        starts_at=at(12, 10), ends_at=at(12, 12))
    seed.posts['d1'] = seed.post(
        P['demo.dmendoza'], type='OFFER', subject='Dibujo',
        title='Dibujo de observación: luz y sombra',
        description='Bodegón con lápiz de grafito. Trae papel de 150 g o más y un borrador blando.',
        modality='IN_PERSON', place='Facultad de Artes, taller de dibujo 2', price=15000, capacity=6,
        starts_at=at(5, 9), ends_at=at(5, 11))
    seed.posts['f1'] = seed.post(
        P['demo.fteliez'], type='OFFER', subject='Natación',
        title='Técnica de crol para principiantes',
        description='Respiración, patada y brazada en el carril. Necesitas gorro y traje de baño.',
        modality='IN_PERSON', place='Piscina del Coliseo, carril 3', price=20000, capacity=5,
        starts_at=at(11, 7), ends_at=at(11, 8, 30))
    seed.posts['t1'] = seed.post(
        P['demo.vsalazar'], type='OFFER', subject='Teatro e improvisación',
        title='Improvisación en grupo: escenas cortas',
        description='Juegos de escena para perder el miedo a hablar en público. No necesitas experiencia.',
        modality='IN_PERSON', place='Sala de teatro, Ciencias Humanas', price=16000, capacity=8,
        starts_at=at(6, 18), ends_at=at(6, 20))
    seed.posts['t2'] = seed.post(
        P['demo.vsalazar'], type='OFFER', subject='Salsa',
        title='Salsa para principiantes: pasos básicos',
        description='Cuenta de ocho y el paso básico en pareja. Ropa cómoda y zapatos de suela lisa.',
        modality='IN_PERSON', place='Coliseo, sala de danza', price=16000, capacity=10,
        starts_at=at(13, 17), ends_at=at(13, 18, 30))

    seed.respond(P['demo.jcastano'], seed.posts['a1'],
                 'Fui monitor de Integral el semestre pasado. Llevo el taller 4 corregido para comparar.')
    seed.respond(P['demo.vrojas'], seed.posts['a1'],
                 'Me queda bien la hora. La sustitución trigonométrica la explico con triángulos dibujados.')
    seed.respond(P['demo.sgomez'], seed.posts['l1'],
                 'Corrijo ensayos argumentativos y conozco las normas APA.')
    seed.respond(P['demo.vrojas'], seed.posts['j1'], 'Me apunto para el repaso de límites.')
    seed.respond(P['demo.ltorres'], seed.posts['m1'], 'Nunca he tocado guitarra; quiero los primeros acordes.')
    seed.respond(P['demo.aquintero'], seed.posts['m1'], 'Tengo una guitarra criolla y quiero el primer ritmo.')
    seed.respond(P['demo.ltorres'], seed.posts['n1'], 'Quiero repasar el balanceo antes del parcial.')
    seed.respond(P['demo.vrojas'], seed.posts['n1'], 'Tengo el taller de estequiometría resuelto.')
    seed.respond(P['demo.sgomez'], seed.posts['d1'], 'Tomé dibujo en el colegio y quiero repasar luz y sombra.')
    seed.respond(P['demo.ltorres'], seed.posts['d1'], 'Nunca he dibujado con carboncillo.')
    seed.respond(P['demo.ltorres'], seed.posts['t1'], 'Quiero perder el miedo a hablar frente a otros.')
    seed.respond(P['demo.aquintero'], seed.posts['t1'], 'Nunca he actuado; me apunto para practicar.')
    seed.respond(P['demo.lbenitez'], seed.posts['g2'], '')


def seed_valeria(seed) -> None:
    P = seed.people
    valeria = P['demo.vrojas']
    andres, laura, lucia, sofia = P['demo.aquintero'], P['demo.lbenitez'], P['demo.ltorres'], P['demo.sgomez']

    # Cuatro tutorías realizadas como tutora.
    seed.past(valeria, [andres, laura], 'Llevo la guía 2 hecha; quiero revisar las listas anidadas.',
              subject='Programación', title='Taller: funciones y listas en Python',
              description='Ejercicios de la guía 2, en parejas.', modality='IN_PERSON',
              place='Edificio 404, sala de cómputo 3', price=15000,
              starts_at=at(-12, 10), ends_at=at(-12, 12))
    seed.past(valeria, [P['demo.smora']], 'Me sirve repasar la reducción por filas antes del parcial.',
              subject='Álgebra lineal', title='Matrices y sistemas de ecuaciones: repaso',
              description='Eliminación gaussiana con ejemplos.', modality='VIRTUAL', price=18000,
              starts_at=at(-5, 15), ends_at=at(-5, 16, 30))
    seed.past(valeria, [lucia, sofia], 'Quiero ver la regla de la cadena con funciones compuestas.',
              subject='Cálculo diferencial', title='Derivadas: regla de la cadena en ejercicios',
              description='Ejercicios del parcial anterior, con solución en el tablero.',
              modality='IN_PERSON', place='Biblioteca Central, sala grupal 2', price=20000,
              starts_at=at(-20, 9), ends_at=at(-20, 11))
    seed.past(valeria, [P['demo.ncardenas']], 'Tengo un programa que falla y no sé en qué línea.',
              subject='Programación', title='Depurar un programa: errores comunes',
              description='Leer el error, imprimir valores y reducir el caso de prueba.',
              modality='VIRTUAL', price=18000, starts_at=at(-9, 16), ends_at=at(-9, 17, 30))

    # Oferta abierta con un inscrito: cupo parcial (6 lugares).
    v5 = seed.post(
        valeria, type='OFFER', subject='Programación',
        title='Programación para principiantes: primer programa en Python',
        description='Variables, condicionales y ciclos con ejercicios cortos. No necesitas experiencia.',
        modality='IN_PERSON', place='Edificio 404, sala de cómputo 3', price=18000, capacity=6,
        starts_at=at(3, 9), ends_at=at(3, 11))
    seed.respond(andres, v5, 'Nunca programé; quiero el primer ejercicio con alguien al lado.')
    seed.posts['v5'] = v5

    # Solicitud abierta propia: Julián y, más tarde, Camilo se postulan.
    v6 = seed.post(
        valeria, type='REQUEST', subject='Cálculo integral',
        title='Integrales impropias: criterios de convergencia',
        description='Quiero saber cuándo una integral impropia converge antes de usarla en el parcial.',
        modality='VIRTUAL', price=25000, starts_at=at(8, 16), ends_at=at(8, 18))
    seed.respond(P['demo.jcastano'], v6, 'Tengo ejercicios de criterios de comparación con solución paso a paso.')
    seed.posts['v6'] = v6

    # Solicitud directa aceptada (tutoría programada como tutora).
    a2 = services.create_direct_request(andres, valeria, {
        'subject': seed.subject['Cálculo diferencial'],
        'title': 'Límites y derivadas: ejercicios del parcial',
        'description': 'Quiero practicar regla de la cadena con los ejercicios del parcial anterior.',
        'modality': 'VIRTUAL', 'place': '', 'price': 20000,
        'starts_at': at(1, 15), 'ends_at': at(1, 16),
    })
    services.answer_direct_request(valeria, a2.pk, True, charge=False)

    # Solicitud directa pendiente recibida.
    seed.direct(laura, valeria, subject='Programación', title='Funciones en Python: ejercicios del taller',
                description='Quiero practicar funciones con retorno antes de la práctica.',
                modality='VIRTUAL', price=15000, starts_at=at(6, 15), ends_at=at(6, 16))
    # Sus inscripciones como aprendiza (ofertas de Julián y Nicolás) están en seed_community.


CALENDAR_TEST_TITLE = 'Tutoría gratuita de prueba: sincronización con Calendar'


def seed_calendar_test(seed) -> None:
    """Dos ofertas gratuitas abiertas y sin inscritos, para verificar la sincronización con Calendar.

    Mañana a las 19:00 y pasado mañana a las 18:00 (hora de Bogotá), de una hora cada una. Las publica
    Valeria, tutora demo, así que `synthetic.disable` las borra con el resto de datos demo.
    """
    tutor = seed.people['demo.vrojas']
    for key, (days, hour) in {'calendar_1': (1, 19), 'calendar_2': (2, 18)}.items():
        seed.posts[key] = seed.post(
            tutor, type='OFFER', subject='Programación', title=CALENDAR_TEST_TITLE,
            description='Sesión gratuita para probar que la tutoría aparece en Google Calendar.',
            modality='VIRTUAL', price=0, capacity=5, starts_at=at(days, hour), ends_at=at(days, hour + 1))


def seed_camilo(seed) -> None:
    """Enriquece la cuenta real de Camilo (clagosm@unal.edu.co). Si no existe, no hace nada.

    Usa los servicios de negocio para lo futuro (así se respetan BR-06 a BR-10) y escribe
    directo solo las tutorías ya realizadas, que los servicios no aceptan.
    """
    P = seed.people
    camilo = Account.objects.filter(email=synthetic.CAMILO_EMAIL).first()
    if camilo is None:
        seed.stdout.write(seed.style.WARNING(f'No existe {synthetic.CAMILO_EMAIL}: no se enriquece.'))
        return

    camilo.full_name = CAMILO_NAME
    camilo.faculty = CAMILO_FACULTY
    camilo.program = CAMILO_PROGRAM
    camilo.semester = CAMILO_SEMESTER
    camilo.save(update_fields=['full_name', 'faculty', 'program', 'semester'])
    camilo.interest_categories.set(Category.objects.filter(name__in=CAMILO_INTERESTS))

    profile, _ = TutorProfile.objects.update_or_create(
        account=camilo, defaults={'bio': CAMILO_BIO, 'active': True,
                                           'approval_status': TutorProfile.Approval.APPROVED})
    profile.subjects.set([seed.subject[name] for name in CAMILO_SUBJECTS])
    profile.availability.all().delete()
    AvailabilitySlot.objects.bulk_create(
        slot_for(profile, at(d, h1), at(d, h2))
        for d, h1, h2 in CAMILO_AVAILABILITY)
    camilo = Account.objects.get(pk=camilo.pk)  # relee el perfil de tutor ya guardado

    # Dos publicaciones propias abiertas, sin inscritos.
    seed.post(camilo, type='OFFER', subject='Programación', title=CAMILO_OFFER_TITLE,
              description='Condicionales, ciclos for y while con ejercicios cortos. Trae tu computador.',
              modality='VIRTUAL', price=18000, capacity=4, starts_at=at(9, 10), ends_at=at(9, 12))
    seed.post(camilo, type='OFFER', subject='Programación', title=CAMILO_FREE_OFFER_TITLE,
              description='Cupos sin pago para probar el flujo gratuito.',
              modality='VIRTUAL', price=0, capacity=8, starts_at=at(10, 16), ends_at=at(10, 18))
    request = seed.post(camilo, type='REQUEST', subject='Álgebra lineal', title=CAMILO_REQUEST_TITLE,
                        description='Entiendo las operaciones, pero no sé demostrar que un subconjunto es subespacio.',
                        modality='VIRTUAL', price=25000, starts_at=at(7, 14), ends_at=at(7, 16))

    # Cuatro tutorías realizadas como tutor, con aprendices demo.
    seed.past(camilo, [P['demo.aquintero'], P['demo.lbenitez']],
              'Quiero ver cómo elegir la sustitución antes de integrar.',
              subject='Cálculo integral', title=CAMILO_PAST_INTEGRAL_TITLE,
              description='Ejercicios de sustitución e integración por partes del taller 4.',
              modality='IN_PERSON', place='Biblioteca Central, sala grupal 1', price=15000,
              starts_at=at(-15, 10), ends_at=at(-15, 12))
    seed.past(camilo, [P['demo.smora']], 'Me sirve repasar determinantes antes del parcial.',
              subject='Álgebra lineal', title=CAMILO_PAST_DETERMINANTS_TITLE,
              description='Determinantes por expansión y por reducción de filas.',
              modality='VIRTUAL', price=18000, starts_at=at(-6, 16), ends_at=at(-6, 17, 30))
    seed.past(camilo, [P['demo.ltorres'], P['demo.vrojas']],
              'Quiero entender cómo recorrer un diccionario sin perderme.',
              subject='Programación', title=CAMILO_PAST_DICTIONARIES_TITLE,
              description='Recorrer listas y diccionarios con ciclos for.',
              modality='VIRTUAL', price=18000, starts_at=at(-20, 14), ends_at=at(-20, 16))
    seed.past(camilo, [P['demo.fteliez']], 'Quiero entender cuándo existe un límite lateral.',
              subject='Cálculo diferencial', title=CAMILO_PAST_LIMITS_TITLE,
              description='Límites laterales, saltos y funciones por partes.',
              modality='IN_PERSON', place='Edificio 404, salón 205', price=15000,
              starts_at=at(-3, 9), ends_at=at(-3, 11))

    # Postulaciones recibidas pendientes en su solicitud abierta.
    seed.respond(P['demo.vrojas'], request,
                 'Tengo el taller de subespacios resuelto; lo explico con ejemplos de R2 y R3.')
    seed.respond(P['demo.jcastano'], request,
                 'Llevo Álgebra lineal junto con Cálculo; puedo usar ejemplos gráficos en R2 y R3.')

    # Postulaciones propias pendientes.
    seed.respond(camilo, seed.posts['a1'],
                 'Puedo revisar integrales por partes con tu taller 4 y ver en qué paso te equivocas.')
    seed.respond(camilo, seed.posts['v6'],
                 'Puedo explicarte los criterios de comparación con ejemplos sencillos.')

    # Solicitud directa aceptada: tutoría programada como tutor.
    l3 = seed.direct(P['demo.lbenitez'], camilo, subject='Programación',
                     title='Listas y ciclos for: primer taller',
                     description='Quiero entender cómo recorrer una lista antes de la práctica.',
                     modality='VIRTUAL', price=15000, starts_at=at(4, 10), ends_at=at(4, 11, 30))
    services.answer_direct_request(camilo, l3.pk, True, charge=False)

    # Solicitud directa pendiente recibida.
    seed.direct(P['demo.aquintero'], camilo, subject='Cálculo diferencial',
                title='Regla de la cadena: ejercicios del parcial',
                description='Ya intenté los ejercicios 1 al 5; quiero comparar mis pasos con los tuyos.',
                modality='VIRTUAL', price=20000, starts_at=at(6, 16), ends_at=at(6, 17))

    # Aprendiz: se inscribe a la oferta de Sebastián y a la de Valentina (tutorías programadas).
    seed.respond(camilo, seed.posts['s1'], 'Quiero llegar al parcial con los diagramas de cuerpo libre claros.')
    seed.respond(camilo, seed.posts['t2'], 'Nunca he bailado salsa; quiero los pasos básicos.')
