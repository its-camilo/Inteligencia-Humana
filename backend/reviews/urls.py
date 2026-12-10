from django.urls import path

from . import views

urlpatterns = [
    path('sessions/<int:pk>/review/', views.SessionReview.as_view()),
    path('tutors/<int:pk>/reviews/', views.TutorReviews.as_view()),
    path('admin/reviews/', views.AdminReviewList.as_view()),
    path('admin/reviews/<int:pk>/hide/', views.AdminReviewHide.as_view()),
    path('admin/reviews/<int:pk>/restore/', views.AdminReviewRestore.as_view()),
]
