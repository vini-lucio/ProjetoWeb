from django import forms
from rh.models import Setores, Horarios, HorariosFuncionarios
from django.forms.widgets import DateInput
from utils.base_forms import BaseFormRelatoriosRh, FormPeriodoInicioFimMixIn, FormDataAssinaturaMixIn


class ReciboValeTransporteForm (FormDataAssinaturaMixIn, FormPeriodoInicioFimMixIn, BaseFormRelatoriosRh):
    ...


class FeriasEmAbertoForm (BaseFormRelatoriosRh):
    setores = Setores.objects.all()

    setor = forms.ModelChoiceField(setores, label="Setor")


class DependentesIrForm (FormDataAssinaturaMixIn, BaseFormRelatoriosRh):
    ...


class MigrarHorariosForm (BaseFormRelatoriosRh):
    horarios = Horarios.objects.all().order_by('inicio', 'fim', '-sexta_fim', 'intervalo_inicio', 'intervalo_fim')

    dias_horarios = {'': '---------'}
    dias_horarios.update(HorariosFuncionarios.dias_horarios)

    horario_atual = forms.ModelChoiceField(horarios, label="Horario Atual")
    horario_novo = forms.ModelChoiceField(horarios, label="Horario Novo")
    dias_novo = forms.ChoiceField(label="Dias Novo", choices=dias_horarios,)  # type: ignore
    data_inicio = forms.DateField(label="Data Inicio", widget=DateInput(attrs={'type': 'date'}))
