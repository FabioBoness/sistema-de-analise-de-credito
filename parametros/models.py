from decimal import Decimal
from django.db import models

class LinhaCredito(models.Model):
    nome = models.CharField(max_length=100, unique=True, verbose_name="Nome da Linha")
    categoria = models.CharField(max_length=50, default='Empresarial', verbose_name="Categoria")
    descricao = models.TextField(blank=True, null=True, verbose_name="Descrição")
    ativa = models.BooleanField(default=True, verbose_name="Ativa")

    class Meta:
        db_table = 'linhas_credito'
        verbose_name = 'Linha de Crédito'
        verbose_name_plural = 'Linhas de Crédito'
        ordering = ['nome']

    def __str__(self):
        return self.nome


class ParametroCredito(models.Model):
    SISTEMAS_AMORTIZACAO_CHOICES = [
        ('SAC_PRE', 'SAC Pré-fixado'),
        ('SAC_POS', 'SAC Pós-fixado'),
        ('PRICE', 'Price'),
        ('SPV', 'SPV'),
    ]
    SISTEMAS_EXIGEM_INDEXADOR = {'SAC_POS', 'SPV'}

    linha_credito = models.ForeignKey(LinhaCredito, on_delete=models.CASCADE, related_name='parametros', verbose_name="Linha de Crédito")
    taxa_juros_minima = models.DecimalField(max_digits=9, decimal_places=4, default=0.015, verbose_name="Taxa de Juros Mínima (% a.m.)")
    taxa_juros_maxima = models.DecimalField(max_digits=9, decimal_places=4, null=True, blank=True, verbose_name="Taxa de Juros Máxima (% a.m.)")
    prazo_minimo_meses = models.IntegerField(default=1, verbose_name="Prazo Mínimo (Meses)")
    prazo_maximo_meses = models.IntegerField(default=60, verbose_name="Prazo Máximo (Meses)")
    carencia_minima_meses = models.IntegerField(default=0, verbose_name="Carência Mínima (Meses)")
    carencia_maxima_meses = models.IntegerField(default=6, verbose_name="Carência Máxima (Meses)")
    sistemas_amortizacao_aceitos = models.JSONField(default=list, blank=True, verbose_name="Sistemas de Amortização Aceitos")
    indexador = models.ForeignKey(
        'TaxaMercado',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='parametros_credito',
        verbose_name="Indexador de Referência"
    )
    periodicidade_maxima = models.CharField(max_length=20, default='Mensal', verbose_name="Periodicidade")
    endividamento_maximo = models.DecimalField(max_digits=9, decimal_places=4, default=0.35, verbose_name="Limite Endividamento Máximo (% decimal)")
    cobertura_minima_garantia = models.DecimalField(max_digits=7, decimal_places=2, default=100.0, verbose_name="Cobertura Mínima de Garantia (%)")
    score_minimo = models.IntegerField(default=500, verbose_name="Score Mínimo")
    rating_minimo = models.CharField(max_length=10, default='C', verbose_name="Rating Mínimo")
    margem_lucro_minima = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name="Margem de Lucro Mínima")
    valor_minimo_operacao = models.DecimalField(max_digits=15, decimal_places=2, default=1000.0, verbose_name="Valor Mínimo da Operação")
    valor_maximo_operacao = models.DecimalField(max_digits=15, decimal_places=2, default=5000000.0, verbose_name="Valor Máximo da Operação")
    ativo = models.BooleanField(default=True, verbose_name="Ativo")

    class Meta:
        db_table = 'parametros_credito'
        verbose_name = 'Parâmetro de Crédito'
        verbose_name_plural = 'Parâmetros de Crédito'

    def get_sistemas_amortizacao_display_list(self):
        choices_map = dict(self.SISTEMAS_AMORTIZACAO_CHOICES)
        return [choices_map.get(cod, cod) for cod in (self.sistemas_amortizacao_aceitos or [])]

    def __str__(self):
        return f"Parâmetros: {self.linha_credito.nome}"


class PesoIndicador(models.Model):
    SENTIDO_CHOICES = [
        ('POSITIVO', 'Positivo (Maior é melhor)'),
        ('NEGATIVO', 'Negativo (Menor é melhor)'),
    ]

    INDICADORES_PADRAO = [
        {
            'codigo': 'score',
            'nome': 'Histórico de Crédito (Score Serasa/SCR)',
            'sentido': 'POSITIVO',
            'peso_padrao': Decimal('0.25'),
        },
        {
            'codigo': 'capacidade_pagamento',
            'nome': 'Capacidade de Pagamento Líquida',
            'sentido': 'POSITIVO',
            'peso_padrao': Decimal('0.25'),
        },
        {
            'codigo': 'endividamento',
            'nome': 'Índice de Endividamento Projetado',
            'sentido': 'NEGATIVO',
            'peso_padrao': Decimal('0.20'),
        },
        {
            'codigo': 'garantias',
            'nome': 'Garantias Oferecidas (Cobertura do Saldo)',
            'sentido': 'POSITIVO',
            'peso_padrao': Decimal('0.15'),
        },
        {
            'codigo': 'tempo_relacionamento',
            'nome': 'Tempo de Atividade / Relacionamento',
            'sentido': 'POSITIVO',
            'peso_padrao': Decimal('0.15'),
        },
    ]

    parametro = models.ForeignKey(ParametroCredito, on_delete=models.CASCADE, related_name='pesos', verbose_name="Parâmetro")
    indicador = models.CharField(max_length=50, verbose_name="Indicador")
    peso = models.DecimalField(max_digits=7, decimal_places=4, default=0.20, verbose_name="Peso (decimal ou %)")
    sentido = models.CharField(max_length=20, choices=SENTIDO_CHOICES, default='POSITIVO', verbose_name="Sentido de Análise")
    ativo = models.BooleanField(default=True, verbose_name="Ativo")

    class Meta:
        db_table = 'pesos_indicadores'
        verbose_name = 'Peso de Indicador'
        verbose_name_plural = 'Pesos dos Indicadores'
        unique_together = ('parametro', 'indicador')

    def __str__(self):
        return f"{self.indicador} (Peso: {self.peso}) - {self.parametro.linha_credito.nome}"


class RegraAlcada(models.Model):
    NIVEIS_VOTACAO_CHOICES = [
        (1, 'Nível 1 - Analista de Crédito'),
        (2, 'Níveis 1 e 2 - Gestor de Alçada / Gerente'),
        (3, 'Níveis 1, 2 e 3 - Comitê Regional / Superintendente'),
        (4, 'Níveis 1, 2, 3 e 4 - Diretoria Executiva / Conselho'),
    ]

    RISCO_PROPONENTE_CHOICES = [
        ('A', 'A - Risco Baixo'),
        ('B', 'B - Risco Moderado'),
        ('C', 'C - Risco Alto'),
        ('D', 'D - Risco Crítico'),
    ]

    TIPO_GARANTIA_CHOICES = [
        ('SEM_GARANTIA', 'Sem Garantia'),
        ('Aval / Fiança', 'Aval / Fiança Solidária'),
        ('Alienação Fiduciária', 'Alienação Fiduciária (Real)'),
        ('Hipoteca', 'Hipoteca Imobiliária (Real)'),
        ('Penhor agrícola', 'Penhor Agrícola / Mercantil (Real)'),
        ('Aplicação Financeira', 'Aplicação Financeira / Cessão (Real)'),
    ]

    GARANTIAS_REAIS = {
        'alienação fiduciária',
        'alienacao fiduciaria',
        'hipoteca',
        'penhor agrícola',
        'penhor agricola',
        'penhor',
        'aplicação financeira',
        'aplicacao financeira',
    }

    linha_credito = models.ForeignKey(LinhaCredito, on_delete=models.CASCADE, related_name='regras_alcada', verbose_name="Linha de Crédito")
    descricao = models.CharField(max_length=150, blank=True, default='', verbose_name="Condição / Descrição")
    valor_minimo = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name="Valor Mínimo")
    valor_maximo = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True, verbose_name="Valor Máximo")
    score_minimo = models.IntegerField(null=True, blank=True, verbose_name="Score Mínimo")
    score_maximo = models.IntegerField(null=True, blank=True, verbose_name="Score Máximo")
    rating = models.CharField(max_length=10, blank=True, null=True, verbose_name="Rating")
    endividamento_minimo = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True, verbose_name="Endividamento Mínimo (%)")
    endividamento_maximo = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True, verbose_name="Endividamento Máximo (%)")
    riscos_proponente = models.JSONField(default=list, blank=True, verbose_name="Riscos do Proponente")
    cobertura_garantia_minima = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True, verbose_name="Cobertura Garantia Real Mínima (%)")
    cobertura_garantia_maxima = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True, verbose_name="Cobertura Garantia Real Máxima (%)")
    tipos_garantia = models.JSONField(default=list, blank=True, verbose_name="Tipos de Garantia")
    niveis_exigidos = models.PositiveSmallIntegerField(default=1, verbose_name="Níveis de Votação Exigidos (1 a 4)")
    ativo = models.BooleanField(default=True, verbose_name="Ativo")

    class Meta:
        db_table = 'regras_alcada'
        verbose_name = 'Regra de Alçada'
        verbose_name_plural = 'Regras de Alçada'
        ordering = ['niveis_exigidos', 'valor_minimo']

    @classmethod
    def eh_garantia_real(cls, tipo_garantia):
        if not tipo_garantia:
            return False
        norm = str(tipo_garantia).strip().lower()
        if 'aval' in norm or 'fiança' in norm or 'fianca' in norm:
            return False
        return True

    @classmethod
    def _normalizar_tipo_garantia(cls, tipo_garantia):
        norm = str(tipo_garantia or '').strip().lower()
        if not norm:
            return 'SEM_GARANTIA'
        if 'aval' in norm or 'fiança' in norm or 'fianca' in norm:
            return 'aval / fiança'
        if 'aliena' in norm:
            return 'alienação fiduciária'
        if 'hipoteca' in norm:
            return 'hipoteca'
        if 'penhor' in norm:
            return 'penhor agrícola'
        if 'aplica' in norm or 'cess' in norm:
            return 'aplicação financeira'
        return norm

    def atende_condicoes(
        self,
        valor,
        endividamento_projetado=None,
        risco_proponente=None,
        cobertura_garantia_real=None,
        tipos_garantia_operacao=None,
    ):
        # 1. Valor da operação
        if self.valor_minimo is not None and valor < self.valor_minimo:
            return False
        if self.valor_maximo is not None and valor > self.valor_maximo:
            return False

        # 2. Índice de endividamento do proponente (%)
        if self.endividamento_minimo is not None:
            if endividamento_projetado is None or endividamento_projetado < self.endividamento_minimo:
                return False
        if self.endividamento_maximo is not None:
            if endividamento_projetado is None or endividamento_projetado > self.endividamento_maximo:
                return False

        # 3. Risco do proponente (A, B, C, D)
        riscos_regra = {str(r).strip().upper()[:1] for r in (self.riscos_proponente or []) if str(r).strip()}
        if self.rating and str(self.rating).strip():
            riscos_regra.add(str(self.rating).strip().upper()[:1])
        if riscos_regra:
            risco_norm = str(risco_proponente or '').strip().upper()[:1]
            if not risco_norm or risco_norm not in riscos_regra:
                return False

        # 4. Percentual de cobertura da garantia real (%)
        if self.cobertura_garantia_minima is not None:
            if cobertura_garantia_real is None or cobertura_garantia_real < self.cobertura_garantia_minima:
                return False
        if self.cobertura_garantia_maxima is not None:
            if cobertura_garantia_real is None or cobertura_garantia_real > self.cobertura_garantia_maxima:
                return False

        # 5. Tipo de garantia
        tipos_regra = [t for t in (self.tipos_garantia or []) if str(t).strip()]
        if tipos_regra:
            tipos_regra_norm = {
                'SEM_GARANTIA' if t == 'SEM_GARANTIA' else self._normalizar_tipo_garantia(t)
                for t in tipos_regra
            }
            lista_op = list(tipos_garantia_operacao or [])
            if not lista_op:
                tipos_op_norm = {'SEM_GARANTIA'}
            else:
                tipos_op_norm = {self._normalizar_tipo_garantia(t) for t in lista_op}
            if not (tipos_op_norm & tipos_regra_norm):
                return False

        return True

    def get_nivel_badge_label(self):
        labels = {
            1: 'Nível 1',
            2: 'Níveis 1 e 2',
            3: 'Níveis 1, 2 e 3',
            4: 'Níveis 1, 2, 3 e 4',
        }
        return labels.get(self.niveis_exigidos, f'Nível {self.niveis_exigidos}')

    def get_aprovador_final(self):
        aprovadores = {
            1: 'Analista de Crédito',
            2: 'Gestor de Alçada / Gerente',
            3: 'Comitê Regional / Superintendente',
            4: 'Diretoria Executiva / Conselho',
        }
        return aprovadores.get(self.niveis_exigidos, '-')

    def get_riscos_display_list(self):
        choices_map = dict(self.RISCO_PROPONENTE_CHOICES)
        riscos = list(self.riscos_proponente or [])
        if self.rating and self.rating not in riscos:
            riscos.append(self.rating)
        return [choices_map.get(r, r) for r in riscos]

    def get_tipos_garantia_display_list(self):
        choices_map = dict(self.TIPO_GARANTIA_CHOICES)
        return [choices_map.get(t, t) for t in (self.tipos_garantia or [])]

    def __str__(self):
        return f"{self.linha_credito.nome}: R$ {self.valor_minimo} até {self.valor_maximo or 'ilimitado'} -> Nível {self.niveis_exigidos}"


class FaixaDecisao(models.Model):
    parametro = models.ForeignKey(ParametroCredito, on_delete=models.CASCADE, related_name='faixas', verbose_name="Parâmetro")
    pontuacao_minima = models.DecimalField(max_digits=9, decimal_places=2, verbose_name="Pontuação Mínima")
    pontuacao_maxima = models.DecimalField(max_digits=9, decimal_places=2, verbose_name="Pontuação Máxima")
    classificacao = models.CharField(max_length=30, verbose_name="Classificação de Risco") # A, B, C, D
    resultado_sugerido = models.CharField(max_length=30, verbose_name="Resultado Sugerido") # APROVADO, APROVADO_COM_RESSALVA, REPROVADO

    class Meta:
        db_table = 'faixas_decisao'
        verbose_name = 'Faixa de Decisão'
        verbose_name_plural = 'Faixas de Decisão'
        ordering = ['-pontuacao_minima']

    def __str__(self):
        return f"{self.classificacao} ({self.pontuacao_minima} - {self.pontuacao_maxima} pts) -> {self.resultado_sugerido}"


class TaxaMercado(models.Model):
    nome = models.CharField(max_length=50, unique=True, verbose_name="Nome da Taxa/Índice")
    tipo = models.CharField(max_length=50, default='Taxa de Juros', verbose_name="Tipo")
    fonte = models.CharField(max_length=80, default='Banco Central do Brasil', verbose_name="Fonte")
    valor_atual = models.DecimalField(max_digits=9, decimal_places=4, verbose_name="Último Valor")
    periodicidade = models.CharField(max_length=20, default='a.a.', verbose_name="Periodicidade")
    data_atualizacao = models.DateField(auto_now=True, verbose_name="Data de Atualização")
    ativo = models.BooleanField(default=True, verbose_name="Ativo")

    class Meta:
        db_table = 'taxas_mercado'
        verbose_name = 'Taxa ou Índice de Mercado'
        verbose_name_plural = 'Taxas e Índices de Mercado'
        ordering = ['nome']

    def __str__(self):
        return f"{self.nome}: {self.valor_atual}% {self.periodicidade}"


class TipoDocumento(models.Model):
    CATEGORIA_CHOICES = [
        ('Cadastral', 'Cadastral'),
        ('Financeiro', 'Financeiro'),
        ('Fiscal', 'Fiscal'),
        ('Garantia Real', 'Garantia Real'),
        ('Técnico', 'Técnico / Projeto'),
        ('Jurídico', 'Jurídico / Certidões'),
        ('Outros', 'Outros'),
    ]

    TIPOS_INICIAIS = [
        ('Contrato Social / Estatuto Atualizado', 'Cadastral', '12 meses'),
        ('Cartão CNPJ e Inscrição Estadual', 'Cadastral', '30 dias'),
        ('RG e CPF', 'Cadastral', 'Vigente'),
        ('Comprovante de Residência', 'Cadastral', '90 dias'),
        ('Balanço Patrimonial e DRE (Últimos 2 anos)', 'Financeiro', 'Exercício Fiscal'),
        ('Comprovante de Renda', 'Financeiro', '90 dias'),
        ('Declaração de Imposto de Renda (IRPF/IRPJ)', 'Fiscal', 'Exercício Vigente'),
        ('Certidão Negativa de Débitos', 'Jurídico', '30 dias'),
        ('Matrícula Atualizada do Imóvel', 'Garantia Real', '30 dias'),
        ('Laudo de Avaliação', 'Técnico', '6 meses'),
    ]

    nome = models.CharField(max_length=120, unique=True, verbose_name="Nome do Documento")
    categoria = models.CharField(max_length=50, choices=CATEGORIA_CHOICES, default='Cadastral', verbose_name="Tipo / Categoria")
    validade_recomendada = models.CharField(max_length=60, blank=True, default='', verbose_name="Validade Recomendada")
    ativo = models.BooleanField(default=True, verbose_name="Ativo")

    class Meta:
        db_table = 'tipos_documento'
        verbose_name = 'Tipo de Documento'
        verbose_name_plural = 'Tipos de Documento'
        ordering = ['nome']

    def __str__(self):
        return f"{self.nome} ({self.categoria})"


class RegraDocumentacaoLinha(models.Model):
    OBRIGATORIEDADE_CHOICES = [
        ('OBRIGATORIO', 'Obrigatório'),
        ('OPCIONAL', 'Opcional'),
    ]

    linha_credito = models.ForeignKey(LinhaCredito, on_delete=models.CASCADE, related_name='regras_documentacao', verbose_name="Linha de Crédito")
    tipo_documento = models.ForeignKey(TipoDocumento, on_delete=models.CASCADE, related_name='regras_linhas', verbose_name="Tipo de Documento")
    obrigatoriedade = models.CharField(max_length=20, choices=OBRIGATORIEDADE_CHOICES, default='OBRIGATORIO', verbose_name="Obrigatoriedade")
    validade_recomendada = models.CharField(max_length=60, blank=True, default='', verbose_name="Validade Recomendada")

    class Meta:
        db_table = 'regras_documentacao_linha'
        verbose_name = 'Regra de Documentação por Linha'
        verbose_name_plural = 'Regras de Documentação por Linha'
        unique_together = ('linha_credito', 'tipo_documento')
        ordering = ['obrigatoriedade', 'tipo_documento__nome']

    def __str__(self):
        return f"{self.linha_credito.nome} - {self.tipo_documento.nome} ({self.get_obrigatoriedade_display()})"
