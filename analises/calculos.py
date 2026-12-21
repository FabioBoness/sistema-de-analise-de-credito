from decimal import Decimal, ROUND_HALF_UP
from datetime import date

def add_months(sourcedate, months):
    month = sourcedate.month - 1 + months
    year = sourcedate.year + month // 12
    month = month % 12 + 1
    day = min(sourcedate.day, 28)
    return date(year, month, day)


def round_curr(val):
    if val is None:
        return Decimal('0.00')
    if not isinstance(val, Decimal):
        val = Decimal(str(val))
    return val.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

def round_rate(val):
    if val is None:
        return Decimal('0.0000')
    if not isinstance(val, Decimal):
        val = Decimal(str(val))
    return val.quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP)

def calcular_simulacao_financeira(
    valor_financiado,
    taxa_juros_mensal_perc,
    prazo_meses,
    sistema='PRICE',
    carencia_meses=0,
    indexador_valor=None,
    indexador_periodicidade='a.a.',
    indexador_nome=None,
):
    """
    Gera o cronograma de financiamento (Price, SAC Pré-fixado, SAC Pós-fixado e SPV)
    e os indicadores de custo.
    taxa_juros_mensal_perc: ex: 1.5 para 1.5% ao mês (spread/taxa contratada).
    """
    pv = Decimal(str(valor_financiado))
    n = max(1, int(prazo_meses))
    carencia = max(0, int(carencia_meses or 0))
    sistema_norm = (sistema or 'PRICE').upper()

    # taxa contratada em decimal: ex: 1.5% = 0.015
    i_spread = Decimal(str(taxa_juros_mensal_perc)) / Decimal('100')

    # Taxa mensal equivalente do indexador (para sistemas pós-fixados: SAC_POS e SPV)
    i_idx = Decimal('0')
    usa_indexador = sistema_norm in ('SAC_POS', 'SPV') and indexador_valor is not None
    if usa_indexador:
        val_idx = Decimal(str(indexador_valor)) / Decimal('100')
        if (indexador_periodicidade or '').strip().lower() == 'a.m.':
            i_idx = val_idx
        else:
            # Converte taxa anual para mensal equivalente: (1 + a)^(1/12) - 1
            i_idx = Decimal(str((1.0 + float(val_idx)) ** (1.0 / 12.0) - 1.0))

    if usa_indexador:
        i_efetiva = (Decimal('1') + i_spread) * (Decimal('1') + i_idx) - Decimal('1')
    else:
        i_efetiva = i_spread

    parcelas = []
    saldo = pv
    total_juros = Decimal('0.00')
    total_amortizacao = Decimal('0.00')
    data_base = date.today()

    # Previsão de IOF e Seguro (estimativa de mercado)
    iof_estimado = round_curr(pv * Decimal('0.012'))
    seguro_estimado = round_curr(pv * Decimal('0.008'))

    if sistema_norm == 'PRICE':
        # Fórmula Price: PMT = PV * [i * (1+i)^n] / [(1+i)^n - 1]
        if i_efetiva > 0 and n > 0:
            fator = (Decimal('1') + i_efetiva) ** n
            pmt = pv * (i_efetiva * fator) / (fator - Decimal('1'))
            pmt = round_curr(pmt)
        else:
            pmt = round_curr(pv / Decimal(str(n)))

        for k in range(1, n + 1):
            data_venc = add_months(data_base, k + carencia)
            juros = round_curr(saldo * i_efetiva)

            if k == n:
                amort = saldo
                prestacao = amort + juros
            else:
                amort = pmt - juros
                if amort > saldo:
                    amort = saldo
                prestacao = pmt

            saldo_pos = max(Decimal('0.00'), saldo - amort)
            total_juros += juros
            total_amortizacao += amort

            parcelas.append({
                'numero': k,
                'data_vencimento': data_venc.strftime('%d/%m/%Y'),
                'saldo_devedor': round_curr(saldo),
                'amortizacao': round_curr(amort),
                'juros': round_curr(juros),
                'prestacao': round_curr(prestacao),
                'saldo_restante': round_curr(saldo_pos),
            })
            saldo = saldo_pos

    elif sistema_norm == 'SPV':
        # Sistema de Pagamento Variável (pós-fixado com correção pelo indexador + spread)
        for k in range(1, n + 1):
            data_venc = add_months(data_base, k + carencia)
            correcao = round_curr(saldo * i_idx)
            saldo_corrigido = saldo + correcao
            juros_spread = round_curr(saldo_corrigido * i_spread)
            encargos = round_curr(correcao + juros_spread)

            if k == n:
                amort = saldo
                prestacao = round_curr(amort + encargos)
            else:
                rest = n - k + 1
                if i_spread > 0:
                    fator = (Decimal('1') + i_spread) ** rest
                    prestacao = round_curr(saldo_corrigido * (i_spread * fator) / (fator - Decimal('1')))
                else:
                    prestacao = round_curr(saldo_corrigido / Decimal(str(rest)))

                amort = prestacao - encargos
                if amort < Decimal('0.00'):
                    amort = Decimal('0.00')
                if amort > saldo:
                    amort = saldo
                    prestacao = round_curr(amort + encargos)

            saldo_pos = max(Decimal('0.00'), saldo - amort)
            total_juros += encargos
            total_amortizacao += amort

            parcelas.append({
                'numero': k,
                'data_vencimento': data_venc.strftime('%d/%m/%Y'),
                'saldo_devedor': round_curr(saldo),
                'amortizacao': round_curr(amort),
                'juros': round_curr(encargos),
                'prestacao': round_curr(prestacao),
                'saldo_restante': round_curr(saldo_pos),
            })
            saldo = saldo_pos

    else:  # SAC_PRE, SAC_POS ou SAC (legado)
        # Amortização constante com juros sobre saldo devedor (pré-fixado ou pós-fixado com indexador)
        amort_const = round_curr(pv / Decimal(str(n)))
        for k in range(1, n + 1):
            data_venc = add_months(data_base, k + carencia)
            juros = round_curr(saldo * i_efetiva)
            if k == n:
                amort = saldo
            else:
                amort = min(amort_const, saldo)
            prestacao = round_curr(amort + juros)
            saldo_pos = max(Decimal('0.00'), saldo - amort)
            total_juros += juros
            total_amortizacao += amort

            parcelas.append({
                'numero': k,
                'data_vencimento': data_venc.strftime('%d/%m/%Y'),
                'saldo_devedor': round_curr(saldo),
                'amortizacao': round_curr(amort),
                'juros': round_curr(juros),
                'prestacao': prestacao,
                'saldo_restante': round_curr(saldo_pos),
            })
            saldo = saldo_pos

    valor_total_operacao = pv + total_juros
    taxa_efetiva_mensal_perc = i_efetiva * Decimal('100')
    taxa_indexador_mensal_perc = i_idx * Decimal('100')
    # Taxa anual aproximada: (1 + i_efetiva)^12 - 1
    taxa_anual = ((Decimal('1') + i_efetiva) ** 12 - Decimal('1')) * Decimal('100')
    # Custo Efetivo Total estimado (% a.a.)
    cet_anual = taxa_anual + Decimal('0.76')

    prestacao_inicial = parcelas[0]['prestacao'] if parcelas else Decimal('0.00')

    return {
        'parcelas': parcelas,
        'sistema': sistema_norm,
        'carencia_meses': carencia,
        'valor_solicitado': round_curr(pv),
        'taxa_contratada_mensal': round_rate(taxa_juros_mensal_perc),
        'taxa_mensal': round_rate(taxa_efetiva_mensal_perc),
        'taxa_indexador_mensal': round_rate(taxa_indexador_mensal_perc),
        'indexador_nome': indexador_nome if usa_indexador else None,
        'indexador_valor': round_rate(indexador_valor) if usa_indexador else None,
        'indexador_periodicidade': indexador_periodicidade if usa_indexador else None,
        'taxa_anual': round_rate(taxa_anual),
        'cet_anual': round_rate(cet_anual),
        'prazo_meses': n,
        'prestacao_inicial': prestacao_inicial,
        'total_juros': round_curr(total_juros),
        'total_amortizacao': round_curr(total_amortizacao),
        'valor_total': round_curr(valor_total_operacao),
        'iof_estimado': iof_estimado,
        'seguro_estimado': seguro_estimado,
        'composicao_custos': {
            'juros': float(total_juros),
            'iof': float(iof_estimado),
            'seguro': float(seguro_estimado),
            'principal': float(pv),
        }
    }
