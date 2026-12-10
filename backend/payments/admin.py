from django.contrib import admin

from .models import Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ['reference', 'payer', 'amount_in_cents', 'status', 'refund_status', 'created_at']
    list_filter = ['status', 'refund_status']
    search_fields = ['reference', 'wompi_transaction_id', 'payer__email']
    readonly_fields = ['reference', 'wompi_transaction_id', 'amount_in_cents', 'created_at']
