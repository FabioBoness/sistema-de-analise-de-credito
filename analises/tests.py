from decimal import Decimal
from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from clientes.models import Cliente
from parametros.models import (
    LinhaCredito,
    ParametroCredito,
    PesoIndicador,
    FaixaDecisao,
    RegraAlcada,
    TaxaMercado,
    TipoDocumento,
    RegraDocumentacaoLinha,
)
from propostas.models import PropostaCredito, OperacaoCredito, Garantia, DocumentoProposta
from analises.calculos import calcular_simulacao_financeira
from analises.services import MotorDecisaoCredito, registrar_voto_proposta, avaliar_estado_votacao
from usuarios.models import Agencia, PerfilUsuario

class CalculosFinanceirosTestCase(TestCase):
    def test_simulacao_price(self):
        # R$ 100.000, 1.5% ao mês, 24 meses
        resultado = calcular_simulacao_financeira(
            valor_financiado=Decimal('100000.00'),
            taxa_juros_mensal_perc=Decimal('1.5'),
            prazo_meses=24,
            sistema='PRICE'
        )
        self.assertEqual(len(resultado['parcelas']), 24)
        self.assertEqual(resultado['prazo_meses'], 24)
        self.assertGreater(resultado['total_juros'], Decimal('0.00'))
        self.assertGreater(resultado['prestacao_inicial'], Decimal('0.00'))
        self.assertEqual(resultado['valor_solicitado'], Decimal('100000.00'))

    def test_simulacao_sac(self):
        # R$ 100.000, 1.5% ao mês, 24 meses
        resultado = calcular_simulacao_financeira(
            valor_financiado=Decimal('100000.00'),
            taxa_juros_mensal_perc=Decimal('1.5'),
            prazo_meses=24,
            sistema='SAC'
        )
        self.assertEqual(len(resultado['parcelas']), 24)
        # No SAC, a primeira prestação é maior que a última
        p_inicial = resultado['parcelas'][0]['prestacao']
        p_final = resultado['parcelas'][-1]['prestacao']
        self.assertGreater(p_inicial, p_final)

    def test_simulacao_sac_pos_e_spv_com_indexador(self):
        sac_pre = calcular_simulacao_financeira(
            valor_financiado=Decimal('100000.00'),
            taxa_juros_mensal_perc=Decimal('1.0'),
            prazo_meses=12,
            sistema='SAC_PRE',
        )
        sac_pos = calcular_simulacao_financeira(
            valor_financiado=Decimal('100000.00'),
            taxa_juros_mensal_perc=Decimal('1.0'),
            prazo_meses=12,
            sistema='SAC_POS',
            indexador_valor=Decimal('13.15'),
            indexador_periodicidade='a.a.',
            indexador_nome='CDI',
        )
        spv = calcular_simulacao_financeira(
            valor_financiado=Decimal('100000.00'),
            taxa_juros_mensal_perc=Decimal('1.0'),
            prazo_meses=12,
            sistema='SPV',
            indexador_valor=Decimal('13.15'),
            indexador_periodicidade='a.a.',
            indexador_nome='CDI',
        )
        self.assertEqual(sac_pos['indexador_nome'], 'CDI')
        self.assertGreater(sac_pos['total_juros'], sac_pre['total_juros'])
        self.assertEqual(sac_pos['total_amortizacao'], Decimal('100000.00'))
        self.assertEqual(sac_pos['parcelas'][-1]['saldo_restante'], Decimal('0.00'))

        self.assertEqual(spv['indexador_nome'], 'CDI')
        self.assertGreater(spv['total_juros'], sac_pre['total_juros'])
        self.assertEqual(spv['total_amortizacao'], Decimal('100000.00'))
        self.assertEqual(spv['parcelas'][-1]['saldo_restante'], Decimal('0.00'))


class MotorDecisaoTestCase(TestCase):
    def setUp(self):
        self.agencia = Agencia.objects.create(codigo='0099', nome='Agência Teste')
        self.cliente = Cliente.objects.create(
            nome='Carlos Teste',
            cpf_cnpj='11122233344',
            renda_mensal=Decimal('20000.00'),
            despesa_mensal=Decimal('8000.00'),
            endividamento_atual=Decimal('2000.00'),
            patrimonio_total=Decimal('300000.00'),
            score=750,
            rating='A',
            tempo_atividade_meses=36,
            movimentacao_media_mensal=Decimal('25000.00')
        )
        self.linha = LinhaCredito.objects.create(nome='Linha Teste', categoria='Geral')
        self.param = ParametroCredito.objects.create(
            linha_credito=self.linha,
            taxa_juros_minima=Decimal('1.5'),
            prazo_maximo_meses=36,
            endividamento_maximo=Decimal('0.35'),
            cobertura_minima_garantia=Decimal('100.0')
        )
        PesoIndicador.objects.create(parametro=self.param, indicador='score', peso=Decimal('0.25'))
        PesoIndicador.objects.create(parametro=self.param, indicador='capacidade_pagamento', peso=Decimal('0.25'))
        PesoIndicador.objects.create(parametro=self.param, indicador='endividamento', peso=Decimal('0.20'))
        PesoIndicador.objects.create(parametro=self.param, indicador='garantias', peso=Decimal('0.15'))
        PesoIndicador.objects.create(parametro=self.param, indicador='tempo_relacionamento', peso=Decimal('0.15'))

        FaixaDecisao.objects.create(parametro=self.param, pontuacao_minima=Decimal('70'), pontuacao_maxima=Decimal('100'), classificacao='A - Risco Baixo', resultado_sugerido='APROVADO')
        FaixaDecisao.objects.create(parametro=self.param, pontuacao_minima=Decimal('0'), pontuacao_maxima=Decimal('69.99'), classificacao='C - Risco Alto', resultado_sugerido='REPROVADO')

        RegraAlcada.objects.create(linha_credito=self.linha, valor_minimo=Decimal('0'), valor_maximo=Decimal('50000'), niveis_exigidos=1)
        RegraAlcada.objects.create(linha_credito=self.linha, valor_minimo=Decimal('50001'), valor_maximo=Decimal('200000'), niveis_exigidos=2)

        self.operacao = OperacaoCredito.objects.create(
            numero_contrato='CTR-TEST-01',
            cliente=self.cliente,
            linha_credito=self.linha,
            agencia=self.agencia,
            valor_financiado=Decimal('40000.00'),
            taxa_juros=Decimal('1.5'),
            prazo_meses=24,
            sistema_amortizacao='PRICE'
        )
        Garantia.objects.create(
            operacao=self.operacao,
            tipo_garantia='Aval',
            valor_garantia=Decimal('50000.00'),
            percentual_cobertura=Decimal('125.0')
        )
        self.proposta = PropostaCredito.objects.create(
            numero_proposta='PROP-TEST-01',
            cliente=self.cliente,
            operacao=self.operacao,
            valor_solicitado=Decimal('40000.00')
        )

        self.user_analista = User.objects.create_user(username='test_analista', password='123')
        PerfilUsuario.objects.create(user=self.user_analista, nivel_votacao_autorizado=1)
        self.user_analista_2 = User.objects.create_user(username='test_analista_2', password='123')
        PerfilUsuario.objects.create(user=self.user_analista_2, nivel_votacao_autorizado=1)
        self.user_analista_3 = User.objects.create_user(username='test_analista_3', password='123')
        PerfilUsuario.objects.create(user=self.user_analista_3, nivel_votacao_autorizado=1)
        self.user_gerente_1 = User.objects.create_user(username='test_gerente_1', password='123')
        PerfilUsuario.objects.create(user=self.user_gerente_1, nivel_votacao_autorizado=2)
        self.user_gerente_2 = User.objects.create_user(username='test_gerente_2', password='123')
        PerfilUsuario.objects.create(user=self.user_gerente_2, nivel_votacao_autorizado=2)

    def test_execucao_motor(self):
        motor = MotorDecisaoCredito(self.proposta)
        dados = motor.executar_analise_completa()

        self.assertIsNotNone(dados['analise'])
        self.assertGreater(dados['pontuacao_final'], 50.0)
        self.assertEqual(dados['niveis_exigidos'], 1) # R$ 40.000 -> Nível 1
        self.assertEqual(dados['recomendacao'], 'APROVADO')

    def test_votacao_workflow(self):
        motor = MotorDecisaoCredito(self.proposta)
        motor.executar_analise_completa()

        # 1º voto favorável no Nível 1 não conclui (regra melhor de 3 exige ao menos 2)
        registrar_voto_proposta(
            proposta=self.proposta,
            usuario=self.user_analista,
            voto='APROVADO',
            parecer='Cliente com excelente score e capacidade.',
            nivel_votacao=1
        )
        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.status, 'EM_ANALISE')

        # Mesmo usuário não pode votar duas vezes no mesmo nível
        with self.assertRaises(ValueError):
            registrar_voto_proposta(
                proposta=self.proposta,
                usuario=self.user_analista,
                voto='APROVADO',
                parecer='Tentativa duplicada.',
                nivel_votacao=1
            )

        # 2º voto favorável por outro usuário conclui a proposta
        registrar_voto_proposta(
            proposta=self.proposta,
            usuario=self.user_analista_2,
            voto='APROVADO',
            parecer='De acordo com a aprovação.',
            nivel_votacao=1
        )
        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.status, 'APROVADO')
        self.assertEqual(self.proposta.valor_aprovado, Decimal('40000.00'))

    def test_melhor_de_3_desempate_e_avanco_multinivel(self):
        # Proposta exigindo 2 níveis (valor R$ 100.000 -> Nível 2)
        self.operacao.valor_financiado = Decimal('100000.00')
        self.operacao.save()
        self.proposta.valor_solicitado = Decimal('100000.00')
        self.proposta.save()
        MotorDecisaoCredito(self.proposta).executar_analise_completa()
        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.nivel_votacao_exigido, 2)

        # Nível 1: 1 favorável + 1 contrário -> empate, continua no Nível 1
        registrar_voto_proposta(self.proposta, self.user_analista, 'APROVADO', 'Favorável 1', 1)
        registrar_voto_proposta(self.proposta, self.user_analista_2, 'REPROVADO', 'Contrário 1', 1)
        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.status, 'EM_ANALISE')
        self.assertEqual(avaliar_estado_votacao(self.proposta)['nivel_atual'], 1)

        # Não pode pular para o Nível 2 antes de concluir o Nível 1
        with self.assertRaises(ValueError):
            registrar_voto_proposta(self.proposta, self.user_gerente_1, 'APROVADO', 'Tentativa antecipada', 2)

        # 3º voto (desempate) favorável com ressalva -> conclui Nível 1 e avança para Nível 2
        registrar_voto_proposta(self.proposta, self.user_analista_3, 'APROVADO_COM_RESSALVA', 'Favorável com ressalva', 1)
        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.status, 'EM_ANALISE')
        self.assertEqual(avaliar_estado_votacao(self.proposta)['nivel_atual'], 2)

        # Nível 2: analista nível 1 não pode votar no Nível 2
        with self.assertRaises(PermissionError):
            registrar_voto_proposta(self.proposta, self.user_analista, 'APROVADO', 'Sem alçada', 2)

        # Nível 2: 2 votos favoráveis de gerentes concluem a proposta como APROVADO_COM_RESSALVA
        registrar_voto_proposta(self.proposta, self.user_gerente_1, 'APROVADO', 'Gerente 1 aprova', 2)
        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.status, 'EM_ANALISE')

        registrar_voto_proposta(self.proposta, self.user_gerente_2, 'APROVADO', 'Gerente 2 aprova', 2)
        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.status, 'APROVADO_COM_RESSALVA')
        self.assertEqual(self.proposta.valor_aprovado, Decimal('100000.00'))

    def test_melhor_de_3_reprovacao_exige_dois_votos_contrarios(self):
        MotorDecisaoCredito(self.proposta).executar_analise_completa()

        # 1º voto contrário não reprova imediatamente
        registrar_voto_proposta(self.proposta, self.user_analista, 'REPROVADO', 'Risco elevado', 1)
        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.status, 'EM_ANALISE')

        # 2º voto contrário encerra e reprova a proposta
        registrar_voto_proposta(self.proposta, self.user_analista_2, 'REPROVADO', 'Concordo com reprovação', 1)
        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.status, 'REPROVADO')
        self.assertIsNone(self.proposta.valor_aprovado)

        # Após reprovada, novos votos são bloqueados
        with self.assertRaises(ValueError):
            registrar_voto_proposta(self.proposta, self.user_analista_3, 'APROVADO', 'Tardio', 1)

    def test_alcada_por_parametros_decisorios(self):
        # Operação atual: R$ 40.000, garantia = Aval (não é garantia real -> cobertura real 0%), risco A.
        # Regra adicional: cobertura de garantia real <= 50% e tipo Aval / Fiança -> exige Nível 3
        RegraAlcada.objects.create(
            linha_credito=self.linha,
            descricao='Garantia apenas fidejussória com baixa cobertura real',
            valor_minimo=Decimal('0'),
            cobertura_garantia_maxima=Decimal('50.00'),
            tipos_garantia=['Aval / Fiança'],
            niveis_exigidos=3,
            ativo=True,
        )

        motor = MotorDecisaoCredito(self.proposta)
        dados = motor.executar_analise_completa()
        self.assertEqual(dados['niveis_exigidos'], 3)

        # Adicionando regra por endividamento >= 15% e risco A -> eleva para Nível 4
        RegraAlcada.objects.create(
            linha_credito=self.linha,
            descricao='Endividamento acima de 15% para risco A',
            valor_minimo=Decimal('0'),
            endividamento_minimo=Decimal('15.00'),
            riscos_proponente=['A'],
            niveis_exigidos=4,
            ativo=True,
        )
        dados2 = motor.executar_analise_completa()
        self.assertEqual(dados2['niveis_exigidos'], 4)

    def test_motor_respeita_indicador_inativo_com_peso_zero(self):
        # Inativar tempo_relacionamento e redistribuir 100% nos demais
        PesoIndicador.objects.filter(parametro=self.param, indicador='tempo_relacionamento').update(ativo=False, peso=Decimal('0.0000'))
        PesoIndicador.objects.filter(parametro=self.param, indicador='score').update(peso=Decimal('0.4000'))

        motor = MotorDecisaoCredito(self.proposta)
        dados = motor.executar_analise_completa()
        self.assertLessEqual(dados['pontuacao_final'], 100.0)
        fator_tempo = [f for f in dados['fatores_avaliados'] if 'Tempo' in f['fator']][0]
        self.assertEqual(fator_tempo['peso'], 0.0)
        self.assertEqual(fator_tempo['situacao'], 'Inativo')

    def test_analise_checklist_documentos_por_linha_e_upload(self):
        doc_obrig = TipoDocumento.objects.create(nome='Contrato Social Análise', categoria='Cadastral')
        doc_opc = TipoDocumento.objects.create(nome='Balancete Análise', categoria='Financeiro')
        RegraDocumentacaoLinha.objects.create(linha_credito=self.linha, tipo_documento=doc_obrig, obrigatoriedade='OBRIGATORIO')
        RegraDocumentacaoLinha.objects.create(linha_credito=self.linha, tipo_documento=doc_opc, obrigatoriedade='OPCIONAL')

        client = Client()
        PerfilUsuario.objects.filter(user=self.user_analista).update(pode_analisar_proposta=True)
        client.login(username='test_analista', password='123')

        resp = client.get(reverse('analise_detalhe', args=[self.proposta.id]))
        self.assertEqual(resp.status_code, 200)
        docs = {d.tipo_documento: d for d in DocumentoProposta.objects.filter(proposta=self.proposta)}
        self.assertEqual(set(docs.keys()), {'Contrato Social Análise', 'Balancete Análise'})
        self.assertTrue(docs['Contrato Social Análise'].obrigatorio)
        self.assertFalse(docs['Balancete Análise'].obrigatorio)

        # Upload deve atualizar o item PENDENTE sem duplicar
        resp_up = client.post(reverse('analise_documento_upload', args=[self.proposta.id]), {
            'tipo_documento': 'Contrato Social Análise',
            'arquivo': SimpleUploadedFile('contrato.pdf', b'%PDF-1.4 ok', content_type='application/pdf'),
            'observacao': 'Validado',
        })
        self.assertEqual(resp_up.status_code, 302)
        self.assertEqual(DocumentoProposta.objects.filter(proposta=self.proposta, tipo_documento='Contrato Social Análise').count(), 1)
        doc_atualizado = DocumentoProposta.objects.get(proposta=self.proposta, tipo_documento='Contrato Social Análise')
        self.assertEqual(doc_atualizado.status, 'EMITIDO')

    def test_votacao_exibe_parecer_proponente_historico_real_e_redireciona_aba_votacao(self):
        self.proposta.parecer_proponente = 'Operação para compra de equipamentos produtivos.'
        self.proposta.save()

        client = Client()
        PerfilUsuario.objects.filter(user=self.user_analista).update(pode_analisar_proposta=True)
        client.login(username='test_analista', password='123')

        resp = client.get(reverse('analise_detalhe', args=[self.proposta.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, '0 operação(ões)')
        self.assertNotContains(resp, '3 operações')
        self.assertContains(resp, 'Operação para compra de equipamentos produtivos.')
        self.assertContains(resp, 'Garantias da Operação')

        resp_voto = client.post(reverse('analise_votar', args=[self.proposta.id]), {
            'voto': 'APROVADO',
            'parecer': 'Aprovado após verificação completa.',
            'nivel_votacao': '1',
        })
        self.assertEqual(resp_voto.status_code, 302)
        self.assertTrue(resp_voto['Location'].endswith(f'/analises/{self.proposta.id}/#votacao'))

    def test_visibilidade_analise_lista_historico_e_excecao_admin_geral(self):
        # Proposta exigindo 2 níveis
        self.operacao.valor_financiado = Decimal('100000.00')
        self.operacao.save()
        self.proposta.valor_solicitado = Decimal('100000.00')
        self.proposta.save()
        MotorDecisaoCredito(self.proposta).executar_analise_completa()

        for u in [self.user_analista, self.user_analista_2, self.user_analista_3, self.user_gerente_1]:
            PerfilUsuario.objects.filter(user=u).update(
                pode_analisar_proposta=True,
                pode_consultar_historico=True,
            )

        # Analista 1 vê a proposta na Análise (pendente do seu voto no Nível 1), mas NÃO no Histórico
        c1 = Client()
        c1.login(username='test_analista', password='123')
        self.assertContains(c1.get(reverse('analise_lista')), self.proposta.numero_proposta)
        self.assertNotContains(c1.get(reverse('proposta_historico')), self.proposta.numero_proposta)

        # Analista 1 vota no Nível 1 -> sai da tela Análise dele e entra no Histórico dele
        registrar_voto_proposta(self.proposta, self.user_analista, 'APROVADO', 'Voto A1', 1)
        self.assertNotContains(c1.get(reverse('analise_lista')), self.proposta.numero_proposta)
        self.assertContains(c1.get(reverse('proposta_historico')), self.proposta.numero_proposta)

        # Analista 2 vota no Nível 1 -> proposta avança para Nível 2
        registrar_voto_proposta(self.proposta, self.user_analista_2, 'APROVADO', 'Voto A2', 1)

        # Analista 1 (que participou do Nível 1) consegue abrir o detalhe e ver inclusive o voto do Analista 2
        det_a1 = c1.get(reverse('analise_detalhe', args=[self.proposta.id]))
        self.assertEqual(det_a1.status_code, 200)
        self.assertContains(det_a1, 'Voto A1')
        self.assertContains(det_a1, 'Voto A2')

        # Analista 3 (Nível 1, NÃO votou na proposta que agora está no Nível 2):
        # não vê na Análise, não vê no Histórico e não pode abrir o detalhe diretamente
        c3 = Client()
        c3.login(username='test_analista_3', password='123')
        self.assertNotContains(c3.get(reverse('analise_lista')), self.proposta.numero_proposta)
        self.assertNotContains(c3.get(reverse('proposta_historico')), self.proposta.numero_proposta)
        det_a3 = c3.get(reverse('analise_detalhe', args=[self.proposta.id]))
        self.assertRedirects(det_a3, reverse('analise_lista'))

        # Gerente 1 (Nível 2) vê a proposta na Análise (pendente do seu voto no Nível 2)
        cg1 = Client()
        cg1.login(username='test_gerente_1', password='123')
        self.assertContains(cg1.get(reverse('analise_lista')), self.proposta.numero_proposta)

        # Administrador Geral (acesso a Configurações: pode_gerenciar_usuarios=True) vê tudo mesmo sem votar
        admin_geral = User.objects.create_user(username='admin_config', password='123')
        PerfilUsuario.objects.create(
            user=admin_geral,
            nivel_votacao_autorizado=1,
            pode_analisar_proposta=True,
            pode_consultar_historico=True,
            pode_gerenciar_usuarios=True,
        )
        c_admin = Client()
        c_admin.login(username='admin_config', password='123')
        self.assertContains(c_admin.get(reverse('analise_lista')), self.proposta.numero_proposta)
        self.assertContains(c_admin.get(reverse('proposta_historico')), self.proposta.numero_proposta)
        self.assertEqual(c_admin.get(reverse('analise_detalhe', args=[self.proposta.id])).status_code, 200)
