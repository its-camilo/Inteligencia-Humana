from django.db.models import Count, Prefetch, Q
from django.utils import timezone
from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.exceptions import NotAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Account
from accounts.services import get_tutor
from config.cache import cached_public_list
from config.errors import DomainError
from config.pagination import page_payload, page_request
from config.search import match_words
from payments.guard import payment_pending_ids
from reviews.models import Review
from reviews.stats import rating_annotations

from . import attendance, chat, lifecycle, scheduling, services, user_timeline
from .services import offer_author_rejected, on_board
from .models import (Post, PostResponse, TutoringSession, WaitlistEntry, completed_as_tutor)
from .serializers import (
    DirectRequestInputSerializer, MessageViewSerializer, MyResponseSerializer, PostEditSerializer, PostInputSerializer,
    PostResponseViewSerializer, PostViewSerializer, ReservationResultSerializer, SessionViewSerializer,
    WaitlistViewSerializer,
)

ACTIVE = Q(responses__status__in=[PostResponse.Status.PENDING, PostResponse.Status.ACCEPTED,
                                  PostResponse.Status.REJECTED])
POST_SEARCH_FIELDS = ('title', 'description', 'subject__name', 'subject__category__name', 'author__full_name')


def post_queryset():
    return (Post.objects
            .select_related('author__tutor_profile', 'subject__category')
            .annotate(response_count=Count('responses', filter=ACTIVE, distinct=True),
                      accepted_count=Count('responses', filter=Q(responses__status=PostResponse.Status.ACCEPTED),
                                           distinct=True)))


def responder_prefetch() -> Prefetch:
    """Quien se postuló, con su perfil de tutor y sus tutorías realizadas, en una sola consulta."""
    return Prefetch('responder', queryset=Account.objects.select_related('tutor_profile')
                    .annotate(completed_tutorings=completed_as_tutor(), **rating_annotations()))


def created_post_view(post: Post) -> dict:
    """Vista de una publicación recién creada, con sus conteos (la misma forma que la cartelera)."""
    return PostViewSerializer(post_queryset().get(pk=post.pk)).data


def posts_by_id(ids):
    return {p.pk: p for p in post_queryset().filter(pk__in=set(ids))}


def visible_post(request, pk) -> Post:
    """Las solicitudes directas solo las ven quien pide y el tutor elegido.

    Una oferta de un tutor rechazado no se muestra a nadie más que a su autor.
    """
    post = get_object_or_404(post_queryset(), pk=pk)
    if post.target_tutor_id and request.user.pk not in (post.author_id, post.target_tutor_id):
        raise Http404
    if post.author_id != request.user.pk and offer_author_rejected(post):
        raise Http404
    return post


class PostList(APIView):
    """GET /posts/ (cartelera, HU-06) y POST /posts/ (publicar)."""

    def get(self, request):
        p = request.query_params
        # La caché pública solo sirve a anónimos sin author_id (ver config/cache.py).
        data = cached_public_list('posts', request, p, lambda: self.posts(request),
                                  cacheable=not p.get('author_id'))
        return Response(data)

    def posts(self, request) -> list | dict:
        services.expire_old_posts()
        p = request.query_params
        qs = post_queryset()
        if p.get('author_id'):
            qs = qs.filter(author_id=p['author_id']).exclude(status=Post.Status.CANCELLED)
            if str(request.user.pk) != p['author_id']:
                qs = qs.filter(target_tutor__isnull=True)
        else:
            qs = on_board(qs.filter(status=Post.Status.OPEN, target_tutor__isnull=True))
        for field in ('type', 'modality', 'subject_id'):
            if p.get(field):
                qs = qs.filter(**{field: p[field]})
        if p.get('category_id'):
            qs = qs.filter(subject__category_id=p['category_id'])
        qs = match_words(qs, p.get('text'), *POST_SEARCH_FIELDS).order_by('starts_at', 'pk')
        request_page = page_request(p)
        if request_page is None:
            return list(PostViewSerializer(qs, many=True).data)
        return page_payload(qs, request_page, lambda rows: list(PostViewSerializer(rows, many=True).data))

    def post(self, request):
        s = PostInputSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        post = services.create_post(request.user, dict(s.validated_data))
        return Response(created_post_view(post), status=status.HTTP_201_CREATED)


class PostDetail(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request, pk):
        services.expire_old_posts()
        post = visible_post(request, pk)
        data = PostViewSerializer(post).data
        if post.author_id == request.user.pk:
            # Issue #93, punto 6: el autor ve si hay inscritos o pagos (bloquea precio, horario y cupo al editar).
            data['has_enrollments'] = services.has_enrollments(post)
        return Response(data)

    def patch(self, request, pk):
        """PATCH /posts/<id>/ — el autor edita su publicación (issue #93, punto 6). Reglas en services.update_post."""
        if not request.user.is_authenticated:
            raise NotAuthenticated()
        if 'type' in request.data or 'modality' in request.data:
            raise DomainError('INVALID', 'El tipo y la modalidad no se pueden cambiar. Retira la publicación y publica otra.')
        s = PostEditSerializer(data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        services.update_post(request.user, pk, dict(s.validated_data))
        return Response(created_post_view(get_object_or_404(Post, pk=pk)))


class PostCancel(APIView):
    def post(self, request, pk):
        services.cancel_post(request.user, pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PostResponses(APIView):
    """GET: el autor ve todas; quien se postuló ve la suya. POST: postularse o tomar cupo."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        post = get_object_or_404(Post, pk=pk)
        qs = post.responses.exclude(status=PostResponse.Status.WITHDRAWN).prefetch_related(responder_prefetch())
        if post.author_id != request.user.pk:
            qs = qs.filter(responder=request.user)
        return Response(PostResponseViewSerializer(qs, many=True).data)

    def post(self, request, pk):
        response = services.respond(request.user, pk, request.data.get('message', ''))
        return Response(ReservationResultSerializer(response).data, status=status.HTTP_201_CREATED)


class ResponseWithdraw(APIView):
    def post(self, request, pk):
        services.withdraw(request.user, pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ResponseAccept(APIView):
    """POST /responses/<id>/accept/ — elijo a esta persona. Con precio, se elige y se paga en el checkout."""

    def post(self, request, pk):
        services.accept(request.user, pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MyResponses(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        qs = (PostResponse.objects.filter(responder=request.user, post__target_tutor__isnull=True)
              .exclude(status=PostResponse.Status.WITHDRAWN).prefetch_related(responder_prefetch()))
        context = {'posts': posts_by_id(r.post_id for r in qs)}
        return Response(MyResponseSerializer(qs, many=True, context=context).data)


class DirectRequestCreate(APIView):
    """POST /tutors/<id>/requests/ — solicitar a un tutor concreto (HU-08)."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        tutor = get_tutor(pk)
        s = DirectRequestInputSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        post = services.create_direct_request(request.user, tutor, dict(s.validated_data))
        return Response(created_post_view(post), status=status.HTTP_201_CREATED)


class IncomingRequests(APIView):
    """GET /requests/incoming/ — solicitudes directas pendientes para mí (HU-09)."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        services.expire_old_posts()
        qs = (post_queryset().filter(target_tutor=request.user, status=Post.Status.OPEN)
              .order_by('starts_at'))
        return Response(PostViewSerializer(qs, many=True).data)


class DirectRequestAnswer(APIView):
    """POST /posts/<id>/answer/ {accept: true|false} (HU-10)."""

    def post(self, request, pk):
        services.answer_direct_request(request.user, pk, bool(request.data.get('accept')))
        return Response(status=status.HTTP_204_NO_CONTENT)


class MySessions(APIView):
    """GET /sessions/mine/ — agenda e historial (HU-11, HU-12)."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        lifecycle.complete_due_sessions()  # las que ya terminaron pasan a "realizada" antes de listar
        mine = Prefetch('reviews', queryset=Review.objects.filter(reviewer=request.user), to_attr='my_reviews')
        qs = (TutoringSession.objects.filter(participants__account=request.user)
              .prefetch_related('participants__account__tutor_profile', mine).distinct())
        posts = posts_by_id(s.post_id for s in qs)
        sessions = sorted(qs, key=lambda s: posts[s.post_id].starts_at)
        pending = payment_pending_ids([s.pk for s in sessions], request.user)  # sin pago, sin calendario ni chat
        past = [s for s in sessions if s.status != TutoringSession.Status.SCHEDULED]
        timelines = user_timeline.timelines_for_sessions(past, request.user) if past else {}
        context = {'request': request, 'posts': posts, 'payment_pending': pending, 'timelines': timelines,
                   'attendance': attendance.reports_by_session(s.pk for s in sessions)}
        return Response(SessionViewSerializer(sessions, many=True, context=context).data)


class SessionTimeline(APIView):
    """GET /sessions/<id>/timeline/ — línea de tiempo de la tutoría para quien participa."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        session = get_object_or_404(
            TutoringSession.objects.select_related('post__subject', 'post__author', 'post__target_tutor', 'cancelled_by')
            .prefetch_related('participants__account'),
            pk=pk, participants__account=request.user,
        )
        return Response(user_timeline.session_timeline(session, request.user))


class SessionCancel(APIView):
    def post(self, request, pk):
        services.cancel_session(request.user, pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SessionConfirm(APIView):
    """POST /sessions/<id>/confirm/ — confirmo que la tutoría se realizó (cierre de sesión)."""

    def post(self, request, pk):
        lifecycle.confirm_session(request.user, pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SessionAttendance(APIView):
    """POST /sessions/<id>/attendance/ {account_id, attended} — digo si la otra parte asistió (HU-21)."""

    def post(self, request, pk):
        try:
            attendee_id = int(request.data.get('account_id'))
        except (TypeError, ValueError):
            raise DomainError('INVALID', 'Falta decir por quién respondes.') from None
        attended = request.data.get('attended')
        if not isinstance(attended, bool):
            raise DomainError('INVALID', 'Responde si asistió o no.')
        attendance.report_attendance(request.user, pk, attendee_id, attended)
        return Response(status=status.HTTP_204_NO_CONTENT)


class AttendanceAppealCreate(APIView):
    """POST /attendance/reports/<id>/appeal/ {text} — apelo una marca «no asistió» que se hizo sobre mí (issue #93)."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        attendance.appeal_absence(request.user, pk, request.data.get('text'))
        return Response(status=status.HTTP_201_CREATED)


class MyAttendance(APIView):
    """GET /attendance/mine/ — mis inasistencias recientes y si puedo agendar tutorías nuevas (RF-34)."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(attendance.standing(request.user.pk))


class SessionMessages(APIView):
    """GET /sessions/<id>/messages/?after=<id> y POST {body}: chat entre los participantes."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        try:
            after = int(request.query_params.get('after', 0))
        except ValueError:
            after = 0
        rows = chat.list_messages(request.user, pk, after)
        return Response(MessageViewSerializer(rows, many=True, context={'request': request}).data)

    def post(self, request, pk):
        message = chat.send_message(request.user, pk, request.data.get('body', ''))
        data = MessageViewSerializer(message, context={'request': request}).data
        data['notice'] = chat.NOTICE if message.was_filtered else ''
        return Response(data, status=status.HTTP_201_CREATED)




class OfferLeave(APIView):
    """POST /posts/<id>/leave/ — entrego mi cupo de una clase."""

    def post(self, request, pk):
        scheduling.leave_offer(request.user, pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class OfferWaitlist(APIView):
    """POST /posts/<id>/waitlist/ — entro a la fila. DELETE — salgo."""

    def post(self, request, pk):
        entry = scheduling.join_waitlist(request.user, pk)
        context = {'posts': posts_by_id([entry.post_id])}
        return Response(WaitlistViewSerializer(entry, context=context).data, status=status.HTTP_201_CREATED)

    def delete(self, request, pk):
        scheduling.leave_waitlist(request.user, pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MyWaitlist(APIView):
    """GET /waitlist/mine/ — mis esperas. Las que ya me dieron cupo salen como PROMOTED."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        qs = (WaitlistEntry.objects.filter(account=request.user)
              .exclude(status=WaitlistEntry.Status.LEFT).order_by('-created_at', '-id'))
        context = {'posts': posts_by_id(e.post_id for e in qs)}
        return Response(WaitlistViewSerializer(qs, many=True, context=context).data)


class FavoriteOffers(APIView):
    """GET /favorites/offers/ — clases abiertas de los tutores que sigo."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        services.expire_old_posts()
        qs = on_board(post_queryset().filter(type=Post.Type.OFFER, status=Post.Status.OPEN,
                                             starts_at__gt=timezone.now(), author__followers__account=request.user)
                      .order_by('starts_at'))
        return Response(PostViewSerializer(qs, many=True).data)
