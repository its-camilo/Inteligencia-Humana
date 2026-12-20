"""python manage.py create_demo_account — cuenta de prueba prueba@unal.edu.co con usuario y contraseña.

La cuenta es tutora validada con perfil completo, y no tiene privilegios de administración: /admin responde 403.
Entra por el mismo ingreso local que el administrador (sin Google).

La contraseña nunca va como argumento (quedaría en el historial de la terminal). Se lee de la variable
DEMO_ACCOUNT_PASSWORD o se pide por teclado. Mínimo 6 caracteres; esa cifra solo aplica a esta cuenta.

  DEMO_ACCOUNT_PASSWORD='...' python manage.py create_demo_account
  python manage.py create_demo_account              # pide la contraseña dos veces
  DEMO_ACCOUNT_PASSWORD='...' python manage.py create_demo_account --from-env   # no hace nada sin la variable

Si la cuenta ya existe, actualiza su perfil y cambia la contraseña. Deja el teléfono de ejemplo 300 123 4567
(el seed no lo pone).
"""
import os
from getpass import getpass

from django.core.management.base import BaseCommand, CommandError

from accounts import services
from config.errors import DomainError


class Command(BaseCommand):
    help = 'Crea o actualiza la cuenta de prueba prueba@unal.edu.co (tutora sin privilegios de administración).'

    def add_arguments(self, parser):
        parser.add_argument('--from-env', action='store_true',
                            help='Solo actúa si DEMO_ACCOUNT_PASSWORD está definida; si no, termina sin error.')

    def handle(self, *args, **options):
        password = os.getenv('DEMO_ACCOUNT_PASSWORD', '')
        if options['from_env'] and not password:
            self.stdout.write('DEMO_ACCOUNT_PASSWORD no está definida: no se crea la cuenta de prueba.')
            return
        if not password:
            password = getpass(f'Contraseña para {services.DEMO_EMAIL} (mínimo {services.DEMO_MIN_PASSWORD}): ')
            if password != getpass('Repite la contraseña: '):
                raise CommandError('Las contraseñas no coinciden.')
        try:
            account, created = services.ensure_demo_account(password, phone=services.EXAMPLE_PHONE)
        except DomainError as e:
            raise CommandError(e.detail)
        self.stdout.write(self.style.SUCCESS(
            f'Cuenta de prueba "{account.email}" {"creada" if created else "actualizada"} '
            '(sin privilegios de administración).'))
