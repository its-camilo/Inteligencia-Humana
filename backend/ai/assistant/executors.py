"""Ejecutores: lo que pasa al confirmar una tarjeta. Cada uno llama a la misma capa de servicios que la API.

No hay validación nueva aquí a propósito: los servicios de tutoring, payments, reviews y accounts ya revisan
permisos, estados, cruces de horario (BR-10) y cobros. Así una acción por el asistente cumple las mismas
reglas que un clic en la aplicación. Si un servicio rechaza la acción, lanza DomainError y nada se guarda.

Cada ejecutor devuelve {'type': 'done', 'message'} o {'type': 'checkout', 'message', 'checkout_url'}.
El pago NUNCA se cobra aquí: solo se pide el checkout de Wompi y el navegador va allá.
"""
from datetime import datetime

from accounts.models import Account, FavoriteTutor
from accounts.services import get_tutor
from catalog.models import Subject
from payments import services as payment_services
from reviews import services as review_services
from tutoring import chat, lifecycle, scheduling
from tutoring.limits import check_publish_limits
from tutoring import services as tservices
from config.errors import DomainError
from tutoring.models import Post


def _done(message: str) -> dict:
    return {'type': 'done', 'message': message}


def _publish(actor: Account, args: dict) -> dict:
    subject = Subject.objects.get(pk=args['subject_id'])
    is_offer = args['kind'] == 'offer'
    data = {
        'type': Post.Type.OFFER if is_offer else Post.Type.REQUEST, 'subject': subject, 'title': args['title'],
        'description': '', 'modality': args['modality'], 'place': args.get('place', ''),
        'price': args['price'], 'capacity': args['capacity'] if is_offer else 1,
        'starts_at': datetime.fromisoformat(args['starts_at']), 'ends_at': datetime.fromisoformat(args['ends_at']),
    }
    check_publish_limits(data['price'], data['capacity'])  # mismo límite que la API al publicar
    post = tservices.create_post(actor, data)
    if is_offer:
        return _done(f'Clase publicada: {post.title}. Ya aparece en la cartelera.')
    return _done('Solicitud publicada. Los tutores pueden postularse y tú eliges a quien prefieras.')


def _book(actor: Account, args: dict) -> dict:
    post = Post.objects.get(pk=args['post_id'])
    if post.price > 0:
        # No se aparta cupo: la persona paga y el cupo se confirma al aprobar Wompi.
        link = payment_services.create_offer_checkout(actor, post.pk)
        return {'type': 'checkout',
                'message': 'Te llevamos al pago seguro de Wompi. No se aparta ningún cupo: se confirma cuando Wompi aprueba el pago.',
                'checkout_url': link['checkout_url']}
    tservices.respond(actor, post.pk, '')
    return _done('Listo, tomaste el cupo. La tutoría ya está en tu agenda.')


def _pay(actor: Account, args: dict) -> dict:
    if args['kind'] == 'response':
        link = payment_services.create_request_checkout(actor, args['id'])
    else:
        link = payment_services.create_checkout(actor, args['id'])
    return {'type': 'checkout', 'message': 'Te llevamos al pago seguro de Wompi. Aquí no se cobra nada.',
            'checkout_url': link['checkout_url']}


def _cancel_session(actor: Account, args: dict) -> dict:
    tservices.cancel_session(actor, args['session_id'])
    return _done('Tutoría cancelada. El horario quedó libre para las dos personas.')


def _confirm_session(actor: Account, args: dict) -> dict:
    lifecycle.confirm_session(actor, args['session_id'])
    return _done('Confirmado. La tutoría se cierra cuando la otra persona también confirme.')


def _give_up_seat(actor: Account, args: dict) -> dict:
    scheduling.leave_offer(actor, args['post_id'])
    return _done('Entregaste tu cupo. La primera persona de la lista de espera lo recibe.')


def _withdraw_response(actor: Account, args: dict) -> dict:
    tservices.withdraw(actor, args['response_id'])
    return _done('Postulación retirada.')


def _choose_response(actor: Account, args: dict) -> dict:
    tservices.accept(actor, args['response_id'])
    return _done('Elegiste a esta persona. Si la tutoría tiene precio, debe pagar para que quede confirmada.')


def _answer_direct(actor: Account, args: dict) -> dict:
    tservices.answer_direct_request(actor, args['post_id'], bool(args['accepted']))
    if args['accepted']:
        return _done('Solicitud aceptada. La tutoría quedó agendada o esperando el pago del estudiante.')
    return _done('Solicitud rechazada.')


def _join_waitlist(actor: Account, args: dict) -> dict:
    scheduling.join_waitlist(actor, args['post_id'])
    return _done('Estás en la lista de espera. Si se libera un cupo, pasas según tu lugar en la fila.')


def _leave_waitlist(actor: Account, args: dict) -> dict:
    scheduling.leave_waitlist(actor, args['post_id'])
    return _done('Saliste de la lista de espera.')


def _favorite_add(actor: Account, args: dict) -> dict:
    tutor = get_tutor(args['tutor_id'])
    if tutor.pk == actor.pk:
        raise DomainError('OWN_PROFILE', 'No puedes agregarte a tus propios favoritos.')
    FavoriteTutor.objects.get_or_create(account=actor, tutor=tutor)
    return _done(f'{tutor.full_name} quedó en tus favoritos.')


def _favorite_remove(actor: Account, args: dict) -> dict:
    FavoriteTutor.objects.filter(account=actor, tutor_id=args['tutor_id']).delete()
    return _done('Quitado de favoritos.')


def _send_message(actor: Account, args: dict) -> dict:
    chat.send_message(actor, args['session_id'], args['body'])
    return _done('Mensaje enviado al chat de la tutoría.')


def _reschedule(actor: Account, args: dict) -> dict:
    scheduling.propose_reschedule(actor, args['session_id'], datetime.fromisoformat(args['starts_at']),
                                  datetime.fromisoformat(args['ends_at']))
    return _done('Propuesta enviada. El horario cambia cuando la otra persona la acepte.')


def _reschedule_answer(actor: Account, args: dict) -> dict:
    scheduling.answer_reschedule(actor, args['proposal_id'], bool(args['accepted']))
    if args['accepted']:
        return _done('Horario cambiado para las dos personas.')
    return _done('Propuesta rechazada. El horario sigue igual.')


def _reschedule_withdraw(actor: Account, args: dict) -> dict:
    scheduling.withdraw_reschedule(actor, args['proposal_id'])
    return _done('Propuesta retirada.')


def _review(actor: Account, args: dict) -> dict:
    review_services.create_review(actor, args['session_id'], args['rating'], args.get('comment', ''))
    return _done('Gracias. Tu reseña ya está publicada.')


def _cancel_post(actor: Account, args: dict) -> dict:
    tservices.cancel_post(actor, args['post_id'])
    return _done('Publicación retirada de la cartelera.')


EXECUTORS = {
    'publish_offer': _publish,
    'publish_request': _publish,
    'book_offer': _book,
    'pay': _pay,
    'cancel_session': _cancel_session,
    'confirm_session': _confirm_session,
    'give_up_seat': _give_up_seat,
    'withdraw_response': _withdraw_response,
    'choose_response': _choose_response,
    'answer_direct': _answer_direct,
    'join_waitlist': _join_waitlist,
    'leave_waitlist': _leave_waitlist,
    'favorite_add': _favorite_add,
    'favorite_remove': _favorite_remove,
    'send_message': _send_message,
    'reschedule': _reschedule,
    'reschedule_answer': _reschedule_answer,
    'reschedule_withdraw': _reschedule_withdraw,
    'review_session': _review,
    'cancel_post': _cancel_post,
}
