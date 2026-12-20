# Tutorías gratuitas (precio 0)

## Regla de precio

Al **publicar** una tutoría (oferta, solicitud o solicitud directa):

- **$0 COP** — tutoría gratuita.
- **$15.000 COP o más** — tutoría paga (hasta $500.000).

Los montos entre **$1 y $14.999** se rechazan con un mensaje claro.

## Comportamiento

- **Gratuitas:** no hay checkout en Wompi ni registro de pago. Tomar un cupo, postularse y ser elegido, o aceptar una solicitud directa confirma el cupo al instante (como un pago aprobado).
- Siguen aplicándose recordatorios, corte de postulación (30 minutos antes), plazo de cancelación (15 minutos) y notificaciones.
- **No hay payouts** para tutorías gratuitas (`payment_required` queda en falso para quien ya está inscrito).

## Interfaz web

En **Publicar** y en la **solicitud directa a un tutor** hay una casilla «Tutoría gratuita» que fija el precio en 0. En carteleras y detalle el precio se muestra como **Gratis** (`formatCOP`).

## Datos de demo

`python manage.py seed_demo` incluye ofertas gratuitas de ejemplo (`Tutoría gratuita de prueba (demo)`).

Para verificar Google Calendar, el seed también publica dos ofertas gratuitas abiertas y sin inscritos de la
tutora Valeria Rojas (`Tutoría gratuita de prueba: sincronización con Calendar`): mañana a las 19:00 y pasado
mañana a las 18:00 (hora de Bogotá), de una hora cada una. Correr `seed_demo` de nuevo no las duplica.

## Tutorías de prueba en producción

Comando de gestión (el tutor debe existir y tener perfil de tutor activo; la materia debe existir en el catálogo):

```bash
python manage.py create_free_test_tutorials \
  --tutor-email TUTOR@unal.edu.co \
  --subject "Cálculo diferencial" \
  --starts-at "2026-12-12T16:00:00-05:00"
```

Equivalente con fecha y hora por separado (zona `America/Bogota`):

```bash
python manage.py create_free_test_tutorials \
  --tutor-email TUTOR@unal.edu.co \
  --date 2026-12-12 \
  --time 16:00 \
  --duration-minutes 120
```

Opciones útiles: `--capacity`, `--count` (varias ofertas en horas consecutivas), `--title`, `--modality`, `--place` (si es presencial).