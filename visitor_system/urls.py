from django.urls import path, include

urlpatterns = [
    path('', include('visitors.urls')),
]