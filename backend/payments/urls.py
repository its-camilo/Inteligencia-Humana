from django.urls import path

from . import views

urlpatterns = [
    path('payments/checkout/', views.Checkout.as_view()),
    path('payments/mine/', views.MyPayments.as_view()),
    path('payments/sessions/<int:pk>/', views.SessionPayments.as_view()),
    path('payments/confirm/', views.ConfirmReturn.as_view()),
    path('payments/wompi/webhook/', views.WompiWebhook.as_view()),
    path('admin/payments/refunds/', views.AdminRefunds.as_view()),
    path('admin/payments/<int:pk>/refund/', views.AdminRefundRetry.as_view()),
    path('admin/payments/<int:pk>/mark-refunded/', views.AdminRefundMarkDone.as_view()),
]
