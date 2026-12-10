from django.urls import path

from . import views

urlpatterns = [
    path('ai/recommendations/', views.Recommendations.as_view()),
    path('ai/search/', views.NaturalSearch.as_view()),
    path('assistant/message/', views.AssistantMessage.as_view()),
    path('assistant/proposals/<int:pk>/confirm/', views.AssistantProposalConfirm.as_view()),
    path('assistant/proposals/<int:pk>/cancel/', views.AssistantProposalCancel.as_view()),
    path('assistant/history/', views.AssistantHistory.as_view()),
]
