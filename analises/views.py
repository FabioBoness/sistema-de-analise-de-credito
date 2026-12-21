import re
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q, Value
from django.db.models.functions import Replace
from django.utils import timezone
from propostas.models import PropostaCredito, DocumentoProposta
from parametros.models import TipoDocumento, RegraDocumentacaoLinha
from usuarios.decorators import permissao_modulo_requerida
from .models import Analise, VotoAnalise
from .services import (
    MotorDecisaoCredito,
    registrar_voto_proposta,
    avaliar_estado_votacao,
    usuario_tem_visao_geral,
    proposta_pendente_voto_usuario,
    usuario_pode_visualizar_proposta,
)

@login_required
@permissao_modulo_requerida('pode_analisar_proposta')
def analise_lista(request):
    """
    Lista de propostas para análise (RF02.01, RF02.02, RF02.03)
    """
    propostas = PropostaCredito.objects.select_related(
        'cliente', 'operacao__linha_credito', 'operacao__indexador'
    ).prefetch_related('votos').order_by('-data_cadastro')
    q = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '')

    if q:
        digitos = re.sub(r'\D', '', q)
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
        filtro_q = (
            Q(cliente__nome__icontains=q) |
            Q(cliente__cpf_cnpj__icontains=q) |
            Q(numero_proposta__icontains=q)
        )
        if digitos:
            filtro_q |= Q(cpf_cnpj_limpo__icontains=digitos)
        propostas = propostas.filter(filtro_q)

    if status_filter:
        propostas = propostas.filter(status=status_filter)

    visao_geral = usuario_tem_visao_geral(request.user)
    perfil = getattr(request.user, 'perfil', None)
    nivel_autorizado = perfil.nivel_votacao_autorizado if perfil else (4 if request.user.is_superuser else 1)

    propostas_lista = []
    for p in propostas:
        estado = avaliar_estado_votacao(p)
        if not visao_geral and not proposta_pendente_voto_usuario(p, request.user, estado_votacao=estado):
            continue
        p.estado_votacao = estado
        propostas_lista.append(p)

    context = {
        'propostas': propostas_lista,
        'q': q,
        'status_filter': status_filter,
        'visao_geral': visao_geral,
        'nivel_autorizado': nivel_autorizado,
    }
    return render(request, 'analises/analise_lista.html', context)


@login_required
@permissao_modulo_requerida('pode_analisar_proposta')
def analise_detalhe(request, proposta_id):
    """
    Tela Principal de Análise de Proposta (Wireframes 4.3.1 a 4.3.5)
    Apresenta as 5 abas integradas:
    1. Dados da Proposta
    2. Análise Financeira (Cronograma Price/SAC/SPV e Composição de Custos)
    3. Análise de Risco (Classificação de Risco, Fatores Ponderados e Conclusão)
    4. Parecer e Votação (Níveis de alçada de 1 a 4, parecer do proponente, parecer técnico e votos)
    5. Documentos (Checklist e anexos)
    """
    proposta = get_object_or_404(
        PropostaCredito.objects.select_related(
            'cliente', 'operacao__linha_credito', 'operacao__agencia', 'operacao__indexador'
        ).prefetch_related('operacao__garantias', 'votos__usuario', 'documentos'),
        id=proposta_id
    )

    # Executar motor de decisão para garantir indicadores calculados
    motor = MotorDecisaoCredito(proposta)
    dados_motor = motor.executar_analise_completa()

    # Votos já registrados e avaliação da regra Melhor de 3 por nível
    votos_registrados = proposta.votos.all().order_by('nivel_votacao', 'data_voto')
    estado_votacao = avaliar_estado_votacao(proposta)

    # Controle de visibilidade: apenas propostas pendentes do voto do usuário,
    # propostas em que ele participou da votação ou Administrador Geral
    if not usuario_pode_visualizar_proposta(proposta, request.user, estado_votacao=estado_votacao):
        messages.error(request, "Você não tem permissão para visualizar esta proposta.")
        return redirect('analise_lista')

    proximo_nivel = estado_votacao['nivel_atual']
    nivel_atual_info = estado_votacao['nivel_atual_info']

    # Verificar permissão de votação do usuário logado
    perfil = getattr(request.user, 'perfil', None)
    nivel_autorizado = perfil.nivel_votacao_autorizado if perfil else (4 if request.user.is_superuser else 1)
    analise_concluida = estado_votacao['concluida'] or (
        proposta.status in ['APROVADO', 'REPROVADO', 'APROVADO_COM_RESSALVA', 'CANCELADA']
    )
    usuario_ja_votou_nivel_atual = False
    if proximo_nivel is not None:
        usuario_ja_votou_nivel_atual = any(
            v.nivel_votacao == proximo_nivel and v.usuario_id == request.user.id
            for v in votos_registrados
        )
    pode_votar_nivel_atual = (
        not analise_concluida
        and proximo_nivel is not None
        and not usuario_ja_votou_nivel_atual
        and ((proximo_nivel <= nivel_autorizado) or request.user.is_superuser)
    )

    # Histórico real do proponente na base
    outras_propostas = PropostaCredito.objects.filter(cliente=proposta.cliente).exclude(id=proposta.id)
    historico_proponente = {
        'total_anteriores': outras_propostas.count(),
        'aprovadas': outras_propostas.filter(status__in=['APROVADO', 'APROVADO_COM_RESSALVA']).count(),
        'reprovadas': outras_propostas.filter(status='REPROVADO').count(),
        'em_analise': outras_propostas.filter(status='EM_ANALISE').count(),
        'possui_restricao': bool(proposta.cliente.inadimplencia_interna or proposta.cliente.inadimplencia_mercado),
    }

    # Documentos da proposta (integrado às regras de documentação da linha)
    linha_op = proposta.operacao.linha_credito if proposta.operacao else None
    regras_doc_linha = list(
        linha_op.regras_documentacao.select_related('tipo_documento').all()
    ) if linha_op else []
    regras_doc_por_nome = {r.tipo_documento.nome.lower(): r for r in regras_doc_linha}

    documentos = proposta.documentos.all()
    if not documentos.exists():
        if regras_doc_linha:
            for regra in regras_doc_linha:
                DocumentoProposta.objects.create(
                    proposta=proposta,
                    tipo_documento=regra.tipo_documento.nome,
                    status='PENDENTE',
                    obrigatorio=(regra.obrigatoriedade == 'OBRIGATORIO'),
                )
        else:
            # Fallback padrão caso a linha não tenha regras de documentação configuradas
            tipos_padrao = [
                'RG e CPF', 'Comprovante de Residência', 'Comprovante de Renda',
                'Declaração de IR', 'Matrícula do Imóvel', 'Laudo de Avaliação',
                'Projeto Técnico', 'Outros Documentos'
            ]
            for t in tipos_padrao:
                DocumentoProposta.objects.create(
                    proposta=proposta,
                    tipo_documento=t,
                    status='EMITIDO' if t in ['RG e CPF', 'Comprovante de Residência', 'Comprovante de Renda'] else 'PENDENTE',
                    obrigatorio=True
                )
        documentos = proposta.documentos.all()

    documentos_obrigatorios_pendentes = [
        d.tipo_documento for d in documentos if d.obrigatorio and d.status != 'EMITIDO'
    ]

    tipos_documento_upload = []
    for td in TipoDocumento.objects.filter(ativo=True):
        regra_match = regras_doc_por_nome.get(td.nome.lower())
        exigencia = regra_match.obrigatoriedade if regra_match else None
        tipos_documento_upload.append({
            'nome': td.nome,
            'categoria': td.categoria,
            'exigencia': exigencia,
        })

    # Proposta anterior e próxima para navegação (respeitando visibilidade do usuário)
    if usuario_tem_visao_geral(request.user):
        proposta_anterior = PropostaCredito.objects.filter(id__lt=proposta.id).order_by('-id').first()
        proposta_proxima = PropostaCredito.objects.filter(id__gt=proposta.id).order_by('id').first()
    else:
        ids_visiveis = [
            p.id for p in PropostaCredito.objects.prefetch_related('votos').order_by('id')
            if usuario_pode_visualizar_proposta(p, request.user)
        ]
        proposta_anterior = PropostaCredito.objects.filter(id__in=ids_visiveis, id__lt=proposta.id).order_by('-id').first()
        proposta_proxima = PropostaCredito.objects.filter(id__in=ids_visiveis, id__gt=proposta.id).order_by('id').first()

    context = {
        'proposta': proposta,
        'analise': dados_motor['analise'],
        'simulacao': dados_motor['simulacao'],
        'pontuacao_final': dados_motor['pontuacao_final'],
        'classificacao_risco': dados_motor['classificacao_risco'],
        'recomendacao': dados_motor['recomendacao'],
        'fatores_avaliados': dados_motor['fatores_avaliados'],
        'alertas_enquadramento': dados_motor['alertas_enquadramento'],
        'historico_proponente': historico_proponente,
        'votos_registrados': votos_registrados,
        'estado_votacao': estado_votacao,
        'proximo_nivel': proximo_nivel,
        'nivel_atual_info': nivel_atual_info,
        'nivel_autorizado': nivel_autorizado,
        'usuario_ja_votou_nivel_atual': usuario_ja_votou_nivel_atual,
        'pode_votar_nivel_atual': pode_votar_nivel_atual,
        'analise_concluida': analise_concluida,
        'documentos': documentos,
        'documentos_obrigatorios_pendentes': documentos_obrigatorios_pendentes,
        'tipos_documento_upload': tipos_documento_upload,
        'proposta_anterior': proposta_anterior,
        'proposta_proxima': proposta_proxima,
    }
    return render(request, 'analises/analise_detalhe.html', context)


@login_required
@permissao_modulo_requerida('pode_analisar_proposta')
def analise_votar(request, proposta_id):
    """
    Submissão de Voto e Parecer Técnico (RF02.11, RF02.12, RF02.14, RF02.15, RF02.17)
    """
    if request.method != 'POST':
        return redirect(f"/analises/{proposta_id}/#votacao")

    proposta = get_object_or_404(PropostaCredito, id=proposta_id)
    voto = request.POST.get('voto')
    parecer = request.POST.get('parecer', '').strip()
    nivel_votacao = int(request.POST.get('nivel_votacao', '1'))

    if not voto:
        messages.error(request, "Por favor, selecione uma decisão para o voto (Aprovar, Aprovar com Ressalva ou Reprovar).")
        return redirect(f"/analises/{proposta_id}/#votacao")

    if not parecer:
        messages.error(request, "A justificativa técnica do voto é obrigatória.")
        return redirect(f"/analises/{proposta_id}/#votacao")

    try:
        registrar_voto_proposta(
            proposta=proposta,
            usuario=request.user,
            voto=voto,
            parecer=parecer,
            nivel_votacao=nivel_votacao
        )
        messages.success(request, f"Voto de nível {nivel_votacao} registrado com sucesso!")
    except PermissionError as pe:
        messages.error(request, str(pe))
    except Exception as e:
        messages.error(request, f"Erro ao registrar voto: {str(e)}")

    return redirect(f"/analises/{proposta_id}/#votacao")


@login_required
@permissao_modulo_requerida('pode_analisar_proposta')
def analise_documento_upload(request, proposta_id):
    """
    Upload de novos documentos ou atualização de checklist na análise (Wireframe 4.3.5)
    """
    if request.method != 'POST':
        return redirect('analise_detalhe', proposta_id=proposta_id)

    proposta = get_object_or_404(PropostaCredito, id=proposta_id)
    tipo_documento = request.POST.get('tipo_documento', 'Documento Geral')
    arquivo = request.FILES.get('arquivo')
    observacao = request.POST.get('observacao', '')

    if arquivo:
        eh_obrigatorio = False
        if proposta.operacao and proposta.operacao.linha_credito:
            regra_doc = RegraDocumentacaoLinha.objects.filter(
                linha_credito=proposta.operacao.linha_credito,
                tipo_documento__nome__iexact=tipo_documento,
            ).first()
            if regra_doc:
                eh_obrigatorio = (regra_doc.obrigatoriedade == 'OBRIGATORIO')

        doc_existente = proposta.documentos.filter(tipo_documento__iexact=tipo_documento).first()
        if doc_existente:
            doc_existente.arquivo = arquivo
            doc_existente.status = 'EMITIDO'
            doc_existente.observacao = observacao or doc_existente.observacao
            doc_existente.save()
        else:
            DocumentoProposta.objects.create(
                proposta=proposta,
                tipo_documento=tipo_documento,
                arquivo=arquivo,
                status='EMITIDO',
                obrigatorio=eh_obrigatorio,
                observacao=observacao
            )
        messages.success(request, f"Documento '{tipo_documento}' anexado com sucesso!")
    else:
        messages.warning(request, "Nenhum arquivo foi selecionado.")

    return redirect(f"/analises/{proposta_id}/#documentos")
