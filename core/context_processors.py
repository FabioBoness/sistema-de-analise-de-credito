def global_context(request):
    """Context processor providing user permissions and notifications globally."""
    context = {
        'app_name': 'Sistema de Análise e Risco de Crédito',
        'current_user_profile': None,
    }
    if request.user.is_authenticated:
        # Check if user has an associated PerfilUsuario
        if hasattr(request.user, 'perfil'):
            context['current_user_profile'] = request.user.perfil
    return context
