from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.urls import reverse
from .models import PerfilUsuario

class UsuarioPermissoesTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_superuser(username='admin_gestor', password='password123')
        PerfilUsuario.objects.create(user=self.admin, pode_gerenciar_usuarios=True)
        self.client.login(username='admin_gestor', password='password123')

    def test_salvar_usuario_com_permissao_instituicao(self):
        response = self.client.post(reverse('salvar_usuario'), {
            'username': 'novo_gestor',
            'first_name': 'Gestor',
            'last_name': 'Instituicao',
            'email': 'gestor@banco.com',
            'cargo': 'Gerente de Agência',
            'setor': 'Agências',
            'nivel_votacao': '2',
            'pode_cadastrar_proposta': 'on',
            'pode_gerenciar_instituicao': 'on',
            'is_active': 'on'
        })
        self.assertEqual(response.status_code, 302)
        novo_user = User.objects.filter(username='novo_gestor').first()
        self.assertIsNotNone(novo_user)
        self.assertTrue(novo_user.perfil.pode_gerenciar_instituicao)
        self.assertFalse(novo_user.perfil.pode_gerenciar_usuarios)

    def test_bloqueio_usuario_sem_permissao_modulo(self):
        # Usuário comum sem permissões
        user_sem_acesso = User.objects.create_user(username='usuario_limitado', password='password123')
        PerfilUsuario.objects.create(
            user=user_sem_acesso,
            pode_cadastrar_proposta=False,
            pode_analisar_proposta=False,
            pode_consultar_historico=False,
            pode_gerenciar_parametros=False,
            pode_gerenciar_instituicao=False,
            pode_gerenciar_usuarios=False
        )
        self.client.login(username='usuario_limitado', password='password123')

        rotas = [
            ('proposta_create', reverse('proposta_create')),
            ('analise_lista', reverse('analise_lista')),
            ('proposta_historico', reverse('proposta_historico')),
            ('parametros_view', reverse('parametros_view')),
            ('instituicao_view', reverse('instituicao_view')),
            ('usuarios_view', reverse('usuarios_view')),
        ]

        for nome, rota in rotas:
            res = self.client.get(rota, follow=True)
            self.assertRedirects(res, reverse('dashboard'))
            self.assertContains(res, 'Acesso não autorizado')

    def test_configuracoes_hub_redirecionamento_correto(self):
        # Usuário apenas com permissão de Agências
        user_agencias = User.objects.create_user(username='user_agencias', password='password123')
        PerfilUsuario.objects.create(
            user=user_agencias,
            pode_gerenciar_instituicao=True,
            pode_gerenciar_usuarios=False
        )
        self.client.login(username='user_agencias', password='password123')
        res = self.client.get(reverse('configuracoes_hub'))
        self.assertRedirects(res, reverse('instituicao_view'))

        # Usuário com permissão de Usuários
        user_gestor = User.objects.create_user(username='user_gestor', password='password123')
        PerfilUsuario.objects.create(
            user=user_gestor,
            pode_gerenciar_instituicao=False,
            pode_gerenciar_usuarios=True
        )
        self.client.login(username='user_gestor', password='password123')
        res = self.client.get(reverse('configuracoes_hub'))
        self.assertRedirects(res, reverse('usuarios_view'))

    def test_respeita_permissao_perfil_mesmo_superuser(self):
        user_superuser_limitado = User.objects.create_superuser(
            username='super_sem_agencia',
            password='password123'
        )
        PerfilUsuario.objects.create(
            user=user_superuser_limitado,
            pode_gerenciar_instituicao=False,
            pode_gerenciar_usuarios=True
        )
        self.client.login(username='super_sem_agencia', password='password123')
        
        # Tentativa de acessar agências deve ser bloqueada mesmo sendo superuser
        res = self.client.get(reverse('instituicao_view'), follow=True)
        self.assertRedirects(res, reverse('dashboard'))
        self.assertContains(res, 'Acesso não autorizado')

    def test_salvar_usuario_revoga_superuser(self):
        super_alvo = User.objects.create_superuser(
            username='super_alvo',
            password='password123'
        )
        PerfilUsuario.objects.create(user=super_alvo, pode_gerenciar_usuarios=True)
        
        # Edita o usuário desmarcando 'pode_gerenciar_usuarios'
        self.client.login(username='admin_gestor', password='password123')
        res = self.client.post(reverse('salvar_usuario'), {
            'user_id': super_alvo.id,
            'first_name': 'Super',
            'last_name': 'Alvo',
            'email': 'super@banco.com',
            'cargo': 'Analista',
            'setor': 'Crédito',
            'nivel_votacao': '1',
            'is_active': 'on'
            # Sem pode_gerenciar_usuarios
        })
        self.assertEqual(res.status_code, 302)
        super_alvo.refresh_from_db()
        self.assertFalse(super_alvo.is_superuser)
        self.assertFalse(super_alvo.is_staff)
        self.assertFalse(super_alvo.perfil.pode_gerenciar_usuarios)



