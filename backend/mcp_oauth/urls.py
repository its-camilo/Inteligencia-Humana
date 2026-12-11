from django.urls import path

from . import views

urlpatterns = [
    path('.well-known/oauth-authorization-server', views.authorization_server_metadata_view),
    path('.well-known/openid-configuration', views.authorization_server_metadata_view),
    path('.well-known/oauth-protected-resource', views.protected_resource_metadata_view),
    path('.well-known/oauth-protected-resource/mcp', views.protected_resource_metadata_view),
    path('oauth/register', views.RegisterView.as_view()),
    path('oauth/authorize', views.AuthorizeView.as_view()),
    path('oauth/token', views.TokenView.as_view()),
    path('oauth/login/', views.login_submit_view),
    path('oauth/consent/', views.consent_view),
]