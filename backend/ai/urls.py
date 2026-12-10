from django.urls import path

from . import views

urlpatterns = [
    path('ai/recommendations/', views.Recommendations.as_view()),
    path('ai/search/', views.NaturalSearch.as_view()),
]
