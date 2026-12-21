from decimal import Decimal
from datetime import datetime, timedelta
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.utils import timezone
from usuarios.models import Agencia, PerfilUsuario
from clientes.models import Cliente, ContaBancaria
from parametros.models import LinhaCredito, ParametroCredito, PesoIndicador, RegraAlcada, FaixaDecisao, TaxaMercado
from propostas.models import PropostaCredito, OperacaoCredito, Garantia, DocumentoProposta
from analises.models import VotoAnalise
from analises.services import MotorDecisaoCredito

class Command(BaseCommand):
    help = 'Popula a base de dados PostgreSQL com dados de demonstração completos do sistema.'

    def handle(self, *args, **kwargs):
        self.stdout.write(self.style.NOTICE("Iniciando população de dados de demonstração..."))

        # 1. Agências
        ag_matriz, _ = Agencia.objects.get_or_create(codigo='0001', defaults={'nome': 'Agência Matriz - Chapecó', 'cidade': 'Chapecó', 'uf': 'SC'})
        ag_centro, _ = Agencia.objects.get_or_create(codigo='0002', defaults={'nome': 'Agência Centro - Joaçaba', 'cidade': 'Joaçaba', 'uf': 'SC'})
        ag_agro, _ = Agencia.objects.get_or_create(codigo='0003', defaults={'nome': 'Agência Agronegócios - Xanxerê', 'cidade': 'Xanxerê', 'uf': 'SC'})

        # 2. Usuários e Perfis
        users_info = [
            ('admin', 'Administrador', 'Geral', 'admin@instituicao.com', 4, 'Administrador Geral', 'TI', True),
            ('joao.silva', 'João', 'Silva', 'joao.silva@instituicao.com', 1, 'Analista de Crédito', 'Crédito', False),
            ('maria.oliveira', 'Maria', 'Oliveira', 'maria.oliveira@instituicao.com', 2, 'Gerente de Alçada', 'Crédito', False),
            ('carlos.santos', 'Carlos', 'Santos', 'carlos.santos@instituicao.com', 3, 'Superintendente Regional', 'Superintendência', False),
            ('ana.costa', 'Ana', 'Costa', 'ana.costa@instituicao.com', 4, 'Diretora de Crédito e Risco', 'Diretoria', False),
        ]

        for uname, fname, lname, email, nivel, cargo, setor, is_admin in users_info:
            user, created = User.objects.get_or_create(username=uname, defaults={'first_name': fname, 'last_name': lname, 'email': email})
            user.set_password('123456')
            user.is_staff = is_admin
            user.is_superuser = is_admin
            user.save()

            perfil, _ = PerfilUsuario.objects.get_or_create(
                user=user,
                defaults={
                    'cargo': cargo,
                    'setor': setor,
                    'nivel_votacao_autorizado': nivel,
                    'pode_cadastrar_proposta': True,
                    'pode_analisar_proposta': True,
                    'pode_consultar_historico': True,
                    'pode_gerenciar_parametros': is_admin or nivel >= 3,
                    'pode_gerenciar_instituicao': is_admin or nivel >= 3,
                    'pode_gerenciar_usuarios': is_admin
                }
            )
            perfil.agencias.add(ag_matriz, ag_centro, ag_agro)

        # 3. Linhas de Crédito e Parâmetros
        linhas_data = [
            ('Crédito Rural', 'Rural', 'Custeio agrícola e pecuário para produtores cooperados', Decimal('1.20'), 24, Decimal('10000'), Decimal('2000000')),
            ('Financiamento de Veículos', 'Veículos', 'Aquisição de veículos e frotas leves e pesadas', Decimal('1.65'), 48, Decimal('15000'), Decimal('350000')),
            ('Capital de Giro', 'Empresarial', 'Suporte a fluxo de caixa para médias e pequenas empresas', Decimal('1.85'), 36, Decimal('20000'), Decimal('1000000')),
            ('Crédito Habitacional', 'Imobiliário', 'Financiamento imobiliário residencial e comercial', Decimal('0.95'), 360, Decimal('50000'), Decimal('3000000')),
            ('Crédito Consignado', 'Pessoal', 'Empréstimo consignado com desconto em folha', Decimal('1.40'), 72, Decimal('1000'), Decimal('100000')),
        ]

        linhas_criadas = {}
        for nome, cat, desc, taxa, prazo, v_min, v_max in linhas_data:
            linha, _ = LinhaCredito.objects.get_or_create(
                nome=nome,
                defaults={'categoria': cat, 'descricao': desc, 'ativa': True}
            )
            linhas_criadas[nome] = linha

            param, _ = ParametroCredito.objects.get_or_create(
                linha_credito=linha,
                defaults={
                    'taxa_juros_minima': taxa,
                    'prazo_maximo_meses': prazo,
                    'valor_minimo_operacao': v_min,
                    'valor_maximo_operacao': v_max,
                    'endividamento_maximo': Decimal('0.35'),
                    'cobertura_minima_garantia': Decimal('100.0'),
                    'score_minimo': 500,
                    'rating_minimo': 'C'
                }
            )

            # Pesos padrão para cada linha
            pesos = [
                ('score', Decimal('0.25'), 'POSITIVO'),
                ('capacidade_pagamento', Decimal('0.25'), 'POSITIVO'),
                ('endividamento', Decimal('0.20'), 'NEGATIVO'),
                ('garantias', Decimal('0.15'), 'POSITIVO'),
                ('tempo_relacionamento', Decimal('0.15'), 'POSITIVO'),
            ]
            for ind, peso, sentido in pesos:
                PesoIndicador.objects.get_or_create(
                    parametro=param,
                    indicador=ind,
                    defaults={'peso': peso, 'sentido': sentido, 'ativo': True}
                )

            # Faixas de decisão
            faixas = [
                (Decimal('80.0'), Decimal('100.0'), 'A - Risco Baixo', 'APROVADO'),
                (Decimal('65.0'), Decimal('79.99'), 'B - Risco Moderado', 'APROVADO'),
                (Decimal('45.0'), Decimal('64.99'), 'C - Risco Alto', 'APROVADO_COM_RESSALVA'),
                (Decimal('0.0'), Decimal('44.99'), 'D - Risco Crítico', 'REPROVADO'),
            ]
            for p_min, p_max, clas, sug in faixas:
                FaixaDecisao.objects.get_or_create(
                    parametro=param,
                    classificacao=clas,
                    defaults={'pontuacao_minima': p_min, 'pontuacao_maxima': p_max, 'resultado_sugerido': sug}
                )

            # Regras de Alçada
            alçadas = [
                (Decimal('0'), Decimal('50000'), 1),
                (Decimal('50001'), Decimal('200000'), 2),
                (Decimal('200001'), Decimal('1000000'), 3),
                (Decimal('1000001'), Decimal('10000000'), 4),
            ]
            for v_ini, v_fim, niv in alçadas:
                RegraAlcada.objects.get_or_create(
                    linha_credito=linha,
                    valor_minimo=v_ini,
                    valor_maximo=v_fim,
                    defaults={'niveis_exigidos': niv, 'ativo': True}
                )

        # 4. Taxas de Mercado
        taxas_data = [
            ('CDI', 'Taxa de Mercado', 'Banco Central do Brasil', Decimal('13.15'), 'a.a.'),
            ('Selic', 'Taxa Básica', 'Banco Central do Brasil', Decimal('13.25'), 'a.a.'),
            ('IPCA', 'Índice de Inflação', 'IBGE', Decimal('4.12'), 'a.a.'),
            ('TR', 'Taxa Referencial', 'Banco Central do Brasil', Decimal('0.11'), 'a.m.'),
            ('TJLP', 'Taxa de Longo Prazo', 'BNDES', Decimal('6.53'), 'a.a.'),
        ]
        for nome, tipo, fonte, val, per in taxas_data:
            TaxaMercado.objects.update_or_create(
                nome=nome,
                defaults={'tipo': tipo, 'fonte': fonte, 'valor_atual': val, 'periodicidade': per}
            )

        # 5. Clientes de Demonstração (Conforme wireframes)
        clientes_data = [
            ('João da Silva', '123.456.789-00', 'PF', Decimal('25000.00'), Decimal('15000.00'), Decimal('350000.00'), Decimal('120000.00'), 720, 'B', 'Produtor Rural e Engenheiro', 60, Decimal('32000.00')),
            ('Construtora Alfa LTDA', '12.345.678/0001-90', 'PJ', Decimal('180000.00'), Decimal('110000.00'), Decimal('1800000.00'), Decimal('450000.00'), 810, 'A', 'Construção Civil', 120, Decimal('210000.00')),
            ('Maria Souza', '987.654.321-00', 'PF', Decimal('12000.00'), Decimal('7000.00'), Decimal('180000.00'), Decimal('45000.00'), 680, 'B', 'Comerciante Varejista', 36, Decimal('15000.00')),
            ('Agropecuária Boa Vista', '12.345.678/0002-80', 'PJ', Decimal('95000.00'), Decimal('55000.00'), Decimal('950000.00'), Decimal('220000.00'), 750, 'A', 'Pecuária e Grãos', 84, Decimal('110000.00')),
            ('Transportes Rápidos LTDA', '98.765.432/0001-10', 'PJ', Decimal('80000.00'), Decimal('52000.00'), Decimal('600000.00'), Decimal('210000.00'), 620, 'C', 'Logística e Cargas', 48, Decimal('85000.00')),
            ('Comércio São Miguel LTDA', '11.222.333/0001-44', 'PJ', Decimal('65000.00'), Decimal('45000.00'), Decimal('400000.00'), Decimal('180000.00'), 590, 'C', 'Supermercado', 30, Decimal('70000.00')),
            ('José Pereira', '456.789.123-00', 'PF', Decimal('18000.00'), Decimal('10000.00'), Decimal('250000.00'), Decimal('60000.00'), 710, 'B', 'Servidor Público', 96, Decimal('22000.00')),
            ('Indústria Beta LTDA', '22.333.444/0001-55', 'PJ', Decimal('350000.00'), Decimal('210000.00'), Decimal('3200000.00'), Decimal('800000.00'), 790, 'A', 'Metalurgia', 140, Decimal('400000.00')),
            ('Carlos Almeida', '111.222.333-00', 'PF', Decimal('8500.00'), Decimal('5000.00'), Decimal('120000.00'), Decimal('30000.00'), 640, 'C', 'Profissional Autônomo', 24, Decimal('9500.00')),
            ('Serviços Horizonte LTDA', '33.444.555/0001-77', 'PJ', Decimal('120000.00'), Decimal('75000.00'), Decimal('800000.00'), Decimal('260000.00'), 730, 'B', 'Serviços de Manutenção', 72, Decimal('130000.00')),
        ]

        clientes_criados = {}
        for nome, doc, tp, rend, desp, pat, endiv, sc, rt, ativ, temp, mov in clientes_data:
            c, _ = Cliente.objects.update_or_create(
                cpf_cnpj=doc,
                defaults={
                    'nome': nome,
                    'tipo_pessoa': tp,
                    'renda_mensal': rend,
                    'despesa_mensal': desp,
                    'patrimonio_total': pat,
                    'endividamento_atual': endiv,
                    'score': sc,
                    'rating': rt,
                    'atividade_remuneratoria': ativ,
                    'tempo_atividade_meses': temp,
                    'movimentacao_media_mensal': mov,
                    'inadimplencia_interna': False,
                    'inadimplencia_mercado': False,
                }
            )
            clientes_criados[doc] = c
            ContaBancaria.objects.get_or_create(
                cliente=c,
                agencia=ag_matriz,
                numero_conta=f"10{c.id:04d}-7",
                defaults={'saldo_atual': Decimal('15000.00')}
            )

        # 6. Propostas e Análises (Conforme Wireframe 4.4 do plano)
        propostas_setup = [
            ('PROP-0001', '123.456.789-00', 'Crédito Rural', Decimal('100000.00'), 24, 'PRICE', 'Penhor agrícola', Decimal('120000.00'), 'EM_ANALISE', 2),
            ('PROP-0002', '12.345.678/0001-90', 'Capital de Giro', Decimal('250000.00'), 36, 'PRICE', 'Aval / Fiança', Decimal('300000.00'), 'APROVADO', 3),
            ('PROP-0003', '987.654.321-00', 'Crédito Consignado', Decimal('30000.00'), 36, 'PRICE', '', Decimal('0'), 'APROVADO', 1),
            ('PROP-0004', '12.345.678/0002-80', 'Crédito Rural', Decimal('180000.00'), 24, 'PRICE', 'Penhor agrícola', Decimal('200000.00'), 'APROVADO_COM_RESSALVA', 2),
            ('PROP-0005', '98.765.432/0001-10', 'Financiamento de Veículos', Decimal('150000.00'), 48, 'PRICE', 'Alienação Fiduciária', Decimal('150000.00'), 'EM_ANALISE', 2),
            ('PROP-0006', '33.444.555/0001-77', 'Capital de Giro', Decimal('500000.00'), 60, 'PRICE', 'Hipoteca', Decimal('600000.00'), 'APROVADO_COM_RESSALVA', 3),
            ('PROP-0007', '111.222.333-00', 'Crédito Consignado', Decimal('30000.00'), 12, 'PRICE', '', Decimal('0'), 'APROVADO', 1),
            ('PROP-0008', '22.333.444/0001-55', 'Crédito Rural', Decimal('1200000.00'), 84, 'SAC', 'Hipoteca', Decimal('1500000.00'), 'EM_ANALISE', 4),
            ('PROP-0009', '456.789.123-00', 'Crédito Consignado', Decimal('70000.00'), 48, 'PRICE', '', Decimal('0'), 'APROVADO', 2),
            ('PROP-0010', '11.222.333/0001-44', 'Capital de Giro', Decimal('120000.00'), 24, 'PRICE', 'Aval / Fiança', Decimal('120000.00'), 'REPROVADO', 2),
            ('PROP-0011', '98.765.432/0001-10', 'Financiamento de Veículos', Decimal('180000.00'), 60, 'PRICE', 'Alienação Fiduciária', Decimal('180000.00'), 'APROVADO', 2),
            ('PROP-0012', '12.345.678/0002-80', 'Crédito Rural', Decimal('250000.00'), 36, 'PRICE', 'Penhor agrícola', Decimal('250000.00'), 'REPROVADO', 3),
            ('PROP-0013', '987.654.321-00', 'Crédito Consignado', Decimal('50000.00'), 36, 'PRICE', '', Decimal('0'), 'REPROVADO', 1),
            ('PROP-0014', '123.456.789-00', 'Crédito Habitacional', Decimal('350000.00'), 240, 'SAC', 'Hipoteca', Decimal('450000.00'), 'APROVADO_COM_RESSALVA', 3),
            ('PROP-0015', '12.345.678/0001-90', 'Capital de Giro', Decimal('800000.00'), 48, 'PRICE', 'Hipoteca', Decimal('1000000.00'), 'APROVADO', 3),
        ]

        admin_user = User.objects.get(username='admin')
        joao_user = User.objects.get(username='joao.silva')
        maria_user = User.objects.get(username='maria.oliveira')
        carlos_user = User.objects.get(username='carlos.santos')
        ana_user = User.objects.get(username='ana.costa')

        votantes_por_nivel = {
            1: (joao_user, maria_user),
            2: (maria_user, carlos_user),
            3: (carlos_user, ana_user),
            4: (ana_user, admin_user),
        }

        for num_p, cpf, linha_n, val, prz, sist, gar_t, gar_v, st, niv in propostas_setup:
            c = clientes_criados[cpf]
            linha = linhas_criadas[linha_n]
            
            op, _ = OperacaoCredito.objects.get_or_create(
                numero_contrato=f"CTR-2025-{num_p[-4:]}",
                defaults={
                    'cliente': c,
                    'linha_credito': linha,
                    'agencia': ag_matriz,
                    'valor_financiado': val,
                    'taxa_juros': Decimal('1.50'),
                    'prazo_meses': prz,
                    'sistema_amortizacao': sist,
                    'finalidade': f"Operação vinculada a {linha_n}"
                }
            )

            if gar_t and gar_v > Decimal('0'):
                Garantia.objects.get_or_create(
                    operacao=op,
                    tipo_garantia=gar_t,
                    defaults={'valor_garantia': gar_v, 'percentual_cobertura': (gar_v / val) * Decimal('100')}
                )

            p, created = PropostaCredito.objects.get_or_create(
                numero_proposta=num_p,
                defaults={
                    'cliente': c,
                    'operacao': op,
                    'valor_solicitado': val,
                    'status': st,
                    'nivel_votacao_exigido': niv,
                    'valor_aprovado': val if 'APROVADO' in st else None,
                }
            )

            # Executar motor
            motor = MotorDecisaoCredito(p)
            motor.executar_analise_completa()

            # Criar checklist de documentos
            tipos_padrao = ['RG e CPF', 'Comprovante de Residência', 'Comprovante de Renda', 'Declaração de IR', 'Matrícula do Imóvel']
            for t in tipos_padrao:
                DocumentoProposta.objects.get_or_create(
                    proposta=p,
                    tipo_documento=t,
                    defaults={'status': 'EMITIDO', 'obrigatorio': True}
                )

            # Se aprovado ou reprovado, simular votos conforme regra de Melhor de 3 por nível
            if st == 'APROVADO':
                for nivel in range(1, niv + 1):
                    for idx, votante in enumerate(votantes_por_nivel[nivel], start=1):
                        VotoAnalise.objects.get_or_create(
                            proposta=p,
                            nivel_votacao=nivel,
                            usuario=votante,
                            defaults={
                                'voto': 'APROVADO',
                                'parecer': f'Parecer favorável Nível {nivel} ({idx}/2). Capacidade financeira comprovada.',
                            },
                        )
                p.status = 'APROVADO'
                p.valor_aprovado = val
                p.data_conclusao = timezone.now()
                p.save()
            elif st == 'APROVADO_COM_RESSALVA':
                for nivel in range(1, niv + 1):
                    for idx, votante in enumerate(votantes_por_nivel[nivel], start=1):
                        VotoAnalise.objects.get_or_create(
                            proposta=p,
                            nivel_votacao=nivel,
                            usuario=votante,
                            defaults={
                                'voto': 'APROVADO_COM_RESSALVA',
                                'parecer': f'Aprovado com ressalva Nível {nivel} ({idx}/2): exigir garantia adicional ou aval.',
                            },
                        )
                p.status = 'APROVADO_COM_RESSALVA'
                p.valor_aprovado = val
                p.data_conclusao = timezone.now()
                p.save()
            elif st == 'REPROVADO':
                for idx, votante in enumerate(votantes_por_nivel[1], start=1):
                    VotoAnalise.objects.get_or_create(
                        proposta=p,
                        nivel_votacao=1,
                        usuario=votante,
                        defaults={
                            'voto': 'REPROVADO',
                            'parecer': f'Reprovado Nível 1 ({idx}/2): proposta fora das políticas de risco e comprometimento de receita.',
                        },
                    )
                p.status = 'REPROVADO'
                p.valor_aprovado = None
                p.data_conclusao = timezone.now()
                p.save()

        self.stdout.write(self.style.SUCCESS("Dados de demonstração populados com sucesso no PostgreSQL!"))
