from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from . import admin_views, views

urlpatterns = [
    path('auth/google/', views.GoogleSignIn.as_view()),
    path('auth/email/', views.EmailSignIn.as_view()),
    path('auth/admin/', views.LocalAdminSignIn.as_view()),
    path('auth/token/refresh/', TokenRefreshView.as_view()),
    path('accounts/register/', views.Register.as_view()),
    path('accounts/me/', views.Me.as_view()),
    path('accounts/me/tutor-profile/', views.MyTutorProfile.as_view()),
    path('accounts/me/export/', views.MyDataExport.as_view()),
    path('accounts/<int:pk>/', views.PublicAccount.as_view()),
    path('tutors/', views.TutorSearch.as_view()),
    path('tutors/<int:pk>/favorite/', views.FavoriteTutorToggle.as_view()),
    path('favorites/', views.FavoriteTutorList.as_view()),
    path('admin/tutors/', admin_views.TutorReviewList.as_view()),
    path('admin/tutors/<int:pk>/approve/', admin_views.TutorApprove.as_view()),
    path('admin/tutors/<int:pk>/reject/', admin_views.TutorReject.as_view()),
    path('admin/audit/', admin_views.AuditLogList.as_view()),
    path('admin/accounts/', admin_views.AccountAdminList.as_view()),
    path('admin/accounts/<int:pk>/active/', admin_views.AccountActiveToggle.as_view()),
]
