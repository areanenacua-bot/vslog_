from django.urls import path

from . import views, management_views

urlpatterns = [
    path('users/', management_views.accounts_view, name='accounts'),
    path('users/create/', management_views.create_account_view, name='create_account'),
    path('users/<int:pk>/edit/', management_views.edit_account_view, name='edit_account'),
    path('users/<int:pk>/status/', management_views.account_status_view, name='account_status'),
    path('users/<int:pk>/password/', management_views.account_password_view, name='account_password'),
    path('offices/', management_views.offices_view, name='offices'),
    path('offices/create/', management_views.office_form_view, name='create_office'),
    path('offices/<int:pk>/edit/', management_views.office_form_view, name='edit_office'),
    path('offices/<int:pk>/remove/', management_views.delete_office_view, name='delete_office'),
    path('visitors/', views.visitor_directory_view, name='visitor_directory'),
    path('visitors/<int:pk>/edit/', views.edit_visitor_view, name='edit_visitor'),
    path('', views.dashboard_view, name='home'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('dashboard/', views.dashboard_view, name='dashboard'),
    path('register-visitor/', views.register_visitor_view, name='register_visitor'),
    path('active-visitors/', views.active_visitors_view, name='active_visitors'),
    path('visitor-history/', views.visitor_history_view, name='visitor_history'),
    path('reports/', views.reports_view, name='reports'),
]
