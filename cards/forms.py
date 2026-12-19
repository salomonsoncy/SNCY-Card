from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ValidationError


User = get_user_model()


class RegistrationForm(UserCreationForm):
    email = forms.EmailField(required=False, label="Adresse e-mail")

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")
        labels = {"username": "Pseudo"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"].label = "Mot de passe"
        self.fields["password1"].widget.attrs.update(
            {
                "autocomplete": "new-password",
                "aria-describedby": "password-requirements",
            }
        )
        self.fields["password2"].label = "Confirmez le mot de passe"
        self.fields["password2"].widget.attrs.update(
            {"autocomplete": "new-password", "aria-describedby": "password-match"}
        )
        self.fields["username"].widget.attrs["autocomplete"] = "username"
        self.fields["email"].widget.attrs["autocomplete"] = "email"

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError("Ce pseudo est déjà utilisé.")
        return username


class LoginForm(forms.Form):
    username = forms.CharField(max_length=150, label="Pseudo")
    password = forms.CharField(
        strip=False,
        label="Mot de passe",
        widget=forms.PasswordInput,
    )
    remember = forms.BooleanField(
        required=False,
        initial=True,
        label="Rester connecté sur cet appareil pendant 30 jours",
    )


class FriendSearchForm(forms.Form):
    username = forms.CharField(max_length=150, label="Pseudo exact")

    def clean_username(self):
        return self.cleaned_data["username"].strip()
