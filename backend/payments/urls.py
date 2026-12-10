from django.urls import path

from . import payout_views, views

urlpatterns = [
    path('payments/checkout/', views.Checkout.as_view()),
    path('payments/mine/', views.MyPayments.as_view()),
    path('payments/sessions/<int:pk>/', views.SessionPayments.as_view()),
    path('payments/confirm/', views.ConfirmReturn.as_view()),
    path('payments/reservations/mine/', views.MyReservations.as_view()),
    path('payments/wompi/webhook/', views.WompiWebhook.as_view()),
    path('payments/payouts/sessions/<int:pk>/', payout_views.PayoutStatus.as_view()),
    path('payments/payouts/sessions/<int:pk>/request/', payout_views.PayoutRequestCreate.as_view()),
    path('payments/payouts/sessions/<int:pk>/opinion/', payout_views.PayoutOpinion.as_view()),
    path('admin/payments/payouts/', payout_views.AdminPayoutList.as_view()),
    path('admin/payments/payouts/<int:pk>/approve/', payout_views.AdminPayoutApprove.as_view()),
    path('admin/payments/payouts/<int:pk>/reject/', payout_views.AdminPayoutReject.as_view()),
    path('admin/payments/payouts/<int:pk>/mark-sent/', payout_views.AdminPayoutMarkSent.as_view()),
    path('admin/payments/payouts/<int:pk>/evidence/<int:evidence_id>/', payout_views.AdminPayoutEvidence.as_view()),
    path('admin/payments/refunds/', views.AdminRefunds.as_view()),
    path('admin/payments/<int:pk>/refund/', views.AdminRefundRetry.as_view()),
    path('admin/payments/<int:pk>/mark-refunded/', views.AdminRefundMarkDone.as_view()),
]
