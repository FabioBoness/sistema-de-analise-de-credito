from django.db import models
from django.contrib.auth.models import User

class Agencia(models.Model):
    codigo = models.CharField(max_length=20, unique=True, verbose_name="Código")
    nome = models.CharField(max_length=100, verbose_name="Nome da Agência")
    cidade = models.CharField(max_length=100, blank=True, null=True, verbose_name="Cidade")
    uf = models.CharField(max_length=2, blank=True, null=True, verbose_name="UF")
    ativa = models.BooleanField(default=True, verbose_name="Ativa")

    class Meta:
        db_table = 'agencias'
        verbose_name = 'Agência'
        verbose_name_plural = 'Agências'
        ordering = ['codigo']

    def __str__(self):
        return f"{self.codigo} - {self.nome}"


class PerfilUsuario(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='perfil')
    cargo = models.CharField(max_length=80, default='Analista de Crédito', verbose_name="Cargo / Perfil")
    setor = models.CharField(max_length=80, default='Crédito', verbose_name="Setor")
    telefone = models.CharField(max_length=30, blank=True, null=True, verbose_name="Telefone")
    nivel_votacao_autorizado = models.PositiveSmallIntegerField(default=1, verbose_name="Nível de Votação Autorizado")
    agencias = models.ManyToManyField(Agencia, blank=True, related_name='usuarios', verbose_name="Agências Vinculadas")
    
    # Permissões por Módulo
    pode_cadastrar_proposta = models.BooleanField(default=True, verbose_name="Cadastro de Proposta")
    pode_analisar_proposta = models.BooleanField(default=True, verbose_name="Análise de Proposta")
    pode_consultar_historico = models.BooleanField(default=True, verbose_name="Histórico de Análises")
    pode_gerenciar_parametros = models.BooleanField(default=False, verbose_name="Gerenciamento de Parâmetros")
    pode_gerenciar_instituicao = models.BooleanField(default=False, verbose_name="Agências")
    pode_gerenciar_usuarios = models.BooleanField(default=False, verbose_name="Gestão de Usuários")

    class Meta:
        db_table = 'usuario_perfis'
        verbose_name = 'Perfil do Usuário'
        verbose_name_plural = 'Perfis de Usuários'

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.username} ({self.cargo})"
