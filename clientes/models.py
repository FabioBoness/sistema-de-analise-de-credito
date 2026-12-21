from django.db import models

class Cliente(models.Model):
    TIPO_PESSOA_CHOICES = [
        ('PF', 'Pessoa Física'),
        ('PJ', 'Pessoa Jurídica'),
    ]

    nome = models.CharField(max_length=150, verbose_name="Nome / Razão Social")
    cpf_cnpj = models.CharField(max_length=18, unique=True, verbose_name="CPF / CNPJ")
    tipo_pessoa = models.CharField(max_length=2, choices=TIPO_PESSOA_CHOICES, default='PF', verbose_name="Tipo de Pessoa")
    email = models.EmailField(blank=True, null=True, verbose_name="E-mail")
    telefone = models.CharField(max_length=30, blank=True, null=True, verbose_name="Telefone")
    estado_civil = models.CharField(max_length=30, blank=True, null=True, verbose_name="Estado Civil")
    
    # Dados Financeiros
    renda_mensal = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name="Renda / Receita Bruta Mensal")
    despesa_mensal = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name="Despesa Mensal")
    score = models.IntegerField(default=600, verbose_name="Score de Crédito")
    rating = models.CharField(max_length=10, default='B', verbose_name="Rating")
    endividamento_atual = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name="Endividamento Atual")
    patrimonio_total = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name="Patrimônio Total")
    atividade_remuneratoria = models.CharField(max_length=100, blank=True, null=True, verbose_name="Atividade Remuneratória / Setor")
    tempo_atividade_meses = models.IntegerField(default=24, verbose_name="Tempo de Atividade (Meses)")
    movimentacao_media_mensal = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name="Movimentação Média Mensal")
    
    # Restrições
    inadimplencia_interna = models.BooleanField(default=False, verbose_name="Inadimplência Interna")
    inadimplencia_mercado = models.BooleanField(default=False, verbose_name="Inadimplência no Mercado (SCR/Serasa)")
    data_cadastro = models.DateTimeField(auto_now_add=True, verbose_name="Data de Cadastro")

    class Meta:
        db_table = 'clientes'
        verbose_name = 'Cliente'
        verbose_name_plural = 'Clientes'
        indexes = [
            models.Index(fields=['nome'], name='idx_clientes_nome'),
            models.Index(fields=['cpf_cnpj'], name='idx_clientes_cpf_cnpj'),
        ]

    def __str__(self):
        return f"{self.nome} ({self.cpf_cnpj})"


class ContaBancaria(models.Model):
    cliente = models.ForeignKey(Cliente, on_delete=models.CASCADE, related_name='contas', verbose_name="Cliente")
    agencia = models.ForeignKey('usuarios.Agencia', on_delete=models.PROTECT, related_name='contas', verbose_name="Agência")
    numero_conta = models.CharField(max_length=30, verbose_name="Número da Conta")
    tipo_conta = models.CharField(max_length=20, default='Corrente', verbose_name="Tipo de Conta")
    saldo_atual = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name="Saldo Atual")
    ativa = models.BooleanField(default=True, verbose_name="Ativa")

    class Meta:
        db_table = 'contas_bancarias'
        verbose_name = 'Conta Bancária'
        verbose_name_plural = 'Contas Bancárias'
        unique_together = ('agencia', 'numero_conta')

    def __str__(self):
        return f"Ag: {self.agencia.codigo} - C/C: {self.numero_conta} ({self.cliente.nome})"
