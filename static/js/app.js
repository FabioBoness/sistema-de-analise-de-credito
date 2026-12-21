/**
 * SISTEMA DE ANÁLISE E RISCO DE CRÉDITO
 * Funções interativas de interface, abas, busca dinâmica e gráficos.
 */

document.addEventListener('DOMContentLoaded', () => {
    // 1. Inicializar abas de navegação
    initTabs();

    // 2. Busca dinâmica de clientes (se estiver na página de cadastro)
    initClienteSearch();

    // 3. Inicializar opções de votação
    initVoteButtons();

    // 4. Fechamento automático de mensagens flash
    initAlerts();

    // 5. Dropdown de submódulos na barra lateral
    initNavDropdowns();

    // 6. Máscara monetária (R$) em todos os campos monetários
    initMoneyMasks();

    // 7. Restrição de números inteiros positivos (prazo, carência)
    initIntegerOnlyInputs();

    // 8. Máscara de taxa de juros (apenas números, vírgula e 2 casas decimais)
    initRateMasks();
});

function formatMoneyBRL(value) {
    if (value === null || value === undefined || value === '') return '';
    let num;
    if (typeof value === 'number') {
        num = value;
    } else {
        let raw = String(value).trim().replace(/R\$/g, '').replace(/\u00a0/g, '').replace(/\s+/g, '');
        if (!raw) return '';
        if (raw.includes(',') && raw.includes('.')) {
            raw = raw.replace(/\./g, '').replace(',', '.');
        } else if (raw.includes(',')) {
            raw = raw.replace(',', '.');
        }
        num = parseFloat(raw);
    }
    if (isNaN(num)) return '';
    return 'R$ ' + num.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function parseMoneyBRL(value) {
    if (value === null || value === undefined) return NaN;
    let raw = String(value).trim().replace(/R\$/g, '').replace(/\u00a0/g, '').replace(/\s+/g, '');
    if (!raw) return NaN;
    if (raw.includes(',') && raw.includes('.')) {
        raw = raw.replace(/\./g, '').replace(',', '.');
    } else if (raw.includes(',')) {
        raw = raw.replace(',', '.');
    }
    return parseFloat(raw);
}

function setMoneyInputValue(el, value) {
    if (!el) return;
    if (value === null || value === undefined || value === '') {
        el.value = '';
    } else {
        el.value = formatMoneyBRL(value);
    }
    el.dispatchEvent(new Event('change', { bubbles: true }));
}

window.formatMoneyBRL = formatMoneyBRL;
window.parseMoneyBRL = parseMoneyBRL;
window.setMoneyInputValue = setMoneyInputValue;

function formatDigitsToBRL(rawValue) {
    const digits = String(rawValue || '').replace(/\D/g, '').slice(0, 15);
    if (!digits) return '';
    const valor = parseInt(digits, 10) / 100;
    return 'R$ ' + valor.toLocaleString('pt-BR', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
    });
}

function initMoneyMasks() {
    const allowedKeys = new Set([
        'Backspace', 'Delete', 'Tab', 'Enter', 'Escape',
        'ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End',
    ]);

    const applyInitialFormat = (input) => {
        if (input.value && input.value.trim() !== '') {
            input.value = formatMoneyBRL(input.value);
        }
    };

    document.querySelectorAll('input.money-mask').forEach(applyInitialFormat);

    // Delegação global garante funcionamento mesmo em campos adicionados dinamicamente
    document.addEventListener('keydown', (e) => {
        const target = e.target;
        if (!target || !target.classList || !target.classList.contains('money-mask') || target.readOnly) return;
        if (e.ctrlKey || e.metaKey || e.altKey) return;
        if (allowedKeys.has(e.key)) return;
        if (/^[0-9]$/.test(e.key)) return;
        // Bloqueia letras e símbolos imediatamente
        e.preventDefault();
    });

    document.addEventListener('input', (e) => {
        const target = e.target;
        if (!target || !target.classList || !target.classList.contains('money-mask') || target.readOnly) return;
        target.value = formatDigitsToBRL(target.value);
    });

    document.addEventListener('paste', (e) => {
        const target = e.target;
        if (!target || !target.classList || !target.classList.contains('money-mask') || target.readOnly) return;
        e.preventDefault();
        const pasted = (e.clipboardData || window.clipboardData).getData('text') || '';
        const formatted = formatMoneyBRL(pasted) || formatDigitsToBRL(pasted);
        target.value = formatted;
        target.dispatchEvent(new Event('input', { bubbles: true }));
    });

    document.addEventListener('blur', (e) => {
        const target = e.target;
        if (!target || !target.classList || !target.classList.contains('money-mask')) return;
        if (target.value && target.value.trim() !== '') {
            target.value = formatMoneyBRL(target.value);
        }
    }, true);
}

function initIntegerOnlyInputs() {
    const allowedKeys = new Set([
        'Backspace', 'Delete', 'Tab', 'Enter', 'Escape',
        'ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End',
    ]);

    document.addEventListener('keydown', (e) => {
        const target = e.target;
        if (!target || !target.classList || !target.classList.contains('integer-only')) return;
        if (e.ctrlKey || e.metaKey || e.altKey) return;
        if (allowedKeys.has(e.key)) return;
        if (/^[0-9]$/.test(e.key)) return;
        // Bloqueia sinais (-, +), decimais (., ,), notação científica (e/E) e letras/símbolos
        e.preventDefault();
    });

    document.addEventListener('input', (e) => {
        const target = e.target;
        if (!target || !target.classList || !target.classList.contains('integer-only')) return;
        const limpo = String(target.value || '').replace(/\D/g, '');
        if (target.value !== limpo) {
            target.value = limpo;
        }
    });

    document.addEventListener('paste', (e) => {
        const target = e.target;
        if (!target || !target.classList || !target.classList.contains('integer-only')) return;
        e.preventDefault();
        const pasted = (e.clipboardData || window.clipboardData).getData('text') || '';
        const limpo = pasted.replace(/\D/g, '');
        target.value = limpo;
        target.dispatchEvent(new Event('input', { bubbles: true }));
    });
}

function formatRateBRL(value) {
    if (value === null || value === undefined || value === '') return '';
    let num;
    if (typeof value === 'number') {
        num = value;
    } else {
        let raw = String(value).trim().replace(/%/g, '').replace(/\s+/g, '');
        if (!raw) return '';
        if (raw.includes(',') && raw.includes('.')) {
            raw = raw.replace(/\./g, '').replace(',', '.');
        } else if (raw.includes(',')) {
            raw = raw.replace(',', '.');
        }
        num = parseFloat(raw);
    }
    if (isNaN(num)) return '';
    return num.toLocaleString('pt-BR', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
        useGrouping: false,
    });
}

function parseRateBRL(value) {
    if (value === null || value === undefined) return NaN;
    let raw = String(value).trim().replace(/%/g, '').replace(/\s+/g, '');
    if (!raw) return NaN;
    if (raw.includes(',') && raw.includes('.')) {
        raw = raw.replace(/\./g, '').replace(',', '.');
    } else if (raw.includes(',')) {
        raw = raw.replace(',', '.');
    }
    return parseFloat(raw);
}

function formatDigitsToRate(rawValue) {
    const digits = String(rawValue || '').replace(/\D/g, '').slice(0, 6);
    if (!digits) return '';
    const valor = parseInt(digits, 10) / 100;
    return valor.toLocaleString('pt-BR', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
        useGrouping: false,
    });
}

window.formatRateBRL = formatRateBRL;
window.parseRateBRL = parseRateBRL;

function initRateMasks() {
    const allowedKeys = new Set([
        'Backspace', 'Delete', 'Tab', 'Enter', 'Escape',
        'ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End',
    ]);

    document.querySelectorAll('input.rate-mask').forEach(input => {
        if (input.value && input.value.trim() !== '') {
            input.value = formatRateBRL(input.value);
        }
    });

    document.addEventListener('keydown', (e) => {
        const target = e.target;
        if (!target || !target.classList || !target.classList.contains('rate-mask')) return;
        if (e.ctrlKey || e.metaKey || e.altKey) return;
        if (allowedKeys.has(e.key)) return;
        if (/^[0-9]$/.test(e.key)) return;
        // Permite apenas dígitos; o separador ',' e as 2 casas decimais são aplicados automaticamente
        e.preventDefault();
    });

    document.addEventListener('input', (e) => {
        const target = e.target;
        if (!target || !target.classList || !target.classList.contains('rate-mask')) return;
        target.value = formatDigitsToRate(target.value);
    });

    document.addEventListener('paste', (e) => {
        const target = e.target;
        if (!target || !target.classList || !target.classList.contains('rate-mask')) return;
        e.preventDefault();
        const pasted = (e.clipboardData || window.clipboardData).getData('text') || '';
        const formatted = formatRateBRL(pasted) || formatDigitsToRate(pasted);
        target.value = formatted;
        target.dispatchEvent(new Event('input', { bubbles: true }));
    });

    document.addEventListener('blur', (e) => {
        const target = e.target;
        if (!target || !target.classList || !target.classList.contains('rate-mask')) return;
        if (target.value && target.value.trim() !== '') {
            target.value = formatRateBRL(target.value);
        }
    }, true);
}

function initNavDropdowns() {
    const dropdownBtns = document.querySelectorAll('.nav-dropdown-btn');
    dropdownBtns.forEach(btn => {
        btn.addEventListener('click', (e) => {
            e.preventDefault();
            const group = btn.closest('.nav-group');
            if (group) {
                group.classList.toggle('open');
            }
        });
    });
}

function initTabs() {
    const tabButtons = document.querySelectorAll('.tab-btn');
    tabButtons.forEach(btn => {
        btn.addEventListener('click', () => {
            const targetId = btn.getAttribute('data-target');
            const parentContainer = btn.closest('.page-container') || document;
            
            // Ativa o botão selecionado e desativa os irmãos
            const siblingButtons = btn.parentElement.querySelectorAll('.tab-btn');
            siblingButtons.forEach(b => b.classList.remove('active'));
            btn.classList.add('active');

            // Ativa o painel de conteúdo correspondente
            const tabPanes = parentContainer.querySelectorAll('.tab-pane');
            tabPanes.forEach(pane => {
                if (pane.id === targetId) {
                    pane.classList.add('active');
                } else {
                    pane.classList.remove('active');
                }
            });
        });
    });
}

function initClienteSearch() {
    const searchInput = document.getElementById('search-cliente-input');
    const searchBtn = document.getElementById('btn-buscar-cliente');
    const resultsContainer = document.getElementById('cliente-search-results');

    if (!searchInput || !searchBtn) return;

    const performSearch = async () => {
        const query = searchInput.value.trim();
        if (query.length < 2) return;

        try {
            searchBtn.innerHTML = 'Buscando...';
            const response = await fetch(`/api/clientes/buscar/?q=${encodeURIComponent(query)}`);
            const data = await response.json();

            if (resultsContainer) {
                resultsContainer.innerHTML = '';
                if (data.clientes && data.clientes.length > 0) {
                    resultsContainer.style.display = 'block';
                    data.clientes.forEach(c => {
                        const item = document.createElement('div');
                        item.className = 'search-result-item';
                        item.style.padding = '8px 12px';
                        item.style.cursor = 'pointer';
                        item.style.borderBottom = '1px solid #e2e8f0';
                        item.innerHTML = `<strong>${c.nome}</strong> - CPF/CNPJ: ${c.cpf_cnpj} (Renda: R$ ${c.renda_mensal})`;
                        item.addEventListener('click', () => {
                            selecionarCliente(c);
                            resultsContainer.style.display = 'none';
                        });
                        resultsContainer.appendChild(item);
                    });
                } else {
                    resultsContainer.style.display = 'block';
                    resultsContainer.innerHTML = '<div style="padding: 10px; color: #64748b;">Nenhum cliente cadastrado encontrado com este termo.</div>';
                }
            }
        } catch (e) {
            console.error('Erro ao buscar cliente:', e);
        } finally {
            searchBtn.innerHTML = 'Buscar';
        }
    };

    searchBtn.addEventListener('click', performSearch);
    searchInput.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            performSearch();
        }
    });
}

function selecionarCliente(c) {
    const idField = document.getElementById('id_cliente');
    const nomeField = document.getElementById('id_cliente_nome');
    const cpfField = document.getElementById('id_cliente_cpf');
    const rendaField = document.getElementById('id_renda_mensal');
    const despesaField = document.getElementById('id_despesa_mensal');
    const endivField = document.getElementById('id_endividamento_atual');
    const patrimonioField = document.getElementById('id_patrimonio_total');
    const scoreBadge = document.getElementById('cliente-score-badge');

    if (idField) idField.value = c.id;
    if (nomeField) nomeField.value = c.nome;
    if (cpfField) cpfField.value = c.cpf_cnpj;
    if (rendaField) rendaField.value = c.renda_mensal;
    if (despesaField) despesaField.value = c.despesa_mensal;
    if (endivField) endivField.value = c.endividamento_atual;
    if (patrimonioField) patrimonioField.value = c.patrimonio_total;
    if (scoreBadge) {
        scoreBadge.innerText = `Score: ${c.score} | Rating: ${c.rating}`;
        scoreBadge.style.display = 'inline-block';
    }
}

function initVoteButtons() {
    const voteCards = document.querySelectorAll('.vote-card-btn');
    const hiddenVoteInput = document.getElementById('id_voto_input');

    if (!hiddenVoteInput) return;

    voteCards.forEach(card => {
        card.addEventListener('click', () => {
            const voteVal = card.getAttribute('data-vote');
            hiddenVoteInput.value = voteVal;

            voteCards.forEach(c => {
                c.classList.remove('selected-aprovado', 'selected-ressalva', 'selected-reprovado');
            });

            if (voteVal === 'APROVADO') {
                card.classList.add('selected-aprovado');
            } else if (voteVal === 'APROVADO_COM_RESSALVA') {
                card.classList.add('selected-ressalva');
            } else if (voteVal === 'REPROVADO') {
                card.classList.add('selected-reprovado');
            }
        });
    });
}

function initAlerts() {
    setTimeout(() => {
        const alerts = document.querySelectorAll('.alert');
        alerts.forEach(a => {
            a.style.transition = 'opacity 0.5s ease';
            a.style.opacity = '0';
            setTimeout(() => a.remove(), 500);
        });
    }, 6000);
}
