"""Datos fijos de los datos de ejemplo: personas demo y el perfil que se aplica a Camilo.

Solo datos y la fecha relativa a hoy que usan. La lógica está en management/commands/seed_demo.py
y _demo_scenarios.py. Personas ficticias: correos con el prefijo "demo.".
"""
from datetime import timedelta

from django.utils import timezone

# Perfil de Camilo (cuenta real). Solo se aplica si su cuenta existe; no la crea.
CAMILO_NAME = 'Camilo Alejandro Lagos Malaver'
CAMILO_FACULTY = 'Ingeniería'
CAMILO_PROGRAM = 'Ingeniería de Sistemas y Computación'
CAMILO_SEMESTER = 8
CAMILO_INTERESTS = ['Académico', 'Deportivo']
CAMILO_SUBJECTS = ['Programación', 'Cálculo diferencial', 'Cálculo integral', 'Álgebra lineal']
CAMILO_BIO = (
    'Estudiante de Ingeniería en la Nacional y tutor de Programación y de Cálculo. Cada sesión empieza '
    'con un ejercicio corto que resuelves tú, con el código a la vista. Luego revisamos los errores más '
    'comunes del tema y practicamos un problema parecido al de tu próxima evaluación. Si traes tus '
    'intentos, aunque estén mal, avanzamos más rápido.'
)
# Días desde hoy, hora inicio y hora fin.
CAMILO_AVAILABILITY = [(1, 9, 13), (4, 8, 12), (6, 15, 18), (9, 9, 12)]

# Cuentas demo. Las que tienen 'bio' son tutoras; las demás solo aprenden.
# 'availability': (días desde hoy, hora inicio, hora fin).
PEOPLE = [
    {'user': 'demo.vrojas', 'name': 'Valeria Rojas Peña', 'faculty': 'Ingeniería',
     'program': 'Ingeniería de Sistemas y Computación', 'semester': 6, 'interests': ['Académico', 'Deportivo'],
     'bio': 'Monitora de Programación de Computadores y de Álgebra lineal. Explico con ejercicios cortos, '
            'mucho papel y ejemplos de la vida diaria. Me gusta que cada sesión termine con un problema '
            'resuelto por quien aprende, no por mí. Antes de cada tutoría pido que traigan el taller con '
            'los intentos, aunque estén mal: de ahí sale lo que hay que repasar.',
     'subjects': ['Programación', 'Álgebra lineal', 'Cálculo diferencial'],
     'availability': [(1, 14, 18), (3, 8, 12), (6, 14, 17)]},
    {'user': 'demo.jcastano', 'name': 'Julián Castaño', 'faculty': 'Ciencias', 'program': 'Matemáticas',
     'semester': 9, 'interests': ['Académico'],
     'bio': 'Estudiante de Matemáticas, noveno semestre. Tres semestres como monitor de Cálculo.',
     'subjects': ['Cálculo diferencial', 'Cálculo integral', 'Álgebra lineal'],
     'availability': [(3, 12, 18), (7, 8, 12)]},
    {'user': 'demo.mospina', 'name': 'Mariana Ospina', 'faculty': 'Artes', 'program': 'Música',
     'semester': 4, 'interests': ['Artístico'],
     'bio': 'Música, énfasis en guitarra. Clases de acordes, ritmo y lectura de cifrado para principiantes.',
     'subjects': ['Guitarra'], 'availability': [(4, 15, 19), (8, 14, 17)]},
    {'user': 'demo.smora', 'name': 'Sebastián Mora', 'faculty': 'Ciencias', 'program': 'Física',
     'semester': 7, 'interests': ['Académico', 'Deportivo'],
     'bio': 'Físico en formación. Resolvemos parciales viejos juntos y repasamos ajedrez los fines de semana.',
     'subjects': ['Física mecánica', 'Probabilidad y estadística', 'Ajedrez'],
     'availability': [(5, 13, 17), (9, 8, 11)]},
    {'user': 'demo.aquintero', 'name': 'Andrés Quintero', 'faculty': 'Ingeniería', 'program': 'Ingeniería Civil',
     'semester': 3, 'interests': ['Académico']},
    {'user': 'demo.lbenitez', 'name': 'Laura Benítez', 'faculty': 'Ciencias Humanas', 'program': 'Filosofía',
     'semester': 5, 'interests': ['Académico']},
    {'user': 'demo.ncardenas', 'name': 'Nicolás Cárdenas', 'faculty': 'Ciencias', 'program': 'Química',
     'semester': 6, 'interests': ['Académico'],
     'bio': 'Químico en formación. Preparo los talleres de estequiometría con ejercicios de laboratorio y '
            'reviso cada balanceo paso a paso.',
     'subjects': ['Química básica', 'Cálculo integral'], 'availability': [(8, 8, 12), (11, 14, 18)]},
    {'user': 'demo.sgomez', 'name': 'Sofía Gómez Ruiz', 'faculty': 'Ciencias Económicas',
     'program': 'Administración de Empresas', 'semester': 4, 'interests': ['Académico', 'Artístico'],
     'bio': 'Estudiante de Administración. Ayudo con inglés de conversación y con la escritura de textos '
            'académicos: estructura, citas y revisión de borradores.',
     'subjects': ['Inglés', 'Lectura y escritura académica'], 'availability': [(2, 14, 18), (12, 9, 13)]},
    {'user': 'demo.dmendoza', 'name': 'Daniel Mendoza Vargas', 'faculty': 'Artes', 'program': 'Artes Plásticas',
     'semester': 5, 'interests': ['Artístico'],
     'bio': 'Dibujo de observación con lápiz y carboncillo. Empezamos por luz y sombra antes de pasar a '
            'figuras completas.',
     'subjects': ['Dibujo'], 'availability': [(5, 8, 12), (10, 14, 17)]},
    {'user': 'demo.ltorres', 'name': 'Lucía Torres Ortiz', 'faculty': 'Ciencias Humanas', 'program': 'Historia',
     'semester': 2, 'interests': ['Académico', 'Artístico']},
    {'user': 'demo.fteliez', 'name': 'Felipe Téllez Moreno', 'faculty': 'Medicina', 'program': 'Medicina',
     'semester': 2, 'interests': ['Deportivo'],
     'bio': 'Nadador desde niño. Enseño crol y respiración a quien nunca ha nadado, con cuidado de la técnica '
            'antes que de la velocidad.',
     'subjects': ['Natación'], 'availability': [(11, 7, 11), (14, 16, 19)]},
    {'user': 'demo.vsalazar', 'name': 'Valentina Salazar Mejía', 'faculty': 'Ciencias Humanas',
     'program': 'Psicología', 'semester': 6, 'interests': ['Artístico', 'Deportivo'],
     'bio': 'Actriz de grupo universitario y bailarina de salsa. Improvisación para perder el miedo a hablar '
            'en público, y salsa para principiantes.',
     'subjects': ['Teatro e improvisación', 'Salsa'], 'availability': [(6, 17, 21), (13, 15, 19)]},
]


def at(days: int, hour: int, minute: int = 0):
    now = timezone.localtime()
    return (now + timedelta(days=days)).replace(hour=hour, minute=minute, second=0, microsecond=0)


# Títulos de las publicaciones que el seed crea a nombre de Camilo. Synthetic los usa para
# borrar solo esas publicaciones al desactivar los datos demo.
CAMILO_OFFER_TITLE = 'Programación en Python: taller de ciclos y condicionales'
CAMILO_FREE_OFFER_TITLE = 'Clase gratuita de repaso (demo)'
CAMILO_PAST_INTEGRAL_TITLE = 'Cálculo integral: sustitución e integración por partes'
CAMILO_PAST_DETERMINANTS_TITLE = 'Álgebra lineal: determinantes paso a paso'
CAMILO_REQUEST_TITLE = 'Álgebra lineal: espacios vectoriales antes del parcial'
CAMILO_PAST_DICTIONARIES_TITLE = 'Diccionarios y listas: ejercicios del taller 3'
CAMILO_PAST_LIMITS_TITLE = 'Cálculo diferencial: límites laterales y continuidad'
CAMILO_SEED_TITLES = (
    CAMILO_OFFER_TITLE, CAMILO_FREE_OFFER_TITLE, CAMILO_PAST_INTEGRAL_TITLE, CAMILO_PAST_DETERMINANTS_TITLE,
    CAMILO_REQUEST_TITLE, CAMILO_PAST_DICTIONARIES_TITLE, CAMILO_PAST_LIMITS_TITLE,
)

# Ofertas gratuitas de la cuenta prueba@unal.edu.co (ver management/commands/_demo_prueba.py).
PRUEBA_TITLES = (
    'Tutoría gratuita de prueba 1', 'Tutoría gratuita de prueba 2', 'Tutoría gratuita de prueba 3',
)
