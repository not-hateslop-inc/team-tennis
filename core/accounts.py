from django.contrib import messages
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods
from django.views.decorators.debug import sensitive_post_parameters

from .forms import SignupForm
from .models import Profile


@sensitive_post_parameters('password1', 'password2')
@require_http_methods(['GET', 'POST'])
def signup(request):
    if request.user.is_authenticated:
        return redirect('event-list')
    form = SignupForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                user = form.save()
                Profile.objects.create(user=user, requested_department=form.cleaned_data['department'], role=None)
        except IntegrityError:
            form.add_error(None, '가입 정보를 저장하지 못했습니다. 아이디를 확인하고 다시 시도해 주세요.')
        else:
            messages.success(request, '회원가입이 완료되었습니다. 로그인할 수 있으며 업무 자료는 역할 승인 후 조회할 수 있습니다.')
            return redirect('login')
    return render(request, 'core/signup.html', {'form': form})
