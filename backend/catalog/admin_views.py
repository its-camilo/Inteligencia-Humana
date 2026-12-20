"""Administración de materias del catálogo (HU-19): crear, editar y borrar.

No hay desactivación: una materia en uso (con publicaciones o tutores) no se borra y el sistema lo dice.
Así el catálogo no cambia de forma silenciosa para quien ya publicó o enseña esa materia.
Todas las vistas exigen `IsPlatformAdmin`, y cada cambio queda en la auditoría.
"""
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts import audit
from accounts.models import AdminAuditLog
from accounts.permissions import IsPlatformAdmin
from config.cache import invalidate_catalog, invalidate_public
from config.errors import DomainError

from .models import Category, Subject


class SubjectAdminSerializer(serializers.ModelSerializer):
    id = serializers.CharField(read_only=True)
    category_id = serializers.CharField(read_only=True)
    category_name = serializers.CharField(source='category.name', read_only=True)
    posts = serializers.IntegerField(source='post_count', read_only=True)
    tutors = serializers.IntegerField(source='tutor_count', read_only=True)

    class Meta:
        model = Subject
        fields = ['id', 'category_id', 'category_name', 'name', 'posts', 'tutors']


class SubjectInput(serializers.Serializer):
    name = serializers.CharField(max_length=80)
    category_id = serializers.IntegerField()

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Escribe el nombre de la materia.')
        return value


def _subjects():
    """Materias con cuántas publicaciones y tutores las usan (las dos cuentas en una sola consulta)."""
    return (Subject.objects.select_related('category')
            .annotate(post_count=Count('post', distinct=True), tutor_count=Count('tutors', distinct=True))
            .order_by('category__name', 'name', 'pk'))


def _row(pk: int) -> dict:
    return SubjectAdminSerializer(_subjects().get(pk=pk)).data


def _check_unique(name: str, exclude_pk: int | None = None) -> None:
    """Nombre repetido sin distinguir mayúsculas ni acentos. (`iexact` de SQLite no pliega las tildes.)"""
    others = Subject.objects.exclude(pk=exclude_pk).values_list('name', flat=True)
    if any(other.casefold() == name.casefold() for other in others):
        raise DomainError('DUPLICATE', f'Ya existe una materia llamada «{name}».', 409)


def _describe(subject: Subject) -> str:
    return f'{subject.name} ({subject.category.name})'


class SubjectAdminList(APIView):
    """GET /admin/subjects/ (todas, con su uso) y POST /admin/subjects/ {name, category_id}."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        return Response(SubjectAdminSerializer(_subjects(), many=True).data)

    @transaction.atomic
    def post(self, request):
        s = SubjectInput(data=request.data)
        s.is_valid(raise_exception=True)
        category = get_object_or_404(Category, pk=s.validated_data['category_id'])
        name = s.validated_data['name']
        _check_unique(name)
        subject = Subject.objects.create(category=category, name=name)
        audit.record(request.user, AdminAuditLog.Action.SUBJECT_CREATED, target_type='subject',
                     target_id=subject.pk, target_label=_describe(subject))
        invalidate_catalog()
        invalidate_public()  # la búsqueda de tutores muestra nombres de materias
        return Response(_row(subject.pk), status=201)


class SubjectAdminDetail(APIView):
    """PUT /admin/subjects/<id>/ {name, category_id} (editar) y DELETE (solo si no tiene uso)."""
    permission_classes = [IsPlatformAdmin]

    @transaction.atomic
    def put(self, request, pk):
        subject = get_object_or_404(Subject.objects.select_related('category').select_for_update(), pk=pk)
        before = _describe(subject)
        s = SubjectInput(data=request.data)
        s.is_valid(raise_exception=True)
        category = get_object_or_404(Category, pk=s.validated_data['category_id'])
        name = s.validated_data['name']
        _check_unique(name, exclude_pk=subject.pk)
        subject.name = name
        subject.category = category
        subject.save(update_fields=['name', 'category'])
        audit.record(request.user, AdminAuditLog.Action.SUBJECT_UPDATED, target_type='subject',
                     target_id=subject.pk, target_label=_describe(subject), detail=f'Antes: {before}')
        invalidate_catalog()
        invalidate_public()
        return Response(_row(subject.pk))

    @transaction.atomic
    def delete(self, request, pk):
        subject = get_object_or_404(Subject.objects.select_for_update(), pk=pk)
        in_use = _subjects().get(pk=pk)
        if in_use.post_count or in_use.tutor_count:
            raise DomainError(
                'IN_USE',
                f'No se puede borrar «{subject.name}»: la usan {in_use.post_count} publicaciones y {in_use.tutor_count} tutores. '
                'Si está mal escrita, edítala en lugar de borrarla.',
                409)
        label = _describe(subject)
        subject.delete()
        audit.record(request.user, AdminAuditLog.Action.SUBJECT_DELETED, target_type='subject',
                     target_id=pk, target_label=label)
        invalidate_catalog()
        invalidate_public()
        return Response(status=204)
