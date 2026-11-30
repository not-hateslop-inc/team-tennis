from django.urls import path
from . import views

urlpatterns = [
    path('', views.event_list, name='event-list'),
    path('events/<str:event_id>/', views.event_detail, name='event-detail'),
    path('finance/<str:record_id>/', views.finance_detail, name='finance-detail'),
    path('recruitment/<str:record_id>/', views.recruitment_detail, name='recruitment-detail'),
    path('api/v1/me/', views.me),
    path('api/v1/events/', views.events_api),
    path('api/v1/events/<str:event_id>/', views.event_api),
    path('api/v1/events/<str:event_id>/finance/', views.finance_api),
    path('api/v1/events/<str:event_id>/actions/', views.actions_api),
    path('api/v1/actions/<int:action_id>/', views.review_action),
]
