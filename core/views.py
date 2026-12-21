import re
from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.contrib import messages
from django.db.models import Count, Value
from django.db.models.functions import Replace
from propostas.models import PropostaCredito, OperacaoCredito
from clientes.models import Cliente
from parametros.models import LinhaCredito
from analises.services import (
    usuario_tem_visao_geral,
    usuario_pode_visualizar_proposta,
    avaliar_estado_votacao,
)

@login_required
def dashboard_view(request):
    """
    Tela Inicial (Wireframe 4.1):
    - KPIs principais
    - Gráfico Donut de Propostas por Status
    - Gráfico de Barras de Propostas por Linha de Crédito
    - Propostas recentes
    """
    visao_geral = usuario_tem_visao_geral(request.user)
    if visao_geral:
        propostas_base = PropostaCredito.objects.all()
    else:
        ids_visiveis = [
            p.id
            for p in PropostaCredito.objects.prefetch_related('votos').all()
            if usuario_pode_visualizar_proposta(p, request.user)
        ]
        propostas_base = PropostaCredito.objects.filter(id__in=ids_visiveis)

    total_analise = propostas_base.filter(status='EM_ANALISE').count()
    total_aprovadas = propostas_base.filter(status='APROVADO').count()
    total_reprovadas = propostas_base.filter(status='REPROVADO').count()
    total_ressalva = propostas_base.filter(status='APROVADO_COM_RESSALVA').count()
    total_canceladas = propostas_base.filter(status='CANCELADA').count()
    total_real = propostas_base.count()
    divisor = total_real or 1

    perc_analise = round((total_analise / divisor) * 100, 1)
    perc_aprovadas = round((total_aprovadas / divisor) * 100, 1)
    perc_reprovadas = round((total_reprovadas / divisor) * 100, 1)
    perc_ressalva = round((total_ressalva / divisor) * 100, 1)

    # Linhas de crédito e contagem de propostas (respeitando visibilidade do usuário)
    linhas = LinhaCredito.objects.filter(ativa=True)
    linhas_labels = []
    linhas_counts = []
    for linha in linhas:
        qtd = propostas_base.filter(operacao__linha_credito=linha).count()
        linhas_labels.append(linha.nome)
        linhas_counts.append(qtd)

    propostas_recentes = list(
        propostas_base.select_related('cliente', 'operacao__linha_credito', 'operacao__indexador')
        .prefetch_related('votos')
        .order_by('-data_cadastro')[:8]
    )
    for p in propostas_recentes:
        p.estado_votacao = avaliar_estado_votacao(p)

    context = {
        'visao_geral': visao_geral,
        'total_analise': total_analise,
        'total_aprovadas': total_aprovadas,
        'total_reprovadas': total_reprovadas,
        'total_ressalva': total_ressalva,
        'total_geral': total_real,
        'perc_analise': perc_analise,
        'perc_aprovadas': perc_aprovadas,
        'perc_reprovadas': perc_reprovadas,
        'perc_ressalva': perc_ressalva,
        'linhas_labels': linhas_labels,
        'linhas_counts': linhas_counts,
        'propostas_recentes': propostas_recentes,
    }
    return render(request, 'core/dashboard.html', context)


def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            messages.success(request, f"Bem-vindo(a), {user.first_name or user.username}!")
            next_url = request.GET.get('next', 'dashboard')
            return redirect(next_url)
        else:
            messages.error(request, "Usuário ou senha inválidos.")

    return render(request, 'core/login.html')


def logout_view(request):
    logout(request)
    messages.info(request, "Sessão encerrada com sucesso.")
    return redirect('login')


@login_required
def api_buscar_clientes(request):
    """
    Endpoint JSON para busca de clientes:
    - Por nome: aceita busca por parte do nome (case-insensitive).
    - Por CPF/CNPJ: exige número completo (11 dígitos para CPF ou 14 para CNPJ),
      aceitando com ou sem pontuação (., -, /).
    """
    q = request.GET.get('q', '').strip()
    if not q:
        return JsonResponse({'clientes': [], 'aviso': ''})

    eh_busca_documento = bool(re.fullmatch(r'[\d.\-/\s]+', q))
    if eh_busca_documento:
        digitos = re.sub(r'\D', '', q)
        if len(digitos) not in (11, 14):
            return JsonResponse({
                'clientes': [],
                'aviso': 'Para buscar por CPF ou CNPJ, informe o número completo (11 dígitos para CPF ou 14 dígitos para CNPJ).'
            })

        clientes = (
            Cliente.objects.annotate(
                cpf_cnpj_limpo=Replace(
                    Replace(
                        Replace(
                            Replace('cpf_cnpj', Value('.'), Value('')),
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
            .filter(cpf_cnpj_limpo=digitos)
            .order_by('nome')
        )
    else:
        clientes = Cliente.objects.filter(nome__icontains=q).order_by('nome')

    data = []
    for c in clientes[:20]:
        data.append({
            'id': c.id,
            'nome': c.nome,
            'cpf_cnpj': c.cpf_cnpj,
            'tipo_pessoa': c.tipo_pessoa,
            'tipo_pessoa_display': c.get_tipo_pessoa_display(),
            'telefone': c.telefone or '',
            'email': c.email or '',
            'renda_mensal': f"{c.renda_mensal:.2f}",
            'despesa_mensal': f"{c.despesa_mensal:.2f}",
            'endividamento_atual': f"{c.endividamento_atual:.2f}",
            'patrimonio_total': f"{c.patrimonio_total:.2f}",
            'score': c.score,
            'rating': c.rating,
        })

    return JsonResponse({'clientes': data, 'aviso': ''})
