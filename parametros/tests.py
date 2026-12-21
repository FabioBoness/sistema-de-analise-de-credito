from decimal import Decimal
from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.urls import reverse
from usuarios.models import Agencia, PerfilUsuario
from parametros.models import (
    LinhaCredito,
    ParametroCredito,
    PesoIndicador,
    RegraAlcada,
    TaxaMercado,
    TipoDocumento,
    RegraDocumentacaoLinha,
)


class InstituicaoFinanceiraTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username='admin_test', password='password123')
        PerfilUsuario.objects.create(
            user=self.user,
            cargo='Gerente Geral',
            pode_gerenciar_parametros=True,
            pode_gerenciar_instituicao=True
        )
        self.client.login(username='admin_test', password='password123')

        self.agencia = Agencia.objects.create(
            codigo='0010',
            nome='Agência Teste',
            cidade='Chapecó',
            uf='SC',
            ativa=True
        )

    def test_instituicao_view_sem_permissao(self):
        user_sem_perm = User.objects.create_user(username='sem_perm', password='password123')
        PerfilUsuario.objects.create(user=user_sem_perm, pode_gerenciar_instituicao=False)
        self.client.login(username='sem_perm', password='password123')
        response = self.client.get(reverse('instituicao_view'), follow=True)
        self.assertRedirects(response, reverse('dashboard'))
        self.assertContains(response, 'Acesso não autorizado')

    def test_instituicao_view_status_code(self):
        response = self.client.get(reverse('instituicao_view'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Agências')
        self.assertContains(response, '0010')
        self.assertContains(response, 'Agência Teste')

    def test_salvar_nova_agencia(self):
        response = self.client.post(reverse('salvar_agencia'), {
            'codigo': '0020',
            'nome': 'Agência Blumenau',
            'cidade': 'Blumenau',
            'uf': 'SC',
            'ativa': 'on'
        })
        self.assertEqual(response.status_code, 302)
        agencia_criada = Agencia.objects.filter(codigo='0020').first()
        self.assertIsNotNone(agencia_criada)
        self.assertEqual(agencia_criada.nome, 'Agência Blumenau')
        self.assertTrue(agencia_criada.ativa)

    def test_alternar_status_agencia(self):
        self.assertTrue(self.agencia.ativa)
        response = self.client.get(reverse('alternar_status_agencia', args=[self.agencia.id]))
        self.assertEqual(response.status_code, 302)
        self.agencia.refresh_from_db()
        self.assertFalse(self.agencia.ativa)

        # Inverter de volta
        response = self.client.get(reverse('alternar_status_agencia', args=[self.agencia.id]))
        self.agencia.refresh_from_db()
        self.assertTrue(self.agencia.ativa)


class LinhaCreditoParametrosTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username='param_admin', password='password123')
        PerfilUsuario.objects.create(
            user=self.user,
            cargo='Superintendente',
            pode_gerenciar_parametros=True,
        )
        self.client.login(username='param_admin', password='password123')

        self.taxa_cdi = TaxaMercado.objects.create(
            nome='CDI',
            tipo='Taxa de Mercado',
            fonte='Banco Central do Brasil',
            valor_atual=Decimal('13.1500'),
            periodicidade='a.a.',
            ativo=True,
        )
        self.taxa_ipca = TaxaMercado.objects.create(
            nome='IPCA',
            tipo='Índice de Inflação',
            fonte='IBGE',
            valor_atual=Decimal('4.1200'),
            periodicidade='a.a.',
            ativo=True,
        )

    def test_parametros_view_exibe_novos_campos_e_opcoes(self):
        response = self.client.get(reverse('parametros_view'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<option value="Geral"')
        self.assertContains(response, 'Prazo Mín. (m)')
        self.assertContains(response, 'Carência Mín. (m)')
        self.assertContains(response, 'Carência Máx. (m)')
        self.assertContains(response, 'Taxa Máxima (% a.m.)')
        self.assertContains(response, 'SAC Pré-fixado')
        self.assertContains(response, 'SAC Pós-fixado')
        self.assertContains(response, 'Price')
        self.assertContains(response, 'SPV')
        self.assertContains(response, 'CDI (13,1500% a.a.)')
        self.assertContains(response, 'IPCA (4,1200% a.a.)')

    def test_criar_linha_credito_com_categoria_geral_e_novos_parametros(self):
        response = self.client.post(reverse('salvar_linha_credito'), {
            'nome': 'Linha Flexível Geral',
            'categoria': 'Geral',
            'descricao': 'Linha multiuso com múltiplos sistemas.',
            'ativa': 'on',
            'valor_minimo': 'R$ 5.000,00',
            'valor_maximo': 'R$ 250.000,00',
            'prazo_minimo_meses': '6',
            'prazo_maximo_meses': '72',
            'carencia_minima_meses': '2',
            'carencia_maxima_meses': '12',
            'sistemas_amortizacao': ['SAC_PRE', 'SAC_POS', 'PRICE', 'SPV'],
            'taxa_juros_minima': '1.25',
            'taxa_juros_maxima': '2.80',
            'indexador_id': str(self.taxa_cdi.id),
        })
        self.assertEqual(response.status_code, 302)

        linha = LinhaCredito.objects.get(nome='Linha Flexível Geral')
        self.assertEqual(linha.categoria, 'Geral')
        self.assertTrue(linha.ativa)

        param = ParametroCredito.objects.get(linha_credito=linha)
        self.assertEqual(param.valor_minimo_operacao, Decimal('5000.00'))
        self.assertEqual(param.valor_maximo_operacao, Decimal('250000.00'))
        self.assertEqual(param.prazo_minimo_meses, 6)
        self.assertEqual(param.prazo_maximo_meses, 72)
        self.assertEqual(param.carencia_minima_meses, 2)
        self.assertEqual(param.carencia_maxima_meses, 12)
        self.assertEqual(param.sistemas_amortizacao_aceitos, ['SAC_PRE', 'SAC_POS', 'PRICE', 'SPV'])
        self.assertEqual(param.taxa_juros_minima, Decimal('1.2500'))
        self.assertEqual(param.taxa_juros_maxima, Decimal('2.8000'))
        self.assertEqual(param.indexador, self.taxa_cdi)

    def test_editar_linha_credito_atualiza_sistemas_e_indexador(self):
        linha = LinhaCredito.objects.create(nome='Capital Especial', categoria='Empresarial')
        ParametroCredito.objects.create(linha_credito=linha)

        response = self.client.post(reverse('salvar_linha_credito'), {
            'linha_id': str(linha.id),
            'nome': 'Capital Especial',
            'categoria': 'Geral',
            'descricao': 'Atualizada',
            'ativa': 'on',
            'valor_minimo': '10000',
            'valor_maximo': '500000',
            'prazo_minimo_meses': '12',
            'prazo_maximo_meses': '48',
            'carencia_minima_meses': '1',
            'carencia_maxima_meses': '3',
            'sistemas_amortizacao': ['SAC_POS', 'SPV', 'INVALIDO'],
            'taxa_juros_minima': '1.10',
            'taxa_juros_maxima': '2.40',
            'indexador_id': str(self.taxa_ipca.id),
        })
        self.assertEqual(response.status_code, 302)

        linha.refresh_from_db()
        param = linha.parametros.first()
        self.assertEqual(linha.categoria, 'Geral')
        self.assertEqual(param.prazo_minimo_meses, 12)
        self.assertEqual(param.prazo_maximo_meses, 48)
        self.assertEqual(param.carencia_minima_meses, 1)
        self.assertEqual(param.carencia_maxima_meses, 3)
        self.assertEqual(param.sistemas_amortizacao_aceitos, ['SAC_POS', 'SPV'])
        self.assertEqual(param.taxa_juros_maxima, Decimal('2.4000'))
        self.assertEqual(param.indexador, self.taxa_ipca)

    def test_indexador_obrigatorio_apenas_para_sac_pos_ou_spv(self):
        # SAC Pós-fixado sem indexador deve falhar
        response = self.client.post(reverse('salvar_linha_credito'), {
            'nome': 'Linha Sem Indexador SAC Pos',
            'categoria': 'Geral',
            'valor_minimo': '1000',
            'valor_maximo': '50000',
            'prazo_minimo_meses': '6',
            'prazo_maximo_meses': '36',
            'carencia_minima_meses': '0',
            'carencia_maxima_meses': '6',
            'sistemas_amortizacao': ['SAC_POS'],
            'taxa_juros_minima': '1.50',
        }, follow=True)
        self.assertFalse(LinhaCredito.objects.filter(nome='Linha Sem Indexador SAC Pos').exists())
        self.assertContains(response, 'O Indexador de Referência é obrigatório')

        # SPV sem indexador deve falhar
        response = self.client.post(reverse('salvar_linha_credito'), {
            'nome': 'Linha Sem Indexador SPV',
            'categoria': 'Geral',
            'valor_minimo': '1000',
            'valor_maximo': '50000',
            'prazo_minimo_meses': '6',
            'prazo_maximo_meses': '36',
            'carencia_minima_meses': '0',
            'carencia_maxima_meses': '6',
            'sistemas_amortizacao': ['SPV'],
            'taxa_juros_minima': '1.50',
        }, follow=True)
        self.assertFalse(LinhaCredito.objects.filter(nome='Linha Sem Indexador SPV').exists())
        self.assertContains(response, 'O Indexador de Referência é obrigatório')

        # Apenas Price e SAC Pré-fixado não exigem indexador e limpam indexador se enviado
        response = self.client.post(reverse('salvar_linha_credito'), {
            'nome': 'Linha Pre Fixada',
            'categoria': 'Geral',
            'valor_minimo': '1000',
            'valor_maximo': '50000',
            'prazo_minimo_meses': '6',
            'prazo_maximo_meses': '36',
            'carencia_minima_meses': '0',
            'carencia_maxima_meses': '6',
            'sistemas_amortizacao': ['PRICE', 'SAC_PRE'],
            'taxa_juros_minima': '1.50',
            'indexador_id': str(self.taxa_cdi.id),
        })
        self.assertEqual(response.status_code, 302)
        linha = LinhaCredito.objects.get(nome='Linha Pre Fixada')
        param = linha.parametros.first()
        self.assertIsNone(param.indexador)

    def test_validacao_prazo_carencia_e_taxa_invalidos(self):
        response = self.client.post(reverse('salvar_linha_credito'), {
            'nome': 'Linha Invalida Prazo',
            'categoria': 'Geral',
            'valor_minimo': '1000',
            'valor_maximo': '10000',
            'prazo_minimo_meses': '36',
            'prazo_maximo_meses': '12',
            'carencia_minima_meses': '0',
            'carencia_maxima_meses': '0',
            'taxa_juros_minima': '1.50',
            'taxa_juros_maxima': '2.50',
        }, follow=True)
        self.assertFalse(LinhaCredito.objects.filter(nome='Linha Invalida Prazo').exists())
        self.assertContains(response, 'não pode ser maior que o prazo máximo')

        response = self.client.post(reverse('salvar_linha_credito'), {
            'nome': 'Linha Invalida Carencia',
            'categoria': 'Geral',
            'valor_minimo': '1000',
            'valor_maximo': '10000',
            'prazo_minimo_meses': '6',
            'prazo_maximo_meses': '24',
            'carencia_minima_meses': '10',
            'carencia_maxima_meses': '6',
            'taxa_juros_minima': '1.50',
            'taxa_juros_maxima': '2.50',
        }, follow=True)
        self.assertFalse(LinhaCredito.objects.filter(nome='Linha Invalida Carencia').exists())
        self.assertContains(response, 'carência mínima em meses não pode ser negativa nem maior que a carência máxima')

        response = self.client.post(reverse('salvar_linha_credito'), {
            'nome': 'Linha Invalida Taxa',
            'categoria': 'Geral',
            'valor_minimo': '1000',
            'valor_maximo': '10000',
            'prazo_minimo_meses': '6',
            'prazo_maximo_meses': '24',
            'carencia_minima_meses': '0',
            'carencia_maxima_meses': '0',
            'taxa_juros_minima': '3.00',
            'taxa_juros_maxima': '2.00',
        }, follow=True)
        self.assertFalse(LinhaCredito.objects.filter(nome='Linha Invalida Taxa').exists())
        self.assertContains(response, 'não pode ser menor que a taxa mínima')


class PesosIndicadoresPorLinhaTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username='pesos_admin', password='password123')
        PerfilUsuario.objects.create(
            user=self.user,
            cargo='Diretor de Risco',
            pode_gerenciar_parametros=True,
        )
        self.client.login(username='pesos_admin', password='password123')

        self.linha_a = LinhaCredito.objects.create(nome='Linha A Rural', categoria='Rural')
        self.param_a = ParametroCredito.objects.create(linha_credito=self.linha_a)

        self.linha_b = LinhaCredito.objects.create(nome='Linha B Empresarial', categoria='Empresarial')
        self.param_b = ParametroCredito.objects.create(linha_credito=self.linha_b)

    def test_salvar_pesos_independentes_por_linha(self):
        resp_a = self.client.post(reverse('salvar_pesos_indicadores'), {
            'linha_id': str(self.linha_a.id),
            'peso_score': '30',
            'sentido_score': 'POSITIVO',
            'ativo_score': 'on',
            'peso_capacidade_pagamento': '30',
            'sentido_capacidade_pagamento': 'POSITIVO',
            'ativo_capacidade_pagamento': 'on',
            'peso_endividamento': '15',
            'sentido_endividamento': 'NEGATIVO',
            'ativo_endividamento': 'on',
            'peso_garantias': '15',
            'sentido_garantias': 'POSITIVO',
            'ativo_garantias': 'on',
            'peso_tempo_relacionamento': '10',
            'sentido_tempo_relacionamento': 'POSITIVO',
            'ativo_tempo_relacionamento': 'on',
        })
        self.assertEqual(resp_a.status_code, 302)

        resp_b = self.client.post(reverse('salvar_pesos_indicadores'), {
            'linha_id': str(self.linha_b.id),
            'peso_score': '10',
            'sentido_score': 'POSITIVO',
            'ativo_score': 'on',
            'peso_capacidade_pagamento': '40',
            'sentido_capacidade_pagamento': 'POSITIVO',
            'ativo_capacidade_pagamento': 'on',
            'peso_endividamento': '25',
            'sentido_endividamento': 'NEGATIVO',
            'ativo_endividamento': 'on',
            'peso_garantias': '25',
            'sentido_garantias': 'POSITIVO',
            'ativo_garantias': 'on',
            # tempo_relacionamento inativo
            'sentido_tempo_relacionamento': 'POSITIVO',
        })
        self.assertEqual(resp_b.status_code, 302)

        pesos_a = {p.indicador: p for p in PesoIndicador.objects.filter(parametro=self.param_a)}
        pesos_b = {p.indicador: p for p in PesoIndicador.objects.filter(parametro=self.param_b)}

        self.assertEqual(pesos_a['score'].peso, Decimal('0.3000'))
        self.assertEqual(pesos_a['tempo_relacionamento'].peso, Decimal('0.1000'))
        self.assertTrue(pesos_a['tempo_relacionamento'].ativo)

        self.assertEqual(pesos_b['score'].peso, Decimal('0.1000'))
        self.assertEqual(pesos_b['capacidade_pagamento'].peso, Decimal('0.4000'))
        self.assertEqual(pesos_b['tempo_relacionamento'].peso, Decimal('0.0000'))
        self.assertFalse(pesos_b['tempo_relacionamento'].ativo)

        # Verificar renderização por linha selecionada
        page_a = self.client.get(f"{reverse('parametros_view')}?linha_id={self.linha_a.id}")
        self.assertContains(page_a, 'value="30.00"')
        page_b = self.client.get(f"{reverse('parametros_view')}?linha_id={self.linha_b.id}")
        self.assertContains(page_b, 'value="40.00"')

    def test_rejeita_soma_pesos_diferente_de_100(self):
        response = self.client.post(reverse('salvar_pesos_indicadores'), {
            'linha_id': str(self.linha_a.id),
            'peso_score': '30',
            'sentido_score': 'POSITIVO',
            'ativo_score': 'on',
            'peso_capacidade_pagamento': '30',
            'sentido_capacidade_pagamento': 'POSITIVO',
            'ativo_capacidade_pagamento': 'on',
            'peso_endividamento': '10',
            'sentido_endividamento': 'NEGATIVO',
            'ativo_endividamento': 'on',
            'peso_garantias': '10',
            'sentido_garantias': 'POSITIVO',
            'ativo_garantias': 'on',
            'peso_tempo_relacionamento': '10',
            'sentido_tempo_relacionamento': 'POSITIVO',
            'ativo_tempo_relacionamento': 'on',
        }, follow=True)
        self.assertContains(response, 'deve ser exatamente 100%')
        self.assertEqual(PesoIndicador.objects.filter(parametro=self.param_a).count(), 0)


class RegrasAlcadaPorLinhaTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username='alcada_admin', password='password123')
        PerfilUsuario.objects.create(
            user=self.user,
            cargo='Diretor de Crédito',
            pode_gerenciar_parametros=True,
        )
        self.client.login(username='alcada_admin', password='password123')

        self.linha_a = LinhaCredito.objects.create(nome='Linha Alçada A', categoria='Empresarial')
        self.linha_b = LinhaCredito.objects.create(nome='Linha Alçada B', categoria='Rural')

    def test_criar_editar_e_excluir_regra_alcada_por_linha(self):
        resp_create = self.client.post(reverse('salvar_regra_alcada'), {
            'linha_id': str(self.linha_a.id),
            'descricao': 'Alto endividamento ou sem garantia real suficiente',
            'niveis_exigidos': '3',
            'ativo': 'on',
            'valor_minimo': '0',
            'valor_maximo': '500000',
            'endividamento_minimo': '40',
            'endividamento_maximo': '80',
            'cobertura_garantia_minima': '0',
            'cobertura_garantia_maxima': '50',
            'riscos_proponente': ['C', 'D'],
            'tipos_garantia': ['SEM_GARANTIA', 'Aval / Fiança'],
        })
        self.assertEqual(resp_create.status_code, 302)

        regra = RegraAlcada.objects.get(linha_credito=self.linha_a)
        self.assertEqual(regra.niveis_exigidos, 3)
        self.assertEqual(regra.endividamento_minimo, Decimal('40.00'))
        self.assertEqual(regra.endividamento_maximo, Decimal('80.00'))
        self.assertEqual(regra.cobertura_garantia_minima, Decimal('0.00'))
        self.assertEqual(regra.cobertura_garantia_maxima, Decimal('50.00'))
        self.assertEqual(regra.riscos_proponente, ['C', 'D'])
        self.assertEqual(regra.tipos_garantia, ['SEM_GARANTIA', 'Aval / Fiança'])
        self.assertEqual(RegraAlcada.objects.filter(linha_credito=self.linha_b).count(), 0)

        # Editar regra
        resp_edit = self.client.post(reverse('salvar_regra_alcada'), {
            'linha_id': str(self.linha_a.id),
            'regra_id': str(regra.id),
            'descricao': 'Alçada máxima diretoria',
            'niveis_exigidos': '4',
            'ativo': 'on',
            'valor_minimo': '100000',
            'valor_maximo': '',
            'endividamento_minimo': '50',
            'endividamento_maximo': '',
            'cobertura_garantia_minima': '',
            'cobertura_garantia_maxima': '30',
            'riscos_proponente': ['D'],
            'tipos_garantia': ['Hipoteca'],
        })
        self.assertEqual(resp_edit.status_code, 302)
        regra.refresh_from_db()
        self.assertEqual(regra.niveis_exigidos, 4)
        self.assertIsNone(regra.valor_maximo)
        self.assertEqual(regra.riscos_proponente, ['D'])
        self.assertEqual(regra.tipos_garantia, ['Hipoteca'])

        # Excluir regra
        resp_del = self.client.post(reverse('excluir_regra_alcada', args=[regra.id]))
        self.assertEqual(resp_del.status_code, 302)
        self.assertFalse(RegraAlcada.objects.filter(id=regra.id).exists())

    def test_validacao_faixas_regra_alcada(self):
        response = self.client.post(reverse('salvar_regra_alcada'), {
            'linha_id': str(self.linha_a.id),
            'descricao': 'Faixa inválida',
            'niveis_exigidos': '2',
            'ativo': 'on',
            'valor_minimo': '1000',
            'endividamento_minimo': '60',
            'endividamento_maximo': '30',
        }, follow=True)
        self.assertContains(response, 'endividamento mínimo não pode ser maior')
        self.assertEqual(RegraAlcada.objects.filter(linha_credito=self.linha_a).count(), 0)


class DocumentacaoPorLinhaTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username='doc_admin', password='password123')
        PerfilUsuario.objects.create(
            user=self.user,
            cargo='Gestor de Parâmetros',
            pode_gerenciar_parametros=True,
        )
        self.client.login(username='doc_admin', password='password123')

        self.linha_a = LinhaCredito.objects.create(nome='Linha Doc Rural', categoria='Rural')
        self.linha_b = LinhaCredito.objects.create(nome='Linha Doc Pessoal', categoria='Pessoal')

    def test_cadastrar_novo_tipo_documento_e_vincular_a_linha(self):
        resp = self.client.post(reverse('salvar_tipo_documento'), {
            'linha_id': str(self.linha_a.id),
            'nome': 'CAF / DAP Atualizada',
            'categoria': 'Cadastral',
            'validade_recomendada': '12 meses',
            'aplicar_na_linha': 'OBRIGATORIO',
        })
        self.assertEqual(resp.status_code, 302)

        tipo_doc = TipoDocumento.objects.get(nome='CAF / DAP Atualizada')
        self.assertEqual(tipo_doc.categoria, 'Cadastral')
        regra = RegraDocumentacaoLinha.objects.get(linha_credito=self.linha_a, tipo_documento=tipo_doc)
        self.assertEqual(regra.obrigatoriedade, 'OBRIGATORIO')
        self.assertFalse(RegraDocumentacaoLinha.objects.filter(linha_credito=self.linha_b, tipo_documento=tipo_doc).exists())

        # Impedir duplicidade case-insensitive
        resp_dup = self.client.post(reverse('salvar_tipo_documento'), {
            'linha_id': str(self.linha_a.id),
            'nome': 'caf / dap atualizada',
            'categoria': 'Cadastral',
        }, follow=True)
        self.assertContains(resp_dup, 'Já existe um tipo de documento cadastrado')

    def test_definir_documentos_obrigatorios_e_opcionais_por_linha(self):
        doc1 = TipoDocumento.objects.create(nome='Doc Teste 1', categoria='Cadastral', validade_recomendada='30 dias')
        doc2 = TipoDocumento.objects.create(nome='Doc Teste 2', categoria='Financeiro', validade_recomendada='90 dias')
        doc3 = TipoDocumento.objects.create(nome='Doc Teste 3', categoria='Garantia Real', validade_recomendada='30 dias')

        # Configurar Linha A: doc1 obrigatório, doc2 opcional, doc3 não exigido
        resp_a = self.client.post(reverse('salvar_documentacao_linha'), {
            'linha_id': str(self.linha_a.id),
            f'exigencia_{doc1.id}': 'OBRIGATORIO',
            f'validade_{doc1.id}': '60 dias',
            f'exigencia_{doc2.id}': 'OPCIONAL',
            f'validade_{doc2.id}': '90 dias',
            f'exigencia_{doc3.id}': 'NAO_EXIGIDO',
        })
        self.assertEqual(resp_a.status_code, 302)

        # Configurar Linha B: doc1 opcional, doc3 obrigatório
        resp_b = self.client.post(reverse('salvar_documentacao_linha'), {
            'linha_id': str(self.linha_b.id),
            f'exigencia_{doc1.id}': 'OPCIONAL',
            f'validade_{doc1.id}': '30 dias',
            f'exigencia_{doc2.id}': 'NAO_EXIGIDO',
            f'exigencia_{doc3.id}': 'OBRIGATORIO',
            f'validade_{doc3.id}': '15 dias',
        })
        self.assertEqual(resp_b.status_code, 302)

        regras_a = {r.tipo_documento_id: r for r in RegraDocumentacaoLinha.objects.filter(linha_credito=self.linha_a)}
        regras_b = {r.tipo_documento_id: r for r in RegraDocumentacaoLinha.objects.filter(linha_credito=self.linha_b)}

        self.assertEqual(regras_a[doc1.id].obrigatoriedade, 'OBRIGATORIO')
        self.assertEqual(regras_a[doc1.id].validade_recomendada, '60 dias')
        self.assertEqual(regras_a[doc2.id].obrigatoriedade, 'OPCIONAL')
        self.assertNotIn(doc3.id, regras_a)

        self.assertEqual(regras_b[doc1.id].obrigatoriedade, 'OPCIONAL')
        self.assertNotIn(doc2.id, regras_b)
        self.assertEqual(regras_b[doc3.id].obrigatoriedade, 'OBRIGATORIO')
        self.assertEqual(regras_b[doc3.id].validade_recomendada, '15 dias')

        # Excluir tipo de documento remove também suas regras
        resp_del = self.client.post(reverse('excluir_tipo_documento', args=[doc1.id]), {
            'linha_id': str(self.linha_a.id),
        })
        self.assertEqual(resp_del.status_code, 302)
        self.assertFalse(TipoDocumento.objects.filter(id=doc1.id).exists())
        self.assertFalse(RegraDocumentacaoLinha.objects.filter(tipo_documento_id=doc1.id).exists())

