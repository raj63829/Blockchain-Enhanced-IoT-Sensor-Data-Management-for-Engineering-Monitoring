from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

SENSOR_CHOICES = [(f'SENSOR_{i:03d}', f'SENSOR_{i:03d}') for i in range(1, 21)]
LOCATION_CHOICES = [
    ('Bridge_A',      'Bridge A'),
    ('Bridge_B',      'Bridge B'),
    ('Building_1',    'Building 1'),
    ('Building_2',    'Building 2'),
    ('Pipeline_X',    'Pipeline X'),
    ('Factory_Line_1','Factory Line 1'),
]


class RegisterForm(UserCreationForm):
    email = forms.EmailField(required=True,
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'your@email.com'}))
    username = forms.CharField(
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Choose a username'}))
    password1 = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Password'}))
    password2 = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Confirm password'}))

    class Meta:
        model = User
        fields = ['username', 'email', 'password1', 'password2']


class PredictionForm(forms.Form):
    sensor_id = forms.ChoiceField(choices=SENSOR_CHOICES,
        widget=forms.Select(attrs={'class': 'form-control'}))
    location = forms.ChoiceField(choices=LOCATION_CHOICES,
        widget=forms.Select(attrs={'class': 'form-control'}))
    temperature_c = forms.FloatField(min_value=0, max_value=100,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01',
                                        'placeholder': 'e.g. 28.5'}))
    vibration_g = forms.FloatField(min_value=0, max_value=5,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.001',
                                         'placeholder': 'e.g. 0.45'}))
    pressure_kpa = forms.FloatField(min_value=50, max_value=150,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01',
                                         'placeholder': 'e.g. 101.3'}))
    humidity_percent = forms.FloatField(min_value=0, max_value=100,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.1',
                                         'placeholder': 'e.g. 65.0'}))
    structural_stress_mpa = forms.FloatField(min_value=0, max_value=200,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01',
                                          'placeholder': 'e.g. 55.0'}))
    battery_percent = forms.FloatField(min_value=0, max_value=100,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.1',
                                         'placeholder': 'e.g. 75.0'}))
