from functools import wraps
from django.shortcuts import redirect
from django.contrib import messages

def permissao_modulo_requerida(nome_permissao):
    """
    Decorator que valida se o usuário autenticado possui permissão para acessar o módulo.
    Superusuários possuem acesso irrestrito a todos os módulos e submódulos.
    """
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('login')

            perfil = getattr(request.user, 'perfil', None)
            if perfil is not None:
                if getattr(perfil, nome_permissao, False):
                    return view_func(request, *args, **kwargs)
                messages.error(request, "Acesso não autorizado: seu perfil de usuário não possui permissão para acessar esta área do sistema.")
                return redirect('dashboard')

            if request.user.is_superuser:
                return view_func(request, *args, **kwargs)

            messages.error(request, "Acesso não autorizado: seu perfil de usuário não possui permissão para acessar esta área do sistema.")
            return redirect('dashboard')
        return _wrapped_view
    return decorator
