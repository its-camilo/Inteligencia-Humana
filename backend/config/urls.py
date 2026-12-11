from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('', include('mcp_oauth.urls')),
    path('admin/', admin.site.urls),
    path('api/', include('accounts.urls')),
    path('api/', include('catalog.urls')),
    path('api/', include('tutoring.urls')),
    path('api/', include('payments.urls')),
    path('api/', include('reviews.urls')),
    path('api/', include('notifications.urls')),
    path('api/', include('ai.urls')),
]
