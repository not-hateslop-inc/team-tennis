from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy
from django.views.generic import RedirectView


DEMO_EVENT_ID = 'EVT-015'
review_home = reverse_lazy('reviews:event-review', kwargs={'event_id': DEMO_EVENT_ID})


class DemoLoginView(auth_views.LoginView):
    template_name = 'reviews/login.html'
    next_page = review_home
    redirect_authenticated_user = True


demo_urlpatterns = [
    path('', RedirectView.as_view(url=review_home), name='review-demo-home'),
    path('accounts/login/', DemoLoginView.as_view(), name='login'),
    path('accounts/logout/', auth_views.LogoutView.as_view(next_page=reverse_lazy('login')), name='logout'),
]
