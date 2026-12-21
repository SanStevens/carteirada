<p align="center"><a href="#bugs-e-prs"><img src="https://img.shields.io/badge/%F0%9F%90%9E%20Bugs%20e%20PRs-leia%20antes%20de%20abrir-ef4444?style=for-the-badge" alt="Bugs e PRs: leia antes de abrir"></a></p>

> [!IMPORTANT]
> **Não é recomendação de investimento.** O Carteirada organiza, calcula e mostra números para você estudar. Ele não diz o que comprar nem o que vender, e "compra" e "venda" dentro do app são anotações na sua carteira, não ordens em corretora. Leia os [Termos de uso](./TERMOS.md) e a [Política de privacidade](./PRIVACIDADE.md).

> [!NOTE]
> **Não é sistema de trader.** O Carteirada é para quem investe e acompanha a própria carteira: a cotação do dia chega com cerca de 15 minutos de atraso e nada aqui manda ordem para corretora. A aba Trader é uma representação de estudo do pregão, inspirada na antiga corbeille (replay, backtest, gráfico técnico e opções), não uma plataforma para operar em tempo real. O imposto de day trade só aparece quando o seu extrato da B3 tem day trade. Ele não é o foco do app.

<div align="center">

<img src=".github/readme/carteirada.svg" width="112" alt="Carteirada" />

# Carteirada

**Sua carteira e a bolsa inteira, no seu computador.**

De graça, de código aberto, e os seus dados ficam neste computador.

[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-22c55e?style=flat-square)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3b82f6?style=flat-square&logo=python&logoColor=white)](https://www.python.org)
[![Nada para instalar](https://img.shields.io/badge/depend%C3%AAncias-nenhuma-4f46e5?style=flat-square)](#requisitos)
[![B3 desde 1986](https://img.shields.io/badge/B3-41%20anos%20de%20preg%C3%B5es-ffb000?style=flat-square)](#de-onde-vêm-os-dados)
[![Open source](https://img.shields.io/badge/open%20source-0800-d8f852?style=flat-square)](#)

<br />

<a href="#instalação-e-execução"><img src="https://img.shields.io/badge/%E2%AC%87%20Como%20instalar-7a4f00?style=for-the-badge" alt="Como instalar" height="44" /></a>
&nbsp;
<a href="https://x.com/mongarde"><img src="https://img.shields.io/badge/Siga%20no%20X-000000?style=for-the-badge&logo=x&logoColor=white" alt="Seguir @mongarde no X" height="44" /></a>

<br /><br />

<img src=".github/readme/inicio.png" alt="Carteirada: tela de início com patrimônio, gráfico, camadas da carteira e maiores posições" width="100%" />

</div>

## 🚧 Pedágio

O Carteirada é grátis. O pedágio não custa nada, só faz isso aqui antes de instalar:

- [ ] [Seguir o @mongarde no X](https://x.com/mongarde)
- [ ] [Cadastrar seu projeto no Mamãe Virei Dev](https://mamaevireidev.com.br)
- [ ] [Visitar o deidegraca.com.br](https://deidegraca.com.br)
- [ ] ⭐ Dar uma estrela aqui no Carteirada

Dentro do app o pedágio tem tela própria no menu, com um cafezinho opcional por Pix para quem quiser apoiar.

## Instalação rápida

**Mac ou Linux:**

```bash
git clone https://github.com/matheusmongarde/carteirada.git
cd carteirada
python3 iniciar.py
```

**Windows (PowerShell):**

```powershell
git clone https://github.com/matheusmongarde/carteirada.git
cd carteirada
python iniciar.py
```

O navegador abre em <http://127.0.0.1:8765> e o passo a passo de boas-vindas começa.

Não precisa de `pip`, `npm` nem conta em lugar nenhum: é só o Python que já vem no computador. Prefere clicar? Abra `Abrir Carteirada.command` no Mac (na primeira vez: botão direito › Abrir) ou `Abrir Carteirada.bat` no Windows.

## Atualizações

- **21/12/2026 · O Carteirada sem abrir o Carteirada.** Um widget mostra o dia da carteira, o próximo provento e o que caiu na conta sem abrir o navegador: na barra de menu do Mac (ou na bandeja do Windows), na área de trabalho em três tamanhos e num painel que abre ao passar o mouse. Dá para ligar e desligar o Carteirada por ele. Avisos do sistema só para o que pede ação ou é boa notícia: caiu na conta, data com amanhã, DARF vencendo e o fechamento do pregão. A extensão do Chrome põe a variação do dia no ícone e, nas páginas de ações do Investidor10, Status Invest e Google Finance, um selo com a sua posição naquele papel e a conta de "e se eu comprar mais aqui" (preço médio novo e quanto a renda sobe). Instala em **Ajustes › Widget**, num clique. O Windows está em teste.
- **20/12/2026 · Opções no imposto, data de aprovação dos dividendos e papéis com número no código.** Negócios com opções do extrato de Negociação entram no imposto pela regra da Receita: o resultado sai na venda, na recompra do que foi lançado ou no vencimento sem exercício, e no exercício o prêmio vai para o custo ou para a venda da ação (venda coberta exercida soma o prêmio à venda). Opção não vira posição da carteira. Os 10% sobre dividendos acima de R$ 50 mil no mês seguem a regra de transição da lei pela data de aprovação que a B3 publica (o Itaú aprovou em dezembro de 2025 proventos com data com em 2026 inteiro); sem ela, pela data com. B3SA3, B5P211, BDRs como M1TA34 e outros papéis com número na raiz do código voltam a entrar pelo extrato e a ter cotação. JCP creditado em dezembro e pago no ano seguinte não entra mais nas duas declarações. ETFs que já saíram da bolsa são reconhecidos pelo nome.
- **20/12/2026 · Cada papel no imposto certo, inclusive os que saíram da bolsa.** Fundo que já saiu da bolsa (incorporado ou encerrado) não está no catálogo do mercado e caía como "papel desconhecido", calculado a 15%. Um FII nessa situação paga 20%. Agora o imposto confere o tipo de cada papel no histórico oficial de pregões da B3, que guarda também quem já saiu, e onde a B3 é clara vale ela: isso também corrigiu papéis que o catálogo marcava errado (ação marcada como Fiagro, fundos de infraestrutura isentos marcados como FII, FII marcado como ETF, units marcadas como ETF). Papel que o importador não achou no catálogo não ganha mais a isenção de R$ 20 mil das ações. Recibo de subscrição de fundo segue o fundo. FIDC, FIP e fundos fiscais (FINAM, FINOR, FISET) vão para "Para conferir", e o aviso agora explica que o imposto muda com o tipo do papel.
- **20/12/2026 · ETF com classe própria e Tesouro a mercado.** ETF (BOVA11, IVVB11, B5P211 e os outros) agora é a classe ETFs, com meta própria na carteira ideal: antes o extrato importado jogava todo ETF em Ações e a meta de ETFs ficava zerada. Quem já tinha ETF em Ações ou em "Exterior / ETFs" passa para ETFs uma vez, na abertura, e uma meta de Exterior antiga ganha aviso para conferir. Nos alertas, nas camadas do Início, nas crises e nas estratégias, o ETF conta pelo que carrega: ETF de Ibovespa é bolsa Brasil, de S&P é exterior, de IMA-B é renda fixa. Tesouro Direto passa a valer o preço de resgate de hoje, pela base pública do Tesouro Transparente, com a curva do lado: a mercado é o que você recebe vendendo hoje, na curva é o que ele paga se levar até o vencimento. CDB e outros títulos continuam na curva. Aporte em renda fixa rende só a partir do dia em que entrou (antes contava desde a primeira aplicação).
- **20/12/2026 · Imposto e declaração como um investidor sério confere.** Venda com lucro e venda com prejuízo de ações no mesmo mês isento se compensam antes da isenção, e só o saldo positivo vai para isentos. JCP entra na declaração do ano em que foi creditado, com 17,5% só para o creditado a partir de 2026, e o creditado e ainda não pago vira a linha 99·07 de Bens e Direitos. O app diz se a bolsa obriga você a declarar (vendas acima de R$ 40 mil ou ganho tributável no ano). Os proventos que caíram na conta pelo extrato de Movimentação da B3 viram a referência: o valor do extrato vale na declaração, na aba Proventos e no card, e o app mostra onde a estimativa era diferente e o que só o extrato tem. Recibo de subscrição e direito de FII entram como compra do papel; incorporação e troca de código levam o custo para o papel novo; uma regra só de quantidade vale em todas as telas. Compra e venda ganham o campo Custos da nota, que entra no preço médio e no resultado. DARF vencido mostra multa e juros pela Selic (Lei 9.430/96). ETF de renda fixa sai do DARF (o IR é retido na fonte) e vai para tributação exclusiva com o código 07·08. Renda fixa da carteira entra em Bens e Direitos com o código certo (04·02, 04·03 para LCI e LCA, 04·01 poupança) pelo valor aplicado em 31/12. Extrato importado antes de o app guardar a corretora ganha aviso para reimportar, que preenche sem duplicar.
- **20/12/2026 · Corretora no lançamento à mão.** Compra e venda digitadas ou coladas por CSV agora têm a corretora (com sugestão das que você já usa), e a lista de Compras e vendas mostra "informar" nas linhas sem ela. O nome digitado bate com o do extrato da B3 ("XP" é a mesma "XP INVESTIMENTOS CCTVM S/A"). Linha sem corretora conta na única corretora do dia; se houver mais de uma, o imposto avisa e pede a corretora em vez de adivinhar.
- **20/12/2026 · Imposto pela regra de cada papel.** As regras da Receita por tipo de papel (ação, unit, FII, Fiagro, FI-Infra, ETF, BDR, direito de subscrição, opção) ficaram numa tabela só, que a apuração, a declaração e o pacote para baixar leem. Day trade agora é só no mesmo dia na mesma corretora: quem vende numa corretora e compra na outra no mesmo dia faz operação comum, com isenção e preço médio certos (o extrato da B3 passa a guardar a corretora; reimportar completa as linhas antigas). Amortização de FII e Fiagro abate o custo das cotas, o que evita prejuízo inventado na venda. Direito de subscrição recebido e vendido entra com custo zero, a 15%, sem a isenção de R$ 20 mil. Bonificação ganha um card para informar o custo por ação que a empresa atribui, que soma ao preço médio. Na declaração, dividendo de BDR sai dos isentos e vai para Rendimentos Tributáveis do Exterior, provento de ETF fica em "a conferir", e Fiagro e BDR ganham os códigos de Bens e Direitos (07·02 e 04·04).
- **20/12/2026 · Importação sem dobrar e imposto sem prejuízo inventado.** Importar os dois extratos da B3 (Negociação e Movimentação) ou colar o mesmo CSV de novo não dobra mais a posição: compra e venda contam pela soma do dia no papel. Quem digitou a carteira à mão e depois importa o extrato fica com as compras do extrato, e a data informada vale só para o que veio antes dele. A fração que a B3 leiloa entra com o preço do leilão em vez de R$ 0 (que virava prejuízo e baixava o imposto devido). Dividendo acima de R$ 50 mil no mês da mesma empresa retém 10% nas três telas, como manda a Lei 15.270/2025. O CSV aceita as linhas sem cabeçalho, como a tela pede, e mostra o que entrou. Liquidação de antes de 27/05/2019 volta 3 pregões (era D+3). A cotação da sua chave de API não some quando ela falha numa rodada.
- **19/12/2026 · Proventos, imposto e carteira na mesma conta.** Quem digita a carteira à mão agora diz desde quando tem cada papel (no cadastro, ou depois, pelo card "Faltam as datas" em Proventos e em Imposto) e a posição entra no histórico com essa data, já contando desdobramentos e bonificações do caminho; a explicação fica escrita na própria linha do histórico. Adicionar um papel que já está na carteira soma na posição em vez de criar outra linha. A aba Proventos, a aba Imposto e o card da carteira passaram a ler a mesma lista de pagamentos e a contar a mesma quantidade em cada data de corte: Fiagro e FII que uma das fontes parou de atualizar voltaram a aparecer nas três, dois pagamentos no mesmo dia não se sobrepõem mais e o card mostra o que caiu na conta nos últimos 12 meses. O imposto diz se a posição veio do extrato da B3 ou de uma data informada, e usa os proventos já baixados enquanto a memória da bolsa não termina. O JCP pago a partir de 2026 retém 17,5% em todas as telas (Lei Complementar 224/2025).
- **19/12/2026 · Casa arrumada para abrir.** A primeira sincronização da bolsa caiu de 20 para 10 minutos: os proventos e desdobramentos agora são coletados por três operários ao mesmo tempo, com freio se a fonte reclamar. O gráfico do patrimônio termina no mesmo número do topo da tela, e quando uma fonte atrasa um dia o app completa o último pregão pelo arquivo oficial da B3. Uma fonte com endereço fora do ar não trava mais a tela por 20 segundos. O que não veio na primeira tentativa é buscado de novo sozinho. Os [Termos de uso](./TERMOS.md) e a [Política de privacidade](./PRIVACIDADE.md) abrem dentro do app, na primeira tela e em **Conexões › Termos e privacidade**. A carteira de exemplo só é criada uma vez.

## Sobre

O Carteirada junta num programa só o que o investidor costuma abrir em cinco abas: a carteira, os proventos, o imposto, a bolsa inteira com balanços oficiais, os métodos dos grandes investidores, o pregão ao vivo e os alertas. Ele roda no seu computador, guarda tudo num banco SQLite na pasta `data/` e busca cotações e balanços direto nas fontes públicas.

> Feito para quem está começando, para quem já vive de dividendos e para quem opera no dia. Nenhuma função é paga e nenhuma fica escondida atrás de plano.

<p align="center">
<img src=".github/readme/carteira.png" alt="Carteira: patrimônio, alocação por classe, proventos e posições" width="49%" />
<img src=".github/readme/ativo.png" alt="Página do ativo: cotação, o que chama atenção, indicadores e histórico" width="49%" />
</p>

## O que o sistema reúne

- **Início:** patrimônio com gráfico, camadas da carteira (renda variável, exterior e renda fixa), maiores posições, o que pode acontecer com a sua carteira agora e as notícias do dia.
- **Carteira:** posições por classe, compras e vendas, proventos recebidos e a receber, imposto e metas. O extrato da B3 (Área do Investidor) entra por planilha e a carteira é montada a partir dele.
- **Oportunidades:** descobertas do dia e radar de dividendos.
- **Mercado:** a B3 inteira para explorar, as pagadoras da bolsa, a lente dos lobos e as crises com os documentos da época. Cada ativo tem página própria com resumo, indicadores, resultados, dividendos, bola de neve, estratégias, lobos, crises e concorrentes.
- **Trader:** representação de estudo do pregão, inspirada na antiga corbeille (o pregão de viva-voz): negócio a negócio com o atraso da B3, gráfico técnico, opções, backtest e replay. Não é plataforma para operar.
- **Estratégias:** 24 métodos (All Weather, Permanent Portfolio, Dividend Growth, GARP e outros) comparados com a sua carteira regra por regra, criador de regras próprias e carteiras de teste.
- **Alertas:** avisos no app, por e-mail e no WhatsApp, e uma porta para o seu próprio robô consultar a carteira.
- **Conexões:** IA com a sua chave, preço da sua conta brapi, memória da bolsa, primeiros passos e termos.

<p align="center">
<img src=".github/readme/estrategias.png" alt="Estratégias: a sua carteira comparada com as regras de cada método" width="100%" />
</p>

## De onde vêm os dados

| Dado | Fonte | Situação mostrada na tela |
| --- | --- | --- |
| Pregões da B3 desde 1986 | Arquivo oficial de cotações históricas da B3 | fechamento oficial |
| Cotação do dia na B3 | B3 e TradingView (atraso de cerca de 15 min) | ao vivo / atrasado / fechamento / sem negócio hoje |
| Histórico, proventos e desdobramentos | Yahoo Finance e Fundamentus, conferidos com o arquivo da B3 | data do dado |
| Balanços do Brasil | CVM Dados Abertos (anual e trimestral) | trimestre e versão entregue |
| Ações e ETFs dos EUA | TradingView | atrasado N min / fechamento |
| Cripto | Binance | ao vivo |
| Juros, inflação e câmbio | Banco Central, FRED e AwesomeAPI | data do dado |
| Notícias | Portais de notícia públicos | hora da matéria |

Sem internet o app continua abrindo com o último valor gravado, marcado como desatualizado, e volta sozinho quando a fonte responde. Dado de terceiro pode chegar atrasado ou errado: confira na fonte oficial antes de decidir qualquer coisa.

## IA, WhatsApp e robôs

Tudo aqui é opcional e fica desligado até você ligar.

| Recurso | Como funciona | Onde ligar |
| --- | --- | --- |
| **IA com a sua chave** | Ollama e LM Studio (rodam no seu computador), ChatGPT, Claude, Gemini, Grok, DeepSeek, Groq, OpenRouter ou qualquer serviço compatível. A chave fica no cofre do sistema, fora do banco. | Conexões |
| **WhatsApp** | Os avisos chegam numa conversa que você escolhe, e o que você escrever lá ("comprei 10 PETR4 a 40,50") entra na carteira. Precisa do Node 20+ e de `npm install --prefix whatsapp`. | Alertas ou Conexões |
| **E-mail** | Os mesmos avisos pela caixa de entrada, com o SMTP do seu provedor. | Alertas ou Conexões |
| **Robôs de fora** | Ligue o seu ChatGPT, Grok, Claude ou um script por API (`/api/bot/acao`) ou MCP (`/mcp`). Ele consulta a carteira e anota compra e venda, ou fica só em consulta. | Alertas › Robôs de fora |

> ⚠️ **A biblioteca do WhatsApp não é oficial.** Ela conecta o seu número como um aparelho a mais, igual ao WhatsApp Web, sem aval da Meta: uso agressivo pode bloquear o número. O Carteirada só fala na conversa que você escolheu e, por padrão, só obedece às suas próprias mensagens.

> 🤖 **A IA analisa junto com você, nunca recomenda compra ou venda.** Quando a IA está ligada, a pergunta e os números da carteira vão para o provedor que você escolheu.

Para apps de IA que só falam MCP por linha de comando, cadastre no app de IA a ponte que vem no projeto, com a chave gerada em **Robôs de fora** na variável `CARTEIRADA_CHAVE`:

```bash
python3 /caminho/para/carteirada/ferramentas/mcp_carteirada.py
```

## Tecnologias

- **Servidor:** Python, só com a biblioteca padrão.
- **Interface:** HTML, CSS e JavaScript puros, sem etapa de build.
- **Persistência:** SQLite local, em `data/carteirada.db` (a sua carteira) e `data/bolsa.db` (a memória da bolsa).
- **Opcional:** Node.js e Baileys, só para a ponte do WhatsApp.

## Requisitos

- Python 3.10 ou superior.
- Cerca de 1 GB livre em disco para a memória da bolsa.
- Internet na primeira abertura, para baixar a história dos pregões.
- Node.js 20 ou superior, só se for usar o WhatsApp.

## Instalação e execução

```bash
git clone https://github.com/matheusmongarde/carteirada.git
cd carteirada
python3 iniciar.py        # no Windows: python iniciar.py
```

Abra <http://127.0.0.1:8765>. Para fechar, `Ctrl+C` no Terminal.

Para usar outra porta ou outro lugar para os dados:

```bash
PORT=9000 CARTEIRADA_DB_PATH=/caminho/carteirada.db python3 iniciar.py
```

### Como atualizar

Dentro da pasta do Carteirada, com ele parado:

```bash
cp -r data data-backup   # backup antes de tudo (no Windows: Copy-Item data data-backup -Recurse)
git pull
python3 iniciar.py
```

### Abrir pelo celular na mesma rede

```bash
CARTEIRADA_REDE=192.168.0.10 python3 iniciar.py   # troque pelo IP deste computador na sua rede
```

Depois abra `http://192.168.0.10:8765` no celular.

> ⚠️ **O Carteirada não tem senha.** Com a rede aberta, quem estiver no mesmo Wi-Fi vê e altera tudo. Use só em rede de casa e **nunca exponha o app na internet**.

## Primeiro acesso

Na primeira vez que abre, o Carteirada mostra o passo a passo de boas-vindas:

1. **Apresentação** do que o app faz, com os Termos e a Privacidade a um clique.
2. **Pedágio:** seguir quem fez.
3. **Como começar:** só olhar com a carteira de exemplo, trazer o extrato da B3 ou cadastrar os ativos à mão.
4. **Memória da bolsa:** o download dos pregões desde 1986. Dá para entrar enquanto baixa.

Os preços dos pregões chegam em cerca de 4 minutos e a sincronização completa, com proventos e conferências, leva por volta de 10. As telas já funcionam enquanto ela anda e se atualizam sozinhas quando o dado chega.

Para usar a sua carteira de verdade: **Carteira › Compras e vendas › Importar extrato da B3**, com a planilha de Negociação ou Movimentação baixada na Área do Investidor. Depois, em **Carteira › Posições**, clique em **Usar meu extrato da B3**.

## Comandos disponíveis

| Comando | Uso |
| --- | --- |
| `python3 iniciar.py` | Abre o Carteirada e o navegador. |
| `python3 app.py` | Só o servidor, sem abrir o navegador. |
| `python3 -m unittest discover -s tests` | Roda os 384 testes, cada um com banco próprio. |
| `npm install --prefix whatsapp` | Instala a biblioteca do WhatsApp (opcional). |
| `node ferramentas/qr_pix.mjs` | Gera de novo o QR do Pix da tela de Pedágio, se você trocar a chave. |

## Estrutura do projeto

```text
app.py                  Servidor e rotas
iniciar.py              Abre o app e o navegador
src/                    Regras de negócio, coleta de dados e contas
src/bolsa_historica.py  Sincronização dos pregões da B3 desde 1986
src/rotinas.py          Preparação automática e rotinas periódicas
src/vivo.py             Entrega rápida das telas enquanto o dado novo chega
static/                 Interface (HTML, CSS e JavaScript)
tests/                  Testes automáticos
whatsapp/               Ponte local do WhatsApp (Node, opcional)
ferramentas/            Ponte MCP e gerador do QR do Pix
widget/                 Widget da barra do Mac, da bandeja do Windows e extensão do Chrome
data/                   Seus dados: banco, memória da bolsa e sessão do WhatsApp
```

## Dados e segurança

Ao instalar ou usar o Carteirada você concorda com os [Termos de uso](./TERMOS.md) e com a [Política de privacidade](./PRIVACIDADE.md). Os dois também abrem dentro do app.

- Seus dados ficam na pasta `data/`. O projeto não tem servidor, cadastro, telemetria nem anúncio, e não recebe nada seu.
- Chaves de IA e senha de e-mail ficam no cofre do sistema ou só na memória da sessão, nunca no banco.
- Faça backup da pasta `data/` antes de atualizar.
- **Não publique nem inclua `data/`, bancos SQLite ou a sessão do WhatsApp em commits, pacotes ou capturas de tela.** A pasta já está no `.gitignore`.
- A chave dos robôs é guardada só como resumo (hash) e pode ser desligada na tela onde foi criada. Trate-a como senha.
- O servidor só responde para o próprio computador, a menos que você ligue a rede local.
- Os cálculos de imposto são apoio para conferência: a responsabilidade pela declaração é sua.

### Segurança testada

Última rodada: **20/12/2026**, em cima do que está neste repositório.

| Ferramenta | O que testa | Resultado |
| --- | --- | --- |
| [gitleaks](https://github.com/gitleaks/gitleaks) | Senhas, chaves e tokens no código e em todo o histórico do git | ✅ Nenhum segredo real. Um aviso falso: o nome do serviço usado no cofre do sistema |
| [Trivy](https://github.com/aquasecurity/trivy) | Dependências com falha conhecida e segredos | ✅ 0 vulnerabilidades nas dependências da ponte do WhatsApp |
| Testes próprios (`tests/`) | Contas da carteira, imposto, proventos, coleta, robôs e conexões | ✅ 384 testes passando |

Achou uma falha? Abra uma [issue](../../issues) descrevendo o problema (sem publicar dados de ninguém) que a gente corrige.

## Documentação relacionada

- [Termos de uso](./TERMOS.md)
- [Política de privacidade](./PRIVACIDADE.md)
- [Licença MIT](./LICENSE)

## Projeto

Carteirada é desenvolvido por [Matheus Mongarde](https://github.com/matheusmongarde). As novidades saem primeiro no X: [@mongarde](https://x.com/mongarde).

Os nomes de investidores e de métodos aparecem como crédito do método estudado. Não há vínculo, patrocínio nem aval de nenhuma pessoa, empresa ou bolsa citada.

## Widget (Mac, Windows e Chrome)

Para ver a carteira sem abrir o app: em **Ajustes › Widget**, clique em **Instalar**. O próprio Carteirada monta o widget neste computador, sem conta de desenvolvedor e sem baixar nada de fora (no Windows ele baixa só a biblioteca do WebView2 da Microsoft). O widget abre sozinho quando o computador liga.

- **Mac:** ícone na barra de menu e, se quiser, um widget na área de trabalho ao lado dos widgets da Apple. Pelo terminal: `python3 widget/mac/instalar.py` (e `--remover` para tirar).
- **Windows (em teste):** ícone na bandeja, no menu Iniciar e na área de trabalho. Pelo terminal: dois cliques em `widget/windows/Instalar widget.bat`. Se algo não funcionar, abra uma issue com o arquivo `%LOCALAPPDATA%\Carteirada\Widget\widget.log`.
- **Chrome:** em `chrome://extensions`, ligue o Modo do desenvolvedor e carregue a pasta `widget/chrome`. Funciona com o widget instalado.

Os números saem do Carteirada deste computador e não vão para lugar nenhum. Os valores em reais começam escondidos (aparecem ao passar o mouse).

## Bugs e PRs

**Este projeto é de vocês.** O código está inteiro aqui, de graça. Baixe, modifique, adapte e deixe do seu jeito: foi para isso que ele foi aberto.

**Não aceitamos Pull Requests.** 🙏 Não é falta de humildade: PR foge do escopo do projeto e atrapalha o desenvolvimento local. Quer algo diferente? Faça um fork e deixe do seu jeito.

**Achou um bug ou um problema?** Abra uma [issue](../../issues) contando o que aconteceu e como reproduzir, ou chame o [@mongarde](https://x.com/mongarde) no X. A gente vai ter o maior prazer do mundo em corrigir. 🧡

**Não colocamos empresas comerciais nos nossos projetos.** Todas as funções são grátis, 0800, para todo mundo. Integração, patrocínio ou serviço pago de terceiro não entra, nem por PR nem por issue.

**Bots abrindo PR e issue automática:** economizem seus tokens. Vão ser fechados sem leitura. 😄
