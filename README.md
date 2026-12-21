# Sistema de Análise e Risco de Crédito

Sistema Web completo de apoio à decisão para concessão de crédito em instituições financeiras, desenvolvido de acordo com o **Plano de Desenvolvimento (Atividade Avaliativa 1 - Projeto Integrador - Unoesc)**, de autoria de **Fábio Jean Boness**.

---

## 🏛️ 1. Arquitetura da Solução

O sistema foi concebido segundo uma arquitetura cliente-servidor em três camadas principais:
1. **Camada de Apresentação (Frontend):** HTML5 semântico, CSS3 corporativo (Inter, glassmorphism e paleta financeira moderna), JavaScript Vanilla modular e visualização analítica com **Chart.js**.
2. **Camada de Aplicação (Backend):** Desenvolvido em **Python 3.12** e **Django 6.0**, implementando motor de decisão de crédito, simulação financeira de amortização (Tabela Price e Sistema SAC), cálculo de capacidade de pagamento e workflow de alçadas em até 4 níveis.
3. **Camada de Persistência (Banco de Dados):** **PostgreSQL** relacional (database `analise_credito`), com integridade referencial, chaves estrangeiras, constraints e índices de otimização de consultas (`idx_clientes_nome`, `idx_propostas_status`, `idx_propostas_data`, `idx_operacoes_cliente`, etc.).

---

## 📦 2. Estrutura Modular da Aplicação

A arquitetura do projeto está dividida em 5 módulos de negócio e um módulo core:

- **`core/`**: Dashboard principal com métricas executivas (KPIs), gráficos de distribuição por status e linhas de crédito, controle de autenticação/sessão e rotas utilitárias.
- **`usuarios/`**: Gestão completa de usuários, permissões de acesso por módulo, agências vinculadas e definição do nível máximo de alçada autorizado (Níveis 1 a 4).
- **`clientes/`**: Cadastro de proponentes (Pessoa Física e Jurídica), contas bancárias, dados de renda, patrimônio líquido, endividamento, score de mercado e histórico de inadimplência.
- **`propostas/`**: Cadastro estruturado de propostas de crédito, contratos vinculados, especificações de garantias reais/pessoais, checklist documental e histórico analítico consolidado com exportação em CSV.
- **`analises/`**: Motor de decisão de crédito com cálculo automatizado de pontuação de risco, capacidade de pagamento, índices de liquidez/solvência, perda esperada estimada (EL), pareceres técnicos e votação sequencial por alçada.
- **`parametros/`**: Parametrização dinâmica das linhas de crédito, taxas mínimas, prazos, pesos dos indicadores (score, capacidade, garantias, tempo de atividade), faixas de decisão (A, B, C, D), travas automáticas e índices de mercado (Selic, CDI, IPCA).

---

## 🚀 3. Funcionalidades e Wireframes Implementados

| Módulo | Wireframe Documentado | Rota | Descrição |
| :--- | :--- | :--- | :--- |
| **Dashboard Inicial** | Item 4.1 | `/` | KPIs em tempo real, Gráfico Donut de Status com total centralizado, Gráfico de Linhas de Crédito e lista de propostas recentes. |
| **Cadastro de Proposta** | Item 4.2 | `/propostas/novo/` | Formulário em 5 etapas com busca dinâmica por CPF/Nome e auto-preenchimento, dados da operação, financeiros e documentação. |
| **Análise de Proposta** | Item 4.3 (4.3.1 a 4.3.5) | `/analises/<id>/` | Workspace com 5 abas integradas:<br>• **Dados da Proposta**: Resumo do cliente e operação.<br>• **Análise Financeira**: Tabela Price/SAC dinâmica e composição de custos (Chart.js).<br>• **Análise de Risco**: Badge do motor de decisão, fatores ponderados e conclusão.<br>• **Parecer e Votação**: Deliberação de alçada (Níveis 1 a 4) e registro de voto.<br>• **Documentos**: Checklist (Emitido/Pendente) e upload. |
| **Histórico de Propostas** | Item 4.4 | `/historico/` | Filtros avançados combinados (período, cliente, proposta, linha, status), paginação, badges estilizados e exportação para CSV. |
| **Gerenciamento de Parâmetros** | Item 4.5 (4.5.1 a 4.5.5) | `/parametros/` | Abas de Linhas de Crédito, Pesos de Indicadores, Políticas de Risco, Taxas/Índices de Mercado e Documentação obrigatória. |
| **Gestão de Usuários** | Item 4.6 | `/usuarios/` | Resumo de métricas, tabela com busca rápida, edição de perfis, controle de permissões por módulo e nível de votação. |

---

## ⚙️ 4. Instalação e Execução Local

### Pré-requisitos
- Python 3.12+
- PostgreSQL 16+ ativo na porta 5432

### Configuração do Banco de Dados
O sistema está conectado ao banco de dados `analise_credito` no PostgreSQL local:
```sql
CREATE DATABASE analise_credito WITH ENCODING = 'UTF8';
```

### Instalação de Dependências
```bash
pip install -r requirements.txt
```

### Execução das Migrações e Povoamento de Dados
```bash
python manage.py migrate
python manage.py popular_dados
```

### Execução dos Testes Automatizados
```bash
python manage.py test analises
```

### Inicialização do Servidor de Desenvolvimento
```bash
python manage.py runserver 127.0.0.1:8000
```
Acesse a aplicação no navegador em: **`http://127.0.0.1:8000/`**

---

## 🔑 5. Credenciais de Acesso para Demonstração

| Usuário | Senha | Perfil / Cargo | Nível de Votação |
| :--- | :--- | :--- | :--- |
| `admin` | `123456` | Administrador Geral (Acesso total) | Nível 4 (Máximo) |
| `joao.silva` | `123456` | Analista de Crédito | Nível 1 |
| `maria.oliveira` | `123456` | Gerente de Alçada | Nível 2 |
| `carlos.santos` | `123456` | Superintendente Regional | Nível 3 |
| `ana.costa` | `123456` | Diretora de Crédito e Risco | Nível 4 |

---

## 📊 6. Motor de Decisão e Regras de Negócio

### Fórmulas Aplicadas:
- **Amortização Tabela Price:**
  $$PMT = PV \cdot \frac{i(1+i)^n}{(1+i)^n - 1}$$
- **Amortização Sistema SAC:**
  $$A = \frac{PV}{n}, \quad J_k = SD_{k-1} \cdot i, \quad P_k = A + J_k$$
- **Capacidade de Pagamento:**
  $$\text{Capacidade Líquida} = \text{Receita Bruta} - \text{Despesas} - \text{Endividamento Atual}$$
- **Perda Esperada (Expected Loss):**
  $$EL = EAD \cdot PD \cdot LGD$$
  Onde $EAD$ é o saldo da operação, $PD$ estimada pela pontuação/score, e $LGD$ mitigada pela cobertura de garantias.
