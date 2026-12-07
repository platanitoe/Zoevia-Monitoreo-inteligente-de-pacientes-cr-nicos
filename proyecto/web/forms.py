from django import forms
from django.conf import settings
from django.contrib.auth import password_validation
from django.contrib.auth.models import User

from .models import (Dispositivo, Documento, Lectura, Paciente, Perfil, PlanTratamiento,
                     RegistroRecuperacion, RegistroSintomas)


class BootstrapMixin:
    """Marca los campos obligatorios para lectores de pantalla (el estilo lo da app.css)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            if campo.required and 'required' not in campo.widget.attrs:
                campo.widget.attrs['aria-required'] = 'true'


class RegistroPacienteForm(BootstrapMixin, forms.Form):
    nombre = forms.CharField(max_length=60)
    apellidos = forms.CharField(max_length=80)
    usuario = forms.CharField(max_length=150, help_text='Solo letras, números y @/./+/-/_')
    correo = forms.EmailField()
    fecha_nacimiento = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'))
    enfermedad_cronica = forms.CharField(max_length=120, required=False, label='Enfermedad crónica')
    password1 = forms.CharField(label='Contraseña', widget=forms.PasswordInput)
    password2 = forms.CharField(label='Repite la contraseña', widget=forms.PasswordInput)
    consentimiento = forms.BooleanField(
        label='Acepto el aviso de privacidad y el tratamiento de mis datos de salud.')

    def clean_usuario(self):
        u = self.cleaned_data['usuario']
        if User.objects.filter(username__iexact=u).exists():
            raise forms.ValidationError('Ese usuario ya existe.')
        return u

    def clean(self):
        datos = super().clean()
        p1, p2 = datos.get('password1'), datos.get('password2')
        if p1 and p2 and p1 != p2:
            self.add_error('password2', 'Las contraseñas no coinciden.')
        elif p1:
            candidato = User(username=datos.get('usuario', ''), email=datos.get('correo', ''),
                             first_name=datos.get('nombre', ''), last_name=datos.get('apellidos', ''))
            try:
                password_validation.validate_password(p1, candidato)
            except forms.ValidationError as e:
                self.add_error('password1', e)
        return datos


class UsuarioAdminForm(BootstrapMixin, forms.Form):
    nombre = forms.CharField(max_length=60)
    apellidos = forms.CharField(max_length=80)
    usuario = forms.CharField(max_length=150)
    correo = forms.EmailField()
    rol = forms.ChoiceField(choices=Perfil.ROLES)
    password1 = forms.CharField(label='Contraseña temporal', widget=forms.PasswordInput)
    cedula = forms.CharField(required=False, label='Cédula (médicos)')
    especialidad = forms.CharField(required=False, label='Especialidad (médicos)')
    parentesco = forms.CharField(required=False, label='Parentesco (cuidadores)')

    def clean_usuario(self):
        u = self.cleaned_data['usuario']
        if User.objects.filter(username__iexact=u).exists():
            raise forms.ValidationError('Ese usuario ya existe.')
        return u

    def clean_password1(self):
        p = self.cleaned_data['password1']
        password_validation.validate_password(p)
        return p


class EquipoForm(BootstrapMixin, forms.ModelForm):
    """Asignación de médico y cuidadores a un paciente (administrador)."""

    class Meta:
        model = Paciente
        fields = ['medico', 'cuidadores', 'enfermedad_cronica']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['medico'].queryset = User.objects.filter(perfil__rol='medico', is_active=True)
        self.fields['medico'].required = False
        self.fields['cuidadores'].queryset = User.objects.filter(perfil__rol='cuidador', is_active=True)
        self.fields['cuidadores'].required = False


class DocumentoForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Documento
        fields = ['tipo', 'archivo']

    def clean_archivo(self):
        f = self.cleaned_data['archivo']
        limite = settings.MAX_UPLOAD_MB * 1024 * 1024
        if f.size > limite:
            raise forms.ValidationError(f'El archivo supera {settings.MAX_UPLOAD_MB} MB.')
        return f


class RecuperacionForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = RegistroRecuperacion
        fields = ['fecha', 'grupo_muscular', 'nivel_dolor', 'nivel_fatiga', 'horas_sueno', 'notas']
        widgets = {
            'nivel_dolor': forms.NumberInput(attrs={'min': 0, 'max': 10, 'step': 1, 'inputmode': 'numeric'}),
            'nivel_fatiga': forms.NumberInput(attrs={'min': 0, 'max': 10, 'step': 1, 'inputmode': 'numeric'}),
            'horas_sueno': forms.NumberInput(attrs={'min': 0, 'max': 24, 'step': 0.5, 'inputmode': 'decimal'}),'fecha': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
                   'notas': forms.Textarea(attrs={'rows': 3})}


class SintomasForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = RegistroSintomas
        fields = ['fecha', 'sintomas', 'estado_animo']
        widgets = {'fecha': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
                   'sintomas': forms.Textarea(attrs={'rows': 3})}


class LecturaForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Lectura
        fields = ['fc', 'spo2', 'pas', 'temperatura']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nombre, (mn, mx, paso) in {'fc': (20, 250, 1), 'spo2': (50, 100, 0.1),
                                       'pas': (50, 260, 1), 'temperatura': (30, 45, 0.1)}.items():
            self.fields[nombre].widget.attrs.update(
                {'min': mn, 'max': mx, 'step': paso, 'inputmode': 'decimal' if paso < 1 else 'numeric'})
        self.fields['fc'].help_text = 'En reposo: bradicardia < 60, normocardia 60-100, taquicardia > 100 lpm.'


class DispositivoForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Dispositivo
        fields = ['nombre', 'tipo']


class PlanForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = PlanTratamiento
        fields = ['descripcion', 'metas', 'inicio', 'fin']
        widgets = {'descripcion': forms.Textarea(attrs={'rows': 4}),
                   'metas': forms.Textarea(attrs={'rows': 3}),
                   'inicio': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
                   'fin': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')}
