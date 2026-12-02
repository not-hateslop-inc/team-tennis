from django.urls import path

from . import views


app_name = 'reviews'

urlpatterns = [
    path('events/<slug:event_id>/review/', views.event_review, name='event-review'),
    path('events/<slug:event_id>/review/documents/<int:link_id>/', views.document_detail, name='document-detail'),
    path('events/<slug:event_id>/review/<int:action_id>/', views.review_form, name='review-form'),
    path('api/v1/events/<slug:event_id>/actions/', views.action_list, name='action-list'),
    path('api/v1/actions/<int:action_id>/', views.action_update, name='action-update'),
]
