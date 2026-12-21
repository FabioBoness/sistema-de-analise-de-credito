from decimal import Decimal, InvalidOperation
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from .models import (
    LinhaCredito,
    ParametroCredito,
    PesoIndicador,
    RegraAlcada,
    FaixaDecisao,
    TaxaMercado,
    TipoDocumento,
    RegraDocumentacaoLinha,
)
from usuarios.models import Agencia
from usuarios.decorators import permissao_modulo_requerida


def _parse_decimal(value, default=None):
    if value is None:
        return default
    raw = str(value).strip()
    if raw == '':
        return default
    raw = raw.replace('R$', '').replace('\xa0', '').replace(' ', '')
    if ',' in raw and '.' in raw:
        raw = raw.replace('.', '').replace(',', '.')
    elif ',' in raw:
        raw = raw.replace(',', '.')
    try:
        return Decimal(raw)
    except InvalidOperation:
        return default


def _parse_int(value, default=0):
    if value is None:
        return default
    raw = str(value).strip()
    if raw == '':
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@login_required
@permissao_modulo_requerida('pode_gerenciar_parametros')
def parametros_view(request):
    """
    Gerenciamento de Parâmetros (Wireframes 4.5.1 a 4.5.5):
    Linhas de Crédito, Critérios de Análise, Políticas de Risco, Taxas/Índices e Documentação.
    """
    linhas = LinhaCredito.objects.all().prefetch_related('parametros__indexador', 'regras_alcada')
    linha_selecionada = linhas.first()
    
    linha_id = request.GET.get('linha_id')
    if linha_id:
        linha_selecionada = get_object_or_404(LinhaCredito, id=linha_id)

    parametro_ativo = None
    pesos = []
    pesos_config = []
    pesos_total_percentual = Decimal('0.00')
    pesos_personalizados = False
    faixas = []
    regras = []
    regra_selecionada = None
    if linha_selecionada:
        parametro_ativo = linha_selecionada.parametros.filter(ativo=True).select_related('indexador').first()
        pesos_map = {}
        if parametro_ativo:
            pesos = list(parametro_ativo.pesos.all())
            pesos_map = {p.indicador.lower(): p for p in pesos}
            pesos_personalizados = len(pesos) > 0
            faixas = parametro_ativo.faixas.all()
        regras = linha_selecionada.regras_alcada.all()

        regra_id = request.GET.get('regra_id')
        if regra_id:
            regra_selecionada = linha_selecionada.regras_alcada.filter(id=regra_id).first()

        for item in PesoIndicador.INDICADORES_PADRAO:
            peso_obj = pesos_map.get(item['codigo'])
            if peso_obj is not None:
                peso_perc = (peso_obj.peso * Decimal('100')).quantize(Decimal('0.01'))
                sentido = peso_obj.sentido
                ativo = peso_obj.ativo
            else:
                peso_perc = (item['peso_padrao'] * Decimal('100')).quantize(Decimal('0.01'))
                sentido = item['sentido']
                ativo = True

            if ativo:
                pesos_total_percentual += peso_perc

            pesos_config.append({
                'codigo': item['codigo'],
                'nome': item['nome'],
                'peso_percentual': peso_perc,
                'peso_padrao_percentual': (item['peso_padrao'] * Decimal('100')).quantize(Decimal('0.01')),
                'sentido': sentido,
                'sentido_padrao': item['sentido'],
                'ativo': ativo,
            })

    taxas = TaxaMercado.objects.all()
    tipos_documento = list(TipoDocumento.objects.filter(ativo=True))
    documentacao_config = []
    docs_obrigatorios_count = 0
    docs_opcionais_count = 0
    if linha_selecionada:
        regras_doc_map = {
            r.tipo_documento_id: r
            for r in linha_selecionada.regras_documentacao.select_related('tipo_documento').all()
        }
        for doc in tipos_documento:
            regra_doc = regras_doc_map.get(doc.id)
            exigencia = regra_doc.obrigatoriedade if regra_doc else 'NAO_EXIGIDO'
            validade = (
                regra_doc.validade_recomendada
                if (regra_doc and regra_doc.validade_recomendada)
                else doc.validade_recomendada
            )
            if exigencia == 'OBRIGATORIO':
                docs_obrigatorios_count += 1
            elif exigencia == 'OPCIONAL':
                docs_opcionais_count += 1

            documentacao_config.append({
                'documento': doc,
                'exigencia': exigencia,
                'validade': validade,
            })

    context = {
        'linhas': linhas,
        'linha_selecionada': linha_selecionada,
        'parametro_ativo': parametro_ativo,
        'pesos': pesos,
        'pesos_config': pesos_config,
        'pesos_total_percentual': pesos_total_percentual,
        'pesos_personalizados': pesos_personalizados,
        'sentido_choices': PesoIndicador.SENTIDO_CHOICES,
        'faixas': faixas,
        'regras': regras,
        'regra_selecionada': regra_selecionada,
        'niveis_votacao_choices': RegraAlcada.NIVEIS_VOTACAO_CHOICES,
        'risco_proponente_choices': RegraAlcada.RISCO_PROPONENTE_CHOICES,
        'tipo_garantia_choices': RegraAlcada.TIPO_GARANTIA_CHOICES,
        'taxas': taxas,
        'tipos_documento': tipos_documento,
        'documentacao_config': documentacao_config,
        'docs_obrigatorios_count': docs_obrigatorios_count,
        'docs_opcionais_count': docs_opcionais_count,
        'categoria_documento_choices': TipoDocumento.CATEGORIA_CHOICES,
        'sistemas_amortizacao_choices': ParametroCredito.SISTEMAS_AMORTIZACAO_CHOICES,
    }
    return render(request, 'parametros/parametros.html', context)


@login_required
@permissao_modulo_requerida('pode_gerenciar_parametros')
def salvar_linha_credito(request):
    if request.method != 'POST':
        return redirect('parametros_view')

    linha_id = request.POST.get('linha_id', '').strip()
    nome = request.POST.get('nome', '').strip()
    categoria = request.POST.get('categoria', 'Empresarial').strip() or 'Empresarial'
    descricao = request.POST.get('descricao', '')
    ativa = request.POST.get('ativa') == 'on'

    redirect_url = f"/parametros/?linha_id={linha_id}#linhas" if linha_id else "/parametros/#linhas"

    if not nome:
        messages.error(request, "O nome da linha de crédito é obrigatório.")
        return redirect(redirect_url)

    prazo_minimo = _parse_int(request.POST.get('prazo_minimo_meses'), 1)
    prazo_maximo = _parse_int(request.POST.get('prazo_maximo_meses'), 60)
    carencia_minima = _parse_int(request.POST.get('carencia_minima_meses'), 0)
    carencia_maxima = _parse_int(request.POST.get('carencia_maxima_meses'), 0)
    taxa_minima = _parse_decimal(request.POST.get('taxa_juros_minima'), Decimal('1.5'))
    taxa_maxima_raw = request.POST.get('taxa_juros_maxima', '').strip()
    taxa_maxima = _parse_decimal(taxa_maxima_raw, None) if taxa_maxima_raw else None
    valor_minimo = _parse_decimal(request.POST.get('valor_minimo'), Decimal('1000'))
    valor_maximo = _parse_decimal(request.POST.get('valor_maximo'), Decimal('5000000'))

    sistemas_validos = {code for code, _ in ParametroCredito.SISTEMAS_AMORTIZACAO_CHOICES}
    sistemas_amortizacao = []
    for sistema in request.POST.getlist('sistemas_amortizacao'):
        if sistema in sistemas_validos and sistema not in sistemas_amortizacao:
            sistemas_amortizacao.append(sistema)

    exige_indexador = any(s in ParametroCredito.SISTEMAS_EXIGEM_INDEXADOR for s in sistemas_amortizacao)
    indexador_id = request.POST.get('indexador_id', '').strip()
    indexador = None
    if exige_indexador:
        if not indexador_id:
            messages.error(request, "O Indexador de Referência é obrigatório quando selecionado SAC Pós-fixado ou SPV.")
            return redirect(redirect_url)
        indexador = TaxaMercado.objects.filter(id=indexador_id).first()
        if not indexador:
            messages.error(request, "Indexador selecionado não encontrado em Taxas e Índices.")
            return redirect(redirect_url)

    if valor_minimo < 0 or valor_maximo < 0 or valor_minimo > valor_maximo:
        messages.error(request, "O valor mínimo da operação não pode ser negativo nem maior que o valor máximo.")
        return redirect(redirect_url)

    if prazo_minimo < 1 or prazo_maximo < 1 or prazo_minimo > prazo_maximo:
        messages.error(request, "O prazo mínimo deve ser de pelo menos 1 mês e não pode ser maior que o prazo máximo.")
        return redirect(redirect_url)

    if carencia_minima < 0 or carencia_maxima < 0 or carencia_minima > carencia_maxima:
        messages.error(request, "A carência mínima em meses não pode ser negativa nem maior que a carência máxima.")
        return redirect(redirect_url)

    if taxa_minima < 0:
        messages.error(request, "A taxa mínima não pode ser negativa.")
        return redirect(redirect_url)

    if taxa_maxima is not None and taxa_maxima < taxa_minima:
        messages.error(request, "A taxa máxima não pode ser menor que a taxa mínima.")
        return redirect(redirect_url)

    if linha_id:
        linha = get_object_or_404(LinhaCredito, id=linha_id)
        if LinhaCredito.objects.filter(nome=nome).exclude(id=linha.id).exists():
            messages.error(request, f"Já existe outra linha de crédito cadastrada com o nome '{nome}'.")
            return redirect(redirect_url)
        linha.nome = nome
        linha.categoria = categoria
        linha.descricao = descricao
        linha.ativa = ativa
        linha.save()
    else:
        if LinhaCredito.objects.filter(nome=nome).exists():
            messages.error(request, f"Já existe uma linha de crédito cadastrada com o nome '{nome}'.")
            return redirect(redirect_url)
        linha = LinhaCredito.objects.create(
            nome=nome,
            categoria=categoria,
            descricao=descricao,
            ativa=ativa
        )

    # Atualizar ou criar Parâmetro associado
    param = linha.parametros.filter(ativo=True).first()
    if param is None:
        param = ParametroCredito.objects.create(
            linha_credito=linha,
            taxa_juros_minima=taxa_minima,
            taxa_juros_maxima=taxa_maxima,
            prazo_minimo_meses=prazo_minimo,
            prazo_maximo_meses=prazo_maximo,
            carencia_minima_meses=carencia_minima,
            carencia_maxima_meses=carencia_maxima,
            valor_minimo_operacao=valor_minimo,
            valor_maximo_operacao=valor_maximo,
            sistemas_amortizacao_aceitos=sistemas_amortizacao,
            indexador=indexador,
        )
    else:
        param.taxa_juros_minima = taxa_minima
        param.taxa_juros_maxima = taxa_maxima
        param.prazo_minimo_meses = prazo_minimo
        param.prazo_maximo_meses = prazo_maximo
        param.carencia_minima_meses = carencia_minima
        param.carencia_maxima_meses = carencia_maxima
        param.valor_minimo_operacao = valor_minimo
        param.valor_maximo_operacao = valor_maximo
        param.sistemas_amortizacao_aceitos = sistemas_amortizacao
        param.indexador = indexador
        param.save()

    messages.success(request, f"Linha de crédito '{linha.nome}' salva com sucesso!")
    return redirect(f"/parametros/?linha_id={linha.id}#linhas")


@login_required
@permissao_modulo_requerida('pode_gerenciar_parametros')
def salvar_pesos_indicadores(request):
    if request.method != 'POST':
        return redirect('/parametros/#criterios')

    linha_id = request.POST.get('linha_id', '').strip()
    if not linha_id:
        messages.error(request, "Selecione uma linha de crédito para salvar os pesos dos indicadores.")
        return redirect('/parametros/#criterios')

    linha = get_object_or_404(LinhaCredito, id=linha_id)
    redirect_url = f"/parametros/?linha_id={linha.id}#criterios"

    sentidos_validos = {code for code, _ in PesoIndicador.SENTIDO_CHOICES}
    registros = []
    soma_ativos = Decimal('0.00')

    for item in PesoIndicador.INDICADORES_PADRAO:
        codigo = item['codigo']
        ativo = request.POST.get(f'ativo_{codigo}') == 'on'
        sentido = request.POST.get(f'sentido_{codigo}', item['sentido']).strip()
        if sentido not in sentidos_validos:
            sentido = item['sentido']

        if ativo:
            peso_perc = _parse_decimal(request.POST.get(f'peso_{codigo}'), None)
            if peso_perc is None or peso_perc < Decimal('0') or peso_perc > Decimal('100'):
                messages.error(request, f"Informe um peso válido entre 0% e 100% para '{item['nome']}'.")
                return redirect(redirect_url)
            peso_perc = peso_perc.quantize(Decimal('0.01'))
            soma_ativos += peso_perc
        else:
            peso_perc = Decimal('0.00')

        registros.append({
            'codigo': codigo,
            'peso_decimal': (peso_perc / Decimal('100')).quantize(Decimal('0.0001')),
            'sentido': sentido,
            'ativo': ativo,
        })

    if soma_ativos != Decimal('100.00'):
        messages.error(
            request,
            f"A soma dos pesos dos indicadores ativos deve ser exatamente 100% (soma atual: {soma_ativos}%)."
        )
        return redirect(redirect_url)

    param = linha.parametros.filter(ativo=True).first()
    if param is None:
        param = ParametroCredito.objects.create(linha_credito=linha)

    with transaction.atomic():
        for reg in registros:
            PesoIndicador.objects.update_or_create(
                parametro=param,
                indicador=reg['codigo'],
                defaults={
                    'peso': reg['peso_decimal'],
                    'sentido': reg['sentido'],
                    'ativo': reg['ativo'],
                }
            )

    messages.success(request, f"Pesos dos indicadores da linha '{linha.nome}' atualizados com sucesso!")
    return redirect(redirect_url)


@login_required
@permissao_modulo_requerida('pode_gerenciar_parametros')
def salvar_regra_alcada(request):
    if request.method != 'POST':
        return redirect('/parametros/#politicas')

    linha_id = request.POST.get('linha_id', '').strip()
    if not linha_id:
        messages.error(request, "Selecione uma linha de crédito para configurar a regra de alçada.")
        return redirect('/parametros/#politicas')

    linha = get_object_or_404(LinhaCredito, id=linha_id)
    regra_id = request.POST.get('regra_id', '').strip()
    redirect_url = f"/parametros/?linha_id={linha.id}&regra_id={regra_id}#politicas" if regra_id else f"/parametros/?linha_id={linha.id}#politicas"

    descricao = request.POST.get('descricao', '').strip()
    niveis_exigidos = _parse_int(request.POST.get('niveis_exigidos'), 1)
    ativo = request.POST.get('ativo') == 'on'

    valor_minimo = _parse_decimal(request.POST.get('valor_minimo'), Decimal('0'))
    valor_maximo = _parse_decimal(request.POST.get('valor_maximo'), None)
    endividamento_minimo = _parse_decimal(request.POST.get('endividamento_minimo'), None)
    endividamento_maximo = _parse_decimal(request.POST.get('endividamento_maximo'), None)
    cobertura_garantia_minima = _parse_decimal(request.POST.get('cobertura_garantia_minima'), None)
    cobertura_garantia_maxima = _parse_decimal(request.POST.get('cobertura_garantia_maxima'), None)

    riscos_validos = {code for code, _ in RegraAlcada.RISCO_PROPONENTE_CHOICES}
    riscos_proponente = []
    for r in request.POST.getlist('riscos_proponente'):
        if r in riscos_validos and r not in riscos_proponente:
            riscos_proponente.append(r)

    tipos_validos = {code for code, _ in RegraAlcada.TIPO_GARANTIA_CHOICES}
    tipos_garantia = []
    for t in request.POST.getlist('tipos_garantia'):
        if t in tipos_validos and t not in tipos_garantia:
            tipos_garantia.append(t)

    if niveis_exigidos not in (1, 2, 3, 4):
        messages.error(request, "O nível de votação exigido deve estar entre 1 e 4.")
        return redirect(redirect_url)

    if valor_minimo is None or valor_minimo < 0 or (valor_maximo is not None and valor_maximo < valor_minimo):
        messages.error(request, "A faixa de valor informada é inválida (valor mínimo não pode ser negativo nem maior que o máximo).")
        return redirect(redirect_url)

    if (endividamento_minimo is not None and endividamento_minimo < 0) or (endividamento_maximo is not None and endividamento_maximo < 0):
        messages.error(request, "Os limites de endividamento não podem ser negativos.")
        return redirect(redirect_url)
    if endividamento_minimo is not None and endividamento_maximo is not None and endividamento_minimo > endividamento_maximo:
        messages.error(request, "O endividamento mínimo não pode ser maior que o endividamento máximo.")
        return redirect(redirect_url)

    if (cobertura_garantia_minima is not None and cobertura_garantia_minima < 0) or (cobertura_garantia_maxima is not None and cobertura_garantia_maxima < 0):
        messages.error(request, "Os limites de cobertura de garantia real não podem ser negativos.")
        return redirect(redirect_url)
    if cobertura_garantia_minima is not None and cobertura_garantia_maxima is not None and cobertura_garantia_minima > cobertura_garantia_maxima:
        messages.error(request, "A cobertura mínima de garantia real não pode ser maior que a cobertura máxima.")
        return redirect(redirect_url)

    rating_legado = riscos_proponente[0] if len(riscos_proponente) == 1 else ''

    if regra_id:
        regra = get_object_or_404(RegraAlcada, id=regra_id, linha_credito=linha)
        regra.descricao = descricao
        regra.valor_minimo = valor_minimo
        regra.valor_maximo = valor_maximo
        regra.endividamento_minimo = endividamento_minimo
        regra.endividamento_maximo = endividamento_maximo
        regra.riscos_proponente = riscos_proponente
        regra.rating = rating_legado
        regra.cobertura_garantia_minima = cobertura_garantia_minima
        regra.cobertura_garantia_maxima = cobertura_garantia_maxima
        regra.tipos_garantia = tipos_garantia
        regra.niveis_exigidos = niveis_exigidos
        regra.ativo = ativo
        regra.save()
        messages.success(request, f"Regra de alçada da linha '{linha.nome}' atualizada com sucesso!")
    else:
        RegraAlcada.objects.create(
            linha_credito=linha,
            descricao=descricao,
            valor_minimo=valor_minimo,
            valor_maximo=valor_maximo,
            endividamento_minimo=endividamento_minimo,
            endividamento_maximo=endividamento_maximo,
            riscos_proponente=riscos_proponente,
            rating=rating_legado,
            cobertura_garantia_minima=cobertura_garantia_minima,
            cobertura_garantia_maxima=cobertura_garantia_maxima,
            tipos_garantia=tipos_garantia,
            niveis_exigidos=niveis_exigidos,
            ativo=ativo,
        )
        messages.success(request, f"Nova regra de alçada cadastrada para a linha '{linha.nome}'!")

    return redirect(f"/parametros/?linha_id={linha.id}#politicas")


@login_required
@permissao_modulo_requerida('pode_gerenciar_parametros')
def excluir_regra_alcada(request, regra_id):
    if request.method != 'POST':
        return redirect('/parametros/#politicas')

    regra = get_object_or_404(RegraAlcada, id=regra_id)
    linha_id = regra.linha_credito_id
    linha_nome = regra.linha_credito.nome
    regra.delete()
    messages.success(request, f"Regra de alçada removida da linha '{linha_nome}'.")
    return redirect(f"/parametros/?linha_id={linha_id}#politicas")


@login_required
@permissao_modulo_requerida('pode_gerenciar_parametros')
def salvar_documentacao_linha(request):
    if request.method != 'POST':
        return redirect('/parametros/#documentacao')

    linha_id = request.POST.get('linha_id', '').strip()
    if not linha_id:
        messages.error(request, "Selecione uma linha de crédito para salvar as regras de documentação.")
        return redirect('/parametros/#documentacao')

    linha = get_object_or_404(LinhaCredito, id=linha_id)
    tipos_ativos = list(TipoDocumento.objects.filter(ativo=True))

    with transaction.atomic():
        for doc in tipos_ativos:
            exigencia = request.POST.get(f'exigencia_{doc.id}', 'NAO_EXIGIDO').strip()
            validade = request.POST.get(f'validade_{doc.id}', '').strip()
            if exigencia in ('OBRIGATORIO', 'OPCIONAL'):
                RegraDocumentacaoLinha.objects.update_or_create(
                    linha_credito=linha,
                    tipo_documento=doc,
                    defaults={
                        'obrigatoriedade': exigencia,
                        'validade_recomendada': validade,
                    }
                )
            else:
                RegraDocumentacaoLinha.objects.filter(
                    linha_credito=linha,
                    tipo_documento=doc
                ).delete()

    messages.success(request, f"Regras de documentação da linha '{linha.nome}' salvas com sucesso!")
    return redirect(f"/parametros/?linha_id={linha.id}#documentacao")


@login_required
@permissao_modulo_requerida('pode_gerenciar_parametros')
def salvar_tipo_documento(request):
    if request.method != 'POST':
        return redirect('/parametros/#documentacao')

    linha_id = request.POST.get('linha_id', '').strip()
    redirect_url = f"/parametros/?linha_id={linha_id}#documentacao" if linha_id else "/parametros/#documentacao"

    nome = request.POST.get('nome', '').strip()
    categoria = request.POST.get('categoria', 'Cadastral').strip()
    validade_recomendada = request.POST.get('validade_recomendada', '').strip()
    aplicar_na_linha = request.POST.get('aplicar_na_linha', '').strip()

    if not nome:
        messages.error(request, "Informe o nome do tipo de documento.")
        return redirect(redirect_url)

    categorias_validas = {code for code, _ in TipoDocumento.CATEGORIA_CHOICES}
    if categoria not in categorias_validas:
        categoria = 'Outros'

    if TipoDocumento.objects.filter(nome__iexact=nome).exists():
        messages.error(request, f"Já existe um tipo de documento cadastrado com o nome '{nome}'.")
        return redirect(redirect_url)

    tipo_doc = TipoDocumento.objects.create(
        nome=nome,
        categoria=categoria,
        validade_recomendada=validade_recomendada,
        ativo=True,
    )

    if linha_id and aplicar_na_linha in ('OBRIGATORIO', 'OPCIONAL'):
        linha = LinhaCredito.objects.filter(id=linha_id).first()
        if linha:
            RegraDocumentacaoLinha.objects.update_or_create(
                linha_credito=linha,
                tipo_documento=tipo_doc,
                defaults={
                    'obrigatoriedade': aplicar_na_linha,
                    'validade_recomendada': validade_recomendada,
                }
            )

    messages.success(request, f"Tipo de documento '{tipo_doc.nome}' cadastrado com sucesso!")
    return redirect(redirect_url)


@login_required
@permissao_modulo_requerida('pode_gerenciar_parametros')
def excluir_tipo_documento(request, tipo_id):
    if request.method != 'POST':
        return redirect('/parametros/#documentacao')

    linha_id = request.POST.get('linha_id', '').strip()
    redirect_url = f"/parametros/?linha_id={linha_id}#documentacao" if linha_id else "/parametros/#documentacao"

    tipo_doc = get_object_or_404(TipoDocumento, id=tipo_id)
    nome = tipo_doc.nome
    tipo_doc.delete()
    messages.success(request, f"Tipo de documento '{nome}' removido com sucesso.")
    return redirect(redirect_url)


@login_required
@permissao_modulo_requerida('pode_gerenciar_parametros')
def salvar_taxa_mercado(request):
    if request.method != 'POST':
        return redirect('parametros_view')

    nome = request.POST.get('nome', '').strip()
    valor = Decimal(request.POST.get('valor', '0'))
    periodicidade = request.POST.get('periodicidade', 'a.a.')
    fonte = request.POST.get('fonte', 'Banco Central do Brasil')

    taxa, _ = TaxaMercado.objects.update_or_create(
        nome=nome,
        defaults={
            'valor_atual': valor,
            'periodicidade': periodicidade,
            'fonte': fonte
        }
    )
    messages.success(request, f"Taxa {taxa.nome} atualizada para {taxa.valor_atual}% {taxa.periodicidade}!")
    return redirect('/parametros/#taxas')


@login_required
@permissao_modulo_requerida('pode_gerenciar_instituicao')
def instituicao_view(request):
    """
    Módulo Instituição Financeira:
    - Métricas e visão consolidada de agências
    - Tabela de agências com filtros de busca e status
    - Painel para cadastrar, editar e inativar/ativar agências
    """
    agencias = Agencia.objects.all().order_by('codigo')

    # Filtros
    q = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '').strip()

    if q:
        agencias = agencias.filter(
            Q(codigo__icontains=q) |
            Q(nome__icontains=q) |
            Q(cidade__icontains=q) |
            Q(uf__icontains=q)
        )

    if status_filter == 'ativa':
        agencias = agencias.filter(ativa=True)
    elif status_filter == 'inativa':
        agencias = agencias.filter(ativa=False)

    total_agencias = Agencia.objects.count()
    total_ativas = Agencia.objects.filter(ativa=True).count()
    total_inativas = Agencia.objects.filter(ativa=False).count()
    total_cidades = Agencia.objects.exclude(cidade__isnull=True).exclude(cidade='').values('cidade').distinct().count()

    agencia_selecionada = None
    agencia_id = request.GET.get('agencia_id')
    if agencia_id:
        agencia_selecionada = get_object_or_404(Agencia, id=agencia_id)
    elif agencias.exists():
        agencia_selecionada = agencias.first()

    ufs = ['AC', 'AL', 'AP', 'AM', 'BA', 'CE', 'DF', 'ES', 'GO', 'MA', 'MT', 'MS', 'MG', 'PA', 'PB', 'PR', 'PE', 'PI', 'RJ', 'RN', 'RS', 'RO', 'RR', 'SC', 'SP', 'SE', 'TO']

    context = {
        'agencias': agencias,
        'agencia_selecionada': agencia_selecionada,
        'total_agencias': total_agencias,
        'total_ativas': total_ativas,
        'total_inativas': total_inativas,
        'total_cidades': total_cidades,
        'q': q,
        'status_filter': status_filter,
        'ufs': ufs,
    }
    return render(request, 'instituicao/instituicao.html', context)


@login_required
@permissao_modulo_requerida('pode_gerenciar_instituicao')
def salvar_agencia(request):
    """Cria ou atualiza uma agência da instituição financeira."""
    if request.method != 'POST':
        return redirect('instituicao_view')

    agencia_id = request.POST.get('agencia_id')
    codigo = request.POST.get('codigo', '').strip()
    nome = request.POST.get('nome', '').strip()
    cidade = request.POST.get('cidade', '').strip()
    uf = request.POST.get('uf', '').strip().upper()

    if not codigo or not nome:
        messages.error(request, "Código e Nome da Agência são obrigatórios.")
        return redirect('instituicao_view')

    if agencia_id:
        agencia = get_object_or_404(Agencia, id=agencia_id)
        if Agencia.objects.filter(codigo=codigo).exclude(id=agencia.id).exists():
            messages.error(request, f"Já existe outra agência cadastrada com o código '{codigo}'.")
            return redirect(f"/instituicao/?agencia_id={agencia.id}")

        agencia.codigo = codigo
        agencia.nome = nome
        agencia.cidade = cidade
        agencia.uf = uf
        # Status ativa/inativa é gerenciado exclusivamente pelo botão de alternância no formulário
        if 'ativa' in request.POST:
            agencia.ativa = request.POST.get('ativa') == 'on'
        agencia.save()
        messages.success(request, f"Agência '{agencia.codigo} - {agencia.nome}' atualizada com sucesso!")
        return redirect(f"/instituicao/?agencia_id={agencia.id}")
    else:
        if Agencia.objects.filter(codigo=codigo).exists():
            messages.error(request, f"Já existe uma agência cadastrada com o código '{codigo}'.")
            return redirect('instituicao_view')

        ativa = (request.POST.get('ativa') == 'on') if 'ativa' in request.POST else True
        agencia = Agencia.objects.create(
            codigo=codigo,
            nome=nome,
            cidade=cidade,
            uf=uf,
            ativa=ativa
        )
        messages.success(request, f"Agência '{agencia.codigo} - {agencia.nome}' cadastrada com sucesso!")
        return redirect(f"/instituicao/?agencia_id={agencia.id}")


@login_required
@permissao_modulo_requerida('pode_gerenciar_instituicao')
def alternar_status_agencia(request, agencia_id):
    """Inativa ou reativa uma agência."""
    agencia = get_object_or_404(Agencia, id=agencia_id)
    agencia.ativa = not agencia.ativa
    agencia.save()
    status_str = "ativada" if agencia.ativa else "inativada"
    messages.success(request, f"Agência '{agencia.codigo} - {agencia.nome}' {status_str} com sucesso.")
    return redirect(f"/instituicao/?agencia_id={agencia.id}")
