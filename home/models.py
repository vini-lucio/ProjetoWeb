from analysis.models import FORNECEDORES
from django.apps import apps
from django.core.mail import get_connection
from django.db import models
from django.utils.text import slugify
from utils.imagens import redimensionar_imagem
from django_summernote.models import AbstractAttachment
from django.db.models import Q, Max, Sum, F
from utils.base_models import BaseLogModel
from utils.converter import (converter_data_django_para_str_ddmmyyyy, converter_data_django_para_dia_semana,
                             somente_digitos, somente_letras_digitos)
from utils.choices import status_ativo_inativo
from utils.conferir_alteracao import campo_django_mudou


class PostAttachment(AbstractAttachment):
    def save(self, *args, **kwargs):
        """Ao salvar uma imagem em algum campo com summernote ela será automaticamente redimensionada"""
        if not self.name:
            self.name = self.file.name

        nome_arquivo_atual = str(self.file.name)
        super_save = super().save(*args, **kwargs)

        if self.file and nome_arquivo_atual != self.file.name:
            redimensionar_imagem(self.file)

        return super_save


"""Ajuste no tamanho da imagem para não distorcer quando o css ampliar com o hover"""
FATOR_AMPLIACAO_HOVER_CSS = 1.05

LARGURA_IMAGEM_PADRAO_PEQUENO = round(70 * FATOR_AMPLIACAO_HOVER_CSS)
ALTURA_IMAGEM_PADRAO_PEQUENO = round(70 * FATOR_AMPLIACAO_HOVER_CSS)

LARGURA_IMAGEM_PADRAO_MEDIO = round(210 * FATOR_AMPLIACAO_HOVER_CSS)
ALTURA_IMAGEM_PADRAO_MEDIO = round(70 * FATOR_AMPLIACAO_HOVER_CSS)

LARGURA_IMAGEM_PADRAO_GRANDE = round(210 * FATOR_AMPLIACAO_HOVER_CSS)
ALTURA_IMAGEM_PADRAO_GRANDE = round(160 * FATOR_AMPLIACAO_HOVER_CSS)


class HomeLinks(models.Model):
    class Meta:
        verbose_name = 'Home Link'
        verbose_name_plural = 'Home Links'
        constraints = [
            models.UniqueConstraint(
                fields=['titulo',],
                name='homelinks_unique_titulo',
                violation_error_message="Titulo é campo unico"
            ),
            models.UniqueConstraint(
                fields=['slug',],
                name='homelinks_unique_slug',
                violation_error_message="Slug é campo unico"
            ),
            models.CheckConstraint(
                check=(Q(link_externo=True) & Q(url_externo__isnull=False)) | Q(link_externo=False),
                name='homelinks_check_url_externo',
                violation_error_message="Informar URL do Link Externo"
            ),
        ]

    tamanhos_botoes = {
        'pequeno': 'Pequeno',
        'medio': 'Medio',
        'grande': 'Grande',
        'comunicado': 'Comunicado',
        'consultoria': 'Consultoria de Vendas',
    }

    help_text_tamanho_botao = "Se alterar esse campo, inclua a imagem novamente para redimensionar"

    help_text_imagem_capa = (
        "Tamanho 'Consultoria de Vendas' e 'Comunicado' não exibe imagem de capa, deixar em branco. "
        "A imagem será redimensionada automaticamente ao incluir nova imagem "
        "de acordo com o tamanho do botão selecionado: "
        f"Pequeno {LARGURA_IMAGEM_PADRAO_PEQUENO}x{ALTURA_IMAGEM_PADRAO_PEQUENO} px, "
        f"Medio {LARGURA_IMAGEM_PADRAO_MEDIO}x{ALTURA_IMAGEM_PADRAO_MEDIO} px, "
        f"Grande {LARGURA_IMAGEM_PADRAO_GRANDE}x{ALTURA_IMAGEM_PADRAO_GRANDE} px"
    )

    help_text_ordem = "Mudar numero para forçar outra ordenação"

    titulo = models.CharField("Título", max_length=30, blank=False, null=False)
    slug = models.SlugField("Slug", default='', null=False, blank=True, max_length=255)
    tamanho_botao = models.CharField("Tamanho do Botão", max_length=30, choices=tamanhos_botoes,  # type:ignore
                                     default='grande', blank=False, null=False,
                                     help_text=help_text_tamanho_botao)  # type:ignore
    imagem_capa = models.ImageField("Imagem de Capa", upload_to='home/link_capa/%Y/%m/',
                                    blank=True, default='', help_text=help_text_imagem_capa)
    link_externo = models.BooleanField("Link Externo", blank=False, null=False, default=False)
    url_externo = models.CharField("URL do Link Externo", max_length=2048, blank=True, null=True)
    visivel = models.BooleanField("Visível", blank=False, null=False, default=True)
    conteudo = models.TextField("Conteudo", blank=True, null=True)
    ordem = models.DecimalField("Ordem", max_digits=7, decimal_places=2,
                                default=1000.00, blank=False, null=False, help_text=help_text_ordem)  # type:ignore

    def clean(self):
        """Garante que url externo fique em branco se não for link externo."""
        if not self.link_externo:
            self.url_externo = ''
        return super().clean()

    def save(self, *args, **kwargs) -> None:
        """Transforma titulo em slug valido para campo slug.

        Redimensiona imagens de acordo com tamanho do botão."""
        if not self.slug == slugify(self.titulo):
            self.slug = slugify(self.titulo)

        imagem_capa_anteior = self.imagem_capa.name
        super_save = super().save(*args, **kwargs)

        if self.imagem_capa and self.imagem_capa.name != imagem_capa_anteior:
            largura = None
            altura = None

            if self.tamanho_botao == 'pequeno':
                largura = LARGURA_IMAGEM_PADRAO_PEQUENO
                altura = ALTURA_IMAGEM_PADRAO_PEQUENO
            elif self.tamanho_botao == 'medio':
                largura = LARGURA_IMAGEM_PADRAO_MEDIO
                altura = ALTURA_IMAGEM_PADRAO_MEDIO
            elif self.tamanho_botao == 'grande':
                largura = LARGURA_IMAGEM_PADRAO_GRANDE
                altura = ALTURA_IMAGEM_PADRAO_GRANDE

            # tamanho imagem comunicado é none, largura maxima de 1200px, somente otimizar
            redimensionar_imagem(self.imagem_capa, largura, altura)

        return super_save

    def __str__(self) -> str:
        return self.titulo


class HomeLinksDocumentos(models.Model):
    class Meta:
        verbose_name = 'Documento Home Link'
        verbose_name_plural = 'Documentos Home Link'
        ordering = 'nome',
        constraints = [
            models.UniqueConstraint(
                fields=['nome', 'home_link',],
                name='homelinksdocumentos_unique_nome',
                violation_error_message="Nome é campo unico dentro de um Home Link"
            ),
        ]

    home_link = models.ForeignKey(HomeLinks, verbose_name="Home Link", on_delete=models.CASCADE,
                                  related_name="%(class)s")
    nome = models.CharField("Nome Documento", max_length=50)
    documento = models.FileField("Documento", upload_to='home/link_documento/%Y/%m/')

    def __str__(self) -> str:
        return self.nome


class SiteSetup(models.Model):
    class Meta:
        verbose_name = "Site Setup"
        verbose_name_plural = "Site Setup"

    help_text_favicon = "A imagem será redimensionada para 32x32 px"
    help_text_logo = "A imagem será redimensionada proporcionalmente para 100 px de altura"

    favicon = models.ImageField("Favicon", upload_to='home/favicon/%Y/%m/', blank=True,
                                null=True, help_text=help_text_favicon)
    logo_cabecalho = models.ImageField("Logo", upload_to='home/logo/%Y/%m/',
                                       blank=True, null=True, help_text=help_text_logo)
    texto_rodape = models.TextField("Texto do Rodapé", blank=True, null=True)
    primeiro_dia_mes = models.DateField("Primeiro Dia do Mês", default='2000-01-01',  # type:ignore
                                        auto_now=False, auto_now_add=False)
    primeiro_dia_util_mes = models.DateField("Primeiro Dia Util do Mês", default='2000-01-01',  # type:ignore
                                             auto_now=False, auto_now_add=False)
    ultimo_dia_mes = models.DateField("Ultimo Dia do Mês", default='2000-01-01',  # type:ignore
                                      auto_now=False, auto_now_add=False)
    primeiro_dia_util_proximo_mes = models.DateField("Primeiro Dia Util do Proximo Mês",
                                                     default='2000-01-01',  # type:ignore
                                                     auto_now=False, auto_now_add=False)
    meta_mes = models.DecimalField("Meta do Mês", default=0.00, max_digits=15, decimal_places=2)  # type:ignore
    dias_uteis_mes = models.DecimalField("Dias Uteis Considerar", default=0.00,  # type:ignore
                                         max_digits=5, decimal_places=2)
    dias_uteis_mes_reais = models.DecimalField("Dias Uteis Reais", default=0.00,  # type:ignore
                                               max_digits=5, decimal_places=2)
    meta_diaria = models.DecimalField("Meta Diaria", default=0.00, max_digits=15, decimal_places=2)  # type:ignore
    meta_diaria_toneladas_produzidas = models.DecimalField("Meta Diaria Toneladas Produzidas", max_digits=15,
                                                           decimal_places=4, default=0.00)  # type:ignore
    despesa_administrativa_fixa = models.DecimalField("Despesa Administrativa Fixa %", default=0.00,  # type:ignore
                                                      max_digits=5, decimal_places=2)
    rentabilidade_verde = models.DecimalField("Rentabilidade Verde %", default=0.00,   # type:ignore
                                              max_digits=5, decimal_places=2)
    rentabilidade_amarela = models.DecimalField("Rentabilidade Amarela %", default=0.00,  # type:ignore
                                                max_digits=5, decimal_places=2)
    rentabilidade_vermelha = models.DecimalField("Rentabilidade Vermelha %", default=0.00,  # type:ignore
                                                 max_digits=5, decimal_places=2)
    atualizacoes_ano = models.IntegerField("Ano", default=2000)
    atualizacoes_ano_inicio = models.IntegerField("Ano Inicio", default=2000)
    atualizacoes_ano_fim = models.IntegerField("Ano Fim", default=2001)
    atualizacoes_data_ano_inicio = models.DateField("Data Ano Inicio", default='2000-01-01',  # type:ignore
                                                    auto_now=False, auto_now_add=False)
    atualizacoes_data_ano_fim = models.DateField("Data Ano Fim", default='2000-12-31',  # type:ignore
                                                 auto_now=False, auto_now_add=False)
    atualizacoes_mes = models.IntegerField("Mês", default=1)
    atualizacoes_data_mes_inicio = models.DateField("Data Mês Inicio", default='2000-01-01',  # type:ignore
                                                    auto_now=False, auto_now_add=False)
    atualizacoes_data_mes_fim = models.DateField("Data Mês Fim", default='2000-01-31',  # type:ignore
                                                 auto_now=False, auto_now_add=False)
    medida_volume_padrao_x = models.DecimalField("Medida Volume Padrão X (m)", max_digits=5, decimal_places=2,
                                                 default=0)  # type:ignore
    medida_volume_padrao_y = models.DecimalField("Medida Volume Padrão Y (m)", max_digits=5, decimal_places=2,
                                                 default=0)  # type:ignore
    medida_volume_padrao_z = models.DecimalField("Medida Volume Padrão Z (m)", max_digits=5, decimal_places=2,
                                                 default=0)  # type:ignore
    aliquota_pis_cofins = models.DecimalField("Aliquota PIS / Cofins %", default=0.00,  # type:ignore
                                              max_digits=5, decimal_places=2)
    aliquota_icms_simples = models.DecimalField("Aliquota ICMS Simples %", default=0.00,  # type:ignore
                                                max_digits=5, decimal_places=2)
    email_envio = models.CharField("e-mail Envio Padrão", max_length=255, null=True, blank=True)
    senha_email_envio = models.CharField("Senha e-mail Envio Padrão", max_length=255, null=True, blank=True)

    def get_email_connection(self) -> tuple:
        """Retorna tupla com a conexão de email com usuario e senha e o email de envio"""
        conexao = get_connection(username=self.email_envio, password=self.senha_email_envio)
        return conexao, self.email_envio

    @property
    def _despesa_administrativa_fixa(self):
        return 'Incluir no cadastro de jobs'

    _despesa_administrativa_fixa.fget.short_description = 'Despesa Administrativa Fixa'  # type:ignore

    @property
    def primeiro_dia_mes_as_ddmmyyyy(self):
        return converter_data_django_para_str_ddmmyyyy(self.primeiro_dia_mes)

    @property
    def primeiro_dia_util_mes_as_ddmmyyyy(self):
        return converter_data_django_para_str_ddmmyyyy(self.primeiro_dia_util_mes)

    @property
    def ultimo_dia_mes_as_ddmmyyyy(self):
        return converter_data_django_para_str_ddmmyyyy(self.ultimo_dia_mes)

    @property
    def primeiro_dia_util_proximo_mes_as_ddmmyyyy(self):
        return converter_data_django_para_str_ddmmyyyy(self.primeiro_dia_util_proximo_mes)

    @property
    def atualizacoes_data_ano_inicio_as_ddmmyyyy(self):
        return converter_data_django_para_str_ddmmyyyy(self.atualizacoes_data_ano_inicio)

    @property
    def atualizacoes_data_ano_fim_as_ddmmyyyy(self):
        return converter_data_django_para_str_ddmmyyyy(self.atualizacoes_data_ano_fim)

    @property
    def atualizacoes_data_mes_inicio_as_ddmmyyyy(self):
        return converter_data_django_para_str_ddmmyyyy(self.atualizacoes_data_mes_inicio)

    @property
    def atualizacoes_data_mes_fim_as_ddmmyyyy(self):
        return converter_data_django_para_str_ddmmyyyy(self.atualizacoes_data_mes_fim)

    @property
    def meta_mes_as_float(self):
        return float(self.meta_mes)

    @property
    def dias_uteis_mes_as_float(self):
        return float(self.dias_uteis_mes)

    @property
    def dias_uteis_mes_reais_as_float(self):
        return float(self.dias_uteis_mes_reais)

    @property
    def meta_diaria_as_float(self):
        return float(self.meta_diaria)

    @property
    def meta_diaria_real_as_float(self):
        if self.dias_uteis_mes_reais == 0:
            return float(0)
        return float(self.meta_mes / self.dias_uteis_mes_reais)

    @property
    def despesa_administrativa_fixa_as_float(self):
        return float(self.despesa_administrativa_fixa)

    @property
    def rentabilidade_verde_as_float(self):
        return float(self.rentabilidade_verde)

    @property
    def rentabilidade_amarela_as_float(self):
        return float(self.rentabilidade_amarela)

    @property
    def rentabilidade_vermelha_as_float(self):
        return float(self.rentabilidade_vermelha)

    @property
    def aliquota_pis_cofins_as_float(self):
        return float(self.aliquota_pis_cofins)

    @property
    def aliquota_icms_simples_as_float(self):
        return float(self.aliquota_icms_simples)

    def clean(self) -> None:
        """Calcula valor de meta diaria corretamente"""
        if self.dias_uteis_mes == 0:
            self.meta_diaria = 0
        else:
            self.meta_diaria = self.meta_mes / self.dias_uteis_mes
        return super().clean()

    def save(self, *args, **kwargs) -> None:
        """Redimensiona imagens de acordo com o campo.

        Se alguma medida de volume padrão for alterado, todos produtos de tamanho padrão são alterados."""
        favicon_anterior = self.favicon.name
        logo_cabecalho_anterior = self.logo_cabecalho.name

        medida_volume_padrao_mudou = campo_django_mudou(SiteSetup, self,
                                                        medida_volume_padrao_x=self.medida_volume_padrao_x,
                                                        medida_volume_padrao_y=self.medida_volume_padrao_y,
                                                        medida_volume_padrao_z=self.medida_volume_padrao_z)

        super_save = super().save(*args, **kwargs)

        if self.favicon and self.favicon.name != favicon_anterior:
            largura = 32
            altura = 32
            redimensionar_imagem(self.favicon, largura, altura)

        if self.logo_cabecalho and self.logo_cabecalho.name != logo_cabecalho_anterior:
            largura = None
            altura = 100
            redimensionar_imagem(self.logo_cabecalho, largura, altura)

        if medida_volume_padrao_mudou:
            produtos_volume_padrao = Produtos.objects.filter(medida_volume_padrao=True)
            for produto in produtos_volume_padrao:
                produto.medida_volume_x = self.medida_volume_padrao_x
                produto.medida_volume_y = self.medida_volume_padrao_y
                produto.medida_volume_z = self.medida_volume_padrao_z
                produto.full_clean()
                produto.save()

        return super_save

    def __str__(self) -> str:
        return "Site Setup"


class AssistentesTecnicos(models.Model):
    class Meta:
        verbose_name = 'Assistente Tecnico'
        verbose_name_plural = 'Assistentes Tecnicos'
        constraints = [
            models.UniqueConstraint(
                fields=['nome',],
                name='assistente_unique_nome',
                violation_error_message="Nome é campo unico"
            ),
        ]

    status_assitentes = status_ativo_inativo

    nome = models.CharField("Nome", max_length=30)
    status = models.CharField("Status", max_length=30, choices=status_assitentes, default='ativo')  # type:ignore

    def __str__(self) -> str:
        return self.nome


class AssistentesTecnicosAgenda(models.Model):
    class Meta:
        verbose_name = 'Agenda VEC'
        verbose_name_plural = 'Agenda VEC'
        ordering = '-data',
        constraints = [
            models.UniqueConstraint(
                fields=['data', 'assistente_tecnico',],
                name='agenda_unique_data_assistente',
                violation_error_message="Assistente Tecnico e Data são unicos dentro da agenda"
            ),
        ]

    data = models.DateField("Data", auto_now=False, auto_now_add=False)
    assistente_tecnico = models.ForeignKey(AssistentesTecnicos, verbose_name="Assistente Tecnico",
                                           on_delete=models.PROTECT, related_name="%(class)s")
    agenda = models.CharField("Agenda", max_length=50)

    @property
    def data_as_ddmmyyyy(self):
        return converter_data_django_para_str_ddmmyyyy(self.data)

    data_as_ddmmyyyy.fget.short_description = 'Data'  # type:ignore

    @property
    def data_dia_semana(self):
        return converter_data_django_para_dia_semana(self.data)

    data_dia_semana.fget.short_description = 'Dia da Semana'  # type:ignore

    def __str__(self) -> str:
        return f'{self.data_as_ddmmyyyy} - {self.assistente_tecnico}'


class Jobs(models.Model):
    class Meta:
        verbose_name = 'Job'
        verbose_name_plural = 'Jobs'
        constraints = [
            models.UniqueConstraint(
                fields=['descricao',],
                name='jobs_unique_descricao',
                violation_error_message="Descrição é unica em Jobs"
            ),
            models.UniqueConstraint(
                fields=['sigla',],
                name='jobs_unique_sigla',
                violation_error_message="Sigla é unica em Jobs"
            ),
        ]

    status_jobs = status_ativo_inativo

    descricao = models.CharField("Descrição", max_length=30)
    sigla = models.CharField("Sigla", max_length=3)
    razao_social = models.CharField("Razão Social", max_length=100, null=True, blank=True)
    cnpj = models.CharField("CNPJ", max_length=20, null=True, blank=True)
    chave_migracao = models.IntegerField("Chave Migração", null=True, blank=True)
    status = models.CharField("Status", max_length=30, choices=status_jobs, default='ativo')  # type:ignore
    despesa_administrativa_fixa = models.DecimalField("Despesa Administrativa Fixa %", default=0.00,  # type:ignore
                                                      max_digits=5, decimal_places=2)
    proporcao_meta = models.DecimalField("Proporção Meta %", default=0.00,  # type:ignore
                                         max_digits=13, decimal_places=10, help_text='da meta definida em site setup')

    def __str__(self) -> str:
        return self.descricao

    @property
    def meta(self):
        site_setup = SiteSetup.objects.first()
        if not site_setup:
            return 0
        meta_total = site_setup.meta_mes
        return round(meta_total * self.proporcao_meta / 100, 2)

    meta.fget.short_description = 'Meta'  # type:ignore

    @property
    def despesa_administrativa_fixa_as_float(self):
        return float(self.despesa_administrativa_fixa)


class Paises(models.Model):
    class Meta:
        verbose_name = 'País'
        verbose_name_plural = 'Países'
        constraints = [
            models.UniqueConstraint(
                fields=['nome',],
                name='paises_unique_nome',
                violation_error_message="Nome é unico em Países"
            ),
            models.UniqueConstraint(
                fields=['chave_analysis',],
                name='paises_unique_chave_analysis',
                violation_error_message="Chave Analysis é unico em Países"
            ),
        ]

    chave_analysis = models.IntegerField("ID Analysis")
    nome = models.CharField("Nome", max_length=30)
    chave_migracao = models.IntegerField("Chave Migração", null=True, blank=True)

    def __str__(self) -> str:
        return self.nome


class Regioes(models.Model):
    class Meta:
        verbose_name = 'Região'
        verbose_name_plural = 'Regiões'
        constraints = [
            models.UniqueConstraint(
                fields=['chave_analysis',],
                name='regioes_unique_chave_analysis',
                violation_error_message="Chave Analysis é unico em Regiões"
            ),
            models.UniqueConstraint(
                fields=['nome',],
                name='regioes_unique_nome',
                violation_error_message="Nome é unico em Regiões"
            ),
        ]

    chave_analysis = models.IntegerField("ID Analysis")
    nome = models.CharField("Nome", max_length=30)

    def __str__(self) -> str:
        return self.nome


class Estados(models.Model):
    class Meta:
        verbose_name = 'Estado'
        verbose_name_plural = 'Estados'
        ordering = 'uf',
        constraints = [
            models.UniqueConstraint(
                fields=['uf',],
                name='estados_unique_uf',
                violation_error_message="UF é unico em Estados"
            ),
            models.UniqueConstraint(
                fields=['chave_analysis',],
                name='estados_unique_chave_analysis',
                violation_error_message="Chave Analysis é unico em Estados"
            ),
            models.UniqueConstraint(
                fields=['sigla',],
                name='estados_unique_sigla',
                violation_error_message="Sigla é unico em Estados"
            ),
        ]

    chave_analysis = models.IntegerField("ID Analysis")
    uf = models.CharField("UF", max_length=30)
    sigla = models.CharField("Sigla", max_length=2)
    regiao = models.ForeignKey(Regioes, verbose_name="Região", on_delete=models.PROTECT, related_name="%(class)s")
    chave_migracao = models.IntegerField("Chave Migração", null=True, blank=True)

    def __str__(self) -> str:
        return self.uf


class EstadosIcms(models.Model):
    class Meta:
        verbose_name = 'Estado ICMS'
        verbose_name_plural = 'Estados ICMS'
        ordering = 'uf_origem__sigla', 'uf_destino__sigla',
        constraints = [
            models.UniqueConstraint(
                fields=['uf_origem', 'uf_destino',],
                name='estadosicms_unique_uf',
                violation_error_message="UF Origem e Destino são unicos em Estados ICMS"
            ),
        ]

    uf_origem = models.ForeignKey(Estados, verbose_name="UF Origem", on_delete=models.CASCADE,
                                  related_name="%(class)s_uf_origem")
    uf_destino = models.ForeignKey(Estados, verbose_name="UF Destino", on_delete=models.CASCADE,
                                   related_name="%(class)s_uf_destino")
    icms = models.DecimalField("ICMS %", max_digits=5, decimal_places=2, default=0)  # type: ignore
    icms_frete = models.DecimalField("ICMS Frete %", max_digits=5, decimal_places=2, default=0)  # type: ignore

    def __str__(self) -> str:
        return f'{self.uf_origem.sigla}-{self.uf_destino.sigla}'


class Cidades(models.Model):
    class Meta:
        verbose_name = 'Cidade'
        verbose_name_plural = 'Cidades'
        constraints = [
            models.UniqueConstraint(
                fields=['chave_analysis',],
                name='cidades_unique_chave_analysis',
                violation_error_message="Chave Analysis é unico em Cidades"
            ),
        ]

    chave_analysis = models.IntegerField("ID Analysis")
    estado = models.ForeignKey(Estados, verbose_name="Estado", on_delete=models.PROTECT, related_name="%(class)s")
    nome = models.CharField("Nome", max_length=70)
    chave_migracao = models.IntegerField("Chave Migração", null=True, blank=True)

    @property
    def estado_sigla(self):
        return self.estado.sigla

    estado_sigla.fget.short_description = 'UF'  # type:ignore

    def __str__(self) -> str:
        return f'{self.nome} - {self.estado.sigla}'


class Bancos(models.Model):
    class Meta:
        verbose_name = 'Banco'
        verbose_name_plural = 'Bancos'
        constraints = [
            models.UniqueConstraint(
                fields=['nome',],
                name='bancos_unique_nome',
                violation_error_message="Nome é unico em Banco"
            ),
        ]

    nome = models.CharField("Nome", max_length=50)

    def __str__(self) -> str:
        return self.nome


class Atualizacoes(models.Model):
    class Meta:
        verbose_name = 'Atualização'
        verbose_name_plural = 'Atualizações'
        constraints = [
            models.UniqueConstraint(
                fields=['descricao',],
                name='atualizacoes_unique_descricao',
                violation_error_message="Descrição é campo unico"
            ),
        ]

    descricao = models.CharField("Descrição", max_length=100)
    app = models.CharField("App", max_length=100)
    arquivo = models.CharField("Arquivo", max_length=100)
    nome_funcao = models.CharField("Nome Função", max_length=200)
    gera_arquivo = models.BooleanField("Gera Arquivo?", default=False)
    observacoes = models.CharField("Observações", max_length=300, blank=True, null=True)

    def __str__(self) -> str:
        return self.descricao


class ProdutosModelosTags(models.Model):
    class Meta:
        verbose_name = 'Produtos Modelos Tag'
        verbose_name_plural = 'Produtos Modelos Tags'
        ordering = 'descricao',
        constraints = [
            models.UniqueConstraint(
                fields=['descricao',],
                name='tags_unique_descricao',
                violation_error_message="Descrição é campo unico"
            ),
        ]

    descricao = models.CharField("Descrição", max_length=100)
    slug = models.SlugField("Slug", blank=True, null=True)

    def save(self, *args, **kwargs) -> None:
        """Transforma descrição em slug valido para campo slug."""
        if not self.slug == slugify(self.descricao):
            self.slug = slugify(self.descricao)

        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.descricao


class ProdutosModelos(BaseLogModel):
    class Meta:
        verbose_name = 'Produtos Modelo'
        verbose_name_plural = 'Produtos Modelos'
        constraints = [
            models.UniqueConstraint(
                fields=['descricao',],
                name='modelos_unique_descricao',
                violation_error_message="Descrição é campo unico"
            ),
        ]

    help_text_imagem = "A imagem será redimensionada proporcionalmente para 300 px de largura"

    descricao = models.CharField("Descrição", max_length=100)
    imagem = models.ImageField("Imagem Principal", upload_to='home/produtos_modelos/%Y/%m/', blank=True, null=True,
                               help_text=help_text_imagem)
    tags = models.ManyToManyField(ProdutosModelosTags, verbose_name="Tags", related_name="%(class)s", blank=True,
                                  default='')
    slug = models.SlugField("Slug", blank=True, null=True)
    url_site = models.CharField("URL do Site", max_length=2048, blank=True, null=True)

    def save(self, *args, **kwargs) -> None:
        """Transforma descrição em slug valido para campo slug.

        Redimensiona imagem com largura maxima correta."""
        if not self.slug == slugify(self.descricao):
            self.slug = slugify(self.descricao)

        imagem_anterior = self.imagem.name

        super_save = super().save(*args, **kwargs)

        if self.imagem and self.imagem.name != imagem_anterior:
            largura = 300
            altura = None
            redimensionar_imagem(self.imagem, largura, altura)

        return super_save

    def __str__(self) -> str:
        return self.descricao


class ProdutosModelosTopicos(BaseLogModel):
    class Meta:
        verbose_name = 'Produtos Modelos Topico'
        verbose_name_plural = 'Produtos Modelos Topicos'
        ordering = 'ordem',

    modelo = models.ForeignKey(ProdutosModelos, verbose_name="Modelo", on_delete=models.PROTECT,
                               related_name="%(class)s")
    titulo = models.CharField("Titulo", max_length=100)
    conteudo = models.TextField("Conteudo")
    ordem = models.IntegerField("Ordem", default=10)

    def save(self, *args, **kwargs) -> None:
        """Novos produto modelo topico sempre serão salvos com a maior ordem do modelo + 10"""
        if not self.pk:
            modelo = ProdutosModelosTopicos.objects.filter(modelo=self.modelo)
            ultima_ordem = modelo.aggregate(Max('ordem'))['ordem__max']
            if ultima_ordem:
                self.ordem = ultima_ordem + 10
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.titulo


class Unidades(models.Model):
    class Meta:
        verbose_name = 'Unidade'
        verbose_name_plural = 'Unidades'
        constraints = [
            models.UniqueConstraint(
                fields=['chave_analysis',],
                name='unidades_unique_chave_analysis',
                violation_error_message="Chave Analysis é unico em Unidades"
            ),
            models.UniqueConstraint(
                fields=['unidade',],
                name='unidades_unique_unidade',
                violation_error_message="Unidade é unico em Unidades"
            ),
        ]

    chave_analysis = models.IntegerField("ID Analysis")
    unidade = models.CharField("Unidade", max_length=6)
    descricao = models.CharField("Descrição", max_length=20)

    def __str__(self) -> str:
        return f'{self.descricao}'


class ProdutosTipos(models.Model):
    class Meta:
        verbose_name = 'Tipo de Produto'
        verbose_name_plural = 'Tipos de Produto'
        constraints = [
            models.UniqueConstraint(
                fields=['chave_analysis',],
                name='produtos_tipos_unique_chave_analysis',
                violation_error_message="Chave Analysis é unico em Produtos Tipos"
            ),
            models.UniqueConstraint(
                fields=['descricao',],
                name='produtos_tipos_unique_descricao',
                violation_error_message="Unidade é unico em Produtos Tipos"
            ),
        ]

    chave_analysis = models.IntegerField("ID Analysis")
    descricao = models.CharField("Descrição", max_length=20)

    def __str__(self) -> str:
        return f'{self.descricao}'


class ProdutosFamilias(models.Model):
    class Meta:
        verbose_name = 'Familia de Produto'
        verbose_name_plural = 'Familias de Produto'
        constraints = [
            models.UniqueConstraint(
                fields=['chave_analysis',],
                name='produtos_familias_unique_chave_analysis',
                violation_error_message="Chave Analysis é unico em Produtos Familias"
            ),
            models.UniqueConstraint(
                fields=['descricao',],
                name='produtos_familias_unique_descricao',
                violation_error_message="Descrição é unico em Produtos Familias"
            ),
        ]

    chave_analysis = models.IntegerField("ID Analysis")
    descricao = models.CharField("Descrição", max_length=50)
    job = models.ForeignKey(Jobs, verbose_name="Job", on_delete=models.PROTECT,
                            related_name="%(class)s", null=True, blank=True)
    proporcao_meta_job = models.DecimalField("Proporção Meta Job %", default=0.00,  # type:ignore
                                             max_digits=13, decimal_places=10)

    def __str__(self) -> str:
        return f'{self.descricao}'


class Produtos(BaseLogModel):
    class Meta:
        verbose_name = 'Produto'
        verbose_name_plural = 'Produtos'
        ordering = 'nome',
        constraints = [
            models.UniqueConstraint(
                fields=['chave_analysis',],
                name='produtos_unique_chave_analysis',
                violation_error_message="Chave Analysis é campo unico"
            ),
            models.UniqueConstraint(
                fields=['nome',],
                name='produtos_unique_nome',
                violation_error_message="Nome é campo unico"
            ),
            models.CheckConstraint(
                check=Q(multiplicidade__gte=0),
                name='produtos_check_multiplicidade',
                violation_error_message="Multiplicidade precisa ser maior ou igual a 0"
            ),
            models.CheckConstraint(
                check=Q(medida_embalagem_x__gte=0),
                name='produtos_check_medida_embalagem_x',
                violation_error_message="Medida Embalagem X precisa ser maior ou igual a 0"
            ),
            models.CheckConstraint(
                check=Q(medida_embalagem_y__gte=0),
                name='produtos_check_medida_embalagem_y',
                violation_error_message="Medida Embalagem Y precisa ser maior ou igual a 0"
            ),
            models.CheckConstraint(
                check=Q(quantidade_volume__gte=0),
                name='produtos_check_quantidade_volume',
                violation_error_message="Quantidade por Volume precisa ser maior ou igual a 0"
            ),
            models.CheckConstraint(
                check=Q(medida_volume_x__gte=0),
                name='produtos_check_medida_volume_x',
                violation_error_message="Medida Volume X precisa ser maior ou igual a 0"
            ),
            models.CheckConstraint(
                check=Q(medida_volume_y__gte=0),
                name='produtos_check_medida_volume_y',
                violation_error_message="Medida Volume Y precisa ser maior ou igual a 0"
            ),
            models.CheckConstraint(
                check=Q(medida_volume_z__gte=0),
                name='produtos_check_medida_volume_z',
                violation_error_message="Medida Volume Z precisa ser maior ou igual a 0"
            ),
            models.CheckConstraint(
                check=Q(m3_volume__gte=0),
                name='produtos_check_m3_volume',
                violation_error_message="m³ do Volume precisa ser maior ou igual a 0"
            ),
            models.CheckConstraint(
                check=Q(aditivo_percentual__gte=0),
                name='produtos_check_aditivo_percentual_0',
                violation_error_message="Aditivo Percentual precisa ser maior ou igual a 0"
            ),
            models.CheckConstraint(
                check=Q(aditivo_percentual__lte=100),
                name='produtos_check_aditivo_percentual_100',
                violation_error_message="Aditivo Percentual precisa ser menor ou igual a 100"
            ),
            models.CheckConstraint(
                check=Q(prioridade__gte=0),
                name='produtos_check_prioridade',
                violation_error_message="Prioridade precisa ser maior ou igual a 0"
            ),
            models.CheckConstraint(
                check=Q(estoque_maximo__gte=0),
                name='produtos_check_estoque_maximo',
                violation_error_message="Estoque Maximo precisa ser maior ou igual a 0"
            ),
            models.CheckConstraint(
                check=Q(estoque_baixo_percentual__gte=0),
                name='produtos_check_estoque_baixo_percentual_0',
                violation_error_message="Estoque Baixo Percentual precisa ser maior ou igual a 0"
            ),
            models.CheckConstraint(
                check=Q(estoque_baixo_percentual__lte=100),
                name='produtos_check_estoque_baixo_percentual_100',
                violation_error_message="Estoque Baixo Percentual precisa ser menor ou igual a 100"
            ),
            models.CheckConstraint(
                check=Q(estoque_critico_percentual__gte=0),
                name='produtos_check_estoque_critico_percentual_0',
                violation_error_message="Estoque Critico Percentual precisa ser maior ou igual a 0"
            ),
            models.CheckConstraint(
                check=Q(estoque_critico_percentual__lte=100),
                name='produtos_check_estoque_critico_percentual_100',
                violation_error_message="Estoque Critico Percentual precisa ser menor ou igual a 100"
            ),
        ]

    tipos_embalagem = {
        # se incluir um novo tipo, verificar arredondamento do calculo de volumes
        'PLASTICO': 'Plastico',
        'RAFIA': 'Rafia',
        'OUTROS': 'Outros',
    }

    status_produtos = status_ativo_inativo

    help_text_medida_volume_padrao = "Ao marcar esse campo será preenchido as medidas do volume de acordo com o definido em Site Setup"

    chave_analysis = models.IntegerField("ID Analysis")
    modelo = models.ForeignKey(ProdutosModelos, verbose_name="Modelo", on_delete=models.PROTECT,
                               related_name="%(class)s", null=True, blank=True)
    unidade = models.ForeignKey(Unidades, verbose_name="Unidade", on_delete=models.PROTECT, related_name="%(class)s")
    nome = models.CharField("Nome", max_length=70)
    descricao = models.CharField("Descrição", max_length=100)
    multiplicidade = models.DecimalField("Multiplicidade", max_digits=8, decimal_places=4, default=0)  # type:ignore
    tipo_embalagem = models.CharField("Tipo Embalagem", max_length=20, null=True, blank=True,
                                      choices=tipos_embalagem)  # type:ignore
    medida_embalagem_x = models.DecimalField("Medida Embalagem X (m)", max_digits=5, decimal_places=2,
                                             default=0)  # type:ignore
    medida_embalagem_y = models.DecimalField("Medida Embalagem Y (m)", max_digits=5, decimal_places=2,
                                             default=0)  # type:ignore
    quantidade_volume = models.DecimalField("Quantidade Por Volume", max_digits=10, decimal_places=4,
                                            default=0)  # type:ignore
    medida_volume_padrao = models.BooleanField("Medida Volume Padrão", default=False,
                                               help_text=help_text_medida_volume_padrao)
    medida_volume_x = models.DecimalField("Medida Volume X (m)", max_digits=5, decimal_places=2,
                                          default=0)  # type:ignore
    medida_volume_y = models.DecimalField("Medida Volume Y (m)", max_digits=5, decimal_places=2,
                                          default=0)  # type:ignore
    medida_volume_z = models.DecimalField("Medida Volume Z (m)", max_digits=5, decimal_places=2,
                                          default=0)  # type:ignore
    m3_volume = models.DecimalField("m³ do Volume", max_digits=7, decimal_places=4, default=0)  # type:ignore
    peso_liquido = models.DecimalField("Peso Liquido (kg)", max_digits=8, decimal_places=4, default=0)  # type:ignore
    peso_bruto = models.DecimalField("Peso Bruto (kg)", max_digits=8, decimal_places=4, default=0)  # type:ignore
    ean13 = models.CharField("Codigo de Barras EAN13", max_length=13, null=True, blank=True)
    status = models.CharField("Status", max_length=10, default='ativo', choices=status_produtos)  # type:ignore
    aditivo_percentual = models.DecimalField("% Aditivo (cor)", max_digits=5, decimal_places=2,
                                             default=0)  # type:ignore
    prioridade = models.DecimalField("Prioridade", max_digits=4, decimal_places=0, default=0)  # type:ignore
    tipo = models.ForeignKey(ProdutosTipos, verbose_name="Tipo", on_delete=models.PROTECT, related_name="%(class)s")
    familia = models.ForeignKey(ProdutosFamilias, verbose_name="Familia", on_delete=models.PROTECT,
                                related_name="%(class)s", null=True, blank=True)
    estoque_maximo = models.DecimalField("Estoque Maximo", max_digits=15, decimal_places=4, default=0,  # type:ignore
                                         help_text="Substitui o padrão da demanda mediana no Dashboard PCP")
    estoque_baixo_percentual = models.DecimalField("Estoque Baixo %", max_digits=5, decimal_places=2, default=0,  # type:ignore
                                                   help_text="Substitui o padrão de 50% da demanda mediana no Dashboard PCP")
    estoque_critico_percentual = models.DecimalField("Estoque Critico %", max_digits=5, decimal_places=2, default=0,  # type:ignore
                                                     help_text="Substitui o padrão de 10% da demanda mediana no Dashboard PCP")
    observacoes_estoque = models.CharField("Observações Estoque", max_length=100, null=True, blank=True)
    chave_migracao = models.IntegerField("Chave Migração", null=True, blank=True)

    @property
    def estoque_disponivel_real(self):
        """Retorna a quantidade em estoque que não esta reprovada ou nas posições de expedição / picking produção.

        Retorno:
        --------
        :float: com a quantidade disponivel em estoque do produto."""
        ProdutosPallets = apps.get_model('estoque', 'ProdutosPallets')
        Enderecos = apps.get_model('estoque', 'Enderecos')

        expedicao = Enderecos.get_endereco_expedicao()  # type:ignore
        picking_producao = Enderecos.get_endereco_picking_producao()  # type:ignore

        pallets_produto = ProdutosPallets.objects.filter(aprovado=True, produto=self).exclude(
            pallet__endereco__in=(expedicao, picking_producao)
        )
        estoque_produto = pallets_produto.aggregate(Sum('quantidade'))['quantidade__sum']
        return estoque_produto if estoque_produto else 0

    @property
    def estoque_disponivel(self):
        """Retorna a quantidade em estoque que não esta reprovada.

        Retorno:
        --------
        :float: com a quantidade disponivel em estoque do produto."""
        ProdutosPallets = apps.get_model('estoque', 'ProdutosPallets')

        pallets_produto = ProdutosPallets.objects.filter(aprovado=True, produto=self)
        estoque_produto = pallets_produto.aggregate(Sum('quantidade'))['quantidade__sum']
        return estoque_produto if estoque_produto else 0

    @property
    def estoque_total(self):
        """Retorna a quantidade total em estoque.

        Retorno:
        --------
        :float: com a quantidade total em estoque do produto."""
        ProdutosPallets = apps.get_model('estoque', 'ProdutosPallets')

        pallets_produto = ProdutosPallets.objects.filter(produto=self)
        estoque_produto = pallets_produto.aggregate(Sum('quantidade'))['quantidade__sum']
        return estoque_produto if estoque_produto else 0

    @classmethod
    def filter_ativos(cls):
        return cls.objects.filter(status='ativo')

    def save(self, *args, **kwargs) -> None:
        """Produtos com medida volume padrão terão medidas preenchias automaticamente de acordo com Site Setup.

        m³ do volume é calculado com a multiplicação das medidas x, y e z do volume."""
        if self.medida_volume_padrao:
            site_setup = SiteSetup.objects.first()
            if site_setup:
                self.medida_volume_x = site_setup.medida_volume_padrao_x
                self.medida_volume_y = site_setup.medida_volume_padrao_y
                self.medida_volume_z = site_setup.medida_volume_padrao_z

        self.m3_volume = self.medida_volume_x * self.medida_volume_y * self.medida_volume_z

        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.nome


class CanaisVendas(models.Model):
    class Meta:
        verbose_name = 'Canal de Vendas'
        verbose_name_plural = 'Canais de Vendas'
        constraints = [
            models.UniqueConstraint(
                fields=['chave_analysis',],
                name='canais_vendas_unique_chave_analysis',
                violation_error_message="Chave Analysis é unico em Canais de Vendas"
            ),
            models.UniqueConstraint(
                fields=['descricao',],
                name='canais_vendas_unique_descricao',
                violation_error_message="Descrição é unico em Canais de Vendas"
            ),
        ]

    chave_analysis = models.IntegerField("ID Analysis")
    descricao = models.CharField("Descrição", max_length=30)

    def __str__(self) -> str:
        return self.descricao


class Vendedores(models.Model):
    class Meta:
        verbose_name = 'Vendedor'
        verbose_name_plural = 'Vendedores'
        ordering = 'nome',
        constraints = [
            models.UniqueConstraint(
                fields=['chave_analysis',],
                name='vendedores_unique_chave_analysis',
                violation_error_message="Chave Analysis é unico em Vendedores"
            ),
            models.UniqueConstraint(
                fields=['nome',],
                name='vendedores_unique_nome',
                violation_error_message="Nome é unico em Vendedores"
            ),
        ]

    status_vendedores = status_ativo_inativo

    chave_analysis = models.IntegerField("ID Analysis")
    nome = models.CharField("Nome", max_length=30)
    canal_venda = models.ForeignKey(CanaisVendas, verbose_name="Canal de Venda", on_delete=models.PROTECT,
                                    related_name="%(class)s")
    responsavel = models.ForeignKey('rh.Funcionarios', verbose_name="Responsavel", on_delete=models.PROTECT,
                                    related_name="%(class)s", null=True, blank=True)
    meta_mes = models.DecimalField("Meta do Mês", default=0.00, max_digits=15, decimal_places=2)  # type:ignore
    considerar_total = models.BooleanField("Considerar Valores no Total", default=False)
    status = models.CharField("Status", max_length=10, choices=status_vendedores, default='ativo')  # type:ignore

    @classmethod
    def filter_ativos(cls):
        return cls.objects.filter(status='ativo')

    def carteira_parametros(self):
        """Retorna os parametros de carteiras e carteiras que não são carteiras para relatorios de vendas.

        Retorno:
        --------
        :dict: com os parametros a serem usados nos relatorios de vendas em kwargs"""
        if self.nome == 'PAREDE DE CONCRETO':
            return {'carteira_parede_de_concreto': True}
        if self.nome == 'PREMOLDADO / POSTE':
            return {'carteira_premoldado_poste': True}
        if self.nome == 'zFLUXUS':
            return {'job': 25}
        return {'carteira': self}

    @property
    def carteira_parametros_formulario(self):
        """Retorna os parametros de carteiras e carteiras que não são carteiras para relatorios de vendas.

        Retorno:
        --------
        :str: com os parametros a serem usados nos relatorios de vendas em formularios na url"""
        if self.nome == 'PAREDE DE CONCRETO':
            return 'carteira_parede_de_concreto=on'
        if self.nome == 'PREMOLDADO / POSTE':
            return 'carteira_premoldado_poste=on'
        if self.nome == 'zFLUXUS':
            return 'job=25'
        return f'carteira={self.chave_analysis}'

    def save(self, *args, **kwargs) -> None:
        """Vendedores inativos terão regiões removidas.

        Atualiza valores do mes atual de meta e real do indicador de metas carteiras do vendedor."""
        if self.pk and self.status == 'inativo':
            regioes = self.vendedoresregioes.all()  # type:ignore
            if regioes:
                regioes.delete()

        super().save(*args, **kwargs)

        if self.pk:
            MetasCarteiras = apps.get_model('dashboards', 'MetasCarteiras')
            MetasCarteiras.atualizar_metas_carteiras_valores(self)  # type:ignore

    def __str__(self) -> str:
        return f'{self.nome}'


class VendedoresRegioes(models.Model):
    class Meta:
        verbose_name = 'Vendedor Região'
        verbose_name_plural = 'Vendedor Regiões'
        constraints = [
            models.UniqueConstraint(
                fields=['vendedor', 'regiao'],
                name='vendedores_regiao_unique',
                violation_error_message="Vendedor e Região são unicos em Vendedores Regiões"
            ),
        ]

    vendedor = models.ForeignKey(Vendedores, verbose_name="Vendedor", on_delete=models.CASCADE,
                                 related_name="%(class)s")
    regiao = models.ForeignKey(Regioes, verbose_name="Região", on_delete=models.CASCADE, related_name="%(class)s")

    def __str__(self) -> str:
        return f'{self.vendedor} - {self.regiao}'


class VendedoresEstados(models.Model):
    class Meta:
        verbose_name = 'Vendedor Estado'
        verbose_name_plural = 'Vendedor Estados'
        constraints = [
            models.UniqueConstraint(
                fields=['vendedor', 'estado'],
                name='vendedores_estado_unique',
                violation_error_message="Vendedor e Estado são unicos em Vendedores Estados"
            ),
        ]

    vendedor = models.ForeignKey(Vendedores, verbose_name="Vendedor", on_delete=models.CASCADE,
                                 related_name="%(class)s")
    estado = models.ForeignKey(Estados, verbose_name="Estado", on_delete=models.CASCADE, related_name="%(class)s")

    def __str__(self) -> str:
        return f'{self.vendedor} - {self.estado}'


class ControleInscricoesEstaduais(models.Model):
    class Meta:
        verbose_name = "Controle Inscrições Estaduais"
        verbose_name_plural = "Controle Inscrições Estaduais"

    ultimo_documento = models.IntegerField("Ultimo Orçamento Conferido")
    ultima_conferencia = models.DateTimeField("Ultima Conferencia", auto_now=False, auto_now_add=False)

    def __str__(self) -> str:
        return "Controle Inscrições Estaduais"


class InscricoesEstaduais(models.Model):
    class Meta:
        verbose_name = 'Inscrição Estadual'
        verbose_name_plural = 'Inscrições Estaduais'

    cnpj = models.CharField("CNPJ", max_length=18)
    inscricao_estadual = models.CharField("Inscrição Estadual", max_length=20, null=True, blank=True)
    estado = models.ForeignKey(Estados, verbose_name="Estado", on_delete=models.PROTECT, related_name="%(class)s",
                               null=True, blank=True)
    habilitado = models.BooleanField("Habilitado", default=True)
    ultima_conferencia = models.DateTimeField("Ultima Conferencia", auto_now=False, auto_now_add=False)

    @property
    def cnpj_digitos(self):
        return somente_letras_digitos(self.cnpj)

    cnpj_digitos.fget.short_description = 'CNPJ'  # type:ignore

    @property
    def inscricao_estadual_digitos(self):
        return somente_digitos(self.inscricao_estadual) if self.inscricao_estadual else None

    inscricao_estadual_digitos.fget.short_description = 'Inscrição Estadual'  # type:ignore

    def __str__(self) -> str:
        return f'{self.cnpj} / {self.estado}'


class Responsaveis(models.Model):
    class Meta:
        verbose_name = 'Responsavel'
        verbose_name_plural = 'Responsaveis'
        constraints = [
            models.UniqueConstraint(
                fields=['nome',],
                name='responsaveis_unique_nome',
                violation_error_message="Nome é unico em Responsaveis"
            ),
        ]

    status_responsaveis = status_ativo_inativo

    funcionario = models.OneToOneField("rh.Funcionarios", verbose_name="Funcionario", on_delete=models.PROTECT,
                                       related_name="%(class)s")
    nome = models.CharField("Nome", max_length=50)
    status = models.CharField("Status", max_length=30, choices=status_responsaveis, default='ativo')  # type:ignore

    def __str__(self) -> str:
        return f'{self.nome} - {self.status}'


class Fornecedores(models.Model):
    class Meta:
        verbose_name = 'Fornecedor'
        verbose_name_plural = 'Fornecedores'
        ordering = 'sigla',
        constraints = [
            models.UniqueConstraint(
                fields=['chave_analysis',],
                name='fornecedores_unique_chave_analysis',
                violation_error_message="Chave Analysis é campo unico"
            ),
            models.UniqueConstraint(
                fields=['sigla',],
                name='fornecedores_unique_sigla',
                violation_error_message="Sigla é campo unico"
            ),
        ]

    chave_analysis = models.IntegerField("ID Analysis")
    sigla = models.CharField("Sigla", max_length=5)

    def get_fornecedor(self):
        return FORNECEDORES.objects.filter(CODFOR=self.chave_analysis).first()

    @property
    def nome(self):
        fornecedor = self.get_fornecedor()
        if not fornecedor:
            return ''
        return fornecedor.NOME

    nome.fget.short_description = 'Nome'  # type:ignore

    @property
    def nome_reduzido(self):
        fornecedor = self.get_fornecedor()
        if not fornecedor:
            return ''
        return fornecedor.NOMERED

    nome_reduzido.fget.short_description = 'Nome Reduzido'  # type:ignore

    def __str__(self) -> str:
        return self.sigla
