from decimal import Decimal
from django.utils import timezone
from django.db import transaction
from .models import Analise, VotoAnalise
from .calculos import calcular_simulacao_financeira, round_curr, round_rate
from parametros.models import ParametroCredito, PesoIndicador, RegraAlcada, FaixaDecisao

class MotorDecisaoCredito:
    """
    Motor de Decisão de Crédito conforme documentação da arquitetura:
    - Executa cálculos financeiros
    - Avalia indicadores parametrizados e pesos configurados
    - Enquadra em faixas de risco
    - Define níveis de alçada e votação
    - Gera parecer técnico e recomendações
    """

    def __init__(self, proposta):
        self.proposta = proposta
        self.cliente = proposta.cliente
        self.operacao = proposta.operacao

    def executar_analise_completa(self):
        # 1. Recuperar parâmetros da linha de crédito
        linha = self.operacao.linha_credito if self.operacao else None
        parametro = None
        if linha:
            parametro = ParametroCredito.objects.select_related('indexador').filter(linha_credito=linha, ativo=True).first()
        
        # Parâmetros padrão de segurança se não houver cadastro específico
        taxa_minima = parametro.taxa_juros_minima if parametro else Decimal('1.5')
        endividamento_max = parametro.endividamento_maximo if parametro else Decimal('0.35')
        cobertura_min = parametro.cobertura_minima_garantia if parametro else Decimal('100.0')

        # 2. Executar simulação financeira (incluindo indexador para sistemas pós-fixados)
        taxa_efetiva = self.operacao.taxa_juros if self.operacao else taxa_minima
        prazo = self.operacao.prazo_meses if self.operacao else 24
        sistema = self.operacao.sistema_amortizacao if self.operacao else 'PRICE'
        carencia = self.operacao.carencia_meses if self.operacao else 0
        valor = self.operacao.valor_financiado if self.operacao else self.proposta.valor_solicitado

        indexador_obj = None
        if self.operacao and self.operacao.indexador:
            indexador_obj = self.operacao.indexador
        elif parametro and parametro.indexador and sistema in ParametroCredito.SISTEMAS_EXIGEM_INDEXADOR:
            indexador_obj = parametro.indexador

        simulacao = calcular_simulacao_financeira(
            valor_financiado=valor,
            taxa_juros_mensal_perc=taxa_efetiva,
            prazo_meses=prazo,
            sistema=sistema,
            carencia_meses=carencia,
            indexador_valor=indexador_obj.valor_atual if indexador_obj else None,
            indexador_periodicidade=indexador_obj.periodicidade if indexador_obj else 'a.a.',
            indexador_nome=indexador_obj.nome if indexador_obj else None,
        )

        # 2b. Verificar enquadramento da operação nos parâmetros da linha de crédito
        alertas_enquadramento = []
        if self.operacao and parametro:
            if valor < parametro.valor_minimo_operacao:
                alertas_enquadramento.append(
                    f"Valor solicitado (R$ {valor:,.2f}) abaixo do mínimo da linha (R$ {parametro.valor_minimo_operacao:,.2f})."
                )
            if valor > parametro.valor_maximo_operacao:
                alertas_enquadramento.append(
                    f"Valor solicitado (R$ {valor:,.2f}) acima do máximo da linha (R$ {parametro.valor_maximo_operacao:,.2f})."
                )
            if prazo < parametro.prazo_minimo_meses or prazo > parametro.prazo_maximo_meses:
                alertas_enquadramento.append(
                    f"Prazo ({prazo} meses) fora dos limites da linha ({parametro.prazo_minimo_meses} a {parametro.prazo_maximo_meses} meses)."
                )
            if carencia < parametro.carencia_minima_meses or carencia > parametro.carencia_maxima_meses:
                alertas_enquadramento.append(
                    f"Carência ({carencia} meses) fora dos limites da linha ({parametro.carencia_minima_meses} a {parametro.carencia_maxima_meses} meses)."
                )
            if taxa_efetiva < parametro.taxa_juros_minima:
                alertas_enquadramento.append(
                    f"Taxa contratada ({taxa_efetiva}% a.m.) abaixo da taxa mínima da linha ({parametro.taxa_juros_minima}% a.m.)."
                )
            if parametro.taxa_juros_maxima is not None and taxa_efetiva > parametro.taxa_juros_maxima:
                alertas_enquadramento.append(
                    f"Taxa contratada ({taxa_efetiva}% a.m.) acima da taxa máxima da linha ({parametro.taxa_juros_maxima}% a.m.)."
                )
            sistemas_aceitos = parametro.sistemas_amortizacao_aceitos or []
            if sistemas_aceitos and sistema not in sistemas_aceitos:
                alertas_enquadramento.append(
                    f"Sistema de amortização ({self.operacao.get_sistema_amortizacao_display()}) não está habilitado nos parâmetros da linha."
                )
            if sistema in ParametroCredito.SISTEMAS_EXIGEM_INDEXADOR and not indexador_obj:
                alertas_enquadramento.append(
                    f"Sistema {self.operacao.get_sistema_amortizacao_display()} exige Indexador de Referência cadastrado na linha."
                )

        prestacao_inicial = simulacao['prestacao_inicial']

        # 3. Cálculos de indicadores financeiros
        renda_mensal = self.cliente.renda_mensal or Decimal('0.00')
        despesa_mensal = self.cliente.despesa_mensal or Decimal('0.00')
        endiv_atual = self.cliente.endividamento_atual or Decimal('0.00')
        patrimonio = self.cliente.patrimonio_total or Decimal('0.00')
        movimentacao = self.cliente.movimentacao_media_mensal or Decimal('0.00')

        # Capacidade de pagamento líquida
        renda_disponivel = max(Decimal('0.00'), renda_mensal - despesa_mensal - endiv_atual)
        capacidade_pagamento = renda_disponivel

        # Endividamento projetado (% da renda mensal comprometida com dívidas totais + nova prestação)
        if renda_mensal > Decimal('0.00'):
            endividamento_projetado = ((endiv_atual + prestacao_inicial) / renda_mensal) * Decimal('100')
        else:
            endividamento_projetado = Decimal('100.00')

        # Liquidez estimada (movimentação anual / obrigações totais)
        obrigacoes_totais = max(Decimal('1000.00'), endiv_atual + valor)
        liquidez = (movimentacao * Decimal('12')) / obrigacoes_totais

        # Solvência (patrimônio / obrigações totais)
        solvencia = patrimonio / obrigacoes_totais

        # Cobertura de garantias (total e garantia real)
        soma_garantias = Decimal('0.00')
        soma_garantias_reais = Decimal('0.00')
        tipos_garantia_operacao = []
        if self.operacao:
            for g in self.operacao.garantias.all():
                soma_garantias += g.valor_garantia
                if g.tipo_garantia:
                    tipos_garantia_operacao.append(g.tipo_garantia)
                if RegraAlcada.eh_garantia_real(g.tipo_garantia):
                    soma_garantias_reais += g.valor_garantia
        cobertura_garantias = (soma_garantias / max(Decimal('1.00'), valor)) * Decimal('100')
        cobertura_garantia_real = (soma_garantias_reais / max(Decimal('1.00'), valor)) * Decimal('100')

        # Perda Esperada Estimada (EL = PD * EAD * LGD)
        # PD aproximada por rating/score
        score = self.cliente.score or 500
        if score >= 800:
            pd = Decimal('0.015')
        elif score >= 650:
            pd = Decimal('0.035')
        elif score >= 500:
            pd = Decimal('0.075')
        else:
            pd = Decimal('0.180')

        # LGD com mitigação de garantias
        lgd = max(Decimal('0.20'), Decimal('1.00') - (cobertura_garantias / Decimal('100') * Decimal('0.70')))
        perda_esperada = round_curr(valor * pd * lgd)

        # 4. Avaliação de fatores de pontuação (Score ponderado)
        fatores_detalhes = []
        
        # Pontuações base individuais de 0 a 100
        # a) Score
        pts_score = min(100.0, max(0.0, float(score) / 10.0))
        # b) Capacidade de Pagamento
        if capacidade_pagamento >= (prestacao_inicial * Decimal('2.0')):
            pts_capacidade = 100.0
            sit_capacidade = 'Excelente'
        elif capacidade_pagamento >= prestacao_inicial:
            pts_capacidade = 80.0
            sit_capacidade = 'Adequada'
        elif capacidade_pagamento >= (prestacao_inicial * Decimal('0.7')):
            pts_capacidade = 50.0
            sit_capacidade = 'Atenção'
        else:
            pts_capacidade = 20.0
            sit_capacidade = 'Crítica'

        # c) Endividamento
        if endividamento_projetado <= Decimal('25.0'):
            pts_endiv = 100.0
            sit_endiv = 'Baixo'
        elif endividamento_projetado <= Decimal('35.0'):
            pts_endiv = 80.0
            sit_endiv = 'Moderado'
        elif endividamento_projetado <= Decimal('50.0'):
            pts_endiv = 50.0
            sit_endiv = 'Elevado'
        else:
            pts_endiv = 15.0
            sit_endiv = 'Crítico'

        # d) Garantias
        if cobertura_garantias >= Decimal('130.0'):
            pts_garantia = 100.0
            sit_garantia = 'Excelente'
        elif cobertura_garantias >= Decimal('100.0'):
            pts_garantia = 85.0
            sit_garantia = 'Adequada'
        elif cobertura_garantias >= Decimal('50.0'):
            pts_garantia = 55.0
            sit_garantia = 'Parcial'
        else:
            pts_garantia = 20.0
            sit_garantia = 'Insuficiente'

        # e) Tempo de Atividade / Relacionamento
        tempo_meses = self.cliente.tempo_atividade_meses or 12
        if tempo_meses >= 48:
            pts_tempo = 100.0
            sit_tempo = 'Excelente'
        elif tempo_meses >= 24:
            pts_tempo = 80.0
            sit_tempo = 'Adequado'
        else:
            pts_tempo = 50.0
            sit_tempo = 'Inicial'

        # Pesos e sentidos (respeitando indicadores configurados na linha, inclusive inativos = peso 0)
        pesos_defaults = {
            'score': (0.25, 'POSITIVO'),
            'capacidade_pagamento': (0.25, 'POSITIVO'),
            'endividamento': (0.20, 'NEGATIVO'),
            'garantias': (0.15, 'POSITIVO'),
            'tempo_relacionamento': (0.15, 'POSITIVO'),
        }
        pesos_db_todos = {}
        if parametro:
            for p in parametro.pesos.all():
                pesos_db_todos[p.indicador.lower()] = p

        def resolver_peso_e_pontos(codigo, pts_base, situacao_base):
            peso_padrao, _ = pesos_defaults[codigo]
            if codigo in pesos_db_todos:
                reg = pesos_db_todos[codigo]
                if not reg.ativo:
                    return 0.0, 0.0, 'Inativo', False
                peso_val = float(reg.peso)
            else:
                peso_val = peso_padrao

            return peso_val, pts_base, situacao_base, True

        peso_score, pts_score_ef, sit_score_ef, ativo_score = resolver_peso_e_pontos(
            'score', pts_score, 'Adequado' if score >= 600 else 'Atenção'
        )
        peso_capacidade, pts_capacidade_ef, sit_capacidade_ef, ativo_capacidade = resolver_peso_e_pontos(
            'capacidade_pagamento', pts_capacidade, sit_capacidade
        )
        peso_endiv, pts_endiv_ef, sit_endiv_ef, ativo_endiv = resolver_peso_e_pontos(
            'endividamento', pts_endiv, sit_endiv
        )
        peso_garantia, pts_garantia_ef, sit_garantia_ef, ativo_garantia = resolver_peso_e_pontos(
            'garantias', pts_garantia, sit_garantia
        )
        peso_tempo, pts_tempo_ef, sit_tempo_ef, ativo_tempo = resolver_peso_e_pontos(
            'tempo_relacionamento', pts_tempo, sit_tempo
        )

        pontuacao_final = (
            (pts_score_ef * peso_score) +
            (pts_capacidade_ef * peso_capacidade) +
            (pts_endiv_ef * peso_endiv) +
            (pts_garantia_ef * peso_garantia) +
            (pts_tempo_ef * peso_tempo)
        )

        # Penalização automática por restrições
        restricao_critica = False
        if self.cliente.inadimplencia_interna or self.cliente.inadimplencia_mercado:
            restricao_critica = True
            pontuacao_final = max(0.0, pontuacao_final - 35.0)

        pontuacao_final = round(pontuacao_final, 2)

        # 5. Enquadramento em Faixas de Decisão
        faixa_encontrada = None
        if parametro:
            faixa_encontrada = parametro.faixas.filter(
                pontuacao_minima__lte=Decimal(str(pontuacao_final)),
                pontuacao_maxima__gte=Decimal(str(pontuacao_final))
            ).first()

        if faixa_encontrada:
            classificacao_risco = faixa_encontrada.classificacao
            recomendacao = faixa_encontrada.resultado_sugerido
        else:
            # Fallback seguro
            if pontuacao_final >= 80:
                classificacao_risco = 'A - Risco Baixo'
                recomendacao = 'APROVADO'
            elif pontuacao_final >= 65:
                classificacao_risco = 'B - Risco Moderado'
                recomendacao = 'APROVADO'
            elif pontuacao_final >= 45:
                classificacao_risco = 'C - Risco Alto'
                recomendacao = 'APROVADO_COM_RESSALVA'
            else:
                classificacao_risco = 'D - Risco Crítico'
                recomendacao = 'REPROVADO'

        if restricao_critica and recomendacao == 'APROVADO':
            recomendacao = 'APROVADO_COM_RESSALVA'
            if self.cliente.inadimplencia_interna:
                recomendacao = 'REPROVADO'

        # 6. Regras de Alçada (Níveis de votação exigidos)
        # Consultar regras de alçada do banco de dados para a linha de crédito
        niveis_exigidos = 1
        regras_alcada = list(RegraAlcada.objects.filter(linha_credito=linha, ativo=True)) if linha else []
        risco_proponente = classificacao_risco or self.cliente.rating
        for regra in regras_alcada:
            if regra.atende_condicoes(
                valor=valor,
                endividamento_projetado=endividamento_projetado,
                risco_proponente=risco_proponente,
                cobertura_garantia_real=cobertura_garantia_real,
                tipos_garantia_operacao=tipos_garantia_operacao,
            ):
                niveis_exigidos = max(niveis_exigidos, regra.niveis_exigidos)

        # Se não houver regra configurada, aplicar alçada padrão conforme documentação:
        if not regras_alcada:
            if valor > Decimal('1000000.00') or classificacao_risco.startswith('D'):
                niveis_exigidos = 4
            elif valor > Decimal('200000.00') or classificacao_risco.startswith('C'):
                niveis_exigidos = 3
            elif valor > Decimal('50000.00') or classificacao_risco.startswith('B'):
                niveis_exigidos = 2
            else:
                niveis_exigidos = 1

        # 7. Redação automática do Parecer Técnico e Condições Recomendadas
        pontos_fortes = []
        pontos_atencao = []
        condicoes_recomendadas = []

        if score >= 700:
            pontos_fortes.append(f"Score de crédito elevado ({score} pontos), indicando excelente histórico de pontualidade.")
        if tempo_meses >= 24:
            pontos_fortes.append(f"Tempo de atividade sólido de {tempo_meses} meses no setor {self.cliente.atividade_remuneratoria or 'de atuação'}.")
        if cobertura_garantias >= Decimal('100.0'):
            pontos_fortes.append(f"Garantias oferecidas cobrem {cobertura_garantias:.1f}% do valor financiado.")

        if endividamento_projetado > Decimal('30.0'):
            pontos_atencao.append(f"Endividamento projetado de {endividamento_projetado:.1f}% da receita mensal.")
        if restricao_critica:
            pontos_atencao.append("Apontamento de restrição/inadimplência na base cadastral ou mercado.")
        if cobertura_garantias < Decimal('80.0'):
            pontos_atencao.append("Cobertura de garantias abaixo de 100% da operação.")
        for alerta_enq in alertas_enquadramento:
            pontos_atencao.append(f"Desenquadramento na linha: {alerta_enq}")

        if recomendacao == 'APROVADO_COM_RESSALVA':
            condicoes_recomendadas.append("Exigência de avalista solidário com renda comprovada ou reforço de garantia real.")
            condicoes_recomendadas.append("Manutenção de reciprocidade bancária e domicílio bancário das vendas.")
        elif recomendacao == 'REPROVADO':
            condicoes_recomendadas.append("Regularização prévia dos apontamentos restritivos para reanálise.")
        else:
            condicoes_recomendadas.append("Operação aprovada nas condições padrão da linha de crédito.")

        parecer_texto = (
            f"Proposta avaliada com pontuação técnica de {pontuacao_final} pontos, enquadrada na faixa {classificacao_risco}. "
            f"Capacidade de pagamento estimada em R$ {capacidade_pagamento:,.2f} com parcela de R$ {prestacao_inicial:,.2f}. "
            f"Recomendação do motor: {recomendacao}."
        )

        # 8. Persistir ou atualizar registro de Análise no banco de dados
        with transaction.atomic():
            analise, created = Analise.objects.update_or_create(
                proposta=self.proposta,
                defaults={
                    'capacidade_pagamento': round_curr(capacidade_pagamento),
                    'liquidez': round_rate(liquidez),
                    'solvencia': round_rate(solvencia),
                    'endividamento_projetado': round_rate(endividamento_projetado),
                    'perda_esperada_estimada': round_curr(perda_esperada),
                    'pontuacao_final': Decimal(str(pontuacao_final)),
                    'classificacao_risco': classificacao_risco,
                    'recomendacao': recomendacao,
                    'parecer_tecnico': parecer_texto,
                    'pontos_fortes': "\n".join(pontos_fortes),
                    'pontos_atencao': "\n".join(pontos_atencao),
                    'condicoes_recomendadas': "\n".join(condicoes_recomendadas),
                }
            )

            # Atualizar proposta
            self.proposta.resultado_pontuacao = Decimal(str(pontuacao_final))
            self.proposta.nivel_votacao_exigido = niveis_exigidos
            self.proposta.save(update_fields=['resultado_pontuacao', 'nivel_votacao_exigido'])

        return {
            'analise': analise,
            'simulacao': simulacao,
            'pontuacao_final': pontuacao_final,
            'classificacao_risco': classificacao_risco,
            'recomendacao': recomendacao,
            'niveis_exigidos': niveis_exigidos,
            'capacidade_pagamento': capacidade_pagamento,
            'endividamento_projetado': endividamento_projetado,
            'cobertura_garantias': cobertura_garantias,
            'liquidez': liquidez,
            'solvencia': solvencia,
            'perda_esperada': perda_esperada,
            'alertas_enquadramento': alertas_enquadramento,
            'fatores_avaliados': [
                {'fator': 'Histórico de Crédito (Score)', 'resultado': f'{score} pts', 'peso': round(peso_score * 100, 2), 'situacao': sit_score_ef, 'ativo': ativo_score},
                {'fator': 'Capacidade de Pagamento', 'resultado': f'R$ {capacidade_pagamento:,.2f}', 'peso': round(peso_capacidade * 100, 2), 'situacao': sit_capacidade_ef, 'ativo': ativo_capacidade},
                {'fator': 'Índice de Endividamento', 'resultado': f'{endividamento_projetado:.1f}%', 'peso': round(peso_endiv * 100, 2), 'situacao': sit_endiv_ef, 'ativo': ativo_endiv},
                {'fator': 'Garantias Oferecidas', 'resultado': f'{cobertura_garantias:.1f}%', 'peso': round(peso_garantia * 100, 2), 'situacao': sit_garantia_ef, 'ativo': ativo_garantia},
                {'fator': 'Tempo de Atividade / Setor', 'resultado': f'{tempo_meses} meses', 'peso': round(peso_tempo * 100, 2), 'situacao': sit_tempo_ef, 'ativo': ativo_tempo},
            ]
        }


def usuario_tem_visao_geral(usuario):
    """
    Retorna True para o Administrador Geral (usuário com acesso ao painel de Configurações:
    Agências ou Usuários, ou superusuário sem perfil restrito).
    """
    if not usuario or not usuario.is_authenticated:
        return False
    perfil = getattr(usuario, 'perfil', None)
    if perfil is None:
        return bool(usuario.is_superuser)
    return bool(perfil.pode_gerenciar_instituicao or perfil.pode_gerenciar_usuarios)


def proposta_pendente_voto_usuario(proposta, usuario, estado_votacao=None):
    """
    Retorna True se a proposta está em análise aguardando voto no nível atual,
    o usuário possui alçada para votar nesse nível e ainda não votou nele.
    """
    if not usuario or not usuario.is_authenticated:
        return False
    if proposta.status != 'EM_ANALISE':
        return False

    estado = estado_votacao if estado_votacao is not None else avaliar_estado_votacao(proposta)
    if estado['concluida'] or estado['nivel_atual'] is None:
        return False

    nivel_atual = estado['nivel_atual']
    perfil = getattr(usuario, 'perfil', None)
    nivel_autorizado = perfil.nivel_votacao_autorizado if perfil else (4 if usuario.is_superuser else 1)

    if nivel_atual > nivel_autorizado and not usuario.is_superuser:
        return False

    votos_nivel = estado['nivel_atual_info']['votos'] if estado['nivel_atual_info'] else []
    ja_votou = any(v.usuario_id == usuario.id for v in votos_nivel)
    return not ja_votou


def usuario_pode_visualizar_proposta(proposta, usuario, estado_votacao=None):
    """
    Usuário pode visualizar o dossiê da proposta se:
    - for Administrador Geral (acesso ao painel de Configurações); OU
    - a proposta estiver pendente do seu voto; OU
    - o usuário já participou do ciclo de votação da proposta.
    """
    if usuario_tem_visao_geral(usuario):
        return True
    if proposta_pendente_voto_usuario(proposta, usuario, estado_votacao=estado_votacao):
        return True
    return proposta.votos.filter(usuario=usuario).exists()


def avaliar_estado_votacao(proposta):
    """
    Avalia o estado da votação da proposta seguindo a regra de Melhor de 3 em cada nível:
    - Cada nível exige pelo menos 2 votos favoráveis ('APROVADO' ou 'APROVADO_COM_RESSALVA')
      de usuários distintos para avançar ao próximo nível (ou concluir a proposta).
    - 2 votos 'REPROVADO' no nível encerram a proposta como 'REPROVADO'.
    """
    todos_votos = list(proposta.votos.select_related('usuario').all().order_by('nivel_votacao', 'data_voto'))
    votos_por_nivel = {}
    for v in todos_votos:
        votos_por_nivel.setdefault(v.nivel_votacao, []).append(v)

    niveis_info = []
    nivel_atual = None
    nivel_atual_info = None
    status_final = 'EM_ANALISE'
    teve_ressalva_aprovada = False
    niveis_aprovados = 0
    encerrada_por_reprovacao = False

    total_niveis = max(1, int(proposta.nivel_votacao_exigido or 1))

    for n in range(1, total_niveis + 1):
        votos_n = votos_por_nivel.get(n, [])
        aprovados = sum(1 for v in votos_n if v.voto == 'APROVADO')
        ressalvas = sum(1 for v in votos_n if v.voto == 'APROVADO_COM_RESSALVA')
        favoraveis = aprovados + ressalvas
        reprovados = sum(1 for v in votos_n if v.voto == 'REPROVADO')
        total_votos = len(votos_n)

        if encerrada_por_reprovacao:
            status_n = 'CANCELADO'
        elif reprovados >= 2:
            status_n = 'REPROVADO'
            encerrada_por_reprovacao = True
            status_final = 'REPROVADO'
        elif favoraveis >= 2:
            if ressalvas > 0:
                status_n = 'APROVADO_COM_RESSALVA'
                teve_ressalva_aprovada = True
            else:
                status_n = 'APROVADO'
            niveis_aprovados += 1
        elif nivel_atual is None:
            status_n = 'EM_ANDAMENTO'
            nivel_atual = n
        else:
            status_n = 'AGUARDANDO'

        info = {
            'nivel': n,
            'aprovados': aprovados,
            'ressalvas': ressalvas,
            'favoraveis': favoraveis,
            'reprovados': reprovados,
            'total_votos': total_votos,
            'status': status_n,
            'votos': votos_n,
        }
        niveis_info.append(info)
        if nivel_atual == n:
            nivel_atual_info = info

    if not encerrada_por_reprovacao and niveis_aprovados >= total_niveis:
        status_final = 'APROVADO_COM_RESSALVA' if teve_ressalva_aprovada else 'APROVADO'

    if proposta.status == 'CANCELADA':
        status_final = 'CANCELADA'

    concluida = status_final in ('APROVADO', 'APROVADO_COM_RESSALVA', 'REPROVADO', 'CANCELADA')

    if concluida:
        resumo_curto = proposta.get_status_display()
    elif nivel_atual_info:
        resumo_curto = f"Nível {nivel_atual}: {nivel_atual_info['favoraveis']}/2 fav. · {nivel_atual_info['reprovados']}/2 cont."
    else:
        resumo_curto = f"Nível 1: 0/2 fav."

    return {
        'niveis': niveis_info,
        'nivel_atual': nivel_atual,
        'nivel_atual_info': nivel_atual_info,
        'status_final': status_final,
        'concluida': concluida,
        'niveis_aprovados': niveis_aprovados,
        'total_niveis': total_niveis,
        'total_votos': len(todos_votos),
        'resumo_curto': resumo_curto,
    }


def registrar_voto_proposta(proposta, usuario, voto, parecer, nivel_votacao=None):
    """
    Registra o parecer e voto técnico de um usuário autorizado seguindo a regra
    de Melhor de 3 em cada nível (mínimo de 2 votos favoráveis/com ressalva para
    avançar ao próximo nível ou concluir; 2 votos contrários reprovam a proposta).
    """
    if voto not in ('APROVADO', 'APROVADO_COM_RESSALVA', 'REPROVADO'):
        raise ValueError("Decisão de voto inválida.")

    perfil = getattr(usuario, 'perfil', None)
    nivel_autorizado = perfil.nivel_votacao_autorizado if perfil else (4 if usuario.is_superuser else 1)

    estado_antes = avaliar_estado_votacao(proposta)
    if estado_antes['concluida'] or proposta.status in ('APROVADO', 'APROVADO_COM_RESSALVA', 'REPROVADO', 'CANCELADA'):
        raise ValueError(f"Esta proposta já foi concluída com status '{proposta.get_status_display()}' e não aceita novos votos.")

    nivel_pendente = estado_antes['nivel_atual']
    if nivel_votacao is None:
        nivel_votacao = nivel_pendente
    else:
        nivel_votacao = int(nivel_votacao)
        if nivel_votacao != nivel_pendente:
            raise ValueError(f"A proposta encontra-se atualmente em votação no Nível {nivel_pendente}.")

    # Validação de alçada de permissão (RNF02.17 / RF02.17)
    if nivel_votacao > nivel_autorizado and not usuario.is_superuser:
        raise PermissionError(
            f"Usuário não tem permissão para votar no nível {nivel_votacao}. Nível autorizado: {nivel_autorizado}."
        )

    # Cada usuário pode votar apenas 1 vez por nível (Melhor de 3 exige votantes distintos)
    if VotoAnalise.objects.filter(proposta=proposta, nivel_votacao=nivel_votacao, usuario=usuario).exists():
        raise ValueError(
            f"Você já registrou seu voto no Nível {nivel_votacao}. Aguarde os demais votantes deste nível."
        )

    with transaction.atomic():
        voto_obj = VotoAnalise.objects.create(
            proposta=proposta,
            nivel_votacao=nivel_votacao,
            usuario=usuario,
            voto=voto,
            parecer=parecer,
        )

        estado_depois = avaliar_estado_votacao(proposta)
        proposta.status = estado_depois['status_final']

        if estado_depois['status_final'] == 'REPROVADO':
            proposta.data_conclusao = timezone.now()
            proposta.valor_aprovado = None
        elif estado_depois['status_final'] in ('APROVADO', 'APROVADO_COM_RESSALVA'):
            proposta.valor_aprovado = proposta.valor_solicitado
            proposta.data_conclusao = timezone.now()
        else:
            proposta.data_conclusao = None

        proposta.save()

    return voto_obj
