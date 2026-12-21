from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q
from .models import PerfilUsuario, Agencia
from .decorators import permissao_modulo_requerida

@login_required
@permissao_modulo_requerida('pode_gerenciar_usuarios')
def usuarios_view(request):
    """
    Gestão de Usuários (Wireframe 4.6):
    - Métricas de usuários (Total, Ativos, Inativos, Perfis)
    - Tabela de usuários com busca e filtros (Cargo, Setor, Alçada, Status)
    - Painel lateral de detalhes e permissões por módulo
    """
    usuarios = User.objects.select_related('perfil').prefetch_related('perfil__agencias').order_by('first_name', 'username')
    agencias = Agencia.objects.filter(ativa=True).order_by('codigo')

    # Filtros
    q = request.GET.get('q', '').strip()
    cargo_filter = request.GET.get('cargo', '').strip()
    setor_filter = request.GET.get('setor', '').strip()
    alcada_filter = request.GET.get('alcada', '').strip()
    status_filter = request.GET.get('status', '').strip()

    if q:
        usuarios = usuarios.filter(
            Q(username__icontains=q) |
            Q(first_name__icontains=q) |
            Q(last_name__icontains=q) |
            Q(email__icontains=q)
        )

    if cargo_filter:
        usuarios = usuarios.filter(perfil__cargo__iexact=cargo_filter)

    if setor_filter:
        usuarios = usuarios.filter(perfil__setor__iexact=setor_filter)

    if alcada_filter:
        try:
            usuarios = usuarios.filter(perfil__nivel_votacao_autorizado=int(alcada_filter))
        except ValueError:
            pass

    if status_filter == 'ativo':
        usuarios = usuarios.filter(is_active=True)
    elif status_filter == 'inativo':
        usuarios = usuarios.filter(is_active=False)

    # Listas dinâmicas para os filtros
    cargos_disponiveis = (
        PerfilUsuario.objects.exclude(cargo__isnull=True)
        .exclude(cargo='')
        .values_list('cargo', flat=True)
        .distinct()
        .order_by('cargo')
    )
    setores_disponiveis = (
        PerfilUsuario.objects.exclude(setor__isnull=True)
        .exclude(setor='')
        .values_list('setor', flat=True)
        .distinct()
        .order_by('setor')
    )

    total_usuarios = User.objects.count()
    total_ativos = User.objects.filter(is_active=True).count()
    total_inativos = User.objects.filter(is_active=False).count()
    perc_ativos = round((total_ativos / max(1, total_usuarios)) * 100, 1)

    usuario_selecionado = usuarios.first()
    user_id = request.GET.get('user_id')
    if user_id:
        usuario_selecionado = get_object_or_404(User, id=user_id)

    context = {
        'usuarios': usuarios,
        'usuario_selecionado': usuario_selecionado,
        'agencias': agencias,
        'total_usuarios': total_usuarios,
        'total_ativos': total_ativos,
        'total_inativos': total_inativos,
        'perc_ativos': perc_ativos,
        'q': q,
        'cargo_filter': cargo_filter,
        'setor_filter': setor_filter,
        'alcada_filter': alcada_filter,
        'status_filter': status_filter,
        'cargos_disponiveis': cargos_disponiveis,
        'setores_disponiveis': setores_disponiveis,
    }
    return render(request, 'usuarios/usuarios.html', context)


@login_required
@permissao_modulo_requerida('pode_gerenciar_usuarios')
def salvar_usuario(request):
    if request.method != 'POST':
        return redirect('usuarios_view')

    user_id = request.POST.get('user_id')
    username = request.POST.get('username', '').strip()
    first_name = request.POST.get('first_name', '').strip()
    last_name = request.POST.get('last_name', '').strip()
    email = request.POST.get('email', '').strip()
    cargo = request.POST.get('cargo', 'Analista de Crédito')
    setor = request.POST.get('setor', 'Crédito')
    nivel_votacao = int(request.POST.get('nivel_votacao', '1'))
    senha = request.POST.get('password', '').strip()

    # Permissões por módulo (Checkboxes)
    pode_cadastrar = request.POST.get('pode_cadastrar_proposta') == 'on'
    pode_analisar = request.POST.get('pode_analisar_proposta') == 'on'
    pode_historico = request.POST.get('pode_consultar_historico') == 'on'
    pode_parametros = request.POST.get('pode_gerenciar_parametros') == 'on'
    pode_instituicao = request.POST.get('pode_gerenciar_instituicao') == 'on'
    pode_usuarios = request.POST.get('pode_gerenciar_usuarios') == 'on'
    is_active = request.POST.get('is_active') == 'on'

    if user_id:
        user = get_object_or_404(User, id=user_id)
        user.first_name = first_name
        user.last_name = last_name
        user.email = email
        user.is_active = is_active
        if not pode_usuarios and user.username != 'admin':
            user.is_superuser = False
            user.is_staff = False
        if senha:
            user.set_password(senha)
        user.save()
    else:
        if User.objects.filter(username=username).exists():
            messages.error(request, f"Usuário '{username}' já existe.")
            return redirect('usuarios_view')
        user = User.objects.create_user(
            username=username,
            email=email,
            password=senha or '123456',
            first_name=first_name,
            last_name=last_name,
            is_active=is_active
        )

    # Perfil
    perfil, _ = PerfilUsuario.objects.get_or_create(user=user)
    perfil.cargo = cargo
    perfil.setor = setor
    perfil.nivel_votacao_autorizado = nivel_votacao
    perfil.pode_cadastrar_proposta = pode_cadastrar
    perfil.pode_analisar_proposta = pode_analisar
    perfil.pode_consultar_historico = pode_historico
    perfil.pode_gerenciar_parametros = pode_parametros
    perfil.pode_gerenciar_instituicao = pode_instituicao
    perfil.pode_gerenciar_usuarios = pode_usuarios
    perfil.save()

    # Agências vinculadas
    agencias_ids = request.POST.getlist('agencias')
    if agencias_ids:
        perfil.agencias.set(agencias_ids)

    messages.success(request, f"Usuário {user.get_full_name() or user.username} atualizado com sucesso!")
    return redirect(f"/usuarios/?user_id={user.id}")


@login_required
@permissao_modulo_requerida('pode_gerenciar_usuarios')
def alternar_status_usuario(request, user_id):
    user = get_object_or_404(User, id=user_id)
    if user == request.user:
        messages.error(request, "Você não pode desativar seu próprio usuário em sessão.")
    else:
        user.is_active = not user.is_active
        user.save()
        status_str = "ativado" if user.is_active else "desativado"
        messages.success(request, f"Usuário {user.username} {status_str} com sucesso.")
    return redirect(f"/usuarios/?user_id={user.id}")


@login_required
def configuracoes_hub(request):
    """Redireciona para o submódulo de Configurações que o usuário tiver permissão."""
    perfil = getattr(request.user, 'perfil', None)
    if perfil is not None:
        if perfil.pode_gerenciar_usuarios:
            return redirect('usuarios_view')
        elif perfil.pode_gerenciar_instituicao:
            return redirect('instituicao_view')
        messages.error(request, "Acesso não autorizado: seu perfil não possui permissão para acessar o módulo de Configurações.")
        return redirect('dashboard')

    if request.user.is_superuser:
        return redirect('usuarios_view')
    messages.error(request, "Acesso não autorizado: seu perfil não possui permissão para acessar o módulo de Configurações.")
    return redirect('dashboard')

