from django.contrib import admin
from django.urls import path, re_path
from django.shortcuts import redirect
from django.conf import settings
from django.conf.urls.static import static
from django.views.static import serve

from core import views as core_views
from propostas import views as propostas_views
from analises import views as analises_views
from parametros import views as parametros_views
from usuarios import views as usuarios_views

urlpatterns = [
    # Admin nativo do Django
    path('admin/', admin.site.urls),

    # Autenticação e Dashboard (Módulo Core)
    path('', core_views.dashboard_view, name='dashboard'),
    path('login/', core_views.login_view, name='login'),
    path('logout/', core_views.logout_view, name='logout'),
    path('api/clientes/buscar/', core_views.api_buscar_clientes, name='api_buscar_clientes'),

    # Módulo 1 & 3: Cadastro de Proposta e Histórico de Análises
    path('propostas/novo/', propostas_views.proposta_create, name='proposta_create'),
    path('historico/', propostas_views.proposta_historico, name='proposta_historico'),

    # Módulo 2: Análise de Proposta e Motor de Decisão
    path('analises/', analises_views.analise_lista, name='analise_lista'),
    path('analises/<int:proposta_id>/', analises_views.analise_detalhe, name='analise_detalhe'),
    path('analises/<int:proposta_id>/votar/', analises_views.analise_votar, name='analise_votar'),
    path('analises/<int:proposta_id>/documento/', analises_views.analise_documento_upload, name='analise_documento_upload'),

    # Módulo 4: Gerenciamento de Parâmetros
    path('parametros/', parametros_views.parametros_view, name='parametros_view'),
    path('parametros/linha/salvar/', parametros_views.salvar_linha_credito, name='salvar_linha_credito'),
    path('parametros/pesos/salvar/', parametros_views.salvar_pesos_indicadores, name='salvar_pesos_indicadores'),
    path('parametros/alcada/salvar/', parametros_views.salvar_regra_alcada, name='salvar_regra_alcada'),
    path('parametros/alcada/<int:regra_id>/excluir/', parametros_views.excluir_regra_alcada, name='excluir_regra_alcada'),
    path('parametros/documentacao/salvar/', parametros_views.salvar_documentacao_linha, name='salvar_documentacao_linha'),
    path('parametros/documentacao/tipo/salvar/', parametros_views.salvar_tipo_documento, name='salvar_tipo_documento'),
    path('parametros/documentacao/tipo/<int:tipo_id>/excluir/', parametros_views.excluir_tipo_documento, name='excluir_tipo_documento'),
    path('parametros/taxa/salvar/', parametros_views.salvar_taxa_mercado, name='salvar_taxa_mercado'),

    # Módulo Configurações (Submódulos: Agências e Usuários)
    path('configuracoes/', usuarios_views.configuracoes_hub, name='configuracoes_hub'),
    path('configuracoes/agencias/', parametros_views.instituicao_view, name='agencias_view'),
    path('instituicao/', parametros_views.instituicao_view, name='instituicao_view'),
    path('instituicao/agencias/salvar/', parametros_views.salvar_agencia, name='salvar_agencia'),
    path('instituicao/agencias/<int:agencia_id>/status/', parametros_views.alternar_status_agencia, name='alternar_status_agencia'),

    path('usuarios/', usuarios_views.usuarios_view, name='usuarios_view'),
    path('usuarios/salvar/', usuarios_views.salvar_usuario, name='salvar_usuario'),
    path('usuarios/<int:user_id>/status/', usuarios_views.alternar_status_usuario, name='alternar_status_usuario'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
else:
    urlpatterns += [
        re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
    ]
