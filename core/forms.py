from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm

from .models import Department


class SignupForm(UserCreationForm):
    first_name = forms.CharField(label='이름', max_length=150)
    department = forms.ChoiceField(label='부서', choices=Department.choices)

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ('username', 'first_name', 'department')
        labels = {'username': '아이디'}
