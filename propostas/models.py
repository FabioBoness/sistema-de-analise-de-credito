from django.db import models

class OperacaoCredito(models.Model):
    SISTEMA_AMORTIZACAO_CHOICES = [
        ('SAC_PRE', 'SAC Pré-fixado'),
        ('SAC_POS', 'SAC Pós-fixado'),
        ('PRICE', 'Price (Parcelas Fixas)'),
        ('SPV', 'SPV (Sistema de Pagamento Variável)'),
        ('SAC', 'Sistema SAC (Amortização Constante)'),
    ]

    numero_contrato = models.CharField(max_length=50, unique=True, verbose_name="Número do Contrato")
    cliente = models.ForeignKey('clientes.Cliente', on_delete=models.PROTECT, related_name='operacoes', verbose_name="Cliente")
    conta = models.ForeignKey('clientes.ContaBancaria', on_delete=models.SET_NULL, null=True, blank=True, related_name='operacoes', verbose_name="Conta Bancária")
    linha_credito = models.ForeignKey('parametros.LinhaCredito', on_delete=models.PROTECT, related_name='operacoes', verbose_name="Linha de Crédito")
    agencia = models.ForeignKey('usuarios.Agencia', on_delete=models.PROTECT, related_name='operacoes', verbose_name="Agência")
    valor_financiado = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Valor Financiado (R$)")
    taxa_juros = models.DecimalField(max_digits=9, decimal_places=6, verbose_name="Taxa de Juros (% a.m.)")
    prazo_meses = models.IntegerField(verbose_name="Prazo (Meses)")
    periodicidade = models.CharField(max_length=20, default='Mensal', verbose_name="Periodicidade")
    sistema_amortizacao = models.CharField(max_length=20, choices=SISTEMA_AMORTIZACAO_CHOICES, default='PRICE', verbose_name="Sistema de Amortização")
    indexador = models.ForeignKey(
        'parametros.TaxaMercado',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='operacoes',
        verbose_name="Indexador de Referência"
    )
    carencia_meses = models.IntegerField(default=0, verbose_name="Carência (Meses)")
    provisao_informada = models.DecimalField(max_digits=15, decimal_places=2, default=0, null=True, blank=True, verbose_name="Provisão Informada (R$)")
    finalidade = models.CharField(max_length=150, blank=True, null=True, verbose_name="Finalidade da Operação")

    class Meta:
        db_table = 'operacoes_credito'
        verbose_name = 'Operação de Crédito'
        verbose_name_plural = 'Operações de Crédito'
        indexes = [
            models.Index(fields=['cliente'], name='idx_operacoes_cliente'),
            models.Index(fields=['linha_credito'], name='idx_operacoes_linha'),
        ]

    def __str__(self):
        return f"Contrato {self.numero_contrato} - {self.cliente.nome} (R$ {self.valor_financiado})"


class PropostaCredito(models.Model):
    STATUS_CHOICES = [
        ('EM_ANALISE', 'Em Análise'),
        ('APROVADO', 'Aprovado'),
        ('REPROVADO', 'Reprovado'),
        ('APROVADO_COM_RESSALVA', 'Aprovado com Ressalva'),
        ('CANCELADA', 'Cancelada'),
    ]

    numero_proposta = models.CharField(max_length=50, unique=True, verbose_name="Número da Proposta")
    operacao = models.OneToOneField(OperacaoCredito, on_delete=models.CASCADE, related_name='proposta', null=True, blank=True, verbose_name="Operação de Crédito")
    cliente = models.ForeignKey('clientes.Cliente', on_delete=models.PROTECT, related_name='propostas', verbose_name="Cliente Proponente")
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='EM_ANALISE', verbose_name="Status da Análise")
    data_cadastro = models.DateTimeField(auto_now_add=True, verbose_name="Data de Cadastro")
    valor_solicitado = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Valor Solicitado (R$)")
    valor_aprovado = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True, verbose_name="Valor Aprovado (R$)")
    resultado_pontuacao = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True, verbose_name="Resultado Pontuação")
    nivel_votacao_exigido = models.PositiveSmallIntegerField(default=1, verbose_name="Nível de Votação Exigido (1 a 4)")
    data_conclusao = models.DateTimeField(null=True, blank=True, verbose_name="Data de Conclusão")
    parecer_proponente = models.TextField(blank=True, null=True, verbose_name="Parecer do Proponente")
    observacoes = models.TextField(blank=True, null=True, verbose_name="Observações")

    class Meta:
        db_table = 'propostas_credito'
        verbose_name = 'Proposta de Crédito'
        verbose_name_plural = 'Propostas de Crédito'
        ordering = ['-data_cadastro']
        indexes = [
            models.Index(fields=['cliente'], name='idx_propostas_cliente'),
            models.Index(fields=['status'], name='idx_propostas_status'),
            models.Index(fields=['data_cadastro'], name='idx_propostas_data'),
        ]

    def __str__(self):
        return f"{self.numero_proposta} - {self.cliente.nome} ({self.get_status_display()})"


class Garantia(models.Model):
    operacao = models.ForeignKey(OperacaoCredito, on_delete=models.CASCADE, related_name='garantias', verbose_name="Operação")
    tipo_garantia = models.CharField(max_length=50, verbose_name="Tipo de Garantia") # Aval, Hipoteca, Penhor, Alienação Fiduciária
    descricao = models.TextField(blank=True, null=True, verbose_name="Descrição do Bem / Garantia")
    valor_garantia = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Valor da Garantia (R$)")
    percentual_cobertura = models.DecimalField(max_digits=7, decimal_places=2, verbose_name="Percentual de Cobertura (%)")

    class Meta:
        db_table = 'garantias'
        verbose_name = 'Garantia'
        verbose_name_plural = 'Garantias'

    def __str__(self):
        return f"{self.tipo_garantia}: R$ {self.valor_garantia} ({self.percentual_cobertura}%)"


class DocumentoProposta(models.Model):
    STATUS_CHOICES = [
        ('EMITIDO', 'Emitido'),
        ('PENDENTE', 'Pendente'),
    ]

    proposta = models.ForeignKey(PropostaCredito, on_delete=models.CASCADE, related_name='documentos', verbose_name="Proposta")
    tipo_documento = models.CharField(max_length=100, verbose_name="Tipo de Documento")
    arquivo = models.FileField(upload_to='documentos/', null=True, blank=True, verbose_name="Arquivo")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='EMITIDO', verbose_name="Status")
    obrigatorio = models.BooleanField(default=True, verbose_name="Obrigatório")
    data_envio = models.DateTimeField(auto_now_add=True, verbose_name="Data de Envio")
    observacao = models.TextField(blank=True, null=True, verbose_name="Observação")

    class Meta:
        db_table = 'documentos_proposta'
        verbose_name = 'Documento da Proposta'
        verbose_name_plural = 'Documentos da Proposta'
        ordering = ['tipo_documento']

    def __str__(self):
        return f"{self.tipo_documento} - {self.proposta.numero_proposta} ({self.status})"
