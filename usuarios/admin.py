from django.contrib import admin
from .models import Agencia, PerfilUsuario

@admin.register(Agencia)
class AgenciaAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'nome', 'cidade', 'uf', 'ativa')
    list_filter = ('ativa', 'uf')
    search_fields = ('codigo', 'nome', 'cidade')
    ordering = ('codigo',)

@admin.register(PerfilUsuario)
class PerfilUsuarioAdmin(admin.ModelAdmin):
    list_display = ('user', 'cargo', 'setor', 'nivel_votacao_autorizado')
    list_filter = ('nivel_votacao_autorizado', 'cargo')
    search_fields = ('user__username', 'user__first_name', 'user__last_name', 'cargo')

