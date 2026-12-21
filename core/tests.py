from decimal import Decimal
from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.urls import reverse
from usuarios.models import Agencia, PerfilUsuario
from clientes.models import Cliente
from parametros.models import LinhaCredito, ParametroCredito, RegraAlcada
from propostas.models import OperacaoCredito, PropostaCredito
from analises.services import MotorDecisaoCredito, registrar_voto_proposta


class DashboardVisibilidadeTests(TestCase):
    def setUp(self):
        self.agencia = Agencia.objects.create(codigo='0001', nome='Matriz')
        self.cliente = Cliente.objects.create(
            nome='Cliente Dashboard',
            cpf_cnpj='111.222.333-44',
            renda_mensal=Decimal('30000.00'),
            despesa_mensal=Decimal('10000.00'),
            patrimonio_total=Decimal('400000.00'),
            endividamento_atual=Decimal('2000.00'),
            score=760,
            rating='A',
        )
        self.linha = LinhaCredito.objects.create(nome='Linha Dash', categoria='Geral', ativa=True)
        ParametroCredito.objects.create(linha_credito=self.linha)
        RegraAlcada.objects.create(linha_credito=self.linha, valor_minimo=Decimal('0'), valor_maximo=Decimal('200000'), niveis_exigidos=2)

        self.op = OperacaoCredito.objects.create(
            numero_contrato='CTR-DASH-01',
            cliente=self.cliente,
            linha_credito=self.linha,
            agencia=self.agencia,
            valor_financiado=Decimal('100000.00'),
            taxa_juros=Decimal('1.50'),
            prazo_meses=24,
            sistema_amortizacao='PRICE',
        )
        self.proposta = PropostaCredito.objects.create(
            numero_proposta='PROP-DASH-01',
            operacao=self.op,
            cliente=self.cliente,
            valor_solicitado=Decimal('100000.00'),
        )
        MotorDecisaoCredito(self.proposta).executar_analise_completa()

        self.a1 = User.objects.create_user(username='dash_a1', password='123')
        PerfilUsuario.objects.create(user=self.a1, nivel_votacao_autorizado=1)
        self.a2 = User.objects.create_user(username='dash_a2', password='123')
        PerfilUsuario.objects.create(user=self.a2, nivel_votacao_autorizado=1)
        self.a3 = User.objects.create_user(username='dash_a3', password='123')
        PerfilUsuario.objects.create(user=self.a3, nivel_votacao_autorizado=1)

        self.admin = User.objects.create_user(username='dash_admin', password='123')
        PerfilUsuario.objects.create(user=self.admin, nivel_votacao_autorizado=1, pode_gerenciar_usuarios=True)

    def test_dashboard_respeita_visibilidade_por_usuario_e_excecao_admin(self):
        # A1 e A2 votam no Nível 1 -> proposta avança para Nível 2
        registrar_voto_proposta(self.proposta, self.a1, 'APROVADO', 'OK 1', 1)
        registrar_voto_proposta(self.proposta, self.a2, 'APROVADO', 'OK 2', 1)

        # A3 (Nível 1, não participou da votação e proposta está no Nível 2) não vê no Dashboard
        c3 = Client()
        c3.login(username='dash_a3', password='123')
        resp_a3 = c3.get(reverse('dashboard'))
        self.assertEqual(resp_a3.status_code, 200)
        self.assertEqual(resp_a3.context['total_geral'], 0)
        self.assertNotContains(resp_a3, 'PROP-DASH-01')

        # A1 (participou do Nível 1) vê no Dashboard
        c1 = Client()
        c1.login(username='dash_a1', password='123')
        resp_a1 = c1.get(reverse('dashboard'))
        self.assertEqual(resp_a1.context['total_geral'], 1)
        self.assertContains(resp_a1, 'PROP-DASH-01')

        # Admin Geral (acesso a Configurações) vê tudo no Dashboard mesmo sem votar
        c_admin = Client()
        c_admin.login(username='dash_admin', password='123')
        resp_admin = c_admin.get(reverse('dashboard'))
        self.assertEqual(resp_admin.context['total_geral'], 1)
        self.assertContains(resp_admin, 'PROP-DASH-01')
