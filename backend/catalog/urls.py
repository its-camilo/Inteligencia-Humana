from django.urls import path

from . import admin_views, views

urlpatterns = [
    path('categories/', views.CategoryList.as_view()),
    path('subjects/', views.SubjectList.as_view()),
    path('admin/subjects/', admin_views.SubjectAdminList.as_view()),
    path('admin/subjects/<int:pk>/', admin_views.SubjectAdminDetail.as_view()),
]
