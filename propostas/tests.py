from decimal import Decimal
from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from usuarios.models import Agencia, PerfilUsuario
from parametros.models import (
    LinhaCredito,
    ParametroCredito,
    TaxaMercado,
    TipoDocumento,
    RegraDocumentacaoLinha,
)
from propostas.models import PropostaCredito, OperacaoCredito, DocumentoProposta
from clientes.models import Cliente


class PropostaIntegracaoParametrosTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username='prop_user', password='password123')
        PerfilUsuario.objects.create(
            user=self.user,
            cargo='Analista',
            pode_cadastrar_proposta=True,
            pode_analisar_proposta=True,
            pode_consultar_historico=True,
        )
        self.client.login(username='prop_user', password='password123')

        self.agencia = Agencia.objects.create(codigo='0001', nome='Agência Matriz', ativa=True)
        self.cliente = Cliente.objects.create(
            nome='Empresa Integração LTDA',
            cpf_cnpj='44.555.666/0001-77',
            tipo_pessoa='PJ',
            renda_mensal=Decimal('50000.00'),
            despesa_mensal=Decimal('20000.00'),
            patrimonio_total=Decimal('300000.00'),
            endividamento_atual=Decimal('5000.00'),
            score=720,
            rating='B',
        )
        self.taxa_cdi = TaxaMercado.objects.create(
            nome='CDI Teste',
            tipo='Taxa de Mercado',
            fonte='BCB',
            valor_atual=Decimal('13.1500'),
            periodicidade='a.a.',
            ativo=True,
        )
        self.linha = LinhaCredito.objects.create(nome='Linha Integrada Geral', categoria='Geral', ativa=True)
        self.param = ParametroCredito.objects.create(
            linha_credito=self.linha,
            valor_minimo_operacao=Decimal('10000.00'),
            valor_maximo_operacao=Decimal('100000.00'),
            prazo_minimo_meses=6,
            prazo_maximo_meses=36,
            carencia_minima_meses=1,
            carencia_maxima_meses=6,
            taxa_juros_minima=Decimal('1.2000'),
            taxa_juros_maxima=Decimal('2.5000'),
            sistemas_amortizacao_aceitos=['SAC_POS', 'SPV'],
            indexador=self.taxa_cdi,
        )

        self.doc_obrig = TipoDocumento.objects.create(nome='Documento Obrigatório Teste', categoria='Cadastral', validade_recomendada='30 dias')
        self.doc_opc = TipoDocumento.objects.create(nome='Documento Opcional Teste', categoria='Técnico', validade_recomendada='60 dias')
        RegraDocumentacaoLinha.objects.create(
            linha_credito=self.linha,
            tipo_documento=self.doc_obrig,
            obrigatoriedade='OBRIGATORIO',
        )
        RegraDocumentacaoLinha.objects.create(
            linha_credito=self.linha,
            tipo_documento=self.doc_opc,
            obrigatoriedade='OPCIONAL',
        )

    def _payload_base(self):
        return {
            'cliente_id': str(self.cliente.id),
            'nome_cliente': self.cliente.nome,
            'cpf_cnpj': self.cliente.cpf_cnpj,
            'linha_credito_id': str(self.linha.id),
            'valor_solicitado': '50000.00',
            'prazo_meses': '24',
            'carencia_meses': '2',
            'taxa_juros': '1.50',
            'sistema_amortizacao': 'SAC_POS',
            'tipo_garantia': 'Aplicação Financeira',
            'valor_garantia': '60000.00',
            'renda_mensal': '50000.00',
            'despesa_mensal': '20000.00',
            'patrimonio_total': '300000.00',
            'endividamento_atual': '5000.00',
            'parecer_proponente': 'Recursos destinados à expansão de estoque e capital de giro.',
        }

    def test_rejeita_proposta_fora_dos_parametros_da_linha(self):
        payload = self._payload_base()
        payload['valor_solicitado'] = '5000.00'  # abaixo do mínimo
        payload['prazo_meses'] = '48'  # acima do máximo
        payload['carencia_meses'] = '0'  # abaixo da carência mínima
        payload['taxa_juros'] = '3.00'  # acima da taxa máxima
        payload['sistema_amortizacao'] = 'PRICE'  # não aceito na linha
        # sem arquivo obrigatório

        response = self.client.post(reverse('proposta_create'), payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(PropostaCredito.objects.count(), 0)
        self.assertContains(response, 'O valor solicitado deve estar entre')
        self.assertContains(response, 'O prazo deve estar entre 6 e 36 meses')
        self.assertContains(response, 'A carência deve estar entre 1 e 6 meses')
        self.assertContains(response, 'não pode ser superior à taxa máxima')
        self.assertContains(response, 'Sistema de amortização não permitido')
        self.assertContains(response, 'Documento Obrigatório Teste')

    def test_cadastra_proposta_valida_com_indexador_e_documentacao_da_linha(self):
        payload = self._payload_base()
        payload[f'doc_tipo_{self.doc_obrig.id}'] = SimpleUploadedFile('obrig.pdf', b'%PDF-1.4 teste', content_type='application/pdf')

        response = self.client.post(reverse('proposta_create'), payload)
        self.assertEqual(response.status_code, 302)

        proposta = PropostaCredito.objects.get()
        self.assertEqual(proposta.cliente.tipo_pessoa, 'PJ')
        operacao = proposta.operacao
        self.assertEqual(operacao.sistema_amortizacao, 'SAC_POS')
        self.assertEqual(operacao.indexador, self.taxa_cdi)
        self.assertEqual(operacao.carencia_meses, 2)

        docs = {d.tipo_documento: d for d in DocumentoProposta.objects.filter(proposta=proposta)}
        self.assertEqual(docs['Documento Obrigatório Teste'].status, 'EMITIDO')
        self.assertTrue(docs['Documento Obrigatório Teste'].obrigatorio)
        self.assertEqual(docs['Documento Opcional Teste'].status, 'PENDENTE')
        self.assertFalse(docs['Documento Opcional Teste'].obrigatorio)

        # Verificar tela de análise renderizando indexador e documentos
        resp_analise = self.client.get(reverse('analise_detalhe', args=[proposta.id]))
        self.assertEqual(resp_analise.status_code, 200)
        self.assertContains(resp_analise, 'CDI Teste')
        self.assertContains(resp_analise, 'Documento Obrigatório Teste')
        self.assertContains(resp_analise, 'Documento Opcional Teste')
        self.assertContains(resp_analise, 'Parecer do Proponente')
        self.assertContains(resp_analise, 'Recursos destinados à expansão de estoque e capital de giro.')

    def test_cadastra_proposta_com_valores_mascarados_em_reais(self):
        payload = self._payload_base()
        payload['valor_solicitado'] = 'R$ 50.000,75'
        payload['taxa_juros'] = '1,75'
        payload['valor_garantia'] = 'R$ 60.500,25'
        payload['renda_mensal'] = 'R$ 50.000,00'
        payload['despesa_mensal'] = 'R$ 20.000,50'
        payload['patrimonio_total'] = 'R$ 300.000,00'
        payload['endividamento_atual'] = 'R$ 5.000,00'
        payload[f'doc_tipo_{self.doc_obrig.id}'] = SimpleUploadedFile('obrig.pdf', b'%PDF-1.4 teste', content_type='application/pdf')

        response = self.client.post(reverse('proposta_create'), payload)
        self.assertEqual(response.status_code, 302)
        proposta = PropostaCredito.objects.get()
        self.assertEqual(proposta.valor_solicitado, Decimal('50000.75'))
        self.assertEqual(proposta.operacao.taxa_juros, Decimal('1.75'))
        # Dados financeiros do cliente permanecem inalterados (somente leitura da base cadastral)
        self.cliente.refresh_from_db()
        self.assertEqual(self.cliente.despesa_mensal, Decimal('20000.00'))
        garantia = proposta.operacao.garantias.first()
        self.assertEqual(garantia.valor_garantia, Decimal('60500.25'))

    def test_rejeita_proposta_sem_cliente_selecionado_via_busca(self):
        payload = self._payload_base()
        payload['cliente_id'] = ''
        payload[f'doc_tipo_{self.doc_obrig.id}'] = SimpleUploadedFile('obrig.pdf', b'%PDF-1.4 teste', content_type='application/pdf')

        response = self.client.post(reverse('proposta_create'), payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(PropostaCredito.objects.count(), 0)
        self.assertContains(response, 'Selecione um cliente cadastrado utilizando o botão de busca')

    def test_historico_filtros_sem_pontuacao_sistema_e_csv(self):
        payload = self._payload_base()
        payload[f'doc_tipo_{self.doc_obrig.id}'] = SimpleUploadedFile('obrig.pdf', b'%PDF-1.4 teste', content_type='application/pdf')
        self.client.post(reverse('proposta_create'), payload)
        proposta = PropostaCredito.objects.get()

        # Antes de votar, usuário comum não vê a proposta no histórico
        resp_antes = self.client.get(reverse('proposta_historico'))
        self.assertEqual(resp_antes.status_code, 200)
        self.assertEqual(resp_antes.context['total_filtradas'], 0)
        self.assertEqual(len(resp_antes.context['propostas']), 0)

        # Após participar do ciclo de votação, passa a ver no histórico com filtros e CSV
        self.client.post(reverse('analise_votar', args=[proposta.id]), {
            'voto': 'APROVADO',
            'parecer': 'Favorável nível 1.',
            'nivel_votacao': '1',
        })

        # Buscar por CNPJ sem pontuação e sistema SAC_POS
        resp = self.client.get(reverse('proposta_historico'), {
            'cliente': '44555666000177',
            'sistema': 'SAC_POS',
        })
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Empresa Integração LTDA')
        self.assertContains(resp, 'SAC Pós-fixado')
        self.assertContains(resp, 'CDI Teste')
        self.assertContains(resp, 'Carência: 2 m')

        # Exportação CSV contém novas colunas e parecer do proponente
        resp_csv = self.client.get(reverse('proposta_historico'), {'export': 'csv'})
        self.assertEqual(resp_csv.status_code, 200)
        csv_text = resp_csv.content.decode('utf-8-sig')
        self.assertIn('Parecer do Proponente', csv_text)
        self.assertIn('CDI Teste', csv_text)
        self.assertIn('Recursos destinados à expansão de estoque', csv_text)


class BuscaClienteModalAPITests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username='busca_user', password='password123')
        PerfilUsuario.objects.create(
            user=self.user,
            cargo='Analista',
            pode_cadastrar_proposta=True,
        )
        self.client.login(username='busca_user', password='password123')

        self.cliente_pf = Cliente.objects.create(
            nome='João Pedro da Silva',
            cpf_cnpj='123.456.789-00',
            tipo_pessoa='PF',
            telefone='(49) 99999-1111',
            email='joao@exemplo.com',
            renda_mensal=Decimal('15000.00'),
            despesa_mensal=Decimal('6000.00'),
            patrimonio_total=Decimal('200000.00'),
            endividamento_atual=Decimal('1500.00'),
            score=740,
            rating='B',
        )
        self.cliente_pj = Cliente.objects.create(
            nome='Construtora Horizonte LTDA',
            cpf_cnpj='12.345.678/0001-90',
            tipo_pessoa='PJ',
            telefone='(49) 3333-2222',
            email='contato@horizonte.com',
            renda_mensal=Decimal('120000.00'),
            despesa_mensal=Decimal('70000.00'),
            patrimonio_total=Decimal('900000.00'),
            endividamento_atual=Decimal('25000.00'),
            score=810,
            rating='A',
        )

    def test_proposta_form_exibe_modal_busca_cliente(self):
        resp = self.client.get(reverse('proposta_create'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'id="btn-buscar-cliente"')
        self.assertContains(resp, 'id="modal-buscar-cliente"')
        # Dados da Proposta devem iniciar limpos para preenchimento do usuário
        self.assertContains(resp, 'id="id_prazo_meses" class="form-control integer-only" placeholder="Informe o prazo" value=""')
        self.assertContains(resp, 'id="id_carencia_meses" class="form-control integer-only" placeholder="0" value=""')
        self.assertContains(resp, 'id="id_taxa_juros" class="form-control rate-mask" placeholder="0,00" value=""')
        self.assertContains(resp, '<option value="">Selecione um sistema...</option>')
        self.assertNotContains(resp, 'Finalidade da Operação')
        self.assertNotContains(resp, 'Observações Adicionais')
        self.assertNotContains(resp, 'Telefone / Contato')
        self.assertNotContains(resp, 'id="id_email"')
        self.assertNotContains(resp, 'Tipo de Pessoa')
        self.assertContains(resp, 'id="id_cliente_nome"')
        self.assertContains(resp, 'readonly required')
        self.assertContains(resp, 'Parecer do Proponente')
        self.assertContains(resp, 'name="parecer_proponente"')

    def test_busca_por_parte_do_nome_retorna_dados_cadastrais_completos(self):
        resp = self.client.get(reverse('api_buscar_clientes'), {'q': 'Pedro'})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(len(data['clientes']), 1)
        cli = data['clientes'][0]
        self.assertEqual(cli['id'], self.cliente_pf.id)
        self.assertEqual(cli['nome'], 'João Pedro da Silva')
        self.assertEqual(cli['cpf_cnpj'], '123.456.789-00')
        self.assertEqual(cli['tipo_pessoa'], 'PF')
        self.assertEqual(cli['telefone'], '(49) 99999-1111')
        self.assertEqual(cli['email'], 'joao@exemplo.com')
        self.assertEqual(cli['renda_mensal'], '15000.00')

    def test_busca_cpf_cnpj_parcial_nao_retorna_clientes(self):
        for termo in ['123.456', '12345678', '12.345.678']:
            resp = self.client.get(reverse('api_buscar_clientes'), {'q': termo})
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data['clientes'], [])
            self.assertTrue(data['aviso'])

    def test_busca_cpf_e_cnpj_inteiro_com_ou_sem_pontuacao(self):
        # CPF com e sem pontuação
        for termo in ['123.456.789-00', '12345678900']:
            resp = self.client.get(reverse('api_buscar_clientes'), {'q': termo})
            data = resp.json()
            self.assertEqual(len(data['clientes']), 1)
            self.assertEqual(data['clientes'][0]['id'], self.cliente_pf.id)

        # CNPJ com e sem pontuação
        for termo in ['12.345.678/0001-90', '12345678000190']:
            resp = self.client.get(reverse('api_buscar_clientes'), {'q': termo})
            data = resp.json()
            self.assertEqual(len(data['clientes']), 1)
            self.assertEqual(data['clientes'][0]['id'], self.cliente_pj.id)
