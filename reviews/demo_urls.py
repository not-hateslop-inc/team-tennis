from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy
from . import workspace_views
from .protected_views import urlpatterns as protected_urlpatterns


class DemoLoginView(auth_views.LoginView):
    template_name = 'reviews/login.html'
    next_page = reverse_lazy('workspace')
    redirect_authenticated_user = True


demo_urlpatterns = [
    path('', workspace_views.home, name='home'),
    path('workspace/', workspace_views.workspace, name='workspace'),
    path('accounts/login/', DemoLoginView.as_view(), name='login'),
    path('accounts/logout/', auth_views.LogoutView.as_view(next_page=reverse_lazy('home')), name='logout'),
    *protected_urlpatterns,
]
