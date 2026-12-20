"""python manage.py create_local_admin — administrador con usuario y contraseña propios.

No usa Google. La contraseña nunca va como argumento (quedaría en el historial de la terminal):
se lee de la variable LOCAL_ADMIN_PASSWORD o se pide por teclado.

  LOCAL_ADMIN_PASSWORD='...' python manage.py create_local_admin --username admin
  python manage.py create_local_admin --from-env     # en el deploy: no hace nada si no hay variable

Si el usuario ya existe, cambia su contraseña. Deja el teléfono de ejemplo 300 123 4567.
"""
import os
from getpass import getpass

from django.core.management.base import BaseCommand, CommandError

from accounts import services
from config.errors import DomainError


class Command(BaseCommand):
    help = 'Crea o actualiza un administrador local (usuario y contraseña).'

    def add_arguments(self, parser):
        parser.add_argument('--username', default=None,
                            help='Usuario o correo (p. ej. admin@inteligenciahumana.co). '
                                 'Por defecto LOCAL_ADMIN_USERNAME o "admin".')
        parser.add_argument('--from-env', action='store_true',
                            help='Solo actúa si LOCAL_ADMIN_PASSWORD está definida; si no, termina sin error.')

    def handle(self, *args, **options):
        password = os.getenv('LOCAL_ADMIN_PASSWORD', '')
        if options['from_env'] and not password:
            self.stdout.write('LOCAL_ADMIN_PASSWORD no está definida: no se crea administrador local.')
            return
        username = options['username'] or os.getenv('LOCAL_ADMIN_USERNAME', 'admin')
        if not password:
            password = getpass('Contraseña (mínimo 12 caracteres): ')
            if password != getpass('Repite la contraseña: '):
                raise CommandError('Las contraseñas no coinciden.')
        try:
            account, created = services.create_local_admin(username, password, phone=services.EXAMPLE_PHONE)
        except DomainError as e:
            raise CommandError(e.detail)
        self.stdout.write(self.style.SUCCESS(
            f'Administrador local "{account.username}" {"creado" if created else "actualizado"}.'))
