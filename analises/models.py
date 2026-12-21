from django.db import models
from django.contrib.auth.models import User

class Analise(models.Model):
    proposta = models.OneToOneField('propostas.PropostaCredito', on_delete=models.CASCADE, related_name='analise_detalhada', verbose_name="Proposta")
    capacidade_pagamento = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True, verbose_name="Capacidade de Pagamento (R$)")
    liquidez = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True, verbose_name="Índice de Liquidez")
    solvencia = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True, verbose_name="Índice de Solvência")
    endividamento_projetado = models.DecimalField(max_digits=9, decimal_places=4, null=True, blank=True, verbose_name="Endividamento Projetado (%)")
    perda_esperada_estimada = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True, verbose_name="Perda Esperada Estimada (R$)")
    pontuacao_final = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True, verbose_name="Pontuação Final")
    classificacao_risco = models.CharField(max_length=30, null=True, blank=True, verbose_name="Classificação de Risco") # ex: A, B, C, D
    recomendacao = models.CharField(max_length=30, null=True, blank=True, verbose_name="Recomendação do Motor") # APROVADO, REPROVADO, APROVADO_COM_RESSALVA
    
    # Parecer Técnico e Campos de Avaliação
    parecer_tecnico = models.TextField(blank=True, null=True, verbose_name="Parecer Técnico")
    pontos_fortes = models.TextField(blank=True, null=True, verbose_name="Pontos Fortes")
    pontos_atencao = models.TextField(blank=True, null=True, verbose_name="Pontos de Atenção")
    condicoes_recomendadas = models.TextField(blank=True, null=True, verbose_name="Condições Recomendadas")
    
    data_analise = models.DateTimeField(auto_now_add=True, verbose_name="Data da Análise")

    class Meta:
        db_table = 'analises'
        verbose_name = 'Análise Técnica'
        verbose_name_plural = 'Análises Técnicas'

    def __str__(self):
        return f"Análise Proposta {self.proposta.numero_proposta} - {self.classificacao_risco}"


class VotoAnalise(models.Model):
    VOTO_CHOICES = [
        ('APROVADO', 'Aprovado'),
        ('REPROVADO', 'Reprovado'),
        ('APROVADO_COM_RESSALVA', 'Aprovado com Ressalva'),
    ]

    proposta = models.ForeignKey('propostas.PropostaCredito', on_delete=models.CASCADE, related_name='votos', verbose_name="Proposta")
    usuario = models.ForeignKey(User, on_delete=models.PROTECT, related_name='votos_registrados', verbose_name="Usuário Votante")
    nivel_votacao = models.PositiveSmallIntegerField(verbose_name="Nível de Votação (1 a 4)")
    voto = models.CharField(max_length=30, choices=VOTO_CHOICES, verbose_name="Decisão do Voto")
    parecer = models.TextField(verbose_name="Justificativa / Parecer do Voto")
    data_voto = models.DateTimeField(auto_now_add=True, verbose_name="Data e Hora do Voto")

    class Meta:
        db_table = 'votos_analise'
        verbose_name = 'Voto de Análise'
        verbose_name_plural = 'Votos de Análise'
        unique_together = ('proposta', 'nivel_votacao', 'usuario')
        ordering = ['nivel_votacao', 'data_voto']
        indexes = [
            models.Index(fields=['proposta', 'nivel_votacao'], name='idx_votos_proposta_nivel'),
        ]

    def __str__(self):
        return f"Nível {self.nivel_votacao}: {self.voto} por {self.usuario.get_full_name() or self.usuario.username} ({self.proposta.numero_proposta})"
