# Comercial da Qualigran (cópia do Comercial do JOGA Analytics)

**Leia primeiro.** Este repositório é uma CÓPIA do Comercial do produto (`multpelhtlm`, commit `65f1cda`,
12/12/2026), feita para que nada do segmento de rocha encoste na Multpel. O manual do produto (README do repositório do
produto) vale para tudo o que não está listado aqui; os documentos da Multpel foram tirados desta cópia.

## De onde vêm os dados
- **Banco analítico `qualigran_analitico`**, no Postgres compartilhado do servidor JOGA. Quem preenche é o
  **extrator do ERP**, no contêiner `extrator-qualigran`. O código dele **não está aqui** (fica na pasta de
  infraestrutura do projeto, fora de repositório).
- O extrator grava a cópia fiel do ERP, a régua de venda (view `venda_item`) e as tabelas no formato
  Winthor que este app lê (`faturamento_vendas`, `pcclient`, `pcusuari`, `pcprodut`, `pcpedc`…).
- O mapeamento rocha → Winthor (documentado fora do repositório):
  - produto = material; departamento = composição ("tipo de pedra");
  - seção/fornecedor = classe ("linha": básica, importada, exótica); marca = acabamento;
  - supervisor = filial; peso = 1 com qt em m² (valor médio por peso = R$/m²);
  - pedido = documento (o nº do pedido do ERP se repete entre filiais).
- O app roda com `DATA_SOURCE=postgres`. O caminho Power BI fica dormente.

## O que mudou em relação ao produto
| Onde | O quê | Liga/desliga |
|---|---|---|
| `server.py` `/api/me` | informa `sem_custo` e `rotulos_rocha` | `SEM_CUSTO` / `ROTULOS_ROCHA` (padrão 1) |
| `static/joga-header.js` | **Base sem custo**: some coluna, cartão e série de lucro/margem (veio da cópia da Sollis; aqui o "valor médio por peso" FICA, porque é R$/m²). **Vocabulário da rocha**: troca só o texto visível (nunca `<td>`, campo ou código); sem custo, "por lucro" vira "por venda" | idem |
| `static/tema.css` | classes `.so-custo` / `.so-com-sem-custo` e reflow dos cartões | — |
| `static/fetch-resiliente.js` + `/api/pbi/refresh` | topo mostra "Dados atualizados em … · vendas até …" (tabela de cargas do extrator) no lugar do Power BI | modo postgres |
| `provider_sql.py` | `deptos_map_sintetico` lê `pcdepto`/`pcsecao` (nomes reais); `ultima_carga()` | — |
| `vendedores.html` | Top 10 por **venda** (o de lucro sumia no modo sem custo) | — |
| `abc.html` | margem marcada como `.so-custo`; exemplos de busca da rocha | — |
| `categorias.html` | aviso da Multpel trocado pelo da rocha | — |
| `curva_abc.py` | mínimo de produtos para a curva ser "confiável": 40 (era 200, de distribuidor) | `ABC_MIN_PRODUTOS` |
| removidos | dumps de API com dado real da Multpel (`*.json` da raiz, `vend.js`), documentos e manuais da Multpel (`docs/`, `PLANO.md`, `MANUAL.md`, `RCA_ESTRUTURA.md`, README do produto, `.md` da demo) e os `docker-compose` de implantação da Multpel | — |

### Trazido da cópia da Sollis (base sem custo e tablet, 12/12/2026)
| Onde | O quê |
|---|---|
| `rfm.py` | **Ciclo junta notas a até 3 dias** (`juntar_reposicoes`): na Qualigran, parte relevante das recompras cai a até 3 dias (carga dividida). Mantida a régua única do ciclo do produto, que a Sollis não tem. Teste ajustado |
| `static/drill-cliente.js` | Ficha do cliente: "Venda perdida proj." no lugar de "Lucro perdido"; nome do vendedor no lugar de "RCA 123"; lucro por departamento só com custo |
| `categorias.html` | Mapa de árvore: cor = **participação na venda** (sem custo, a margem pintava tudo igual); "x% da venda · n clientes" |
| `server.py` alertas do vendedor | "Em risco" e campeões medidos pela **venda** ("R$ x/mês em compras") |
| `metas.html` | Sem a aba Rentabilidade e sem "Importar do BI"; coluna "Rentab." do editor some (`RE_CUSTO` pega `rentab`) |
| `static/joga-header.js` | Filtros com lista (`datalist`) aplicam na hora no tablet; "+ lucro" sai dos títulos |
| `static/tema.css` | Gráfico em grid encolhe com a tela (girar o tablet não estoura a fileira) |
| `server.py` cockpit do vendedor | "Filial" vem do `pcsuperv` (antes buscava no mapa de vendedores e trazia um cadastro de código igual) |

| `static/periodo.js` + `server.py` (`_periodo_req`) + `provider_sql.py` | **Seletor de período** (mês atual, mês anterior, 3/6 meses, ano, 12 meses, ano anterior, personalizado) no **Dashboard**, em **Vendedores** e no **cockpit**; tudo contra o MESMO período do ano anterior (`yoy_periodo`). Rotas com `?periodo=`: kpis, yoy, top-clientes, categorias, vendedores, `/api/vendedor/<cod>/serie` e a nova `/api/serie/positivacao` |
| `index.html` (cópia da Sollis + mês em andamento calculado no navegador) | Dashboard por venda: Top 10 com venda/% da venda/clientes, série com o ano anterior tracejado, crescimento seguindo o período. **Mix médio = produtos por cliente** (antes somava dia a dia e dava 177) |
| `vendedores.html` (cópia da Sollis) + `/api/vendedores/pdf` | Lista de vendedores no lugar da busca por texto; clientes positivados mês a mês; um vendedor → a venda dele mês a mês; **PDF da tela** (sem lucro) |
| `vendedor.html` (cópia da Sollis) | Cockpit com período e a venda mês a mês contra o ano anterior |
| `receita.html` | Roscas e barras com valor e % escritos |

| `performance_comercial.py` + `performance.html` | **Performance recalibrada para a Qualigran** (aprovado pelo Gabriel, 12/12/2026). A régua era da Multpel: 97% dos vendedores-mês ficavam abaixo de 85% de cobertura (nota 0) e ninguém ranqueava. Agora: sem rentabilidade; pesos Receita 35 · Cobertura 25 · Mix 20 · Frequência 20; cobertura e frequência em escala linear calibrada nos 12 meses dela (p10 → 0, p90 → 10: cobertura 11,1% → 61,9%, frequência 1,11 → 2,25); receita e mix pela meta, quando cadastrada; **nota parcial já ranqueia**. Testes reescritos |

Ficaram de fora, de propósito: app do vendedor, pedidos, faturamento, cadastros, preços e limite de comissão,
Registro, Equipe e metas por produto (escopo da Sollis, não contratado aqui). O seletor de período e o PDF de Vendedores também vieram (tabela acima).

### Tela Receita (`/receita`, 12/12/2026): a paridade com o Tableau
Uma tela no lugar de **Receita Mensal + Raio-X Cliente + Raio-X Material** (no Tableau são a mesma tela com
filtros diferentes). Código: `receita.py` (SQL, só modo Postgres), `receita.html`, rotas `/api/receita` e
`/api/receita/opcoes` no `server.py`; item "Receita" no menu. Testes: `tests/test_receita.py`.
- **Filtros**: período (mês, 3/6/12 meses, ano, ano anterior, ano anterior + atual, intervalo), filial, mercado,
  tipo de pedra, linha, forma de pagamento, vendedor e material; clique em estado e cliente vira filtro;
  botão "Limpar filtros".
- **Comparação**: tudo contra o MESMO período do ano anterior. Acumulado do ano × mesmo ponto do ano anterior
  (o "% atingido" do Tableau).
- **Blocos**: cartões (faturado, desconto, seguro, outras despesas, m², pedidos, valor médio, clientes,
  materiais, preço por m²); mês a mês; mapas por estado e por cidade; filial, linha, tipo de pedra e forma de
  pagamento; preço por m² mês a mês; espessura (só CHAPA, porque no bloco o campo é a altura em metros); rankings.
- **Com material escolhido**: "para quem oferecer", isto é, clientes que compraram no período e nunca levaram
  o material (o "Who never" do Tableau).
- **Com cliente escolhido**: primeira e última compra.
- **Mapas**: Leaflet (CDN) + malha dos estados do IBGE e coordenadas por código IBGE, em `static/geo/`
  (`FONTES.md`). Sem mapa de fundo de terceiros: os gratuitos passaram a exigir chave.
- O extrator grava no `faturamento_vendas` as colunas `desconto`, `seguro`, `outras_desp`, `cobranca`, `cidade`,
  `cod_ibge` e `uf_cliente` (cidade e UF do cadastro; o IBGE só quando a UF do município bate com a do cliente).

## Módulo Financeiro (13/12/2026)
Área própria, como a Gestão de Estoque: pacote `financeiro/` (blueprint `/financeiro`), área `financeiro` no cadastro do
usuário (Admin), cartão no portal e menu lateral próprio. Só existe com `financeiro` no `MODULOS`.
- Abas (14/12/2026, pedido do João): **Fluxo de caixa · Contas a receber · Inadimplência · Contas a pagar · DRE**.
- **Fluxo de caixa** (`/financeiro/`, tela inicial): tabela DIA A DIA das próximas 13 semanas (ou por semana) com entradas,
  saídas, resultado e saldo de fechamento; clicar no dia abre os títulos (`/api/fluxo/dia`); botão Excel (CSV no navegador).
  Vencimento em sábado/domingo/feriado nacional cai no dia útil seguinte (`dados.dia_util`, `feriados`; municipal não).
  Saldo inicial DIGITADO (guardado no navegador): o saldo dos bancos não fecha pelo ERP (testado em 14/12: todas as contas
  dariam negativo — falta saldo de abertura e parte do movimento). Importação sem título: opção "incluir importação
  prevista" (média dos 3 últimos meses ÷ 21 dias úteis). Vencidos ficam numa linha FORA do saldo (não têm data).
  Cartão de ciclo financeiro = prazo médio de recebimento − prazo médio de pagamento (12 meses).
- **Contas a receber** (`/financeiro/receber`): só o A VENCER — por semana, prazo até vencer, clientes (próximo
  vencimento, "deve" se também tem vencido, WhatsApp), quebra por vendedor/filial/cobrança, PMR, % pago em dia.
- **Inadimplência** (`/financeiro/inadimplencia`): o VENCIDO — aging, inadimplência 31–180 dias, provável perda (180+),
  devedores "ainda comprando", crédito de clientes, e ranking por vendedor com % do vencido sobre o que ele vendeu em
  12 meses (base para limite de crédito/comissão). As duas telas leem a mesma `dados.receber()`.
- **Contas a pagar** (`/financeiro/pagar`): a vencer por semana, aging, fornecedores (clique = extrato), despesa por
  linha do DRE e por conta do ERP, maiores vencidos, PMP e % pago em dia. Vendedor não se aplica aqui nem na DRE (a
  despesa não é do vendedor e o ERP não tem custo do produto).
- **DRE** (`/financeiro/dre`): desenho da DRE da Tabela Auditoria (chips de ano/mês, mês a mês ou acumulado × ano
  anterior, cascata, composição, Pareto, detalhamento linha → conta → lançamento). Competência ou caixa.
- Regras em `financeiro/dados.py` (`REGRAS`, `classificar`): plano gerencial do ERP por prefixo; contêiner/invoice =
  importação (pelo caixa); conta de banco = conta sem código com nome de banco/caixa; sem conta fica fora do resultado.
- **Classificação sugerida** (chave "ERP + sugerida" | "Só ERP"): primeiro pelo histórico (`HIST_REGRAS`: despachante/
  invoice = importação, tarifa, comissão, retirada, passagem; cheque devolvido = fora); senão a linha do DRE em que o mesmo
  fornecedor cai nas outras vezes (≥ 80% do valor, ≥ 3 lançamentos; ignora cheque devolvido/empréstimo). Marcada como
  "sugerida" no detalhe; `/financeiro/api/dre/sugestoes.csv` lista tudo para o financeiro corrigir no ERP.
- **Lotes de baixa do caixa não entram**: "PG. - …" / "REC. - …" sem contrapartida são o lado do banco de títulos já
  baixados (conferido: batem com as baixas da mesma pessoa no mesmo dia). Somá-los contava o pagamento duas vezes.
- Lê `redsis_faturas`, `redsis_faturbx`, `redsis_caixa`, `redsis_conta`, `redsis_cobranca` (o extrator grava).
- O `joga-header.js` não aplica o modo sem custo nem os rótulos da rocha em `/financeiro` ("Custo" e "Fornecedor" lá
  são os termos certos).

## App do vendedor no celular (`/celular`, 12/2026)
Veio do app de vendas da Sollis **sem a parte de pedido** (a Qualigran tira pedido no ERP). Abas: **Hoje** (quem ligar pelo
ritmo de compra + retornos agendados), **Clientes** (busca) e **Recuperar** (atrasados e quem parou, pelo que deixou de
comprar). Ficha do cliente: ligar/WhatsApp (telefones do cadastro do ERP; cliente do exterior usa o número com o código do
país), aviso de título vencido, plano de ação, materiais no ponto de repor, "saindo bem e ele ainda não compra" (mais
vendidos em 90 dias no tipo de pedra dele) e o que parou. Instala na tela inicial (PWA). Contas em `celular.py`; rotas
`/api/celular/*`; lista e carteira são as do Comercial, com o mesmo escopo (vendedor vê a carteira dele).

## Ajustes do Comercial (13/12/2026, lista do João)

- **Filtro de filial no Dashboard**: no modo banco os endpoints ignoravam o `?supervisor=` (os números não
  mudavam). Agora passam por `_rbac_sql_sup(sup)`. Até 8 filiais viram botões (`#botoesSup`); a lista de
  filiais (`provider_sql.supervisores_map`) só traz quem vendeu nos últimos 2 anos.
- **Período**: `static/periodo.js` ganhou "Escolher mês…" (calendário de mês + setas) em toda tela que
  aceita "Personalizado"; vira `range:` do 1º ao último dia (o mês corrente vai até hoje).
- **Dashboard**: clique no vendedor do Top 10 → top 10 clientes e produtos dele no período
  (`/api/dashboard/vendedor/<cod>/top`); clique no cliente → painel do cliente com os 10 itens mais comprados.
- **UF "EX"** = cliente do exterior no ERP: o selo mostra "Exterior" (só o texto; o valor do filtro continua EX).
- **Receita**: período em vigor escrito no topo; siglas das UFs no mapa; nomes das 8 maiores cidades
  quando um estado está filtrado; rótulo das barras não é mais cortado.
- **Carteira**: chip "Sem curva" (sem compra nos 12 meses fechados, ou novo do mês) — A + B + C + Sem curva
  = o total; "Receita perdida" em vermelho; botão de WhatsApp na lista do dia (número montado no servidor,
  mesma regra do `/celular`: só celular; exterior com o código do país); PDF da lista com quebra de linha.
- **Cockpit do vendedor**: voltar/trocar de vendedor no topo; o alerta "clientes em risco" abre a lista com
  o plano de ação de cada um. "Sem vendedor" (código 0/-1) não tem mais link para cockpit.
- **Radar**: no painel do cliente, ranking de vendedores do produto em 12 meses
  (`/api/radar/produto/<cod>/vendedores`), marcando quem vendeu para aquele cliente.
- **Gerencial**: "(Sem time)"/"(Sem RCA)" filtram com `time=sem`/`vendedor=sem` (antes abriam a empresa inteira).
- **Evolução**: o seletor "Universo" (Campo/Lojas/Telemarketing, da cópia) virou "Filial".
- **Cidades**: o extrator (`projetar.py`, fora deste repositório) grava a cidade do cliente em MAIÚSCULAS e,
  quando a UF bate, pelo nome da tabela de municípios — o cadastro tinha "SaO PAULO", "IçARA".

## Data da venda = EMISSÃO, e botão de filial em toda aba (16/12/2026)

- **Data da venda = emissão da nota** (`DATA_VENDA` no `redsis.py` do extrator, fora deste repositório), como no relatório
  "Ranking de vendas" do ERP, com que a empresa compara o painel. Antes era a data de saída (a do Tableau): nota emitida
  hoje com saída marcada para o fim do mês só aparecia no fim do mês. `faturamento_vendas.dtsaida` guarda essa data (o nome
  da coluna vem do produto). Emissão com ano absurdo cai para a saída.
- **Cada nota soma o cabeçalho** (produto + seguro + outras despesas): a diferença de arredondamento vai para o maior item.
- **Nota sem vendedor ou sem o NOME dele = SEM VENDEDOR (código 0)**, a linha em branco do relatório. Aparece no ranking de
  Vendedores (a soma fecha com a venda), mas não entra em nota, média da equipe nem alerta. O ranking de um período inclui
  quem vendeu nele mesmo que já tenha saído.
- Continuam fora da venda: **frete** (regra da empresa) e nota para o próprio grupo.
- **Botões de filial: `static/filial.js`**, o mesmo componente nas 15 abas do Comercial e nas 4 do Financeiro com filial (a DRE não
  tem: os custos estão lançados na Matriz). A filial escolhida fica lembrada ao trocar de aba (`sessionStorage`, limpa no
  login). Só admin e leitura; supervisor segue com o filtro da tela. A barra diz o que "filial" significa ali: a da NOTA
  (Dashboard, Receita, Metas, Categorias, Curva ABC), a do vendedor DONO DO CLIENTE (Carteira, Mix, Radar, Tendências,
  Gerencial, Recuperação, Tratativas, Evolução) ou a do VENDEDOR (Vendedores, Performance). Tela nova: `Filial.montar(...)`.
- **Mix**: filial e vendedor filtram no servidor, na lista inteira (antes só as 200 linhas da tela).
- **Gerencial**: CSV e PDF saem com a filial ou o vendedor aberto na tela.

## Metas = Dashboard (15/12/2026)

- **Realizado das Metas = a venda do Dashboard** (`faturamento_vendas`, data da SAÍDA). Vinha do `pcpedc` pela data do
  pedido, e o que foi pedido num mês e saiu no outro não batia. Total e linha da filial: filial da NOTA; linha do vendedor:
  tudo o que ele vendeu. A nota de Performance usa o mesmo número. O `pcpedc` segue gravado, mas sem tela que o leia.
- Com meta cadastrada só em algumas filiais, o total sem filtro soma só as filiais com meta (regra do produto).
- **"Hoje" do dado** (`provider_sql.hoje_analitico`) relê a cada minuto; antes ficava preso até o app reiniciar. O nº da
  carga entra na chave do cache (`_cache_ns`): chegou carga, todas as telas recalculam juntas.

## Levar uma melhoria do produto para cá
É cópia, não fork com histórico comum: aplicar à mão (patch do commit do produto) e conferir os arquivos da
tabela acima. **Nunca copie o produto por cima**: perde o sem custo, os rótulos e os nomes reais.

## Implantação
- Imagem: `ghcr.io/jogasolucoesempresarias-debug/qualigran:latest`, gerada pelo GitHub Actions a cada push
  na `main` (`.github/workflows/deploy.yml`).
- Stack: `deploy/stack-qualigran.yml` (modelo; os segredos ficam no Portainer, nunca no git).
- Endereço: `https://qualigran.jogasolucoes.com.br`.
- Banco do app: `qualigran_app`. O usuário `qualigran_app` é dono dele e só LÊ o `qualigran_analitico`.
- Depois do 1º deploy: `python -X utf8 init_db.py` dentro do contêiner (cria as tabelas e o admin).
