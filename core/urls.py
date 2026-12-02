from django.urls import path
from . import views, finance_sheets
from .ai_views import ask_api, question_page

urlpatterns = [
    path('ai/', question_page, name='ai-question'),
    path('api/v1/ai/ask/', ask_api, name='ai-ask'),
    path('', views.event_list, name='event-list'),
    path('documents/', views.document_list, name='document-list'),
    path('documents/<str:document_id>/', views.document_detail, name='document-detail'),
    path('finance/', views.finance_list, name='finance-list'),
    path('finance/sheets/<str:sheet>/', finance_sheets.sheet_list, name='accounting-list'),
    path('finance/sheets/<str:sheet>/<str:source_key>/', finance_sheets.sheet_detail, name='accounting-detail'),
    path('recruitment/', views.recruitment_list, name='recruitment-list'),
    path('events/<str:event_id>/', views.event_detail, name='event-detail'),
    path('events/<str:event_id>/actions/<int:action_id>/', views.review_action_form, name='review-action-form'),
    path('finance/<str:record_id>/', views.finance_detail, name='finance-detail'),
    path('recruitment/<str:record_id>/', views.recruitment_detail, name='recruitment-detail'),
    path('api/v1/me/', views.me),
    path('api/v1/events/', views.events_api),
    path('api/v1/events/<str:event_id>/', views.event_api),
    path('api/v1/events/<str:event_id>/finance/', views.finance_api),
    path('api/v1/events/<str:event_id>/actions/', views.actions_api),
    path('api/v1/actions/<int:action_id>/', views.review_action),
]
