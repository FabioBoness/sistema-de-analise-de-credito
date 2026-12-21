import csv
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponse
from django.db import transaction
from django.db.models import Q, Count, Value
from django.db.models.functions import Replace
from django.utils import timezone
from .models import PropostaCredito, OperacaoCredito, Garantia, DocumentoProposta
from clientes.models import Cliente, ContaBancaria
from parametros.models import LinhaCredito, ParametroCredito, RegraAlcada
from usuarios.models import Agencia
from usuarios.decorators import permissao_modulo_requerida
from analises.services import MotorDecisaoCredito, avaliar_estado_votacao, usuario_tem_visao_geral


def _parse_decimal(value, default=Decimal('0')):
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


def _montar_config_linhas(linhas_credito):
    sistemas_map = dict(ParametroCredito.SISTEMAS_AMORTIZACAO_CHOICES)
    sistemas_padrao = [
        {'codigo': cod, 'label': label}
        for cod, label in ParametroCredito.SISTEMAS_AMORTIZACAO_CHOICES
    ]
    config = {}
    for linha in linhas_credito:
        param = linha.parametros.filter(ativo=True).select_related('indexador').first()
        regras_doc = list(linha.regras_documentacao.select_related('tipo_documento').all())

        if param:
            sistemas_aceitos = param.sistemas_amortizacao_aceitos or []
            sistemas_list = [
                {'codigo': cod, 'label': sistemas_map.get(cod, cod)}
                for cod in sistemas_aceitos
            ] if sistemas_aceitos else sistemas_padrao

            indexador_info = {
                'id': param.indexador.id,
                'nome': param.indexador.nome,
                'valor_atual': float(param.indexador.valor_atual),
                'periodicidade': param.indexador.periodicidade,
            } if param.indexador else None

            config[str(linha.id)] = {
                'nome': linha.nome,
                'categoria': linha.categoria,
                'valor_minimo': float(param.valor_minimo_operacao),
                'valor_maximo': float(param.valor_maximo_operacao),
                'prazo_minimo': param.prazo_minimo_meses,
                'prazo_maximo': param.prazo_maximo_meses,
                'carencia_minima': param.carencia_minima_meses,
                'carencia_maxima': param.carencia_maxima_meses,
                'taxa_minima': float(param.taxa_juros_minima),
                'taxa_maxima': float(param.taxa_juros_maxima) if param.taxa_juros_maxima is not None else None,
                'sistemas_amortizacao': sistemas_list,
                'sistemas_exigem_indexador': list(ParametroCredito.SISTEMAS_EXIGEM_INDEXADOR),
                'indexador': indexador_info,
                'documentos': [
                    {
                        'tipo_id': r.tipo_documento.id,
                        'nome': r.tipo_documento.nome,
                        'categoria': r.tipo_documento.categoria,
                        'obrigatorio': r.obrigatoriedade == 'OBRIGATORIO',
                        'validade': r.validade_recomendada or r.tipo_documento.validade_recomendada,
                    }
                    for r in regras_doc
                ],
            }
        else:
            config[str(linha.id)] = {
                'nome': linha.nome,
                'categoria': linha.categoria,
                'valor_minimo': 0.0,
                'valor_maximo': None,
                'prazo_minimo': 1,
                'prazo_maximo': None,
                'carencia_minima': 0,
                'carencia_maxima': None,
                'taxa_minima': 0.0,
                'taxa_maxima': None,
                'sistemas_amortizacao': sistemas_padrao,
                'sistemas_exigem_indexador': list(ParametroCredito.SISTEMAS_EXIGEM_INDEXADOR),
                'indexador': None,
                'documentos': [
                    {
                        'tipo_id': r.tipo_documento.id,
                        'nome': r.tipo_documento.nome,
                        'categoria': r.tipo_documento.categoria,
                        'obrigatorio': r.obrigatoriedade == 'OBRIGATORIO',
                        'validade': r.validade_recomendada or r.tipo_documento.validade_recomendada,
                    }
                    for r in regras_doc
                ],
            }
    return config


@login_required
@permissao_modulo_requerida('pode_cadastrar_proposta')
def proposta_create(request):
    """
    Cadastro de Proposta (Wireframe 4.2):
    Formulário estruturado em 5 seções integrado aos parâmetros da linha de crédito.
    """
    linhas_credito = LinhaCredito.objects.filter(ativa=True).prefetch_related(
        'parametros__indexador',
        'regras_documentacao__tipo_documento',
    )
    agencias = Agencia.objects.filter(ativa=True)
    linhas_config = _montar_config_linhas(linhas_credito)
    form_data = {}

    if request.method == 'POST':
        form_data = request.POST
        try:
            # 1. Dados do Cliente (somente leitura na tela: selecionado da base cadastral via busca)
            cliente_id = request.POST.get('cliente_id', '').strip()
            cliente = Cliente.objects.filter(id=cliente_id).first() if cliente_id else None

            # 2. Dados da Proposta & Operação
            linha_id = request.POST.get('linha_credito_id', '').strip()
            linha = get_object_or_404(LinhaCredito, id=linha_id, ativa=True)
            param = linha.parametros.filter(ativo=True).select_related('indexador').first()
            regras_doc = list(linha.regras_documentacao.select_related('tipo_documento').all())

            valor_solicitado = _parse_decimal(request.POST.get('valor_solicitado'), None)
            prazo_meses = _parse_int(request.POST.get('prazo_meses'), None)
            taxa_juros = _parse_decimal(request.POST.get('taxa_juros'), None)
            sistema_amortizacao = request.POST.get('sistema_amortizacao', '').strip()
            carencia_meses = _parse_int(request.POST.get('carencia_meses'), 0)
            parecer_proponente = request.POST.get('parecer_proponente', '').strip()

            # 3. Validações integradas aos parâmetros da linha de crédito
            erros = []
            if not cliente:
                erros.append("Selecione um cliente cadastrado utilizando o botão de busca.")
            if valor_solicitado is None or valor_solicitado <= 0:
                erros.append("Informe o valor solicitado da proposta.")
            if prazo_meses is None or prazo_meses < 1:
                erros.append("Informe o prazo em meses da proposta.")
            if taxa_juros is None or taxa_juros < 0:
                erros.append("Informe a taxa de juros (% a.m.) da proposta.")
            if not sistema_amortizacao:
                erros.append("Selecione o sistema de amortização da proposta.")

            indexador_operacao = None
            if param and not erros:
                if valor_solicitado < param.valor_minimo_operacao or valor_solicitado > param.valor_maximo_operacao:
                    erros.append(
                        f"O valor solicitado deve estar entre R$ {param.valor_minimo_operacao:,.2f} e R$ {param.valor_maximo_operacao:,.2f} para a linha '{linha.nome}'."
                    )
                if prazo_meses < param.prazo_minimo_meses or prazo_meses > param.prazo_maximo_meses:
                    erros.append(
                        f"O prazo deve estar entre {param.prazo_minimo_meses} e {param.prazo_maximo_meses} meses para a linha '{linha.nome}'."
                    )
                if carencia_meses < param.carencia_minima_meses or carencia_meses > param.carencia_maxima_meses:
                    erros.append(
                        f"A carência deve estar entre {param.carencia_minima_meses} e {param.carencia_maxima_meses} meses para a linha '{linha.nome}'."
                    )
                if taxa_juros < param.taxa_juros_minima:
                    erros.append(
                        f"A taxa de juros ({taxa_juros}% a.m.) não pode ser inferior à taxa mínima da linha ({param.taxa_juros_minima}% a.m.)."
                    )
                if param.taxa_juros_maxima is not None and taxa_juros > param.taxa_juros_maxima:
                    erros.append(
                        f"A taxa de juros ({taxa_juros}% a.m.) não pode ser superior à taxa máxima da linha ({param.taxa_juros_maxima}% a.m.)."
                    )

                sistemas_aceitos = param.sistemas_amortizacao_aceitos or []
                if sistemas_aceitos and sistema_amortizacao not in sistemas_aceitos:
                    sistemas_map = dict(ParametroCredito.SISTEMAS_AMORTIZACAO_CHOICES)
                    aceitos_str = ', '.join(sistemas_map.get(s, s) for s in sistemas_aceitos)
                    erros.append(
                        f"Sistema de amortização não permitido para a linha '{linha.nome}'. Sistemas aceitos: {aceitos_str}."
                    )

                if sistema_amortizacao in ParametroCredito.SISTEMAS_EXIGEM_INDEXADOR:
                    if not param.indexador:
                        erros.append(
                            f"A linha '{linha.nome}' exige um Indexador de Referência configurado para o sistema escolhido."
                        )
                    else:
                        indexador_operacao = param.indexador

            if regras_doc:
                docs_faltantes = [
                    r.tipo_documento.nome
                    for r in regras_doc
                    if r.obrigatoriedade == 'OBRIGATORIO' and f'doc_tipo_{r.tipo_documento_id}' not in request.FILES
                ]
                if docs_faltantes:
                    erros.append(
                        f"Anexe os documentos obrigatórios para a linha '{linha.nome}': {', '.join(docs_faltantes)}."
                    )

            if erros:
                for erro in erros:
                    messages.error(request, erro)
                context = {
                    'linhas_credito': linhas_credito,
                    'agencias': agencias,
                    'linhas_config': linhas_config,
                    'sistemas_amortizacao_choices': ParametroCredito.SISTEMAS_AMORTIZACAO_CHOICES,
                    'tipos_garantia_choices': [
                        (cod, label) for cod, label in RegraAlcada.TIPO_GARANTIA_CHOICES if cod != 'SEM_GARANTIA'
                    ],
                    'form_data': form_data,
                }
                return render(request, 'propostas/proposta_form.html', context)

            with transaction.atomic():
                agencia = agencias.first() or Agencia.objects.create(codigo='0001', nome='Agência Matriz')

                # Gerar números de identificação únicos (RF01.10)
                ano_atual = datetime.now().year
                seq = PropostaCredito.objects.count() + 1
                while PropostaCredito.objects.filter(numero_proposta=f"PROP-{seq:04d}").exists() or OperacaoCredito.objects.filter(numero_contrato=f"CTR-{ano_atual}-{seq:04d}").exists():
                    seq += 1
                numero_proposta = f"PROP-{seq:04d}"
                numero_contrato = f"CTR-{ano_atual}-{seq:04d}"

                operacao = OperacaoCredito.objects.create(
                    numero_contrato=numero_contrato,
                    cliente=cliente,
                    linha_credito=linha,
                    agencia=agencia,
                    valor_financiado=valor_solicitado,
                    taxa_juros=taxa_juros,
                    prazo_meses=prazo_meses,
                    sistema_amortizacao=sistema_amortizacao,
                    indexador=indexador_operacao,
                    carencia_meses=carencia_meses,
                )

                # Garantia informada
                tipo_garantia = request.POST.get('tipo_garantia', '').strip()
                valor_garantia = _parse_decimal(request.POST.get('valor_garantia'), Decimal('0'))
                if tipo_garantia and valor_garantia > Decimal('0'):
                    cobertura = (valor_garantia / valor_solicitado) * Decimal('100') if valor_solicitado > 0 else Decimal('0')
                    Garantia.objects.create(
                        operacao=operacao,
                        tipo_garantia=tipo_garantia,
                        descricao=f"Garantia informada na proposta {numero_proposta}",
                        valor_garantia=valor_garantia,
                        percentual_cobertura=cobertura
                    )

                # Salvar Proposta (RF01.11)
                proposta = PropostaCredito.objects.create(
                    numero_proposta=numero_proposta,
                    operacao=operacao,
                    cliente=cliente,
                    status='EM_ANALISE',
                    valor_solicitado=valor_solicitado,
                    parecer_proponente=parecer_proponente
                )

                # Salvar documentação conforme regras da linha (ou fallback se linha sem regras)
                if regras_doc:
                    for regra in regras_doc:
                        file_key = f'doc_tipo_{regra.tipo_documento_id}'
                        uploaded = request.FILES.get(file_key)
                        DocumentoProposta.objects.create(
                            proposta=proposta,
                            tipo_documento=regra.tipo_documento.nome,
                            arquivo=uploaded,
                            status='EMITIDO' if uploaded else 'PENDENTE',
                            obrigatorio=(regra.obrigatoriedade == 'OBRIGATORIO'),
                        )
                else:
                    for file_key in request.FILES:
                        uploaded = request.FILES[file_key]
                        tipo_doc = file_key.replace('_', ' ').title()
                        DocumentoProposta.objects.create(
                            proposta=proposta,
                            tipo_documento=tipo_doc,
                            arquivo=uploaded,
                            status='EMITIDO',
                            obrigatorio=True
                        )

                # Executar motor de decisão inicial
                motor = MotorDecisaoCredito(proposta)
                motor.executar_analise_completa()

            messages.success(request, f"Proposta {proposta.numero_proposta} cadastrada e enviada para análise com sucesso!")
            return redirect('analise_detalhe', proposta_id=proposta.id)

        except Exception as e:
            messages.error(request, f"Erro ao cadastrar proposta: {str(e)}")

    context = {
        'linhas_credito': linhas_credito,
        'agencias': agencias,
        'linhas_config': linhas_config,
        'sistemas_amortizacao_choices': ParametroCredito.SISTEMAS_AMORTIZACAO_CHOICES,
        'tipos_garantia_choices': [
            (cod, label) for cod, label in RegraAlcada.TIPO_GARANTIA_CHOICES if cod != 'SEM_GARANTIA'
        ],
        'form_data': form_data,
    }
    return render(request, 'propostas/proposta_form.html', context)


@login_required
@permissao_modulo_requerida('pode_consultar_historico')
def proposta_historico(request):
    """
    Histórico de Análises e Propostas (Wireframe 4.4):
    - Filtros por cliente (nome ou CPF/CNPJ com ou sem pontuação), proposta, linha, sistema, período e status
    - Tabela consolidada com condições da operação, carência, indexador e progresso de votação
    - Exportação completa para CSV
    """
    propostas = PropostaCredito.objects.select_related(
        'cliente', 'operacao__linha_credito', 'operacao__indexador'
    ).prefetch_related('operacao__garantias', 'votos').all()

    # Controle de visibilidade: usuários comuns veem apenas propostas em que participaram
    # do ciclo de votação; Administrador Geral (acesso a Configurações) vê todas
    visao_geral = usuario_tem_visao_geral(request.user)
    if not visao_geral:
        propostas = propostas.filter(votos__usuario=request.user).distinct()

    # Filtros
    q_cliente = request.GET.get('cliente', '').strip()
    q_proposta = request.GET.get('proposta', '').strip()
    q_linha = request.GET.get('linha', '')
    q_sistema = request.GET.get('sistema', '')
    q_status = request.GET.get('status', '')
    data_inicio = request.GET.get('data_inicio', '')
    data_fim = request.GET.get('data_fim', '')

    if q_cliente:
        digitos = re.sub(r'\D', '', q_cliente)
        propostas = propostas.annotate(
            cpf_cnpj_limpo=Replace(
                Replace(
                    Replace(
                        Replace('cliente__cpf_cnpj', Value('.'), Value('')),
                        Value('-'),
                        Value(''),
                    ),
                    Value('/'),
                    Value(''),
                ),
                Value(' '),
                Value(''),
            )
        )
        filtro_cli = Q(cliente__nome__icontains=q_cliente) | Q(cliente__cpf_cnpj__icontains=q_cliente)
        if digitos:
            filtro_cli |= Q(cpf_cnpj_limpo__icontains=digitos)
        propostas = propostas.filter(filtro_cli)
    if q_proposta:
        propostas = propostas.filter(numero_proposta__icontains=q_proposta)
    if q_linha:
        propostas = propostas.filter(operacao__linha_credito_id=q_linha)
    if q_sistema:
        propostas = propostas.filter(operacao__sistema_amortizacao=q_sistema)
    if q_status:
        propostas = propostas.filter(status=q_status)
    if data_inicio:
        propostas = propostas.filter(data_cadastro__date__gte=data_inicio)
    if data_fim:
        propostas = propostas.filter(data_cadastro__date__lte=data_fim)

    total_filtradas = propostas.count()

    # Exportar CSV se solicitado
    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
        response['Content-Disposition'] = f'attachment; filename="historico_propostas_{datetime.now().strftime("%Y%m%d_%H%M")}.csv"'

        writer = csv.writer(response, delimiter=';')
        writer.writerow([
            'Nº Proposta', 'Data Cadastro', 'Cliente', 'CPF/CNPJ', 'Natureza',
            'Linha de Crédito', 'Categoria', 'Valor Solicitado', 'Prazo (m)', 'Carência (m)',
            'Taxa (% a.m.)', 'Sistema Amortização', 'Indexador', 'Garantias',
            'Valor Aprovado', 'Status', 'Alçada Exigida', 'Votos Registrados',
            'Pontuação', 'Parecer do Proponente'
        ])

        for p in propostas:
            op = p.operacao
            garantias_str = ', '.join(
                f"{g.tipo_garantia} (R$ {g.valor_garantia:.2f})".replace('.', ',')
                for g in op.garantias.all()
            ) if op else ''
            parecer_txt = (p.parecer_proponente or p.observacoes or '').replace('\r', ' ').replace('\n', ' ')
            writer.writerow([
                p.numero_proposta,
                p.data_cadastro.strftime('%d/%m/%Y %H:%M'),
                p.cliente.nome,
                p.cliente.cpf_cnpj,
                p.cliente.get_tipo_pessoa_display(),
                op.linha_credito.nome if op else '',
                op.linha_credito.categoria if op else '',
                f"R$ {p.valor_solicitado:.2f}".replace('.', ','),
                op.prazo_meses if op else '',
                op.carencia_meses if op else 0,
                f"{op.taxa_juros:.2f}%".replace('.', ',') if op else '',
                op.get_sistema_amortizacao_display() if op else '',
                op.indexador.nome if (op and op.indexador) else 'Pré-fixado',
                garantias_str or 'Sem garantia',
                f"R$ {p.valor_aprovado:.2f}".replace('.', ',') if p.valor_aprovado else '-',
                p.get_status_display(),
                f"Nível {p.nivel_votacao_exigido}",
                f"{p.votos.count()} voto(s) - {avaliar_estado_votacao(p)['resumo_curto']}",
                f"{p.resultado_pontuacao}" if p.resultado_pontuacao else '-',
                parecer_txt,
            ])
        return response

    linhas_credito = LinhaCredito.objects.filter(ativa=True)
    propostas_lista = list(propostas)
    for p in propostas_lista:
        p.estado_votacao = avaliar_estado_votacao(p)

    context = {
        'propostas': propostas_lista,
        'total_filtradas': total_filtradas,
        'visao_geral': visao_geral,
        'linhas_credito': linhas_credito,
        'sistemas_amortizacao_choices': ParametroCredito.SISTEMAS_AMORTIZACAO_CHOICES,
        'filtros': {
            'cliente': q_cliente,
            'proposta': q_proposta,
            'linha': q_linha,
            'sistema': q_sistema,
            'status': q_status,
            'data_inicio': data_inicio,
            'data_fim': data_fim,
        }
    }
    return render(request, 'propostas/historico.html', context)
