from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from django.utils.html import format_html_join

from config.errors import DomainError

from . import payouts
from .models import Payment, PayoutEmail, PayoutEvidence, PayoutRequest


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ['reference', 'payer', 'amount_in_cents', 'status', 'refund_status', 'created_at']
    list_filter = ['status', 'refund_status']
    search_fields = ['reference', 'wompi_transaction_id', 'payer__email']
    readonly_fields = ['reference', 'wompi_transaction_id', 'amount_in_cents', 'created_at']


class PayoutDecisionForm(forms.ModelForm):
    """Decisión del administrador. Los campos del modelo son de solo lectura: solo cambia el estado vía servicios."""
    DECISIONS = [
        ('', '— Ninguna —'),
        ('approve', 'Aprobar (solo si está en revisión)'),
        ('reject', 'Rechazar con el motivo de abajo (solo si está en revisión)'),
        ('mark_sent', 'Marcar pago como enviado con la fecha y la referencia (solo si está aprobado)'),
    ]
    decision = forms.ChoiceField(choices=DECISIONS, required=False, label='Acción')
    decision_reason = forms.CharField(required=False, max_length=payouts.REASON_MAX, label='Motivo del rechazo',
                                      widget=forms.Textarea(attrs={'rows': 2}))
    decision_sent_on = forms.DateField(required=False, label='Fecha de envío de la transferencia',
                                       widget=forms.DateInput(attrs={'type': 'date'}))
    decision_reference = forms.CharField(required=False, max_length=payouts.REF_MAX,
                                         label='Referencia de la transferencia')

    class Meta:
        model = PayoutRequest
        fields = []

    def clean(self):
        data = super().clean()
        decision = data.get('decision')
        if not decision:
            return data
        try:
            payouts.check_decision(self.instance, decision, reason=data.get('decision_reason'),
                                   sent_on=data.get('decision_sent_on'), reference=data.get('decision_reference'))
        except DomainError as e:
            raise ValidationError(e.detail)
        return data


@admin.register(PayoutRequest)
class PayoutRequestAdmin(admin.ModelAdmin):
    """Revisión manual de pagos a tutores: evidencias, opiniones y la decisión (aprobar, rechazar, enviar)."""
    form = PayoutDecisionForm
    list_display = ['id', 'tutor', 'session', 'amount', 'tutor_amount', 'status', 'created_at']
    list_filter = ['status']
    search_fields = ['tutor__email', 'tutor__full_name']
    readonly_fields = ['session', 'tutor', 'summary', 'amount', 'tutor_amount', 'status', 'created_at',
                       'reviewers_status',
                       'evidence_links', 'rejection_reason', 'reviewed_by', 'reviewed_at', 'sent_on',
                       'transfer_reference', 'sent_by', 'wompi_payout_id', 'dispersion_error']
    fieldsets = [
        ('Solicitud', {'fields': ['status', 'tutor', 'session', 'amount', 'tutor_amount', 'summary',
                                  'reviewers_status', 'created_at']}),
        ('Evidencias', {'fields': ['evidence_links']}),
        ('Decisión del administrador', {'fields': ['decision', 'decision_reason', 'decision_sent_on',
                                                   'decision_reference']}),
        ('Registro', {'fields': ['rejection_reason', 'reviewed_by', 'reviewed_at', 'sent_on', 'transfer_reference',
                                 'sent_by', 'wompi_payout_id', 'dispersion_error']}),
    ]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description='opiniones de estudiantes')
    def reviewers_status(self, obj):
        return f'{payouts.received_count(obj)} de {payouts.required_reviewers(obj).count()} recibidas'

    @admin.display(description='archivos')
    def evidence_links(self, obj):
        if obj.pk is None:
            return '—'
        rows = PayoutEvidence.objects.filter(payout=obj)
        if not rows:
            return 'Sin evidencias.'
        return format_html_join(
            '', '<div><a href="{}">{}</a> · {} · {} KB</div>',
            ((reverse('admin:payments_payoutrequest_evidence', args=[obj.pk, e.pk]), e.original_name,
              e.get_kind_display(), e.size_bytes // 1024 or 1) for e in rows))

    def get_urls(self):
        custom = [path('<int:payout_id>/evidence/<int:evidence_id>/',
                       self.admin_site.admin_view(self.evidence_view), name='payments_payoutrequest_evidence')]
        return custom + super().get_urls()

    def evidence_view(self, request, payout_id, evidence_id):
        """Descarga una evidencia. Solo con permiso para ver solicitudes (staff)."""
        if not self.has_view_permission(request):
            raise PermissionDenied
        evidence = get_object_or_404(PayoutEvidence, pk=evidence_id, payout_id=payout_id)
        return FileResponse(evidence.file.open('rb'), as_attachment=True, filename=evidence.original_name,
                            content_type=evidence.content_type)

    def save_model(self, request, obj, form, change):
        decision = form.cleaned_data.get('decision')
        if not decision:
            return
        data = form.cleaned_data
        try:
            if decision == 'approve':
                payouts.approve(request.user, obj.pk)
            elif decision == 'reject':
                payouts.reject(request.user, obj.pk, data['decision_reason'])
            else:
                payouts.mark_sent(request.user, obj.pk, data['decision_sent_on'], data['decision_reference'])
        except DomainError as e:  # el estado pudo cambiar entre que se mostró la página y se guardó
            self.message_user(request, e.detail, level=messages.ERROR)
            return
        self.message_user(request, 'Decisión registrada.', level=messages.SUCCESS)


@admin.register(PayoutEmail)
class PayoutEmailAdmin(admin.ModelAdmin):
    """Solo lectura: el envío lo hace `send_payout_emails`."""
    list_display = ['id', 'payout', 'recipient', 'subject', 'status', 'attempts', 'sent_at']
    list_filter = ['status']
    search_fields = ['to_email', 'subject']
    readonly_fields = [f.name for f in PayoutEmail._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
